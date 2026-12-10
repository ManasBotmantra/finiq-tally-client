"""
Helper module: Fetch supplier (vendor) masters from Tally for a given
ledger group path (defaults to "Sundry Creditors"), and produce a JSON
list + a styled Excel workbook (as bytes).
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

import requests
from lxml import etree

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_SUPPLIER_GROUP = "Sundry Creditors"
NUMERIC_CHAR_REF_RE = re.compile(r"&#(x?[0-9A-Fa-f]+);")
PLACEHOLDER_TAX_ID_VALUES = {
    "na",
    "none",
    "nil",
    "null",
    "notapplicable",
    "notavailable",
}


# ---------------------------------------------------------------------------
# XML utilities
# ---------------------------------------------------------------------------

def _build_collection_request(
    request_id: str,
    collection_name: str,
    collection_type: str,
    fetch_fields: str,
    company_name: str | None = None,
) -> str:
    company_var = (
        f"\n      <SVCURRENTCOMPANY>{escape(company_name)}</SVCURRENTCOMPANY>"
        if company_name
        else ""
    )
    return f"""
<ENVELOPE>
 <HEADER>
    <VERSION>1</VERSION>
    <TALLYREQUEST>Export</TALLYREQUEST>
    <TYPE>Collection</TYPE>
    <ID>{request_id}</ID>
 </HEADER>
 <BODY>
    <DESC>
        <STATICVARIABLES>
            <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>{company_var}
        </STATICVARIABLES>
        <TDL>
            <TDLMESSAGE>
                <COLLECTION NAME="{collection_name}">
                    <TYPE>{collection_type}</TYPE>
                    <FETCH>{fetch_fields}</FETCH>
                </COLLECTION>
            </TDLMESSAGE>
        </TDL>
    </DESC>
 </BODY>
</ENVELOPE>
"""


def _is_valid_xml_char(ch: str | int) -> bool:
    code = ch if isinstance(ch, int) else ord(ch)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )


def _sanitize_xml_text(text: str) -> str:
    cleaned = "".join(ch for ch in text if _is_valid_xml_char(ch))

    def _sanitize_charref(match: re.Match) -> str:
        token = match.group(1)
        try:
            codepoint = int(token[1:], 16) if token.lower().startswith("x") else int(token)
        except ValueError:
            return ""
        return match.group(0) if _is_valid_xml_char(codepoint) else ""

    return NUMERIC_CHAR_REF_RE.sub(_sanitize_charref, cleaned)


def _normalize(text: str | None) -> str:
    return (text or "").strip()


def _normalize_key(text: str | None) -> str:
    return _normalize(text).casefold()


def _normalize_tax_id(text: str | None) -> str | None:
    value = _normalize(text)
    if not value:
        return None

    value = re.sub(r"[\x00-\x1F\x7F]+", " ", value).strip()
    value = re.sub(r"\s+", " ", value)
    if not value:
        return None

    placeholder_key = re.sub(r"[^A-Za-z0-9]+", "", value).casefold()
    if placeholder_key in PLACEHOLDER_TAX_ID_VALUES:
        return None

    return value


def _extract_vendor_tax_id(ledger: etree._Element) -> str | None:
    candidates: list[str | None] = [
        ledger.findtext("VATTINNUMBER"),
        ledger.findtext("VATINNUMBER"),
        ledger.findtext("PARTYGSTIN"),
        ledger.findtext("GSTIN"),
    ]
    candidates.extend(node.text for node in ledger.findall(".//LEDGSTREGDETAILS.LIST/GSTIN"))

    for candidate in candidates:
        normalized = _normalize_tax_id(candidate)
        if normalized:
            return normalized

    return None


def fetch_xml(tally_url: str, xml_payload: str) -> etree._Element:
    """Send XML request to Tally and return the parsed root element."""
    response = requests.post(tally_url, data=xml_payload, timeout=300)
    response.raise_for_status()

    raw = response.content
    strict_parser = etree.XMLParser(recover=False, huge_tree=True)
    recover_parser = etree.XMLParser(recover=True, huge_tree=True)

    try:
        return etree.fromstring(raw, parser=strict_parser)
    except etree.XMLSyntaxError:
        pass

    encodings: list[str] = []
    if response.encoding:
        encodings.append(response.encoding)
    if getattr(response, "apparent_encoding", None):
        encodings.append(response.apparent_encoding)
    encodings.extend(["utf-8", "cp1252", "latin-1"])

    seen: set[str] = set()
    for encoding in encodings:
        normalized = (encoding or "").strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)

        try:
            decoded = raw.decode(normalized)
        except UnicodeDecodeError:
            continue

        cleaned = _sanitize_xml_text(decoded)
        try:
            return etree.fromstring(cleaned.encode("utf-8"), parser=strict_parser)
        except etree.XMLSyntaxError:
            try:
                return etree.fromstring(cleaned.encode("utf-8"), parser=recover_parser)
            except etree.XMLSyntaxError:
                continue

    cleaned = _sanitize_xml_text(raw.decode("utf-8", errors="replace"))
    return etree.fromstring(cleaned.encode("utf-8"), parser=recover_parser)


# ---------------------------------------------------------------------------
# Tally data fetchers
# ---------------------------------------------------------------------------

def fetch_companies(tally_url: str) -> list[str]:
    """Fetch all loaded company names from Tally."""
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="CompanyCollection",
            collection_name="CompanyCollection",
            collection_type="Company",
            fetch_fields="Name",
        ),
    )

    names: set[str] = set()
    for company in root.findall(".//COMPANY"):
        name = _normalize(company.get("NAME") or company.findtext("NAME"))
        if name:
            names.add(name)

    if not names:
        for node in root.findall(".//COMPANYNAME"):
            name = _normalize(node.text)
            if name:
                names.add(name)

    return sorted(names, key=str.casefold)


def resolve_company_name(tally_url: str, company_name: str) -> str:
    """Resolve company name case-insensitively; raise ValueError if not found."""
    available = fetch_companies(tally_url)
    if not available:
        raise RuntimeError(
            "No companies found in Tally. Load/open at least one company and retry."
        )

    lookup = {name.casefold(): name for name in available}
    resolved = lookup.get(company_name.strip().casefold())
    if resolved:
        return resolved

    available_str = ", ".join(available)
    raise ValueError(
        f"Company '{company_name}' not found in Tally. Available companies: {available_str}"
    )


def fetch_group_parent_map(tally_url: str, company_name: str) -> dict[str, str]:
    """Fetch all groups and build a map of group -> parent group (casefolded keys)."""
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="GroupCollection",
            collection_name="GroupCollection",
            collection_type="Group",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )

    group_parent_map: dict[str, str] = {}
    for group in root.findall(".//GROUP"):
        group_name = _normalize(group.get("NAME") or group.findtext("NAME"))
        parent_name = _normalize(group.findtext("PARENT"))
        if not group_name:
            continue
        group_parent_map[_normalize_key(group_name)] = _normalize_key(parent_name)

    return group_parent_map


def _belongs_to_group(parent_name: str, target_group: str, group_parent_map: dict[str, str]) -> bool:
    """Return True when parent group is target_group itself or any descendant of it."""
    target_key = _normalize_key(target_group)
    current_key = _normalize_key(parent_name)
    visited: set[str] = set()

    while current_key and current_key not in visited:
        if current_key == target_key:
            return True
        visited.add(current_key)
        current_key = group_parent_map.get(current_key, "")

    return False


def fetch_suppliers(
    tally_url: str,
    company_name: str,
    supplier_group: str = DEFAULT_SUPPLIER_GROUP,
) -> list[dict]:
    """
    Fetch ledgers whose parent group belongs to *supplier_group* at any level in the
    group hierarchy (direct group or nested subgroup).

    Returns a list of dicts:
        {supplier_ledger, supplier_name, supplier_trn}
    """
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="SupplierLedgerCollection",
            collection_name="SupplierLedgerCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent, VATTINNUMBER, GSTIN, PARTYGSTIN, LEDGSTREGDETAILS.GSTIN",
            company_name=company_name,
        ),
    )

    group_parent_map = fetch_group_parent_map(tally_url, company_name)
    suppliers: list[dict] = []

    for ledger in root.findall(".//LEDGER"):
        parent = _normalize(ledger.findtext("PARENT"))
        if not _belongs_to_group(parent, supplier_group, group_parent_map):
            continue

        name = _normalize(ledger.get("NAME") or ledger.findtext("NAME"))
        if not name:
            continue

        trn = _extract_vendor_tax_id(ledger)
        suppliers.append(
            {
                "supplier_ledger": name,
                "supplier_trn": trn,
            }
        )

    suppliers.sort(key=lambda row: row["supplier_ledger"].casefold())
    return suppliers


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_supplier_master_data(
    tally_url: str,
    company_name: str,
    supplier_ledger_group: str = DEFAULT_SUPPLIER_GROUP,
) -> tuple[list[dict], str]:
    """
    Resolve company and fetch suppliers under *supplier_ledger_group*.

    Returns:
        (supplier_rows, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)
    group = supplier_ledger_group.strip() or DEFAULT_SUPPLIER_GROUP
    suppliers = fetch_suppliers(tally_url, resolved, supplier_group=group)
    return suppliers, resolved
