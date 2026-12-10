"""
Helper module: Fetch inventory master from Tally for one validated company.

Returned payload structure:
{
  "company": "...",
  "godowns": ["Main Location", ...],
  "units":   ["Ctn", "Kg", "PCS", ...],
  "purchase_accounts": ["Purchases", "Import Purchases", ...],
  "stock_items": [
    {"item_name": "...", "stock_group": "...", "top_group": "...", "base_unit": "..."},
    ...
  ]
}
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

import requests
from lxml import etree

# Default root group name in Tally for purchase ledgers (case-insensitive match)
DEFAULT_PURCHASE_ROOT_GROUP = "Purchase Accounts"

NUMERIC_CHAR_REF_RE = re.compile(r"&#(x?[0-9A-Fa-f]+);")


# ---------------------------------------------------------------------------
# XML transport helpers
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

    def _sanitize_charref(match: re.Match[str]) -> str:
        token = match.group(1)
        try:
            codepoint = int(token[1:], 16) if token.lower().startswith("x") else int(token)
        except ValueError:
            return ""
        return match.group(0) if _is_valid_xml_char(codepoint) else ""

    return NUMERIC_CHAR_REF_RE.sub(_sanitize_charref, cleaned)


def _fetch_xml(tally_url: str, xml_payload: str) -> etree._Element:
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
# Utilities
# ---------------------------------------------------------------------------


def _norm(text: str | None) -> str:
    return (text or "").strip()


def _norm_key(text: str | None) -> str:
    return _norm(text).casefold()


# ---------------------------------------------------------------------------
# Company resolution
# ---------------------------------------------------------------------------


def fetch_companies(tally_url: str) -> list[str]:
    root = _fetch_xml(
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
        name = _norm(company.get("NAME") or company.findtext("NAME"))
        if name:
            names.add(name)
    if not names:
        for node in root.findall(".//COMPANYNAME"):
            name = _norm(node.text)
            if name:
                names.add(name)
    return sorted(names, key=str.casefold)


def resolve_company_name(tally_url: str, company_name: str) -> str:
    available = fetch_companies(tally_url)
    if not available:
        raise RuntimeError(
            "No companies found in Tally. Load/open at least one company and retry."
        )
    lookup = {n.casefold(): n for n in available}
    resolved = lookup.get(company_name.strip().casefold())
    if resolved:
        return resolved
    raise ValueError(
        f"Company '{company_name}' not found in Tally. "
        f"Available: {', '.join(available)}"
    )


# ---------------------------------------------------------------------------
# Godown master
# ---------------------------------------------------------------------------


def _fetch_godowns(tally_url: str, company_name: str) -> list[str]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="GodownCollection",
            collection_name="GodownCollection",
            collection_type="Godown",
            fetch_fields="Name",
            company_name=company_name,
        ),
    )
    names: list[str] = []
    for g in root.findall(".//GODOWN"):
        name = _norm(g.get("NAME") or g.findtext("NAME"))
        if name:
            names.append(name)
    return sorted(names, key=str.casefold)


# ---------------------------------------------------------------------------
# Unit of Measure master
# ---------------------------------------------------------------------------


def _fetch_units(tally_url: str, company_name: str) -> list[str]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="UnitCollection",
            collection_name="UnitCollection",
            collection_type="Unit",
            fetch_fields="Name",
            company_name=company_name,
        ),
    )
    names: list[str] = []
    for u in root.findall(".//UNIT"):
        name = _norm(u.get("NAME") or u.findtext("NAME"))
        if name:
            names.append(name)
    return sorted(names, key=str.casefold)


# ---------------------------------------------------------------------------
# Stock-group hierarchy
# ---------------------------------------------------------------------------


def _fetch_stock_group_parent_map(
    tally_url: str, company_name: str
) -> tuple[dict[str, str], dict[str, str]]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="StockGroupCollection",
            collection_name="StockGroupCollection",
            collection_type="Stock Group",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )
    gmap: dict[str, str] = {}
    name_map: dict[str, str] = {}
    for group in root.findall(".//STOCKGROUP"):
        gname = _norm(group.get("NAME") or group.findtext("NAME"))
        pname = _norm(group.findtext("PARENT"))
        if gname:
            key = _norm_key(gname)
            gmap[key] = _norm_key(pname)
            name_map[key] = gname
    return gmap, name_map


def _resolve_top_group(
    group_name: str,
    gmap: dict[str, str],
    name_map: dict[str, str],
) -> str | None:
    current = _norm_key(group_name)
    visited: set[str] = set()
    last_key = current
    while current and current not in visited:
        visited.add(current)
        parent = gmap.get(current, "")
        if not parent:
            break
        last_key = current
        current = parent
    return name_map.get(last_key) or name_map.get(_norm_key(group_name))


# ---------------------------------------------------------------------------
# Stock item fetch
# ---------------------------------------------------------------------------


def _fetch_stock_items(tally_url: str, company_name: str) -> list[dict]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="InventoryMasterCollection",
            collection_name="InventoryMasterCollection",
            collection_type="Stock Item",
            fetch_fields="Name, Parent, BaseUnits",
            company_name=company_name,
        ),
    )

    gmap, name_map = _fetch_stock_group_parent_map(tally_url, company_name)

    items: list[dict] = []
    for item in root.findall(".//STOCKITEM"):
        name = _norm(item.get("NAME") or item.findtext("NAME"))
        if not name:
            continue

        parent_group = _norm(item.findtext("PARENT")) or None
        base_unit = _norm(item.findtext("BASEUNITS")) or None

        top_group: str | None = None
        if parent_group:
            top_group = _resolve_top_group(parent_group, gmap, name_map) or parent_group

        items.append(
            {
                "item_name": name,
                "stock_group": parent_group,
                "top_group": top_group,
                "base_unit": base_unit,
            }
        )

    items.sort(key=lambda r: r["item_name"].casefold())
    return items


# ---------------------------------------------------------------------------
# Purchase accounts (ledgers under "Purchase Accounts" at any depth)
# ---------------------------------------------------------------------------


def _build_group_descendant_set(
    root_group: str,
    group_parent_map: dict[str, str],
) -> set[str]:
    root_key = _norm_key(root_group)
    descendants: set[str] = {root_key}
    changed = True
    while changed:
        changed = False
        for child_key, parent_key in group_parent_map.items():
            if parent_key in descendants and child_key not in descendants:
                descendants.add(child_key)
                changed = True
    return descendants


def _fetch_ledger_group_map(tally_url: str, company_name: str) -> dict[str, str]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="LedgerGroupCollection",
            collection_name="LedgerGroupCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )
    lg_map: dict[str, str] = {}
    for ledger in root.findall(".//LEDGER"):
        name = _norm(ledger.get("NAME") or ledger.findtext("NAME"))
        parent = _norm(ledger.findtext("PARENT"))
        if name:
            lg_map[name] = parent
    return lg_map


def _fetch_group_parent_map(tally_url: str, company_name: str) -> dict[str, str]:
    root = _fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="LedgerGroupHierarchy",
            collection_name="LedgerGroupHierarchy",
            collection_type="Group",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )
    gmap: dict[str, str] = {}
    for group in root.findall(".//GROUP"):
        gname = _norm(group.get("NAME") or group.findtext("NAME"))
        pname = _norm(group.findtext("PARENT"))
        if gname:
            gmap[_norm_key(gname)] = _norm_key(pname)
    return gmap


def _fetch_purchase_accounts(
    tally_url: str,
    company_name: str,
    purchase_account_group: str = DEFAULT_PURCHASE_ROOT_GROUP,
) -> list[str]:
    group_parent_map = _fetch_group_parent_map(tally_url, company_name)
    purchase_group_keys = _build_group_descendant_set(purchase_account_group, group_parent_map)
    ledger_group_map = _fetch_ledger_group_map(tally_url, company_name)

    purchase_ledgers: list[str] = [
        ledger_name
        for ledger_name, parent_group in ledger_group_map.items()
        if _norm_key(parent_group) in purchase_group_keys
    ]
    return sorted(purchase_ledgers, key=str.casefold)


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------


def get_inventory_master_data(
    tally_url: str,
    company_name: str,
    purchase_account_group: str = DEFAULT_PURCHASE_ROOT_GROUP,
) -> tuple[dict, str]:
    """
    Resolve company, fetch all inventory master collections, and return the
    assembled payload together with the resolved company name.

    Args:
        tally_url: Tally server URL (e.g. http://localhost:9000)
        company_name: Company name as loaded in Tally
        purchase_account_group: Root ledger group used to identify purchase
            accounts (default: "Purchase Accounts")

    Returns:
        (inventory_payload_dict, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)

    godowns = _fetch_godowns(tally_url, resolved)
    units = _fetch_units(tally_url, resolved)
    purchase_accounts = _fetch_purchase_accounts(
        tally_url, resolved, purchase_account_group=purchase_account_group
    )
    stock_items = _fetch_stock_items(tally_url, resolved)

    payload = {
        "inventory_master_json": {
            "godowns": godowns,
            "units": units,
            "purchase_accounts": purchase_accounts,
            "stock_items": stock_items,
        }
    }
    return payload, resolved
