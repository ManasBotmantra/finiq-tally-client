# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Two audiences, both confirmed: BotMantra delivery staff (engineers/analysts who need Tally data to feed automations) and client-side finance staff (accountants running the tool on the machine where Tally lives). The job: connect to a running Tally, pull specific datasets, see when each was last fetched, and export them as a ZIP to hand over. Many users are non-technical accountants.

## Product Purpose
BM Agents Tally Client is a desktop app (Electron shell around a local Python API and a Vite/React UI) that pulls Ledger Master, Bank Statement History and Purchase History Ledger from a running Tally as XML, shows per-company freshness, lets the user view the data, and exports selected datasets as a ZIP. Success: a user with no technical background completes connect, fetch and export without help.

## Positioning
A standalone exporter (confirmed: no platform tie-in or upload). It talks directly to Tally's local XML interface and keeps Tally's own XML intact rather than converting it.

## Operating Context
Runs on the Windows machine that has Tally open, shipped as a portable `.exe` (`release/BM-Agents-*.exe`). Connects to Tally on port 9000, then 9001, with a manual host/port override for other machines. Data is stored in `backend/data/<company>/` as `<dataset>.xml` plus `meta.json` with last-fetched times. Bank Statement History and Purchase History Ledger require a date range (1 month, 3 months, 6 months or 1 year) on every fetch.

## Capabilities and Constraints
- Datasets: Ledger Master, Bank Statement History, Purchase History Ledger.
- Card status: fetched within 7 days = "Configured", older = "Needs update".
- Export is a ZIP of only the selected `.xml` files, no manifest.
- Tally data stays local: nothing leaves the machine except the user's explicit export (confirmed constraint).
- Windows is the shipped target (portable exe); no other platform was confirmed.

## Brand Commitments
Follow the finiq-fe brand: theme tokens are copied from finiq-fe (restyle in `frontend/src/index.css` and `frontend/src/components/`), and logos live in `frontend/src/assets/` (`logo.png`, `logo_white.png`). Publisher: BotMantra. Product name in the app: "BM Agents".

## Evidence on Hand
Working app and a built `.exe` in `release/`. No testimonials, usage data or screenshots on hand; do not fabricate any.

## Product Principles
- Plain language over Tally jargon: a non-technical accountant should never need documentation.
- Always show state honestly: connected or not, what was fetched, and when.
- Local and private by default; export is the only exit and is always user-initiated.
- Preserve Tally's data exactly as received.

## Accessibility & Inclusion
No formal standard established. Users are non-technical, so clarity, readable defaults and recoverable errors matter. Required standard (e.g. WCAG AA) is undecided.
