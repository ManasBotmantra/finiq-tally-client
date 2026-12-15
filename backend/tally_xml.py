"""
tally_xml.py
Fetch datasets from Tally and keep Tally's own XML (no JSON conversion).

Ledger Master also carries the stock masters (stock items, godowns, stock groups, units).

Each dataset is one XML file: a <TALLYDATA> wrapper holding the raw <ENVELOPE>
response of every Tally request that dataset needs, e.g.

    <TALLYDATA DATASET="ledger_master" COMPANY="..." FROMDATE="" TODATE="" ...>
      <ENVELOPE>...groups...</ENVELOPE>
      <ENVELOPE>...ledgers...</ENVELOPE>
    </TALLYDATA>

Responses are the parsed/sanitised trees from fetch_xml (Tally sometimes emits
characters that are illegal in XML 1.0, so the raw bytes cannot always be kept
verbatim).
"""

from __future__ import annotations

from datetime import date, datetime, timezone

import requests
from lxml import etree

from tally_purchase_history import (
    _build_collection_request,
    fetch_xml,
    resolve_company_name,
)

# Period choices offered in the UI -> number of months to go back.
DATE_RANGES = {"1m": 1, "3m": 3, "6m": 6, "1y": 12}

# Datasets whose Tally query is limited by a date range.
DATED_DATASETS = {"bank_statement_history", "purchase_history_ledger"}

_VOUCHER_FIELDS = {
    "bank_statement_history": (
        "Date, VoucherTypeName, Narration, "
        "AllLedgerEntries.LedgerName, LedgerEntries.LedgerName, "
        "AllLedgerEntries.IsDeemedPositive, LedgerEntries.IsDeemedPositive"
    ),
    "purchase_history_ledger": (
        "Date, VoucherTypeName, VoucherNumber, PartyLedgerName, "
        "AllLedgerEntries.LedgerName, LedgerEntries.LedgerName"
    ),
}
_VOUCHER_FILTER = {
    "bank_statement_history": '$VoucherTypeName = "Receipt" OR $VoucherTypeName = "Payment"',
    "purchase_history_ledger": '$VoucherTypeName = "Purchase"',
}


_ALL_COMPANIES_REQUEST = """
<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Export</TALLYREQUEST>
  <TYPE>Collection</TYPE>
  <ID>List of Companies</ID>
 </HEADER>
 <BODY>
  <DESC>
   <STATICVARIABLES>
    <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
   </STATICVARIABLES>
  </DESC>
 </BODY>
</ENVELOPE>
"""


def list_all_companies(tally_url: str) -> list[str]:
    """
    Names of every company in Tally's data folder, open or not, via Tally's
    built-in "List of Companies" collection. Best effort: returns [] if Tally
    does not answer in the expected shape.
    """
    try:
        response = requests.post(tally_url, data=_ALL_COMPANIES_REQUEST, timeout=30)
        response.raise_for_status()
        root = etree.fromstring(response.content, parser=etree.XMLParser(recover=True, huge_tree=True))
    except Exception:  # noqa: BLE001
        return []
    names: set[str] = set()
    for node in root.iter("COMPANY"):
        name = (node.get("NAME") or node.findtext("NAME") or "").strip()
        if name:
            names.add(name)
    return sorted(names, key=str.casefold)


def date_window(range_key: str, today: date | None = None) -> tuple[str, str]:
    """(from, to) as ISO dates: first day of the month N months back -> first day of next month."""
    months = DATE_RANGES[range_key]
    today = today or date.today()
    index = today.year * 12 + (today.month - 1) - months
    start = date(index // 12, index % 12 + 1, 1)
    nxt = today.year * 12 + today.month  # month index of the following month
    end = date(nxt // 12, nxt % 12 + 1, 1)
    return start.isoformat(), end.isoformat()


def validate_custom_window(date_from: str | None, date_to: str | None) -> tuple[str, str]:
    """Both ISO dates (inclusive), from <= to."""
    try:
        start = date.fromisoformat(date_from or "")
        end = date.fromisoformat(date_to or "")
    except ValueError:
        raise ValueError("Enter both dates as YYYY-MM-DD.") from None
    if start > end:
        raise ValueError("The start date must be on or before the end date.")
    return start.isoformat(), end.isoformat()


def _tally_date(iso: str) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%Y%m%d")


def _collection(url: str, company: str, name: str, ctype: str, fields: str, **kw) -> etree._Element:
    return fetch_xml(
        url,
        _build_collection_request(
            request_id=name,
            collection_name=name,
            collection_type=ctype,
            fetch_fields=fields,
            company_name=company,
            **kw,
        ),
    )


def fetch_dataset_xml(
    tally_url: str,
    company_name: str,
    key: str,
    date_range: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> tuple[bytes, str, int, dict]:
    """
    Fetch one dataset. Returns (xml_bytes, resolved_company, item_count, period)
    where period is {"range", "from", "to"} (empty for undated datasets).
    """
    try:
        resolved = resolve_company_name(tally_url, company_name)
    except ValueError:
        raise ValueError(
            f"'{company_name}' is not open in Tally. Open it in Tally and retry "
            "(Tally can only export data from open companies)."
        ) from None
    responses: list[etree._Element] = []
    period: dict = {}

    if key in DATED_DATASETS:
        if date_range == "custom":
            d_from, d_to = validate_custom_window(date_from, date_to)
        elif date_range in DATE_RANGES:
            d_from, d_to = date_window(date_range)
        else:
            raise ValueError("Choose a date range: 1 month, 3 months, 6 months, 1 year or custom dates.")
        period = {"range": date_range, "from": d_from, "to": d_to}

    # NOTE: Tally handles one request at a time, so these stay sequential.
    if key in ("ledger_master", "purchase_history_ledger"):
        responses.append(_collection(tally_url, resolved, "GroupCollection", "Group", "Name, Parent"))
        responses.append(_collection(tally_url, resolved, "LedgerCollection", "Ledger", "Name, Parent"))
    if key == "ledger_master":
        # Stock master, so no separate Master.xml upload is needed.
        responses.append(
            _collection(
                tally_url,
                resolved,
                "StockItemCollection",
                "Stock Item",
                "Name, Parent, BaseUnits, LanguageName.List, GSTDetails.List, VATDetails.List",
            )
        )
        responses.append(_collection(tally_url, resolved, "GodownCollection", "Godown", "Name, Parent"))
        responses.append(_collection(tally_url, resolved, "StockGroupCollection", "Stock Group", "Name, Parent"))
        responses.append(_collection(tally_url, resolved, "UnitCollection", "Unit", "Name"))
    if key in DATED_DATASETS:
        responses.append(
            _collection(
                tally_url,
                resolved,
                "VoucherCollection",
                "Voucher",
                _VOUCHER_FIELDS[key],
                from_date=_tally_date(period["from"]),
                to_date=_tally_date(period["to"]),
                filter_expr=_VOUCHER_FILTER[key],
            )
        )
    if not responses:
        raise ValueError(f"Unknown dataset: {key}")

    wrapper = etree.Element(
        "TALLYDATA",
        DATASET=key,
        COMPANY=resolved,
        FROMDATE=period.get("from", ""),
        TODATE=period.get("to", ""),
        FETCHEDAT=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    for root in responses:
        wrapper.append(root)

    # ledger_master counts ledgers; the dated ones count vouchers.
    count = len(wrapper.findall(".//VOUCHER" if key in DATED_DATASETS else ".//LEDGER"))
    xml = etree.tostring(wrapper, pretty_print=True, xml_declaration=True, encoding="utf-8")
    return xml, resolved, count, period
