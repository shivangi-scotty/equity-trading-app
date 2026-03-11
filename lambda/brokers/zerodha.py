"""
brokers/zerodha.py
====================
Zerodha Kite Connect — Personal API. Router calls these; no GCP required.
"""

import logging
from kiteconnect import KiteConnect

log = logging.getLogger(__name__)


def get_login_url(api_key: str) -> str:
    """Return Zerodha login URL. User opens in browser, logs in with TOTP, then Zerodha redirects to your redirect URL with request_token."""
    kite = KiteConnect(api_key=api_key)
    return kite.login_url()


def get_access_token(api_key: str, api_secret: str, request_token: str) -> str:
    """Exchange request_token (from redirect) for access_token. Return access_token string."""
    kite = KiteConnect(api_key=api_key)
    data = kite.generate_session(request_token, api_secret)
    return data["access_token"]


def _kite(api_key: str, access_token: str) -> KiteConnect:
    kite = KiteConnect(api_key=api_key)
    kite.set_access_token(access_token)
    return kite


def get_holdings(api_key: str, access_token: str) -> list:
    """Return list of holdings; each dict has symbol, avg_price, qty, ltp (for sheet_db.write_holdings)."""
    kite = _kite(api_key, access_token)
    raw = kite.holdings()
    out = []
    for h in raw:
        out.append({
            "symbol": h.get("tradingsymbol", ""),
            "avg_price": float(h.get("average_price", 0)),
            "qty": int(h.get("quantity", 0)),
            "ltp": float(h.get("last_price", 0)),
        })
    return out


def get_positions(api_key: str, access_token: str) -> list:
    """Return flat list of open positions (net + day). Each dict has symbol, qty, product, avg_price, ltp, pnl."""
    kite = _kite(api_key, access_token)
    raw = kite.positions()
    if isinstance(raw, dict):
        net = raw.get("net", [])
        day = raw.get("day", [])
        return list(net) + list(day)
    return list(raw) if isinstance(raw, list) else []


def get_funds(api_key: str, access_token: str) -> dict:
    """Return dict with available_cash for write_funds."""
    kite = _kite(api_key, access_token)
    try:
        raw = kite.margins(segment="equity")
    except Exception:
        raw = kite.margins()
    cash = 0
    if isinstance(raw, dict):
        eq = raw.get("equity", raw)
        if isinstance(eq, dict):
            avail = eq.get("available", {})
            cash = float(avail.get("cash", avail.get("live_balance", 0)))
    return {"available_cash": cash}
