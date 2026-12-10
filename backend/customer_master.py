"""
customer_master.py
Fetch customer (debtor) masters from Tally for a given ledger group path
(defaults to "Sundry Debtors").

Mirrors the structure of supplier_master.py — shared XML/parsing utilities
are re-imported from there to avoid duplication.
"""

from __future__ import annotations

from supplier_master import (
    fetch_xml,
    fetch_group_parent_map,
    _build_collection_request,
    _normalize,
    _belongs_to_group,
    _extract_vendor_tax_id,
    resolve_company_name,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_CUSTOMER_GROUP = "Sundry Debtors"


# ---------------------------------------------------------------------------
# Customer fetcher
# ---------------------------------------------------------------------------

def fetch_customers(
    tally_url: str,
    company_name: str,
    customer_group: str = DEFAULT_CUSTOMER_GROUP,
) -> list[dict]:
    """
    Fetch ledgers whose parent group belongs to *customer_group* at any level
    in the group hierarchy (direct group or nested subgroup).

    Returns a list of dicts:
        {customer_ledger, customer_trn}
    """
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="CustomerLedgerCollection",
            collection_name="CustomerLedgerCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent, VATTINNUMBER, GSTIN, PARTYGSTIN, LEDGSTREGDETAILS.GSTIN",
            company_name=company_name,
        ),
    )

    group_parent_map = fetch_group_parent_map(tally_url, company_name)
    customers: list[dict] = []

    for ledger in root.findall(".//LEDGER"):
        parent = _normalize(ledger.findtext("PARENT"))
        if not _belongs_to_group(parent, customer_group, group_parent_map):
            continue

        name = _normalize(ledger.get("NAME") or ledger.findtext("NAME"))
        if not name:
            continue

        trn = _extract_vendor_tax_id(ledger)
        customers.append(
            {
                "customer_ledger": name,
                "customer_trn": trn,
            }
        )

    customers.sort(key=lambda row: row["customer_ledger"].casefold())
    return customers


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_customer_master_data(
    tally_url: str,
    company_name: str,
    customer_ledger_group: str = DEFAULT_CUSTOMER_GROUP,
) -> tuple[list[dict], str]:
    """
    Resolve company and fetch customers under *customer_ledger_group*.

    Returns:
        (customer_rows, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)
    group = customer_ledger_group.strip() or DEFAULT_CUSTOMER_GROUP
    customers = fetch_customers(tally_url, resolved, customer_group=group)
    return customers, resolved
