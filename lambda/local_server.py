"""
local_server.py
=================
Runs the Lambda logic as a local Flask HTTP server for development.

SHEET ACCESS — two modes (no GCP required for mode B):
  A) GCP: set GOOGLE_SHEET_ID + GOOGLE_CREDS_JSON → Python uses Sheets API (gspread).
  B) Apps Script proxy: set SHEET_WEB_APP_URL → Python POSTs/GETs to your sheet's
     Web App (doPost/doGet). Sheet runs as "Me", no service account.

HOW TO RUN (Apps Script proxy — no GCP):
  Step 1 — In .env (project root or lambda/): SHEET_WEB_APP_URL=https://script.google.com/...
  Step 2 — Deploy your sheet's Apps Script as Web App; paste the URL into .env.
  Step 3 — cd lambda/ && python local_server.py

ENDPOINTS:
  POST /                          → main handler (action = auth_status / holdings / ...)
  GET  /                          → Zerodha auth callback (?request_token=xxx)
  GET  /services/kite-callback/   → same (Zerodha redirect URL)
  GET  /health                    → ping
  GET  /accounts                  → list accounts (debug)
"""

import json
import logging
import os
import sys

from flask import Flask, request, jsonify
from dotenv import load_dotenv

_lambda_dir = os.path.dirname(os.path.abspath(__file__))
_root_dir = os.path.dirname(_lambda_dir)

# Load .env: lambda/ first, then project root (so root .env works when lambda/.env absent)
load_dotenv(os.path.join(_lambda_dir, ".env"))
load_dotenv(os.path.join(_root_dir, ".env"))

# Sheet: either Apps Script Web App (no GCP) or GCP credentials
web_app_url = os.environ.get("SHEET_WEB_APP_URL", "").strip()
has_gcp = os.environ.get("GOOGLE_SHEET_ID") and os.environ.get("GOOGLE_CREDS_JSON")

if web_app_url:
    pass  # Apps Script proxy — no GCP needed
elif has_gcp:
    pass  # SheetDB with service account
else:
    print("\n❌  Sheet access: set either")
    print("    SHEET_WEB_APP_URL=https://script.google.com/macros/s/.../exec   (Apps Script proxy, no GCP)")
    print("    or  GOOGLE_SHEET_ID=... and GOOGLE_CREDS_JSON=...   (GCP service account)\n")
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


def _create_db():
    """Same sheet connection as lambda_function (for callback flow)."""
    if os.environ.get("SHEET_WEB_APP_URL", "").strip():
        from sheet_webapp_client import SheetWebAppClient
        return SheetWebAppClient(os.environ["SHEET_WEB_APP_URL"].strip())
    from sheet_db import SheetDB
    return SheetDB(os.environ["GOOGLE_SHEET_ID"], os.environ["GOOGLE_CREDS_JSON"])


def _callback_html_success(access_token: str, account: str) -> tuple:
    """Success page: show token for user to copy into Masters F, set H=Active."""
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Login success</title>
<style>body{{font-family:sans-serif;max-width:32em;margin:2em auto;padding:1em;}}
 pre{{background:#f5f5f5;padding:1em;overflow-x:auto;word-break:break-all;}}
 .step{{margin:1em 0;}}</style></head><body>
<h1>Login successful</h1>
<p><strong>Account:</strong> {account}</p>
<p class="step">1. Copy the access_token below:</p>
<pre id="tok">{access_token}</pre>
<button onclick="navigator.clipboard.writeText(document.getElementById('tok').innerText)">Copy token</button>
<p class="step">2. In your Google Sheet → <strong>Masters</strong> tab, find the row for <strong>{account}</strong>.</p>
<p class="step">3. Paste the token into <strong>column F</strong> (access_token).</p>
<p class="step">4. Set <strong>column H</strong> (status) = <strong>Active</strong>.</p>
<p>Then repeat for other accounts (TAB345, TB987, …) using Trading → Show Login URL for each.</p>
</body></html>"""
    from flask import Response
    return Response(html, mimetype="text/html"), 200


def _callback_html_error(message: str, status: int = 400) -> tuple:
    from flask import Response
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Login error</title>
<style>body{{font-family:sans-serif;max-width:32em;margin:2em auto;padding:1em;}}</style></head><body>
<h1>Error</h1><p>{message}</p>
<p>Use Trading → Show Login URL in the sheet first, then open the URL and log in.</p>
</body></html>"""
    return Response(html, mimetype="text/html"), status


def _handle_callback_request():
    """
    Zerodha redirects here with ?request_token=xxx.
    Use pending-login account from sheet, exchange token, show success page with
    access_token for user to copy into Masters (no auto-save).
    """
    request_token = (request.args.get("request_token") or "").strip()
    if not request_token:
        return _callback_html_error("Missing request_token in URL.")

    try:
        db = _create_db()
        pending = db.get_pending_login_account()
        if not pending:
            return _callback_html_error(
                "No pending login. In the sheet use Trading → Show Login URL for the account you want, then open that URL and log in."
            )
        acc = db.get_account(pending)
        from router import _broker
        broker = _broker(acc)
        access_token = broker.get_access_token(acc["api_key"], acc["api_secret"], request_token)
        db.write_pending_login_account("")  # clear so next login is explicit
        log.info("Callback success for %s", pending)
        return _callback_html_success(access_token, pending)
    except Exception as e:
        log.exception("Callback failed")
        return _callback_html_error(str(e), 500)


# ── Main handler — same as Lambda ───────────────────────────────────────────────
@app.route("/", methods=["POST", "GET"])
def main():
    if request.method == "GET":
        # Zerodha auth callback: GET /?request_token=xxx
        return _handle_callback_request()
    raw  = request.data.decode("utf-8")
    log.info("→ POST body: %s", raw[:200])
    event = {"body": raw}
    result = lambda_handler(event, {})
    body   = json.loads(result["body"])
    log.info("← %d: %s", result["statusCode"], str(body)[:200])
    return jsonify(body), result["statusCode"]


# ── Zerodha redirect URL (e.g. http://127.0.0.1:8000/services/kite-callback/) ───
@app.route("/services/kite-callback/", methods=["GET"])
def kite_callback():
    """Zerodha developer console redirect URL. Same as GET /."""
    return _handle_callback_request()


# ── Health check ────────────────────────────────────────────────────────────────
@app.route("/health")
def health():
    mode = "webapp" if os.environ.get("SHEET_WEB_APP_URL", "").strip() else "gcp"
    return jsonify({"status": "ok", "server": "local_dev", "sheet_mode": mode})


# ── Debug: list accounts ────────────────────────────────────────────────────────
@app.route("/accounts")
def accounts():
    try:
        if os.environ.get("SHEET_WEB_APP_URL", "").strip():
            from sheet_webapp_client import SheetWebAppClient
            db = SheetWebAppClient(os.environ["SHEET_WEB_APP_URL"].strip())
        else:
            from sheet_db import SheetDB
            db = SheetDB(os.environ["GOOGLE_SHEET_ID"], os.environ["GOOGLE_CREDS_JSON"])
        accs = db.get_all_accounts()
        safe = [{k: ("***" if k in ("api_secret", "access_token") else v)
                 for k, v in a.items()} for a in accs]
        return jsonify({"accounts": safe, "count": len(safe)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ── Entry point ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    callback_url = f"http://127.0.0.1:{port}/services/kite-callback/"
    print(f"""
╔══════════════════════════════════════════════════════╗
║   Equity Trading  —  Local Dev Server                ║
╠══════════════════════════════════════════════════════╣
║   Server   :  http://localhost:{port}                   ║
║   Health   :  http://localhost:{port}/health            ║
║   Accounts :  http://localhost:{port}/accounts          ║
║   Callback :  {callback_url}
╠══════════════════════════════════════════════════════╣
║   Zerodha redirect URL (developer console):         ║
║   {callback_url}
║   (Or use http://127.0.0.1:{port}/ if you prefer root)   ║
╚══════════════════════════════════════════════════════╝
""")
    app.run(host="0.0.0.0", port=port, debug=True, use_reloader=True)
