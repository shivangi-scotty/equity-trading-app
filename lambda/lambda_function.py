"""
lambda_function.py
====================
Main AWS Lambda entry point — matches exactly what the Strategy Plan describes.

ARCHITECTURE (from Plan → Sheet 1: Project Overview):
  Google Sheet → Apps Script → Lambda → Zerodha Kite API → Sheet (write-back)

ACTIONS SUPPORTED (from Plan → Sheet 2: Phase-wise Plan):
  Phase 2: auth/login, auth/callback     ← Zerodha OAuth daily token
  Phase 3: holdings                      ← kite.holdings() + yfinance LTP → Execution tab C4:G16
  Phase 3: positions                     ← kite.positions() → Sheet
  Phase 3: funds                         ← kite.margins() → ledger cell
  Phase 4: order                         ← kite.place_order() LIMIT/MARKET → Order Log tab
  Phase 4: cancel_order                  ← kite.cancel_order()
  Phase 4: order_history                 ← kite.orders() → Order Log tab
  Phase 5: check_triggers                ← Apps Script calls this every 1 min

ENV VARS (set in AWS Lambda → Configuration → Environment variables):
  GOOGLE_SHEET_ID    : Sheet ID from URL (/d/<ID>/edit)
  GOOGLE_CREDS_JSON  : Service account JSON, minified to 1 line
  LOG_LEVEL          : DEBUG | INFO (default: INFO)

SETUP STEPS (from Plan → Sheet 3: Tech Stack):
  1. Create Lambda function (Python 3.11, x86_64)
  2. pip install kiteconnect gspread google-auth yfinance -t ./layer/python
     zip layer → upload as Lambda layer → attach to function
  3. Set env vars above
  4. Enable Function URL (Lambda → Config → Function URL → Auth: NONE)
  5. Copy Function URL → paste into Code.gs as LAMBDA_URL
"""

import json
import logging
import os
import traceback

from sheet_db import SheetDB
from sheet_webapp_client import SheetWebAppClient
from router import route_action

log = logging.getLogger()
log.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))


def lambda_handler(event, context):
    """
    Entry point. Called by AWS Lambda for every request from Apps Script.

    Request body (JSON) — sent by UrlFetchApp.fetch() in Code.gs:
    {
        "action":  "holdings" | "order" | "check_triggers" | ...,
        "account": "GTJ171",
        ... action-specific fields (see router.py)
    }

    Returns standard Lambda response dict.
    """
    log.info("Received: %s", json.dumps(event)[:400])

    # ── Parse body ──────────────────────────────────────────────────
    try:
        if isinstance(event.get("body"), str):
            body = json.loads(event["body"])
        elif isinstance(event.get("body"), dict):
            body = event["body"]
        else:
            body = event   # direct invocation (EventBridge scheduled trigger)
    except (json.JSONDecodeError, AttributeError):
        return _resp(400, {"error": "Invalid JSON body"})

    action = str(body.get("action", "")).strip()
    if not action:
        return _resp(400, {"error": "Missing 'action' field in request body"})

    # ── Connect to Sheet: GCP (SheetDB) or Apps Script Web App (no GCP) ────────
    try:
        web_app_url = os.environ.get("SHEET_WEB_APP_URL", "").strip()
        if web_app_url:
            db = SheetWebAppClient(web_app_url)
        else:
            db = SheetDB(
                sheet_id=os.environ["GOOGLE_SHEET_ID"],
                creds_json=os.environ["GOOGLE_CREDS_JSON"],
            )
    except KeyError as e:
        return _resp(500, {"error": f"Missing env var: {e}. Set SHEET_WEB_APP_URL or (GOOGLE_SHEET_ID + GOOGLE_CREDS_JSON)."})
    except Exception as e:
        return _resp(500, {"error": f"Sheet connection failed: {e}"})

    # ── Route action ────────────────────────────────────────────────
    try:
        result = route_action(action, body, db)
        return _resp(200, result)
    except ValueError as e:
        return _resp(400, {"error": str(e)})
    except PermissionError as e:
        return _resp(401, {"error": str(e)})
    except Exception as e:
        log.error("Error: %s\n%s", e, traceback.format_exc())
        return _resp(500, {"error": str(e)})


def _resp(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",  # allow Apps Script (any origin)
        },
        "body": json.dumps(body),
    }
