"""
router.py
===========
Action dispatcher — maps action strings to handler functions.

MATCHES PLAN (Sheet 2: Phase-wise Plan, Sheet 4: Code Examples):
  Phase 2 tasks → _handle_auth_login, _handle_auth_callback
  Phase 3 tasks → _handle_holdings (kite.holdings() → C4:G16), positions, funds
  Phase 4 tasks → _handle_order (LIMIT/MARKET), cancel, history → Order Log tab
  Phase 5 tasks → _handle_check_triggers (every 1 min, yfinance price check)

SCALABILITY (from Plan → Sheet 1: Architecture):
  BROKER_MAP = dict of broker name → module path
  Adding Dhan = create brokers/dhan.py + add 1 line here. Nothing else changes.
"""

import importlib
import logging
from datetime import datetime
from typing   import Any

from sheet_db import SheetDB

log = logging.getLogger(__name__)

# ── Broker registry (Plan → Sheet 1: "scale to Dhan/Angel later") ──────────────
# Key   = broker column value in Masters tab (exact spelling matters)
# Value = module path to import
BROKER_MAP = {
    "Zerodha":  "brokers.zerodha",
    # "Dhan":     "brokers.dhan",    # ← uncomment when brokers/dhan.py is implemented
    # "AngelOne": "brokers.angel",   # ← uncomment when brokers/angel.py is implemented
}


def route_action(action: str, body: dict, db: SheetDB) -> dict:
    """
    Route incoming action to the correct handler function.
    Raises ValueError / PermissionError / Exception — caught in lambda_function.py.
    """
    handlers = {
        # Phase 2: Auth
        "auth_login":     _handle_auth_login,
        "auth_callback":  _handle_auth_callback,
        "auth_status":    _handle_auth_status,
        # Phase 3: Portfolio Access (CEO Phase 1)
        "holdings":       _handle_holdings,
        "positions":      _handle_positions,
        "funds":          _handle_funds,
        # Phase 4: Trade Execution (CEO Phase 2)
        "order":          _handle_order,
        "cancel_order":   _handle_cancel_order,
        "order_history":  _handle_order_history,
        # Phase 5: Trigger Engine (CEO Phase 3)
        "check_triggers": _handle_check_triggers,
    }
    handler = handlers.get(action)
    if not handler:
        raise ValueError(f"Unknown action '{action}'. Valid: {sorted(handlers)}")
    log.info("→ %s", action)
    return handler(body, db)


# ── Internal helpers ────────────────────────────────────────────────────────────

def _broker(account: dict) -> Any:
    """Load the correct broker module for this account."""
    name = str(account.get("broker", "")).strip()
    path = BROKER_MAP.get(name)
    if not path:
        raise ValueError(f"Broker '{name}' not in BROKER_MAP. Add it to router.py.")
    return importlib.import_module(path)


def _account(body: dict, db: SheetDB) -> dict:
    """Read account row from Masters tab. Raises ValueError if missing."""
    u = str(body.get("account", "")).strip()
    if not u:
        raise ValueError("Missing 'account' field")
    return db.get_account(u)


def _require_token(acc: dict) -> None:
    """Raise PermissionError if account has no valid access token."""
    if not acc.get("access_token") or acc.get("status") != "Active":
        raise PermissionError(
            f"{acc['username']} is not logged in (status: {acc.get('status','?')}). "
            f"Open the login URL first: POST action=auth_login&account={acc['username']}"
        )


# ── Phase 2: Auth ───────────────────────────────────────────────────────────────

def _handle_auth_login(body: dict, db: SheetDB) -> dict:
    """
    Returns the Zerodha OAuth URL. Stores account in sheet as "pending login" so
    the callback (browser redirect) knows which account to show token for.
    """
    acc    = _account(body, db)
    broker = _broker(acc)
    url    = broker.get_login_url(acc["api_key"])
    db.write_pending_login_account(acc["username"])
    return {"login_url": url, "account": acc["username"],
            "message": f"Open this URL in your browser to login for {acc['username']}"}


def _handle_auth_callback(body: dict, db: SheetDB) -> dict:
    """
    Plan Phase 2: "Lambda endpoint: GET /auth/callback → exchange token → write to Sheet"
    Called by Zerodha redirect after login. Saves access_token to Masters tab.
    """
    username      = str(body.get("account", "")).strip()
    request_token = str(body.get("request_token", "")).strip()
    if not username or not request_token:
        raise ValueError("Missing account or request_token")

    acc          = db.get_account(username)
    broker       = _broker(acc)
    access_token = broker.get_access_token(acc["api_key"], acc["api_secret"], request_token)

    db.save_access_token(username, access_token)
    return {"message": f"Login successful for {username}", "token_saved": True}


def _handle_auth_status(body: dict, db: SheetDB) -> dict:
    """
    Plan Phase 2: "Apps Script: on Sheet open check token in Masters → show status in E1"
    Checks all accounts, writes status to Execution tab E1.
    """
    accounts = db.get_all_accounts()
    statuses = {a["username"]: a.get("status", "Missing")
                for a in accounts if a.get("username")}
    db.write_auth_status(statuses)
    return {
        "statuses": statuses,
        "active":  [u for u, s in statuses.items() if s == "Active"],
        "expired": [u for u, s in statuses.items() if s != "Active"],
    }


# ── Phase 3: Portfolio Access ────────────────────────────────────────────────────

def _handle_holdings(body: dict, db: SheetDB) -> dict:
    """
    Plan Phase 3:
      "Lambda: kite.holdings() → format → write to Execution tab C4:G16"
      "Lambda: fetch LTP via yfinance for each symbol → write to D column"

    Fetches for all active accounts if no specific account given.
    """
    # Determine which accounts to fetch
    if body.get("account"):
        acc = _account(body, db)
        _require_token(acc)
        accounts_to_fetch = [acc]
    else:
        accounts_to_fetch = [
            a for a in db.get_all_accounts()
            if a.get("status") == "Active" and a.get("access_token")
        ]
    if not accounts_to_fetch:
        raise PermissionError("No accounts active. Login first.")

    all_holdings, errors = [], []
    for acc in accounts_to_fetch:
        try:
            broker   = _broker(acc)
            holdings = broker.get_holdings(acc["api_key"], acc["access_token"])
            for h in holdings:
                # Plan: "fetch LTP via yfinance for each symbol"
                try:
                    h["ltp"] = _get_ltp_yfinance(h["symbol"])
                except Exception:
                    pass  # keep kite's ltp if yfinance fails
                h["account"] = acc["username"]
                h["broker"]  = acc["broker"]
            all_holdings.extend(holdings)
        except Exception as e:
            log.error("Holdings failed for %s: %s", acc.get("username"), e)
            errors.append({"account": acc.get("username"), "error": str(e)})
            if "token" in str(e).lower():
                db.clear_access_token(acc["username"])

    # Plan: "write to Execution tab C4:G16"
    if all_holdings:
        db.write_holdings(all_holdings)

    return {"holdings": all_holdings, "count": len(all_holdings), "errors": errors}


def _handle_positions(body: dict, db: SheetDB) -> dict:
    """Plan Phase 3: kite.positions() → write open positions to Sheet."""
    acc    = _account(body, db)
    _require_token(acc)
    broker = _broker(acc)
    positions = broker.get_positions(acc["api_key"], acc["access_token"])
    db.write_positions(acc["username"], positions)
    return {"positions": positions, "count": len(positions)}


def _handle_funds(body: dict, db: SheetDB) -> dict:
    """Plan Phase 3: "Lambda: kite.margins() → write available funds to ledger cell" """
    acc    = _account(body, db)
    _require_token(acc)
    broker = _broker(acc)
    funds  = broker.get_funds(acc["api_key"], acc["access_token"])
    db.write_funds(acc["username"], funds)
    return {"funds": funds, "account": acc["username"]}


# ── Phase 4: Trade Execution ─────────────────────────────────────────────────────

def _handle_order(body: dict, db: SheetDB) -> dict:
    """
    Plan Phase 4:
      "Lambda: read order from Sheet row → kite.place_order() → write order_id"
      "Lambda: support LIMIT and MARKET order types based on price field"
      "Lambda: write order_id + SUCCESS/FAILED to Order Log tab"

    Order form cell mapping (Plan → Sheet 1, Execution tab layout):
      F28 = symbol       F29 = exchange    F30 = transaction
      F31 = product      F32 = price       F33 = qty
      F34 = account      F35 = stop_loss   F36-F38 = targets
    """
    required = ["account", "symbol", "exchange", "transaction", "product", "qty"]
    missing  = [f for f in required if not body.get(f)]
    if missing:
        raise ValueError(f"Missing fields: {missing}")

    acc    = _account(body, db)
    _require_token(acc)
    broker = _broker(acc)

    order_params = {
        "symbol":      str(body["symbol"]).upper().strip(),
        "exchange":    str(body["exchange"]).upper().strip(),
        "transaction": str(body["transaction"]).upper().strip(),  # BUY or SELL
        "product":     str(body["product"]).upper().strip(),      # CNC, MIS, NRML
        "qty":         int(body["qty"]),
        "price":       float(body["price"]) if body.get("price") else None,
        # Plan: "LIMIT if price filled, MARKET if blank"
    }

    order_id = broker.place_order(acc["api_key"], acc["access_token"], order_params)

    # Plan Phase 4: "write order_id + SUCCESS/FAILED to Order Log tab"
    db.log_order(
        account=acc["username"], broker=acc["broker"],
        symbol=order_params["symbol"], transaction=order_params["transaction"],
        qty=order_params["qty"], price=order_params.get("price"),
        order_id=str(order_id), status="SUCCESS",
    )

    return {
        "status":   "success",
        "order_id": str(order_id),
        "account":  acc["username"],
        "broker":   acc["broker"],
        "message":  (
            f"{order_params['transaction']} {order_params['qty']} × "
            f"{order_params['symbol']} — placed via {acc['broker']}"
        ),
    }


def _handle_cancel_order(body: dict, db: SheetDB) -> dict:
    """Plan Phase 4: "Lambda: kite.cancel_order() + kite.modify_order() endpoints" """
    order_id = str(body.get("order_id", "")).strip()
    if not order_id:
        raise ValueError("Missing 'order_id'")
    acc    = _account(body, db)
    _require_token(acc)
    broker = _broker(acc)
    success = broker.cancel_order(acc["api_key"], acc["access_token"], order_id)
    return {"status": "cancelled" if success else "failed", "order_id": order_id}


def _handle_order_history(body: dict, db: SheetDB) -> dict:
    """Plan Phase 4: "Lambda: kite.orders() → refresh today's order book to Order Log tab" """
    acc    = _account(body, db)
    _require_token(acc)
    broker = _broker(acc)
    orders = broker.get_orders(acc["api_key"], acc["access_token"])
    return {"orders": orders, "count": len(orders), "account": acc["username"]}


# ── Phase 5: Trigger Engine ──────────────────────────────────────────────────────

def _handle_check_triggers(body: dict, db: SheetDB) -> dict:
    """
    Plan Phase 5 — all 6 trigger tasks:
      "Apps Script: read Active rows from Triggers tab → call Lambda"
      "Lambda: fetch current price via yfinance for each trigger symbol"
      "Lambda: evaluate condition (ltp >= T1 or ltp <= SL)"
      "Lambda: if condition met → kite.place_order() → write to Order Log"
      "Lambda: update trigger row status: Active → Fired / Expired"

    Called by Apps Script time-based trigger every 1 min (Code.gs: checkTriggers).
    Also callable via EventBridge cron for reliability.
    """
    triggers = db.get_active_triggers()
    if not triggers:
        return {"message": "No active triggers", "checked": 0, "fired": 0}

    fired, errors = 0, []

    for t in triggers:
        try:
            # Plan: "Lambda: fetch current price via yfinance for each trigger symbol"
            ltp           = _get_ltp_yfinance(t["symbol"])
            trigger_price = float(t.get("trigger_price", 0))
            trigger_type  = str(t.get("type", "")).strip()   # Target | StopLoss

            # Plan: "Lambda: evaluate condition (ltp >= T1 or ltp <= SL)"
            condition_met = (
                (trigger_type == "Target"   and ltp >= trigger_price) or
                (trigger_type == "StopLoss" and ltp <= trigger_price)
            )

            if condition_met:
                log.info("Trigger: %s %s LTP=%.2f threshold=%.2f",
                         trigger_type, t["symbol"], ltp, trigger_price)

                # Plan: "Lambda: if condition met → kite.place_order() → write to Order Log"
                _handle_order(body={
                    "account":     t["account"],
                    "symbol":      t["symbol"],
                    "exchange":    t.get("exchange", "NSE"),
                    "transaction": t["transaction"],
                    "product":     t["product"],
                    "qty":         t["qty"],
                    "price":       None,   # MARKET when trigger fires
                }, db=db)

                fired += 1
                # Plan: "Lambda: update trigger row status: Active → Fired"
                db.update_trigger_status(
                    t["_row"], "Fired",
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                )

        except Exception as e:
            log.error("Trigger error row %s: %s", t.get("_row"), e)
            errors.append({"symbol": t.get("symbol"), "error": str(e)})

    return {"checked": len(triggers), "fired": fired, "errors": errors}


# ── Price helper ─────────────────────────────────────────────────────────────────

def _get_ltp_yfinance(symbol: str) -> float:
    """
    Plan Phase 3 + 5: "fetch LTP via yfinance (free, 15min delay)"
    Plan Code Examples Sheet: get_ltp_yfinance() function exactly as shown.

    To upgrade to real-time: replace this function body with kite.quote() call.
    That requires Kite Connect paid plan (Rs.500/month).
    """
    import yfinance as yf
    # Plan Code Examples: "ticker = yf.Ticker(f'{symbol}.NS')"
    ticker = yf.Ticker(f"{symbol}.NS")
    price  = ticker.fast_info.last_price
    if not price:
        raise ValueError(f"yfinance returned no price for {symbol}.NS")
    return float(price)
