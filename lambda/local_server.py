"""
local_server.py
=================
Runs the Lambda logic as a local Flask HTTP server for development.

WHY THIS EXISTS:
  Lambda runs in AWS — you can't click a button and debug it.
  This file wraps lambda_function.py so you can run it on your laptop,
  watch logs in real time, and connect Google Sheet to it via ngrok.

HOW TO RUN:
  Step 1 — Install dependencies:
    pip install flask python-dotenv kiteconnect gspread google-auth yfinance

  Step 2 — Create .env file in this folder (copy from .env.example):
    GOOGLE_SHEET_ID=your_sheet_id_here
    GOOGLE_CREDS_JSON={"type":"service_account",...}
    LOG_LEVEL=DEBUG

  Step 3 — Run this server:
    cd lambda/
    python local_server.py

  Step 4 — In another terminal, expose to internet via ngrok:
    ngrok http 5000
    → gives you: https://abc123.ngrok.io

  Step 5 — Paste ngrok URL into Code.gs:
    const LAMBDA_URL = 'https://abc123.ngrok.io/';

  Step 6 — Click buttons in Google Sheet. Watch logs here.

  Step 7 — When ready for production:
    Replace LAMBDA_URL in Code.gs with your real Lambda Function URL.

ENDPOINTS:
  POST /          → main handler (action = holdings / order / check_triggers / ...)
  GET  /health    → quick ping to confirm server is running
  GET  /accounts  → list all accounts in Masters tab (useful for debug)
"""

import json
import logging
import os
import sys

from flask import Flask, request, jsonify
from dotenv import load_dotenv

# Load .env file — must be in the same folder as this script
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# Validate env vars before starting
missing = [v for v in ["GOOGLE_SHEET_ID", "GOOGLE_CREDS_JSON"] if not os.environ.get(v)]
if missing:
    print(f"\n❌  Missing env vars: {missing}")
    print("    Create a .env file in lambda/ folder. See .env.example\n")
    sys.exit(1)

from lambda_function import lambda_handler

# ── Logging setup ───────────────────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, os.environ.get("LOG_LEVEL", "DEBUG").upper(), logging.DEBUG),
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("local_server")

app = Flask(__name__)


# ── Main handler — same as Lambda ───────────────────────────────────────────────
@app.route("/", methods=["POST", "GET"])
def main():
    if request.method == "GET":
        # Zerodha auth callback arrives as GET with ?request_token=xxx
        params  = dict(request.args)
        account = params.pop("account", os.environ.get("DEFAULT_ACCOUNT", "GTJ171"))
        event   = {"body": json.dumps({
            "action":        "auth_callback",
            "account":       account,
            "request_token": params.get("request_token", ""),
        })}
    else:
        raw  = request.data.decode("utf-8")
        log.info("→ POST body: %s", raw[:200])
        event = {"body": raw}

    result = lambda_handler(event, {})
    body   = json.loads(result["body"])
    log.info("← %d: %s", result["statusCode"], str(body)[:200])
    return jsonify(body), result["statusCode"]


# ── Health check ────────────────────────────────────────────────────────────────
@app.route("/health")
def health():
    return jsonify({"status": "ok", "server": "local_dev",
                    "sheet_id": os.environ.get("GOOGLE_SHEET_ID", "not set")})


# ── Debug: list accounts ────────────────────────────────────────────────────────
@app.route("/accounts")
def accounts():
    from sheet_db import SheetDB
    try:
        db   = SheetDB(os.environ["GOOGLE_SHEET_ID"], os.environ["GOOGLE_CREDS_JSON"])
        accs = db.get_all_accounts()
        # Mask sensitive fields for display
        safe = [{k: ("***" if k in ("api_secret", "access_token") else v)
                 for k, v in a.items()} for a in accs]
        return jsonify({"accounts": safe, "count": len(safe)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Entry point ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"""
╔══════════════════════════════════════════════════════╗
║   Equity Trading  —  Local Dev Server                ║
╠══════════════════════════════════════════════════════╣
║   Server  :  http://localhost:{port}                    ║
║   Health  :  http://localhost:{port}/health             ║
║   Accounts:  http://localhost:{port}/accounts           ║
╠══════════════════════════════════════════════════════╣
║   Next step: run ngrok in another terminal           ║
║     ngrok http {port}                                   ║
║   Then paste ngrok URL into Code.gs as LAMBDA_URL    ║
╚══════════════════════════════════════════════════════╝
""")
    app.run(host="0.0.0.0", port=port, debug=True, use_reloader=True)
