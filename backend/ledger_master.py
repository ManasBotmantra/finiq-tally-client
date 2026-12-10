"""
Helper module: Fetch all ledgers from Tally, organise them under their groups
in a hierarchical structure, and produce a JSON dict + an Excel workbook (as bytes).
"""

import re
from collections import defaultdict
from xml.sax.saxutils import escape

import requests
from lxml import etree

# ---------------------------------------------------------------------------
# Constants / style helpers
# ---------------------------------------------------------------------------

NUMERIC_CHAR_REF_RE = re.compile(r"&#(x?[0-9A-Fa-f]+);")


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
    """Return True if the character/codepoint is allowed in XML 1.0 documents."""
    code = ch if isinstance(ch, int) else ord(ch)
    return (
        code in (0x9, 0xA, 0xD)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )


def _sanitize_xml_text(text: str) -> str:
    """Remove invalid XML 1.0 characters and invalid numeric char references."""
    cleaned = "".join(ch for ch in text if _is_valid_xml_char(ch))

    def _sanitize_charref(match: re.Match) -> str:
        token = match.group(1)
        try:
            codepoint = int(token[1:], 16) if token.lower().startswith("x") else int(token)
        except ValueError:
            return ""
        return match.group(0) if _is_valid_xml_char(codepoint) else ""

    return NUMERIC_CHAR_REF_RE.sub(_sanitize_charref, cleaned)


def fetch_xml(tally_url: str, xml_payload: str) -> etree._Element:
    """Send XML request to Tally and return the parsed root element."""
    response = requests.post(tally_url, data=xml_payload, timeout=30)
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
    if response.apparent_encoding:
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
    for comp in root.findall(".//COMPANY"):
        name = (comp.get("NAME") or comp.findtext("NAME") or "").strip()
        if name:
            names.add(name)

    if not names:
        for name_node in root.findall(".//COMPANYNAME"):
            name = (name_node.text or "").strip()
            if name:
                names.add(name)

    return sorted(names, key=str.casefold)


def resolve_company_name(tally_url: str, company_name: str) -> str:
    """Resolve company name (case-insensitive); raise ValueError if not found."""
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


def fetch_groups(tally_url: str, company_name: str | None = None) -> dict[str, str]:
    """Fetch all groups from Tally. Returns {group_name: parent_group_name}."""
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
    groups: dict[str, str] = {}
    for grp in root.findall(".//GROUP"):
        name = grp.get("NAME") or grp.findtext("NAME") or ""
        parent = (grp.findtext("PARENT") or "").strip()
        if name:
            groups[name] = parent
    return groups


def fetch_ledgers(tally_url: str, company_name: str | None = None) -> list[dict]:
    """Fetch all ledgers from Tally. Returns list of {name, parent} dicts."""
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="LedgerCollection",
            collection_name="LedgerCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )
    ledgers: list[dict] = []
    for led in root.findall(".//LEDGER"):
        name = led.get("NAME") or led.findtext("NAME") or ""
        parent = (led.findtext("PARENT") or "").strip()
        if name:
            ledgers.append({"name": name, "parent": parent})
    return ledgers


# ---------------------------------------------------------------------------
# Hierarchy builder
# ---------------------------------------------------------------------------

def build_hierarchy(groups: dict[str, str], ledgers: list[dict]) -> dict:
    """
    Build a nested dict:
    {
      "Group Name": {
        "groups": { ... nested sub-groups ... },
        "ledgers": ["Ledger 1", "Ledger 2", ...]
      }
    }
    """
    children_groups: dict[str, list[str]] = defaultdict(list)
    for name, parent in groups.items():
        children_groups[parent].append(name)

    group_ledgers: dict[str, list[str]] = defaultdict(list)
    for led in ledgers:
        group_ledgers[led["parent"]].append(led["name"])

    def build_subtree(group_name: str) -> dict:
        node: dict = {}
        sub_groups = sorted(children_groups.get(group_name, []))
        if sub_groups:
            node["groups"] = {sg: build_subtree(sg) for sg in sub_groups}
        leds = sorted(group_ledgers.get(group_name, []))
        if leds:
            node["ledgers"] = leds
        return node

    root_parent = "Primary"
    tree: dict = {rg: build_subtree(rg) for rg in sorted(children_groups.get(root_parent, []))}

    for key in ("", root_parent):
        orphan_ledgers = sorted(group_ledgers.get(key, []))
        if orphan_ledgers:
            tree.setdefault("_ungrouped_ledgers", []).extend(orphan_ledgers)

    return tree


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_ledger_master_data(tally_url: str, company_name: str) -> tuple[dict, str]:
    """
    Resolve company, fetch groups + ledgers, build hierarchy.

    Returns:
        (hierarchy_dict, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)
    groups = fetch_groups(tally_url, company_name=resolved)
    ledgers = fetch_ledgers(tally_url, company_name=resolved)
    hierarchy = build_hierarchy(groups, ledgers)
    return hierarchy, resolved
