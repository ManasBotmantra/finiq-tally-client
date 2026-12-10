import base64
import logging
import json
import os
from datetime import datetime
from typing import List
import configparser
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from ledger_master import get_ledger_master_data
from tally_ledger import get_tally_ledger_data
from tally_purchase_history import get_supplier_posting_ledger_data
from tally_bs_history import get_tally_bs_history_data
from inventory_master import get_inventory_master_data
from create_ledger import create_ledger
import requests

logging.basicConfig(
    filename="tally_bot.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

app = FastAPI(title="Tally Integration API")

# Configure CORS
allow_origins = ["http://localhost:5656"]

# Load .env variables
load_dotenv()

# Try to read from config.ini
config = configparser.ConfigParser()
config.read('config.ini')

cors_origin = os.getenv("CORS_ORIGIN")
if not cors_origin and config.has_section('SERVICE') and config.has_option('SERVICE', 'CORS_ORIGIN'):
    cors_origin = config.get('SERVICE', 'CORS_ORIGIN')

if cors_origin:
    for origin in cors_origin.split(','):
        cleaned_origin = origin.strip(' "\'').rstrip('/')
        if cleaned_origin:
            allow_origins.append(cleaned_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class StandardResponse(BaseModel):
    status_code: int = Field(..., description="Status code")
    status_description: str = Field(..., description="Status description")
    error_message: str = Field(default="", description="Error message if any")
    response_body: dict = Field(default_factory=dict, description="Response data")


class TallyCheckRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name to verify in Tally")


class TallyCheckResponse(BaseModel):
    status: str = Field(..., description="Status: 'success' or 'fail'")
    message: str = Field(..., description="Detailed message about the connection status")


class LedgerMasterRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://192.168.68.146:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")


class TallyLedgerRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")
    type: str = Field(..., description="Type of ledger data to fetch (e.g., 'supplier')")
    payload: dict = Field(default_factory=dict, description="Type-specific parameters")

class InventoryMasterRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")
    purchase_account_group: str = Field(
        default="Purchase Accounts",
        description="Root ledger group used to identify purchase accounts (default: 'Purchase Accounts')",
    )


class CreateLedgerRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")
    ledger_name: str = Field(..., description="Name of the ledger to create or update")
    parent_group: str = Field(..., description="Tally group under which the ledger should be created (e.g. 'Sundry Creditors')")


class BankStatementHistoryRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")


class TrialBalanceRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")
    start_date: str = Field(default="", description="Start date in YYYY-MM-DD format (optional)")
    end_date: str = Field(default="", description="End date in YYYY-MM-DD format (optional)")


class DateRange(BaseModel):
    from_date: str = Field(default="", description="Start date in YYYY-MM-DD format (optional)")
    to_date: str = Field(default="", description="End date in YYYY-MM-DD format (optional)")


class TaxLedgers(BaseModel):
    tax_type: str = Field(default="", description="Tax type (VAT | GST)")
    vat: str = Field(default="", description="VAT ledger name")
    cgst: str = Field(default="", description="CGST ledger name")
    sgst: str = Field(default="", description="SGST ledger name")
    igst: str = Field(default="", description="IGST ledger name")


class SupplierPostingLedgerRequest(BaseModel):
    tally_endpoint: str = Field(..., description="Tally endpoint URL (e.g., http://localhost:9000)")
    company_name: str = Field(..., description="Company name as it appears in Tally")
    supplier_ledger_group: str = Field(
        default="",
        description="Ledger group to filter suppliers (default: 'Sundry Creditors')",
    )
    date_range: DateRange = Field(default_factory=DateRange, description="Optional date range filter for purchase vouchers")
    tax_ledgers: TaxLedgers = Field(default_factory=TaxLedgers, description="Tax ledgers to exclude")


@app.get("/health", response_model=StandardResponse)
async def health_check():
    """Health check endpoint"""
    return StandardResponse(
        status_code=200,
        status_description="SUCCESS",
        error_message="",
        response_body={"status": "healthy"}
    )


@app.post("/check-tally", response_model=StandardResponse)
async def check_tally_connection(request: TallyCheckRequest):
    """
    Check if Tally is running at the specified endpoint and verify
    that the given company is loaded in Tally.

    - **tally_endpoint**: Tally endpoint URL to check
    - **company_name**: Company name to verify in Tally
    """
    try:
        version="1.2"
        # Step 1: Check basic connectivity
        response = requests.get(request.tally_endpoint, timeout=10)

        if response.status_code not in [200, 404, 405]:
            logging.warning(f"Tally returned status {response.status_code} at {request.tally_endpoint}")
            response_data = StandardResponse(
                status_code=400,
                status_description="SYSTEM EXCEPTION",
                error_message=f"Tally returned unexpected status code: {response.status_code}",
                response_body={"version": "1.1"}
            )
            return JSONResponse(status_code=400, content=response_data.model_dump())

        logging.info(f"Tally connection successful at {request.tally_endpoint}")

        # Step 2: Verify company is loaded in Tally
        from ledger_master import fetch_companies
        available_companies = fetch_companies(request.tally_endpoint)

        if not available_companies:
            response_data = StandardResponse(
                status_code=404,
                status_description="NOT FOUND",
                error_message="Tally is reachable but no companies are currently loaded. Please open a company in Tally.",
                response_body={"tally_status": "connected", "company_status": "no_companies_loaded", "version": "1.1"}
            )
            return JSONResponse(status_code=404, content=response_data.model_dump())

        lookup = {name.casefold(): name for name in available_companies}
        resolved = lookup.get(request.company_name.strip().casefold())

        if not resolved:
            available_str = ", ".join(available_companies)
            logging.warning(
                f"Company '{request.company_name}' not found in Tally at {request.tally_endpoint}. "
                f"Available: {available_str}"
            )
            response_data = StandardResponse(
                status_code=404,
                status_description="NOT FOUND",
                error_message=(
                    f"Company '{request.company_name}' is not loaded in Tally. "
                    f"Available companies: {available_str}"
                ),
                response_body={"tally_status": "connected", "company_status": "not_found", "available_companies": available_companies, "version": version}
            )
            return JSONResponse(status_code=404, content=response_data.model_dump())

        logging.info(f"Company '{resolved}' found in Tally at {request.tally_endpoint}")
        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "tally_status": "connected",
                "company_status": "found",
                "company_name": resolved,
                "message": f"Tally is running and company '{resolved}' is loaded.",
                "version": version,
            }
        )

    except requests.exceptions.Timeout:
        logging.error(f"Tally connection timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={"version": version}
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"Tally connection error at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={"version": version}
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"Tally connection check failed: {str(e)}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=f"Error checking Tally connection: {str(e)}",
            response_body={"version": version}
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_ledger_master", response_model=StandardResponse)
async def get_tally_ledger_master(request: LedgerMasterRequest):
    """
    Fetch all ledgers from Tally and return them organised in a hierarchical
    group structure.

    - **tally_endpoint**: Tally server URL (e.g. http://192.168.68.146:9000)
    - **company_name**: Company name as loaded in Tally
    """
    try:
        logging.info(
            f"get_tally_ledger_master called | endpoint={request.tally_endpoint} | company={request.company_name}"
        )

        hierarchy, resolved_company = get_ledger_master_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
        )

        logging.info(
            f"get_tally_ledger_master success | company={resolved_company}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "ledger_json": hierarchy,
            },
        )

    except ValueError as e:
        # Company not found in Tally
        logging.warning(f"get_tally_ledger_master ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_tally_ledger_master: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_tally_ledger_master: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_tally_ledger_master unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_ledger", response_model=StandardResponse)
async def get_tally_ledger(request: TallyLedgerRequest):
    """
    Fetch ledger data from Tally based on the requested type.

    - **tally_endpoint**: Tally server URL (e.g. http://localhost:9000)
    - **company_name**: Company name as loaded in Tally
    - **type**: Type of data to fetch (e.g. 'supplier')
    - **payload**: Type-specific parameters
    """
    try:
        logging.info(
            f"get_tally_ledger called | type={request.type} | endpoint={request.tally_endpoint} "
            f"| company={request.company_name}"
        )

        response_body, resolved_company = get_tally_ledger_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
            ledger_type=request.type,
            payload=request.payload,
        )

        logging.info(
            f"get_tally_ledger success | type={request.type} | company={resolved_company}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body=response_body,
        )

    except ValueError as e:
        logging.warning(f"get_tally_ledger ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_tally_ledger: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_tally_ledger: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_tally_ledger unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_purchase_history", response_model=StandardResponse)
async def get_tally_purchase_history(request: SupplierPostingLedgerRequest):
    """
    Fetch supplier-to-posting-ledger mapping using purchase voucher history.

    - **tally_endpoint**: Tally server URL
    - **company_name**: Company name as loaded in Tally
    - **supplier_ledger_group**: Group used to identify suppliers (default: 'Sundry Creditors')
    - **date_range**: Optional from_date / to_date (YYYY-MM-DD) to scope purchase vouchers
    - **tax_ledgers**: Tax ledgers to exclude from mapping
    - **particular_ledgers_path**: Path rules that define which ledgers are valid posting targets
    """
    try:
        logging.info(
            f"get_tally_purchase_history called | endpoint={request.tally_endpoint} "
            f"| company={request.company_name}"
        )

        supplier_ledgers, resolved_company = get_supplier_posting_ledger_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
            supplier_ledger_group=request.supplier_ledger_group,
            tax_ledgers=request.tax_ledgers.model_dump(),
            from_date_iso=request.date_range.from_date or None,
            to_date_iso=request.date_range.to_date or None,
        )

        logging.info(
            f"get_tally_purchase_history success | company={resolved_company} "
            f"| suppliers={len(supplier_ledgers)}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "purchase_ledger_history": supplier_ledgers,
            },
        )

    except ValueError as e:
        logging.warning(f"get_tally_purchase_history ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_tally_purchase_history: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_tally_purchase_history: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_tally_purchase_history unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_bs_history", response_model=StandardResponse)
async def get_tally_bs_history(request: BankStatementHistoryRequest):
    """
    Fetch bank statement history from Tally.

    - **tally_endpoint**: Tally server URL (e.g. http://localhost:9000)
    - **company_name**: Company name as loaded in Tally
    """
    try:
        logging.info(
            f"get_tally_bs_history called | endpoint={request.tally_endpoint} "
            f"| company={request.company_name}"
        )

        history, resolved_company = get_tally_bs_history_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
        )

        logging.info(
            f"get_tally_bs_history success | company={resolved_company}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "bank_statement_history_json": history,
            },
        )

    except ValueError as e:
        logging.warning(f"get_tally_bs_history ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_tally_bs_history: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_tally_bs_history: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_tally_bs_history unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_inventory_master", response_model=StandardResponse)
async def get_tally_inventory_master(request: InventoryMasterRequest):
    """
    Fetch the full inventory master from Tally for one validated company.

    Returns godowns, units of measure, purchase accounts, and all stock items
    (with stock group, top group, and base unit) as a structured JSON payload.

    - **tally_endpoint**: Tally server URL (e.g. http://localhost:9000)
    - **company_name**: Company name as loaded in Tally
    """
    try:
        logging.info(
            f"get_tally_inventory_master called | endpoint={request.tally_endpoint} "
            f"| company={request.company_name}"
        )

        payload, resolved_company = get_inventory_master_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
            purchase_account_group=request.purchase_account_group,
        )

        inv = payload["inventory_master_json"]
        logging.info(
            f"get_tally_inventory_master success | company={resolved_company} "
            f"| godowns={len(inv['godowns'])} "
            f"| units={len(inv['units'])} "
            f"| purchase_accounts={len(inv['purchase_accounts'])} "
            f"| stock_items={len(inv['stock_items'])}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body=payload,
        )

    except ValueError as e:
        logging.warning(f"get_tally_inventory_master ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_tally_inventory_master: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_tally_inventory_master: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_tally_inventory_master unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/create_tally_ledger", response_model=StandardResponse)
async def create_tally_ledger(request: CreateLedgerRequest):
    """
    Create or update a ledger in Tally under the specified parent group.

    Uses an idempotent upsert (ACTION="Create Alter"):
      - If the ledger does not exist it is created.
      - If the ledger already exists it is updated in place.

    - **tally_endpoint**: Tally server URL (e.g. http://localhost:9000)
    - **company_name**: Company name as loaded in Tally
    - **ledger_name**: Name of the new ledger
    - **parent_group**: Tally group to create the ledger under
    """
    try:
        logging.info(
            f"create_tally_ledger called | endpoint={request.tally_endpoint} "
            f"| company={request.company_name} | ledger={request.ledger_name} "
            f"| group={request.parent_group}"
        )

        result = create_ledger(
            ledger_name=request.ledger_name,
            parent_group=request.parent_group,
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
        )

        if not result["success"]:
            logging.warning(
                f"create_tally_ledger Tally error | ledger={request.ledger_name} "
                f"| message={result['message']}"
            )
            response_data = StandardResponse(
                status_code=400,
                status_description="TALLY ERROR",
                error_message=result["message"],
                response_body={"raw_xml": result.get("raw_xml", "")},
            )
            return JSONResponse(status_code=400, content=response_data.model_dump())

        logging.info(
            f"create_tally_ledger success | ledger={request.ledger_name} "
            f"| message={result['message']}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "ledger_name": request.ledger_name,
                "parent_group": request.parent_group,
                "message": result["message"],
            },
        )

    except ValueError as e:
        logging.warning(f"create_tally_ledger ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"create_tally_ledger: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"create_tally_ledger: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"create_tally_ledger unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


@app.post("/get_tally_trial_balance", response_model=StandardResponse)
async def get_tally_trial_balance(request: TrialBalanceRequest):
    """
    Fetch trial balance data from Tally.

    - **tally_endpoint**: Tally server URL (e.g. http://localhost:9000)
    - **company_name**: Company name as loaded in Tally
    - **start_date**: Start date (optional, defaults to 1 year ago)
    - **end_date**: End date (optional, defaults to today)
    """
    try:
        logging.info(
            f"get_trial_balance called | endpoint={request.tally_endpoint} "
            f"| company={request.company_name}"
        )

        from trial_balance import get_trial_balance_data
        data, resolved_company = get_trial_balance_data(
            tally_url=request.tally_endpoint,
            company_name=request.company_name,
            start_date=request.start_date,
            end_date=request.end_date,
        )

        logging.info(
            f"get_trial_balance success | company={resolved_company}"
        )

        return StandardResponse(
            status_code=200,
            status_description="SUCCESS",
            error_message="",
            response_body={
                "trial_balance": data,
            },
        )

    except ValueError as e:
        logging.warning(f"get_trial_balance ValueError: {e}")
        response_data = StandardResponse(
            status_code=404,
            status_description="NOT FOUND",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=404, content=response_data.model_dump())

    except requests.exceptions.Timeout:
        logging.error(f"get_trial_balance: Tally timeout at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=408,
            status_description="TIMEOUT",
            error_message=f"Connection timeout - Tally may not be running at {request.tally_endpoint}",
            response_body={},
        )
        return JSONResponse(status_code=408, content=response_data.model_dump())

    except requests.exceptions.ConnectionError:
        logging.error(f"get_trial_balance: Cannot connect to Tally at {request.tally_endpoint}")
        response_data = StandardResponse(
            status_code=503,
            status_description="SERVICE UNAVAILABLE",
            error_message=f"Cannot connect to Tally at {request.tally_endpoint}. Please check if Tally is running.",
            response_body={},
        )
        return JSONResponse(status_code=503, content=response_data.model_dump())

    except Exception as e:
        logging.error(f"get_trial_balance unexpected error: {e}")
        response_data = StandardResponse(
            status_code=400,
            status_description="SYSTEM EXCEPTION",
            error_message=str(e),
            response_body={},
        )
        return JSONResponse(status_code=400, content=response_data.model_dump())


if __name__ == "__main__":
    import uvicorn

    # Disable uvicorn's default logging and rely on your file logging
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_config=None  # Disable uvicorn logging configuration
    )
