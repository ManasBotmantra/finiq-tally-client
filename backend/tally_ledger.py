"""
tally_ledger.py
Dispatcher for the /get_tally_ledger endpoint.

Adds a new ledger type by:
  1. Implementing the handler in its own module (e.g. supplier_master.py).
  2. Adding a branch in get_tally_ledger_data below.
"""

from __future__ import annotations

from supplier_master import get_supplier_master_data, DEFAULT_SUPPLIER_GROUP
from customer_master import get_customer_master_data, DEFAULT_CUSTOMER_GROUP
from employee_master import get_employee_master_data, DEFAULT_EMPLOYEE_GROUP

SUPPORTED_TYPES = ["supplier", "customer", "employee"]


def get_tally_ledger_data(
    tally_url: str,
    company_name: str,
    ledger_type: str,
    payload: dict,
) -> tuple[dict, str]:
    """
    Dispatch to the appropriate handler based on *ledger_type*.

    Returns:
        (response_body dict, resolved_company_name)

    Raises:
        ValueError: if ledger_type is not supported or company not found.
    """
    ledger_type = ledger_type.strip().lower()

    if ledger_type == "supplier":
        supplier_ledger_group = payload.get("supplier_ledger_group", "") or ""
        suppliers, resolved_company = get_supplier_master_data(
            tally_url=tally_url,
            company_name=company_name,
            supplier_ledger_group=supplier_ledger_group,
        )
        return {"supplier_master_json": suppliers}, resolved_company

    if ledger_type == "customer":
        customer_ledger_group = payload.get("customer_ledger_group", "") or ""
        customers, resolved_company = get_customer_master_data(
            tally_url=tally_url,
            company_name=company_name,
            customer_ledger_group=customer_ledger_group,
        )
        return {"customer_master_json": customers}, resolved_company

    if ledger_type == "employee":
        employee_ledger_group = payload.get("employee_ledger_group", "") or ""
        employees, resolved_company = get_employee_master_data(
            tally_url=tally_url,
            company_name=company_name,
            employee_ledger_group=employee_ledger_group,
        )
        return {"employee_ledger_json": employees}, resolved_company

    raise ValueError(
        f"Unsupported type: '{ledger_type}'. Supported types: {', '.join(SUPPORTED_TYPES)}"
    )
