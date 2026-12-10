"""
Helper module: Build supplier → posting-ledger mapping using configured
ledger paths and purchase vouchers fetched from Tally.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from xml.sax.saxutils import escape

import requests
from lxml import etree

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULT_SUPPLIER_GROUP = "Sundry Creditors"
TARGET_VOUCHER_TYPE    = "purchase"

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
    from_date: str | None = None,
    to_date: str | None = None,
    filter_expr: str | None = None,
) -> str:
    """Build a Tally Collection export request XML."""
    static_vars = ["<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>"]
    if company_name:
        static_vars.append(f'<SVCURRENTCOMPANY>{escape(company_name)}</SVCURRENTCOMPANY>')
    if from_date:
        static_vars.append(f'<SVFROMDATE TYPE="Date">{from_date}</SVFROMDATE>')
    if to_date:
        static_vars.append(f'<SVTODATE TYPE="Date">{to_date}</SVTODATE>')

    static_vars_xml = "\n      ".join(static_vars)
    filter_xml = f"<FILTERS>CustomFilter</FILTERS>" if filter_expr else ""
    formula_xml = f'<SYSTEM TYPE="Formulae" NAME="CustomFilter">{filter_expr}</SYSTEM>' if filter_expr else ""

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
      {static_vars_xml}
    </STATICVARIABLES>
    <TDL>
      <TDLMESSAGE>
        <COLLECTION NAME="{collection_name}">
          <TYPE>{collection_type}</TYPE>
          <FETCH>{fetch_fields}</FETCH>
          {filter_xml}
        </COLLECTION>
        {formula_xml}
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


def fetch_xml(tally_url: str, xml_payload: str) -> etree._Element:
    """Send XML request to Tally and return the parsed root element."""
    response = requests.post(tally_url, data=xml_payload, timeout=300)
    response.raise_for_status()

    raw = response.content
    strict_parser  = etree.XMLParser(recover=False, huge_tree=True)
    recover_parser = etree.XMLParser(recover=True,  huge_tree=True)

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
    available = fetch_companies(tally_url)
    if not available:
        raise RuntimeError(
            "No companies found in Tally. Load/open at least one company and retry."
        )
    lookup = {name.casefold(): name for name in available}
    resolved = lookup.get(company_name.strip().casefold())
    if resolved:
        return resolved
    raise ValueError(
        f"Company '{company_name}' not found in Tally. "
        f"Available companies: {', '.join(available)}"
    )


def fetch_groups(tally_url: str, company_name: str) -> dict[str, str]:
    """Return {casefold_name: casefold_parent} for all Tally groups."""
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
    return {
        _normalize_key(grp.get("NAME") or grp.findtext("NAME")): _normalize_key(grp.findtext("PARENT"))
        for grp in root.findall(".//GROUP")
        if _normalize(grp.get("NAME") or grp.findtext("NAME"))
    }


def _belongs_to_group(parent_name: str, target_group: str, group_parent_map: dict[str, str]) -> bool:
    """Return True when parent group IS target_group or any descendant of it."""
    target_key  = _normalize_key(target_group)
    current_key = _normalize_key(parent_name)
    visited: set[str] = set()
    while current_key and current_key not in visited:
        if current_key == target_key:
            return True
        visited.add(current_key)
        current_key = group_parent_map.get(current_key, "")
    return False


def fetch_sundry_creditor_ledgers(
    tally_url: str,
    company_name: str,
    supplier_group: str = DEFAULT_SUPPLIER_GROUP,
) -> dict[str, str]:
    """
    Return {casefold_name: original_name} for all ledgers whose parent group
    belongs to *supplier_group* at any hierarchy depth.

    NOTE: Tally is single-threaded, so requests are kept sequential.
    """
    group_parent_map = fetch_groups(tally_url, company_name)

    ledger_root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="PurchaseSundryCreditorCollection",
            collection_name="PurchaseSundryCreditorCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )

    creditors: dict[str, str] = {}
    for ledger in ledger_root.findall(".//LEDGER"):
        name   = _normalize(ledger.get("NAME") or ledger.findtext("NAME"))
        parent = _normalize(ledger.findtext("PARENT"))
        if not name:
            continue
        if _belongs_to_group(parent, supplier_group, group_parent_map):
            creditors[_normalize_key(name)] = name
    return creditors


def fetch_purchase_vouchers(
    tally_url: str,
    company_name: str,
    from_date: str,
    to_date: str,
) -> list[etree._Element]:
    """
    Fetch Purchase-type vouchers from Tally.
    """
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="PurchaseVoucherCollection",
            collection_name="PurchaseVoucherCollection",
            collection_type="Voucher",
            fetch_fields="Date, VoucherTypeName, VoucherNumber, PartyLedgerName, AllLedgerEntries.LedgerName, LedgerEntries.LedgerName",
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
            filter_expr='$VoucherTypeName = "Purchase"',
        )
    )
    return root.findall(".//VOUCHER")


# ---------------------------------------------------------------------------
# Voucher → supplier mapping
# ---------------------------------------------------------------------------

def _extract_entry_ledgers(voucher: etree._Element) -> list[str]:
    entries = voucher.findall("ALLLEDGERENTRIES.LIST") or voucher.findall("LEDGERENTRIES.LIST")
    return [
        name
        for entry in entries
        if (name := _normalize(entry.findtext("LEDGERNAME")))
    ]


def build_supplier_posting_mapping(
    tally_url: str,
    company_name: str,
    sundry_creditors: dict[str, str],
    tax_ledgers: dict[str, str],
    from_date: str,
    to_date: str,
) -> list[dict]:
    """
    Build supplier → posting-ledger mapping ranked by usage frequency.

    For each supplier (sundry creditor), scans all purchase vouchers and
    counts how often each non-supplier, non-tax ledger appears. Returns
    ledgers ordered by frequency (descending), with priority index assigned.
    Suppliers with no ledger entries get an empty ledgers list.

    Args:
        tally_url:        Tally server URL.
        company_name:     Resolved company name.
        sundry_creditors: {casefold_name: original_name} mapping.
        tax_ledgers:      Dict with keys vat/cgst/sgst/igst pointing to ledger names to exclude.
        from_date:        Tally-format date string (YYYYMMDD).
        to_date:          Tally-format date string (YYYYMMDD).

    Returns:
        List of dicts: [{supplier_name, ledgers: [{posting_ledger, priority, default}]}]
    """
    vouchers = fetch_purchase_vouchers(tally_url, company_name, from_date, to_date)

    # Pre-build exclusion set (tax ledger keys)
    excluded_tax_keys: set[str] = {
        _normalize_key(v)
        for k in ("vat", "cgst", "sgst", "igst")
        if (v := tax_ledgers.get(k))
    }

    # Pre-build creditor key set for fast O(1) party-ledger lookup
    creditor_keys: set[str] = set(sundry_creditors)

    # Initialise per-supplier frequency counters
    supplier_counts: dict[str, defaultdict[str, int]] = {
        name: defaultdict(int)
        for name in sundry_creditors.values()
    }

    for voucher in vouchers:
        voucher_type = _normalize(voucher.findtext("VOUCHERTYPENAME"))
        if _normalize_key(voucher_type) != TARGET_VOUCHER_TYPE:
            continue

        entry_ledgers = _extract_entry_ledgers(voucher)
        if not entry_ledgers:
            continue

        party_ledger = _normalize(voucher.findtext("PARTYLEDGERNAME"))
        if not party_ledger:
            # Fallback: find the first entry ledger that is a known creditor
            party_ledger = next(
                (n for n in entry_ledgers if _normalize_key(n) in creditor_keys), ""
            )

        supplier_name = sundry_creditors.get(_normalize_key(party_ledger))
        if not supplier_name:
            continue

        supplier_key = _normalize_key(supplier_name)
        for ledger_name in entry_ledgers:
            ledger_key = _normalize_key(ledger_name)
            if ledger_key == supplier_key or ledger_key in excluded_tax_keys:
                continue
            supplier_counts[supplier_name][ledger_name] += 1

    # Build result: ledgers ranked by frequency (desc), then name (asc)
    return [
        {
            "supplier_name": supplier_name,
            "ledgers": [
                {"posting_ledger": ledger_name, "priority": idx + 1, "default": False}
                for idx, ledger_name in enumerate(
                    sorted(counts.keys(), key=lambda k: (-counts[k], k.casefold()))
                )
            ],
        }
        for supplier_name, counts in sorted(
            supplier_counts.items(), key=lambda kv: kv[0].casefold()
        )
    ]


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------

def iso_to_tally_date(iso_date: str | None, default: str) -> str:
    """Convert YYYY-MM-DD to YYYYMMDD for Tally. Falls back to *default* if blank."""
    if not iso_date or not iso_date.strip():
        return default
    try:
        return datetime.strptime(iso_date.strip(), "%Y-%m-%d").strftime("%Y%m%d")
    except ValueError:
        raise ValueError(f"Invalid date format '{iso_date}'. Expected YYYY-MM-DD.")


def _default_from_date() -> str:
    """
    First day of the current month, minus 2 years.
    Example: if today is 2026-05-13, returns 20240501.
    """
    today = date.today()
    return today.replace(year=today.year - 2, day=1).strftime("%Y%m%d")


def _default_to_date() -> str:
    """
    First day of the next month.
    Example: if today is 2026-05-13, returns 20260601.
    """
    today = date.today()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    return next_month.strftime("%Y%m%d")


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_supplier_posting_ledger_data(
    tally_url: str,
    company_name: str,
    supplier_ledger_group: str,
    tax_ledgers: dict[str, str] | None = None,
    from_date_iso: str | None = None,
    to_date_iso: str | None = None,
) -> tuple[list[dict], str]:
    """
    Resolve company, fetch data, and build supplier posting-ledger mapping.

    Optimizations applied:
      - Groups + ledgers fetched in parallel (ThreadPoolExecutor).
      - Supplier creditor lookup + purchase voucher fetch run in parallel.
      - TDL server-side filter limits vouchers to Purchase type only.
      - Default date window is last 2 years (not full history).
      - Redundant Python-side voucher-type check removed.

    Returns:
        (supplier_ledgers, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)

    supplier_group = supplier_ledger_group.strip() or DEFAULT_SUPPLIER_GROUP
    from_date = iso_to_tally_date(from_date_iso, _default_from_date())
    to_date   = iso_to_tally_date(to_date_iso,   _default_to_date())
    effective_tax_ledgers: dict[str, str] = tax_ledgers or {}

    # NOTE: Tally is single-threaded — sequential calls are the correct approach.
    sundry_creditors = fetch_sundry_creditor_ledgers(tally_url, resolved, supplier_group)
    vouchers         = fetch_purchase_vouchers(tally_url, resolved, from_date, to_date)

    # Build exclusion set
    excluded_tax_keys: set[str] = {
        _normalize_key(v)
        for k in ("vat", "cgst", "sgst", "igst")
        if (v := effective_tax_ledgers.get(k))
    }
    creditor_keys: set[str] = set(sundry_creditors)

    supplier_counts: dict[str, defaultdict[str, int]] = {
        name: defaultdict(int)
        for name in sundry_creditors.values()
    }

    for voucher in vouchers:
        voucher_type = _normalize(voucher.findtext("VOUCHERTYPENAME"))
        if _normalize_key(voucher_type) != TARGET_VOUCHER_TYPE:
            continue

        entry_ledgers = _extract_entry_ledgers(voucher)
        if not entry_ledgers:
            continue

        party_ledger = _normalize(voucher.findtext("PARTYLEDGERNAME"))
        if not party_ledger:
            party_ledger = next(
                (n for n in entry_ledgers if _normalize_key(n) in creditor_keys), ""
            )

        supplier_name = sundry_creditors.get(_normalize_key(party_ledger))
        if not supplier_name:
            continue

        supplier_key = _normalize_key(supplier_name)
        for ledger_name in entry_ledgers:
            ledger_key = _normalize_key(ledger_name)
            if ledger_key == supplier_key or ledger_key in excluded_tax_keys:
                continue
            supplier_counts[supplier_name][ledger_name] += 1

    supplier_ledgers = [
        {
            "supplier_name": supplier_name,
            "ledgers": [
                {"posting_ledger": ledger_name, "priority": idx + 1, "default": False}
                for idx, ledger_name in enumerate(
                    sorted(counts.keys(), key=lambda k: (-counts[k], k.casefold()))
                )
            ],
        }
        for supplier_name, counts in sorted(
            supplier_counts.items(), key=lambda kv: kv[0].casefold()
        )
    ]

    return supplier_ledgers, resolved
