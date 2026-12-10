"""
Create a new ledger in Tally under a specific group using the Import XML API.

Programmatic usage:
    from create_ledger import create_ledger
    result = create_ledger("My New Ledger", "Sundry Creditors", tally_url="http://localhost:9000", company_name="My Company")
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape

import requests
from lxml import etree

# ---------------------------------------------------------------------------
# XML sanitization helpers
# ---------------------------------------------------------------------------

NUMERIC_CHAR_REF_RE = re.compile(r"&#(x?[0-9A-Fa-f]+);")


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


# ---------------------------------------------------------------------------
# Generic XML transport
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


def _post_xml(tally_url: str, xml_payload: str, timeout: int = 300) -> etree._Element:
    """POST an XML payload to Tally and return the parsed response root."""
    response = requests.post(tally_url, data=xml_payload, timeout=timeout)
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
# Company resolution helpers
# ---------------------------------------------------------------------------


def _norm(text: str | None) -> str:
    return (text or "").strip()


def fetch_companies(tally_url: str) -> list[str]:
    """Return a sorted list of company names currently open in Tally."""
    root = _post_xml(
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
    """Case-insensitive lookup; raises ValueError if the company is not open in Tally."""
    available = fetch_companies(tally_url)
    if not available:
        raise RuntimeError(
            "No companies found in Tally. Open at least one company and retry."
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
# Import XML builder  (write operation)
# ---------------------------------------------------------------------------


def _build_ledger_import_xml(
    ledger_name: str,
    parent_group: str,
    company_name: str | None = None,
) -> str:
    """
    Build a Tally Import XML envelope that creates or updates a ledger (upsert).

    ACTION="Create Alter" is an idempotent upsert:
      - Creates the ledger when it does not exist  -> Tally increments <CREATED>.
      - Updates the ledger when it already exists  -> Tally increments <ALTERED>.
    """
    if company_name:
        static_vars = (
            f"\n  <DESC>\n"
            f"   <STATICVARIABLES>\n"
            f"    <SVCURRENTCOMPANY>{escape(company_name)}</SVCURRENTCOMPANY>\n"
            f"   </STATICVARIABLES>\n"
            f"  </DESC>"
        )
    else:
        static_vars = ""

    return f"""
<ENVELOPE>
 <HEADER>
  <VERSION>1</VERSION>
  <TALLYREQUEST>Import</TALLYREQUEST>
  <TYPE>Data</TYPE>
  <ID>All Masters</ID>
 </HEADER>
 <BODY>{static_vars}
  <DATA>
   <TALLYMESSAGE xmlns:UDF="TallyUDF">
    <LEDGER NAME="{escape(ledger_name)}" ACTION="Create Alter">
     <NAME>{escape(ledger_name)}</NAME>
     <PARENT>{escape(parent_group)}</PARENT>
    </LEDGER>
   </TALLYMESSAGE>
  </DATA>
 </BODY>
</ENVELOPE>
"""


# ---------------------------------------------------------------------------
# Response inspector
# ---------------------------------------------------------------------------


def _parse_import_response(root: etree._Element) -> dict:
    """
    Extract key fields from the Tally import response envelope.

    Returns a dict with keys:
        success  (bool)  - True when Tally confirms the import succeeded.
        message  (str)   - Human-readable status / error text.
        raw_xml  (str)   - Full response as a string (for debugging).
    """
    raw_xml = etree.tostring(root, encoding="unicode", pretty_print=True)

    line_errors = [
        _norm(el.text) for el in root.findall(".//LINEERROR") if _norm(el.text)
    ]
    if line_errors:
        return {
            "success": False,
            "message": "; ".join(line_errors),
            "raw_xml": raw_xml,
        }

    created = _norm(root.findtext(".//CREATED"))
    altered = _norm(root.findtext(".//ALTERED"))

    if created and created != "0":
        return {
            "success": True,
            "message": f"Ledger created successfully (Tally CREATED={created}).",
            "raw_xml": raw_xml,
        }
    if altered and altered != "0":
        return {
            "success": True,
            "message": f"Ledger already existed; updated successfully (Tally ALTERED={altered}).",
            "raw_xml": raw_xml,
        }

    return {
        "success": True,
        "message": "Import request sent. No explicit error returned by Tally.",
        "raw_xml": raw_xml,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def create_ledger(
    ledger_name: str,
    parent_group: str,
    tally_url: str,
    company_name: str | None = None,
    *,
    resolve_company: bool = True,
) -> dict:
    """
    Create a ledger in Tally under the specified parent group.

    Parameters
    ----------
    ledger_name     : Name of the ledger to create (e.g. "ABC Trading LLC").
    parent_group    : The Tally group under which the ledger should be created
                      (e.g. "Sundry Creditors", "Bank Accounts", "Sales Accounts").
    tally_url       : Tally server URL (e.g. "http://localhost:9000").
    company_name    : Optional. Name of the Tally company to target.
    resolve_company : When True (default) and company_name is supplied, the
                      company name is validated against Tally (case-insensitive).

    Returns
    -------
    dict with keys:
        success  (bool)  - True if Tally accepted the import without errors.
        message  (str)   - Status or error description.
        raw_xml  (str)   - Full Tally response XML string (useful for debugging).

    Raises
    ------
    ValueError       - ledger_name/parent_group empty, or company not found in Tally.
    RuntimeError     - No companies open in Tally.
    requests.HTTPError - Network / HTTP error communicating with Tally.
    """
    if not ledger_name.strip():
        raise ValueError("ledger_name must not be empty.")
    if not parent_group.strip():
        raise ValueError("parent_group must not be empty.")

    resolved_company: str | None = None
    if company_name:
        if resolve_company:
            resolved_company = resolve_company_name(tally_url, company_name)
        else:
            resolved_company = company_name.strip()

    xml_payload = _build_ledger_import_xml(
        ledger_name=ledger_name.strip(),
        parent_group=parent_group.strip(),
        company_name=resolved_company,
    )

    response_root = _post_xml(tally_url, xml_payload)
    return _parse_import_response(response_root)
