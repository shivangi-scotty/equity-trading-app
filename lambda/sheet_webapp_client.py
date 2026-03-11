"""
sheet_webapp_client.py
=======================
Sheet access via Apps Script Web App (doPost/doGet) — no GCP, no service account.

Python sends POST/GET to SHEET_WEB_APP_URL. The sheet's doPost(e) / doGet(e)
writes/reads the spreadsheet with the script's "Me" authority.

Same interface as SheetDB so router and lambda_handler can use either.
"""

import json
import logging
from typing import Any, Optional
from urllib.parse import urlencode

import requests

log = logging.getLogger(__name__)


class SheetWebAppClient:
    """
    Talks to Google Sheet via deployed Apps Script Web App (doPost / doGet).
    No GOOGLE_CREDS_JSON or GCP required.
    """

    def __init__(self, web_app_url: str):
        self._url = web_app_url.rstrip("/")
        log.info("Sheet client: Web App at %s", self._url)

    def _get(self, params: dict) -> dict:
        clean = {k: v for k, v in params.items() if v is not None}
        q = urlencode(clean)
        url = f"{self._url}?{q}" if q else self._url
        try:
            r = requests.get(url, timeout=30, allow_redirects=True)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            preview = ""
            try:
                preview = (r.text or "")[:200]  # type: ignore[name-defined]
            except Exception:
                pass
            log.error("Web App GET failed: %s (%s)", e, preview)
            raise RuntimeError(f"Sheet Web App GET failed: {e}") from e

    def _post(self, payload: dict) -> dict:
        try:
            r = requests.post(
                self._url,
                json=payload,
                timeout=30,
                allow_redirects=True,  # Apps Script often 302s to googleusercontent
            )
            r.raise_for_status()
            return r.json()
        except Exception as e:
            preview = ""
            try:
                preview = (r.text or "")[:200]  # type: ignore[name-defined]
            except Exception:
                pass
            log.error("Web App POST failed: %s (%s)", e, preview)
            raise RuntimeError(f"Sheet Web App POST failed: {e}") from e

    # ── Same interface as SheetDB ────────────────────────────────────────────

    def get_account(self, username: str) -> dict:
        out = self._get({"action": "get_account", "account": username})
        if out.get("error"):
            raise ValueError(out["error"])
        return out.get("account", out)

    def get_all_accounts(self) -> list[dict]:
        out = self._get({"action": "get_all_accounts"})
        if out.get("error"):
            raise RuntimeError(out["error"])
        return out.get("accounts", [])

    def get_pending_login_account(self) -> str:
        """Which account is about to complete login (set when Show Login URL is used)."""
        out = self._get({"action": "get_pending_login_account"})
        if out.get("error"):
            return ""
        return (out.get("account") or "").strip()

    def write_pending_login_account(self, account: str) -> None:
        """Set pending login account so callback knows which Masters row to use."""
        out = self._post({"action": "write_pending_login_account", "account": (account or "").strip()})
        if out.get("error"):
            raise RuntimeError(out["error"])
        log.info("Pending login account set: %s", account)

    def save_access_token(self, username: str, access_token: str) -> None:
        out = self._post({
            "action": "save_access_token",
            "account": username,
            "access_token": access_token,
        })
        if out.get("error"):
            raise RuntimeError(out["error"])
        log.info("Token saved via Web App: %s", username)

    def clear_access_token(self, username: str) -> None:
        out = self._post({"action": "clear_access_token", "account": username})
        if out.get("error"):
            raise RuntimeError(out["error"])

    def write_auth_status(self, statuses: dict) -> None:
        out = self._post({"action": "write_auth_status", "statuses": statuses})
        if out.get("error"):
            raise RuntimeError(out["error"])
        log.info("E1 ← auth status via Web App")

    def write_holdings(self, holdings: list[dict]) -> None:
        # Send list of { symbol, avg_price, ltp, qty }
        rows = []
        by_symbol = {}
        for h in holdings:
            sym = h.get("symbol")
            if sym and sym not in by_symbol:
                by_symbol[sym] = h
        for h in sorted(by_symbol.values(), key=lambda x: x.get("symbol", "")):
            rows.append({
                "symbol": h.get("symbol", ""),
                "avg_price": round(float(h.get("avg_price", 0)), 2),
                "ltp": round(float(h.get("ltp", 0)), 2),
                "qty": int(h.get("qty", 0)),
            })
        out = self._post({"action": "write_holdings", "holdings": rows})
        if out.get("error"):
            raise RuntimeError(out["error"])
        log.info("Wrote %d holdings via Web App", len(rows))

    def write_positions(self, username: str, positions: list) -> None:
        rows = []
        for p in positions:
            sym = p.get("tradingsymbol", p.get("symbol", ""))
            qty = int(p.get("quantity", p.get("qty", 0)))
            prod = p.get("product", "")
            avg = round(float(p.get("average_price", p.get("avg_price", 0))), 2)
            ltp = round(float(p.get("last_price", p.get("ltp", 0))), 2)
            pnl = round(float(p.get("pnl", 0)), 2)
            rows.append({"symbol": sym, "qty": qty, "product": prod, "avg_price": avg, "ltp": ltp, "pnl": pnl})
        out = self._post({
            "action": "write_positions",
            "account": username,
            "positions": rows,
        })
        if out.get("error"):
            raise RuntimeError(out["error"])
        log.info("Wrote %d positions via Web App", len(rows))

    def write_funds(self, username: str, funds: dict) -> None:
        out = self._post({
            "action": "write_funds",
            "account": username,
            "funds": funds,
        })
        if out.get("error"):
            raise RuntimeError(out["error"])

    def log_order(
        self,
        account: str,
        broker: str,
        symbol: str,
        transaction: str,
        qty: int,
        price: Optional[float],
        order_id: str,
        status: str,
        notes: str = "",
    ) -> None:
        out = self._post({
            "action": "log_order",
            "account": account,
            "broker": broker,
            "symbol": symbol,
            "transaction": transaction,
            "qty": qty,
            "price": price,
            "order_id": order_id,
            "status": status,
            "notes": notes,
        })
        if out.get("error"):
            raise RuntimeError(out["error"])

    def get_active_triggers(self) -> list[dict]:
        out = self._get({"action": "get_active_triggers"})
        if out.get("error"):
            raise RuntimeError(out["error"])
        return out.get("triggers", [])

    def update_trigger_status(self, row: int, status: str, fired_at: str = "") -> None:
        out = self._post({
            "action": "update_trigger_status",
            "row": row,
            "status": status,
            "fired_at": fired_at,
        })
        if out.get("error"):
            raise RuntimeError(out["error"])
