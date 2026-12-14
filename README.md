# BM Agents – Tally Client (local dev)

Pulls **Ledger Master**, **Bank Statement History** and **Purchase History Ledger** from a running Tally
as XML, shows when each was last fetched, and exports them as a ZIP.

## Run
    npm install          # once, in this folder
    npm run setup        # once: frontend deps + Python venv
    npm run dev          # API on :8765, UI on http://localhost:5656

## Layout
- `backend/` – copy of the Tally Bot (`main.py` etc., unchanged) + `local_api.py` (/api routes) + `server.py` (entry)
- `frontend/` – Vite + React + Tailwind UI. Theme tokens are copied from finiq-fe, so restyle in `src/index.css` and `src/components/`
- Fetched data lives in `backend/data/<company>/` (`<dataset>.xml` + meta.json with last-fetched times)

## Notes
- Connect tries Tally on 9000 then 9001; use the "another machine or port?" link for others.
- Card badge: fetched within 7 days = Configured, older = Needs update (`STALE_AFTER_MS` in App.tsx).
- Bank Statement History and Purchase History Ledger need a date range: every fetch asks for 1 month, 3 months, 6 months, 1 year or custom start and end dates (`date_window` and `validate_custom_window` in `tally_xml.py`).
- Data is stored as Tally's own XML (a `<TALLYDATA>` wrapper around each raw `<ENVELOPE>` response), not converted to JSON.
- The ZIP contains only the selected `.xml` files, no manifest.
