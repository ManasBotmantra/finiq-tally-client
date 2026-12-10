"""
tally_bs_history.py
Fetch bank statement history from Tally — extracts narration → particular
ledger mappings from Receipt and Payment vouchers over the last 2 years.
"""

from __future__ import annotations

from datetime import date

from tally_purchase_history import (
    _build_collection_request,
    _normalize,
    fetch_xml,
    resolve_company_name,
)


# ---------------------------------------------------------------------------
# Voucher types of interest
# ---------------------------------------------------------------------------

TARGET_VOUCHER_TYPES = {"receipt", "payment"}


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------


def _default_from_date() -> str:
    """First day of the current month, minus 3 months (YYYYMMDD)."""
    today = date.today()
    month = today.month - 3
    year = today.year
    if month <= 0:
        month += 12
        year -= 1
    return today.replace(year=year, month=month, day=1).strftime("%Y%m%d")



def _default_to_date() -> str:
    """First day of the next month (YYYYMMDD)."""
    today = date.today()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    return next_month.strftime("%Y%m%d")


# ---------------------------------------------------------------------------
# Tally data fetcher
# ---------------------------------------------------------------------------

def fetch_receipt_payment_vouchers(
    tally_url: str,
    company_name: str,
    from_date: str,
    to_date: str,
):
    """
    Fetch Receipt and Payment vouchers from Tally.
    Uses a TDL filter: $VoucherTypeName = "Receipt" OR $VoucherTypeName = "Payment"
    """
    root = fetch_xml(
        tally_url,
        _build_collection_request(
            request_id="BSHistoryVoucherCollection",
            collection_name="BSHistoryVoucherCollection",
            collection_type="Voucher",
            fetch_fields=(
                "Date, VoucherTypeName, Narration, "
                "AllLedgerEntries.LedgerName, LedgerEntries.LedgerName, "
                "AllLedgerEntries.IsDeemedPositive, LedgerEntries.IsDeemedPositive"
            ),
            company_name=company_name,
            from_date=from_date,
            to_date=to_date,
            filter_expr='$VoucherTypeName = "Receipt" OR $VoucherTypeName = "Payment"',
        ),
    )
    return root.findall(".//VOUCHER")


# ---------------------------------------------------------------------------
# Narration → Particular Ledger extraction
# ---------------------------------------------------------------------------

def _extract_particular_ledger(voucher) -> str | None:
    """
    Extract the 'particular' ledger from a Receipt/Payment voucher.

    In Tally Receipt/Payment vouchers there are typically two sides:
      - The bank/cash ledger (IsDeemedPositive = Yes for Receipt, No for Payment)
      - The particular ledger (the contra side)

    For Receipt vouchers: the particular ledger has IsDeemedPositive = No
    For Payment vouchers: the particular ledger has IsDeemedPositive = Yes

    We identify the particular ledger as the one on the debit side
    (IsDeemedPositive = Yes) for Payment, and the credit side
    (IsDeemedPositive = No) for Receipt.

    Simplified approach: return the first non-bank-side ledger, i.e. the
    ledger whose IsDeemedPositive differs from the voucher's primary flow.
    """
    voucher_type = _normalize(voucher.findtext("VOUCHERTYPENAME")).casefold()

    entries = (
        voucher.findall("ALLLEDGERENTRIES.LIST")
        or voucher.findall("LEDGERENTRIES.LIST")
    )

    if not entries:
        return None

    # For Receipt: bank side is IsDeemedPositive=Yes, particular is No
    # For Payment: bank side is IsDeemedPositive=No, particular is Yes
    if voucher_type == "receipt":
        particular_flag = "no"
    else:  # payment
        particular_flag = "yes"

    for entry in entries:
        deemed_positive = _normalize(entry.findtext("ISDEEMEDPOSITIVE")).casefold()
        ledger_name = _normalize(entry.findtext("LEDGERNAME"))
        if deemed_positive == particular_flag and ledger_name:
            return ledger_name

    # Fallback: if there are exactly 2 entries, return the second one
    if len(entries) == 2:
        ledger_name = _normalize(entries[1].findtext("LEDGERNAME"))
        if ledger_name:
            return ledger_name

    return None


def build_narration_ledger_mapping(
    tally_url: str,
    company_name: str,
    from_date: str,
    to_date: str,
) -> dict[str, str]:
    """
    Build a {narration: particular_ledger} mapping from Receipt and Payment
    vouchers.

    When the same narration maps to multiple ledgers, the most frequently
    used ledger wins.
    """
    vouchers = fetch_receipt_payment_vouchers(
        tally_url, company_name, from_date, to_date,
    )

    # Track frequency: narration → {ledger → count}
    narration_ledger_counts: dict[str, dict[str, int]] = {}

    for voucher in vouchers:
        voucher_type = _normalize(voucher.findtext("VOUCHERTYPENAME")).casefold()
        if voucher_type not in TARGET_VOUCHER_TYPES:
            continue

        narration = _normalize(voucher.findtext("NARRATION"))
        if not narration:
            continue

        particular_ledger = _extract_particular_ledger(voucher)
        if not particular_ledger:
            continue

        if narration not in narration_ledger_counts:
            narration_ledger_counts[narration] = {}
        counts = narration_ledger_counts[narration]
        counts[particular_ledger] = counts.get(particular_ledger, 0) + 1

    # For each narration, pick the ledger with the highest count
    result: dict[str, str] = {}
    for narration, counts in narration_ledger_counts.items():
        best_ledger = max(counts, key=lambda k: counts[k])
        result[narration] = best_ledger

    return result


# ---------------------------------------------------------------------------
# High-level entry point used by the API
# ---------------------------------------------------------------------------

def get_tally_bs_history_data(
    tally_url: str,
    company_name: str,
) -> tuple[dict[str, str], str]:
    """
    Resolve company, fetch Receipt and Payment vouchers for the last 3 months,
    and build a narration → particular ledger mapping.

    Returns:
        (bank_statement_history_json, resolved_company_name)

        bank_statement_history_json is a dict: {"<narration>": "<ledger_name>"}
    """
    resolved = resolve_company_name(tally_url, company_name)

    from_date = _default_from_date()
    to_date = _default_to_date()

    mapping = build_narration_ledger_mapping(
        tally_url, resolved, from_date, to_date,
    )

    return mapping, resolved
