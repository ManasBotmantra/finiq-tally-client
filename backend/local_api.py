"""
Local API for the Tally client UI. All routes live under /api.

Design notes
- Handlers are plain `def` (not async) so FastAPI runs them in its threadpool;
  the Tally helpers use blocking `requests` and would otherwise freeze the server.
- Snapshots are stored on disk under <app_dir>/data/<company-slug>/ and written
  atomically. `fetched_at` is only set after a successful fetch, and a failed
  fetch keeps the previous snapshot.
- A lock serialises Tally calls: Tally handles XML requests one at a time.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import sys
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ledger_master import fetch_companies, get_ledger_master_data
from tally_bs_history import get_tally_bs_history_data
from tally_purchase_history import get_supplier_posting_ledger_data

router = APIRouter(prefix="/api")

# --------------------------------------------------------------------------
# Paths (resolved from the app folder, never the working directory)
# --------------------------------------------------------------------------


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


# TALLY_CLIENT_HOME lets the packaged app keep data in a writable user folder.
DATA_DIR = Path(os.environ.get("TALLY_CLIENT_HOME") or app_dir()) / "data"

# The two datasets this client manages: key -> (file name, title)
DATASETS = {
    "ledger_master": ("ledger_master.json", "Ledger Master"),
    "bank_statement_history": ("bank_statement_history.json", "Bank Statement History"),
    "purchase_history_ledger": ("purchase_history_ledger.json", "Purchase History Ledger"),
}

CANDIDATE_PORTS = (9000, 9001)
PROBE_TIMEOUT = 3

_tally_lock = threading.Lock()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def company_slug(name: str) -> str:
    slug = _BAD_CHARS.sub("_", name).strip(" .")
    return slug or "company"


def company_dir(name: str) -> Path:
    return DATA_DIR / company_slug(name)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def read_meta(name: str) -> dict:
    meta_path = company_dir(name) / "meta.json"
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            logging.warning("Could not read %s", meta_path)
    return {"company_name": name, "datasets": {}}


def write_meta(name: str, meta: dict) -> None:
    meta["company_name"] = name
    atomic_write_json(company_dir(name) / "meta.json", meta)


def dataset_status(name: str) -> dict:
    meta = read_meta(name)
    out = {}
    for key, (filename, title) in DATASETS.items():
        info = meta.get("datasets", {}).get(key) or {}
        exists = (company_dir(name) / filename).exists()
        out[key] = {
            "title": title,
            "fetched_at": info.get("fetched_at") if exists else None,
            "count": info.get("count") if exists else None,
            "last_error": info.get("last_error"),
            "last_error_at": info.get("last_error_at"),
        }
    return out


def count_items(key: str, payload) -> int:
    """Rough size indicator shown on the card."""
    if key == "bank_statement_history" and isinstance(payload, dict):
        return len(payload)
    if key == "purchase_history_ledger" and isinstance(payload, list):
        return len(payload)  # number of suppliers
    if key == "ledger_master":
        total = 0

        def walk(node):
            nonlocal total
            if isinstance(node, dict):
                if isinstance(node.get("ledgers"), list):
                    total += len(node["ledgers"])
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(payload)
        return total
    return 0


def probe_port(port: int) -> dict | None:
    """Return {'endpoint', 'companies'} only if the port really answers like Tally."""
    endpoint = f"http://localhost:{port}"
    try:
        requests.get(endpoint, timeout=PROBE_TIMEOUT)
    except requests.exceptions.RequestException:
        return None
    try:
        with _tally_lock:
            companies = fetch_companies(endpoint)
    except Exception as exc:  # noqa: BLE001
        logging.info("Port %s answered but is not Tally (%s)", port, exc)
        return None
    if not companies:
        # Tally is up but nothing is open; still a valid Tally endpoint.
        return {"endpoint": endpoint, "companies": []}
    return {"endpoint": endpoint, "companies": companies}


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------


class ConnectRequest(BaseModel):
    host: str = Field(default="localhost")
    port: int | None = Field(default=None, description="Leave empty to auto-detect 9000 then 9001")


class FetchRequest(BaseModel):
    tally_endpoint: str
    company_name: str
    datasets: list[str] | None = None


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------


@router.get("/health")
def health():
    return {"status": "ok", "time": now_iso()}


@router.post("/connect")
def connect(req: ConnectRequest):
    """Find Tally (9000 then 9001, or a manual host/port) and list open companies."""
    host = (req.host or "localhost").strip()
    ports = [req.port] if req.port else list(CANDIDATE_PORTS)
    tried = []
    for port in ports:
        endpoint = f"http://{host}:{port}"
        tried.append(endpoint)
        try:
            requests.get(endpoint, timeout=PROBE_TIMEOUT)
        except requests.exceptions.RequestException:
            continue
        try:
            with _tally_lock:
                companies = fetch_companies(endpoint)
        except Exception as exc:  # noqa: BLE001
            logging.info("%s answered but is not Tally: %s", endpoint, exc)
            continue
        return {
            "connected": True,
            "tally_endpoint": endpoint,
            "companies": companies,
            "message": (
                f"Connected to Tally at {endpoint}"
                if companies
                else "Connected to Tally, but no company is open. Open a company in Tally and reconnect."
            ),
        }
    raise HTTPException(
        status_code=503,
        detail=f"Could not find Tally. Tried: {', '.join(tried)}. Is Tally running with its HTTP server enabled?",
    )


@router.get("/status")
def status(company_name: str):
    return {"company_name": company_name, "datasets": dataset_status(company_name)}


@router.post("/fetch")
def fetch(req: FetchRequest):
    """Fetch the requested datasets from Tally, one after another."""
    keys = req.datasets or list(DATASETS)
    unknown = [k for k in keys if k not in DATASETS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown dataset(s): {', '.join(unknown)}")

    results = {}
    resolved_name = req.company_name
    with _tally_lock:  # sequential, and only one Tally request at a time
        for key in keys:
            filename, _title = DATASETS[key]
            try:
                if key == "ledger_master":
                    payload, resolved = get_ledger_master_data(req.tally_endpoint, req.company_name)
                elif key == "purchase_history_ledger":
                    # Defaults: 'Sundry Creditors' group, last 2 years, no tax-ledger exclusions
                    # (System Config is built in here, so there are no tax ledgers to exclude).
                    payload, resolved = get_supplier_posting_ledger_data(
                        req.tally_endpoint, req.company_name, "", {}, None, None
                    )
                else:
                    payload, resolved = get_tally_bs_history_data(req.tally_endpoint, req.company_name)
                resolved_name = resolved or resolved_name
                atomic_write_json(company_dir(resolved_name) / filename, payload)
                meta = read_meta(resolved_name)
                meta.setdefault("datasets", {})[key] = {
                    "fetched_at": now_iso(),
                    "count": count_items(key, payload),
                    "last_error": None,
                    "last_error_at": None,
                }
                write_meta(resolved_name, meta)
                results[key] = {"ok": True}
            except Exception as exc:  # noqa: BLE001
                logging.error("fetch %s failed: %s", key, exc)
                meta = read_meta(resolved_name)
                entry = meta.setdefault("datasets", {}).setdefault(key, {})
                entry["last_error"] = str(exc)
                entry["last_error_at"] = now_iso()
                write_meta(resolved_name, meta)
                results[key] = {"ok": False, "error": str(exc)}

    return {
        "company_name": resolved_name,
        "results": results,
        "datasets": dataset_status(resolved_name),
    }


@router.get("/dataset")
def get_dataset(company_name: str, key: str):
    """Return one stored JSON (used for the 'view' action)."""
    if key not in DATASETS:
        raise HTTPException(status_code=400, detail="Unknown dataset")
    path = company_dir(company_name) / DATASETS[key][0]
    if not path.exists():
        raise HTTPException(status_code=404, detail="Not fetched yet")
    return Response(content=path.read_bytes(), media_type="application/json")


@router.get("/export")
def export_zip(company_name: str, datasets: str | None = None):
    """Zip the fetched JSONs plus a manifest. Layout is provisional."""
    folder = company_dir(company_name)
    status_map = dataset_status(company_name)
    available = [k for k, v in status_map.items() if v["fetched_at"]]
    if datasets:
        wanted = {d.strip() for d in datasets.split(",") if d.strip()}
        unknown = wanted - set(DATASETS)
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unknown dataset(s): {', '.join(sorted(unknown))}")
        available = [k for k in available if k in wanted]
    if not available:
        raise HTTPException(status_code=404, detail="Nothing to export. Pick at least one dataset that has been fetched.")

    manifest = {
        "company_name": company_name,
        "exported_at": now_iso(),
        "files": {
            DATASETS[k][0]: {
                "title": DATASETS[k][1],
                "fetched_at": status_map[k]["fetched_at"],
                "count": status_map[k]["count"],
            }
            for k in available
        },
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for k in available:
            filename = DATASETS[k][0]
            zf.write(folder / filename, arcname=filename)
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    zip_name = f"{company_slug(company_name)}-{stamp}.zip"
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{zip_name}"'},
    )
