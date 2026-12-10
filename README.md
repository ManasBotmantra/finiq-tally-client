# BM Agents – Tally Client (local dev)

Pulls **Ledger Master** and **Bank Statement History** from a running Tally,
shows when each was last fetched, and exports them as a ZIP.

## Run
    npm install          # once, in this folder
    npm run setup        # once: frontend deps + Python venv
    npm run dev          # API on :8765, UI on http://localhost:5656

## Layout
- `backend/` – copy of the Tally Bot (`main.py` etc., unchanged) + `local_api.py` (/api routes) + `server.py` (entry)
- `frontend/` – Vite + React + Tailwind UI. Theme tokens are copied from finiq-fe, so restyle in `src/index.css` and `src/components/`
- Fetched data lives in `backend/data/<company>/` (json + meta.json with last-fetched times)

## Notes
- Connect tries Tally on 9000 then 9001; use the "another machine or port?" link for others.
- Card badge: fetched within 7 days = Configured, older = Needs update (`STALE_AFTER_MS` in App.tsx).
- Bank Statement History covers the last ~3 months (see `_default_from_date` in tally_bs_history.py).
- Zip layout is provisional: one JSON per dataset + manifest.json.
