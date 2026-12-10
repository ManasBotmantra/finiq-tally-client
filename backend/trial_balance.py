import requests
import xml.etree.ElementTree as ET
from collections import defaultdict
from xml.sax.saxutils import escape
from datetime import date
from ledger_master import resolve_company_name, fetch_groups, fetch_ledgers


def _build_path_lookup(tally_url: str, company_name: str) -> tuple[dict, dict]:
    """
    Fetch the group hierarchy and ledger list from Tally, then build:
      1. path_lookup: {name: [{"path": [...], "is_group": bool}, ...]}
      2. group_children: {group_name: set of direct child names}

    The is_group flag lets us distinguish group paths from ledger paths
    when the same name exists as both.
    """
    groups = fetch_groups(tally_url, company_name=company_name)
    ledgers = fetch_ledgers(tally_url, company_name=company_name)

    def _group_ancestors(group_name: str) -> list[str]:
        """Walk up the parent chain and return [root, ..., group_name]."""
        parts: list[str] = []
        visited: set[str] = set()
        current = group_name
        while current and current not in visited:
            visited.add(current)
            parts.append(current)
            current = groups.get(current, "")
        parts.reverse()
        return parts

    def _clean_ancestors(parts: list[str]) -> list[str]:
        """Remove 'Primary' root (not in coa_master) from ancestor chain."""
        return [p for p in parts if p != "Primary"]

    lookup: dict[str, list[dict]] = defaultdict(list)

    # Paths for groups (exclude the group itself — it's already in account_name)
    for group_name in groups:
        ancestors = _group_ancestors(group_name)
        lookup[group_name].append({
            "path": _clean_ancestors(ancestors[:-1]),
            "is_group": True
        })

    # Paths for ledgers (parent group path only, ledger name is in account_name)
    for led in ledgers:
        name = led["name"]
        parent = led["parent"]
        ancestors = _group_ancestors(parent)
        lookup[name].append({
            "path": _clean_ancestors(ancestors),
            "is_group": False
        })

    # Build direct children lookup for each group
    # (used for look-ahead: if next entry is a child, current entry is the group)
    group_children: dict[str, set[str]] = defaultdict(set)
    for name, parent in groups.items():
        if parent:
            group_children[parent].add(name)
    for led in ledgers:
        if led["parent"]:
            group_children[led["parent"]].add(led["name"])

    return dict(lookup), dict(group_children)


def get_trial_balance_data(tally_url: str, company_name: str, start_date: str = "", end_date: str = "") -> tuple[list, str]:
    resolved = resolve_company_name(tally_url, company_name)

    # Build path lookup and children map from the actual Tally hierarchy
    path_lookup, group_children = _build_path_lookup(tally_url, resolved)

    if not start_date or not end_date:
        today = date.today()
        # Default to past one year if dates are not provided
        try:
            # Handle leap years correctly
            one_year_ago = today.replace(year=today.year - 1)
        except ValueError:
            one_year_ago = today.replace(year=today.year - 1, day=28)

        to_date_str = today.strftime("%Y%m%d")
        from_date_str = one_year_ago.strftime("%Y%m%d")

        start_date = start_date or from_date_str
        end_date = end_date or to_date_str

    # Normalize dates to YYYYMMDD format expected by Tally
    start_date = start_date.replace("-", "")
    end_date = end_date.replace("-", "")

    # We explicitly request Opening, Transactions, and Closing to guarantee 3 data blocks
    xml_payload = f"""
<ENVELOPE>
    <HEADER>
        <VERSION>1</VERSION>
        <TALLYREQUEST>Export</TALLYREQUEST>
        <TYPE>Data</TYPE>
        <ID>Trial Balance</ID>
    </HEADER>
    <BODY>
        <DESC>
            <STATICVARIABLES>
                <SVCURRENTCOMPANY>{escape(resolved)}</SVCURRENTCOMPANY>
                <SVFROMDATE>{escape(start_date)}</SVFROMDATE>
                <SVTODATE>{escape(end_date)}</SVTODATE>
                <EXPLODEFLAG>Yes</EXPLODEFLAG>
                <EXPLODEALLLEVELS>Yes</EXPLODEALLLEVELS>
                <DSPSHOWOPENING>Yes</DSPSHOWOPENING>
                <DSPSHOWTRANS>Yes</DSPSHOWTRANS>
                <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
            </STATICVARIABLES>
        </DESC>
    </BODY>
</ENVELOPE>
"""

    response = requests.post(tally_url, data=xml_payload)
    response.raise_for_status()

    root = ET.fromstring(response.text)

    def parse_float(val):
        if not val:
            return 0.0
        try:
            return float(val.strip())
        except ValueError:
            return 0.0

    # ---------------------------------------------------------------
    # Pass 1: Collect all (account_name, info_element) pairs in order
    # ---------------------------------------------------------------
    entries: list[tuple[str, ET.Element]] = []
    current_account = None

    for element in root.iter():
        if element.tag == 'DSPACCNAME':
            name_node = element.find('DSPDISPNAME')
            if name_node is not None and name_node.text:
                current_account = name_node.text.strip()

        elif element.tag == 'DSPACCINFO' and current_account:
            entries.append((current_account, element))
            current_account = None

    # ---------------------------------------------------------------
    # Pass 2: Resolve paths using context-aware look-ahead
    # ---------------------------------------------------------------
    # For names with multiple paths (group + ledger), we check whether
    # the NEXT entry in the trial balance is a known child of this name
    # in the hierarchy. If yes → it's the group. If no → it's the ledger.
    #
    # Remaining limitation: if the same LEDGER name exists under two
    # different parent groups (e.g. "Bank Charges" under both "Direct
    # Expenses" and "Indirect Expenses"), we fall back to a sequential
    # counter. This could mismatch if Tally's ordering differs from our
    # lookup ordering. This scenario is extremely rare in practice.
    # ---------------------------------------------------------------
    json_output = []
    # Track usage for names that appear as the same type in multiple groups
    group_counters: dict[str, int] = defaultdict(int)
    ledger_counters: dict[str, int] = defaultdict(int)

    for i, (account_name, info_elem) in enumerate(entries):
        # Parse amounts
        op_val = parse_float((info_elem.findtext(".//DSPOPAMTA") or ""))
        dr_val = parse_float((info_elem.findtext(".//DSPDRAMTA") or ""))
        cr_val = parse_float((info_elem.findtext(".//DSPCRAMTA") or ""))
        cl_val = parse_float((info_elem.findtext(".//DSPCLAMTA") or ""))

        # Resolve path
        path_entries = path_lookup.get(account_name, [])

        if not path_entries:
            # Not found in hierarchy (e.g. system-generated entries)
            full_path = []

        elif len(path_entries) == 1:
            # Unambiguous — only one path exists
            full_path = path_entries[0]["path"]

        else:
            # Multiple paths — use look-ahead to determine group vs ledger
            next_name = entries[i + 1][0] if i + 1 < len(entries) else None
            children = group_children.get(account_name, set())

            if next_name and next_name in children:
                # Next entry IS a child of this name → this is the GROUP
                group_paths = [p for p in path_entries if p["is_group"]]
                if group_paths:
                    idx = group_counters[account_name]
                    if idx < len(group_paths):
                        full_path = group_paths[idx]["path"]
                        group_counters[account_name] += 1
                    else:
                        full_path = group_paths[0]["path"]
                else:
                    full_path = path_entries[0]["path"]
            else:
                # Not followed by children → this is the LEDGER
                ledger_paths = [p for p in path_entries if not p["is_group"]]
                if ledger_paths:
                    idx = ledger_counters[account_name]
                    if idx < len(ledger_paths):
                        full_path = ledger_paths[idx]["path"]
                        ledger_counters[account_name] += 1
                    else:
                        full_path = ledger_paths[0]["path"]
                else:
                    full_path = path_entries[0]["path"]

        account_data = {
            "account_name": account_name,
            "path": full_path,
            "opening_balance": op_val,
            "debit": abs(dr_val),
            "credit": abs(cr_val),
            "closing_balance": cl_val,
            "balance_type": "Dr" if cl_val < 0 else "Cr"
        }
        json_output.append(account_data)

    return json_output, resolved


