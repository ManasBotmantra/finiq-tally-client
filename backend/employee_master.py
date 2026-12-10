"""
employee_master.py
Fetch employee ledgers from Tally for a given ledger group path
(defaults to "Salaries and Allowances").

Reuses XML/parsing utilities from supplier_master.py to avoid duplication.
Only the ledger name is returned — no TRN needed for employee ledgers.
"""

from __future__ import annotations

from supplier_master import (
    fetch_xml,
    fetch_group_parent_map,
    _build_collection_request,
    _normalize,
    _belongs_to_group,
    resolve_company_name,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_EMPLOYEE_GROUP = "Salaries and Allowances"


# ---------------------------------------------------------------------------
# Employee fetcher
# ---------------------------------------------------------------------------

def fetch_employees(
    tally_url: str,
    company_name: str,
    employee_group: str = DEFAULT_EMPLOYEE_GROUP,
) -> list[dict]:
    """
    Fetch ledgers whose parent group belongs to *employee_group* at any level
    in the group hierarchy (direct group or nested subgroup).

    Returns a list of dicts:
        {employee_ledger}
    """
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="EmployeeLedgerCollection",
            collection_name="EmployeeLedgerCollection",
            collection_type="Ledger",
            fetch_fields="Name, Parent",
            company_name=company_name,
        ),
    )

    group_parent_map = fetch_group_parent_map(tally_url, company_name)
    employees: list[dict] = []

    for ledger in root.findall(".//LEDGER"):
        parent = _normalize(ledger.findtext("PARENT"))
        if not _belongs_to_group(parent, employee_group, group_parent_map):
            continue

        name = _normalize(ledger.get("NAME") or ledger.findtext("NAME"))
        if not name:
            continue

        employees.append({"employee_ledger": name})

    employees.sort(key=lambda row: row["employee_ledger"].casefold())
    return employees


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_employee_master_data(
    tally_url: str,
    company_name: str,
    employee_ledger_group: str = DEFAULT_EMPLOYEE_GROUP,
) -> tuple[list[dict], str]:
    """
    Resolve company and fetch employee ledgers under *employee_ledger_group*.

    Returns:
        (employee_rows, resolved_company_name)
    """
    resolved = resolve_company_name(tally_url, company_name)
    group = employee_ledger_group.strip() or DEFAULT_EMPLOYEE_GROUP
    employees = fetch_employees(tally_url, resolved, employee_group=group)
    return employees, resolved
