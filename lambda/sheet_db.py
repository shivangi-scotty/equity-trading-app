"""
sheet_db.py
=============
Google Sheets as the database — reads and writes all 4 tabs.

TAB LAYOUT (from Plan → Sheet 1: Project Overview + Sheet 2: Phase tasks):

  Execution tab  — main dashboard (holdings C4:G16, order form F28:F38, status E1)
  Masters tab    — account credentials + access_token storage
  OrderLog tab   — every order placed (audit trail, never delete)
  Triggers tab   — user-defined trigger rules (symbol, type, price, qty...)

MASTERS TAB COLUMNS (Plan → Sheet 7: Credentials & Accounts):
  A: account_holder | B: broker | C: username | D: api_key
  E: api_secret | F: access_token | G: token_date | H: status

ORDER LOG TAB COLUMNS (Plan → Sheet 2: Phase 4 tasks):
  A: timestamp | B: account | C: broker | D: symbol
  E: transaction | F: qty | G: price | H: order_id | I: status | J: notes

TRIGGERS TAB COLUMNS (Plan → Sheet 2: Phase 5 tasks):
  A: symbol | B: type (Target/StopLoss) | C: trigger_price
  D: transaction | E: qty | F: product | G: account | H: exchange
  I: status | J: fired_at
"""

import json
import logging
from datetime import date, datetime
from typing   import Optional

import gspread
from google.oauth2.service_account import Credentials

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly",
]

# Tab names — must match what you create in the Google Sheet
TAB_EXECUTION = "Execution"
TAB_MASTERS   = "Masters"
TAB_ORDER_LOG = "OrderLog"
TAB_TRIGGERS  = "Triggers"

# Execution tab cell addresses (from Plan → Sheet 1: Execution tab layout)
CELL_AUTH_STATUS  = "E1"       # ✅ ALL ACTIVE or ⚠️ NEED LOGIN
CELL_PENDING_LOGIN = "C1"      # Which account is pending OAuth callback (for multi-account)
CELL_HOLDINGS_START = "C4"     # Holdings table starts here (cols C–G, rows 4–16)
CELL_FUNDS        = "F18"      # Available cash / ledger balance
POSITIONS_START_ROW = 20       # Positions table: row 20 = header, 21+ = data (cols A–G: Account, Symbol, Qty, Product, Avg Price, LTP, P&L)
CELL_ORDER_RESULT = "F40"      # Order ID written back after placing


class SheetDB:
    """Read/write Google Sheets as a database."""

    def __init__(self, sheet_id: str, creds_json: str):
        creds = Credentials.from_service_account_info(
            json.loads(creds_json), scopes=SCOPES
        )
        gc        = gspread.authorize(creds)
        self._wb  = gc.open_by_key(sheet_id)
        log.info("Connected to Sheet: %s", sheet_id)

    def _tab(self, name: str) -> gspread.Worksheet:
        return self._wb.worksheet(name)

    # ── Masters tab: credentials + token ────────────────────────────

    def get_account(self, username: str) -> dict:
        """
        Return one account row from Masters tab as a dict.
        Adds '_row' key (1-based row index) for updates.
        Raises ValueError if not found.
        """
        ws      = self._tab(TAB_MASTERS)
        records = ws.get_all_records(head=1)
        for i, row in enumerate(records, start=2):
            if str(row.get("username", "")).strip() == username:
                return {**row, "_row": i}
        raise ValueError(
            f"Account '{username}' not found in Masters tab. "
            f"Add a row with username={username}."
        )

    def get_all_accounts(self) -> list[dict]:
        """Return all rows from Masters tab."""
        return self._tab(TAB_MASTERS).get_all_records(head=1)

    def get_pending_login_account(self) -> str:
        """Which account is about to complete login (Execution C1)."""
        val = self._tab(TAB_EXECUTION).acell(CELL_PENDING_LOGIN).value
        return (val or "").strip()

    def write_pending_login_account(self, account: str) -> None:
        """Set pending login account in Execution C1."""
        self._tab(TAB_EXECUTION).update(CELL_PENDING_LOGIN, [[(account or "").strip()]])
        log.info("Pending login account set: %s", account)

    def save_access_token(self, username: str, access_token: str) -> None:
        """
        Plan Phase 2: "Lambda: exchange token → write to Sheet"
        Writes access_token, today's date, and status=Active to Masters tab.
        """
        acc   = self.get_account(username)
        row   = acc["_row"]
        today = date.today().isoformat()
        # Columns F=access_token, G=token_date, H=status
        self._tab(TAB_MASTERS).update(f"F{row}:H{row}", [[access_token, today, "Active"]])
        log.info("Token saved: %s (row %d)", username, row)

    def clear_access_token(self, username: str) -> None:
        """Mark account as Expired when Kite rejects the token."""
        acc = self.get_account(username)
        self._tab(TAB_MASTERS).update(f"F{acc['_row']}:H{acc['_row']}", [["", "", "Expired"]])

    # ── Execution tab: write-back ────────────────────────────────────

    def write_auth_status(self, statuses: dict) -> None:
        """
        Plan Phase 2: "Apps Script: on Sheet open check token → show status in E1"
        Writes login status summary to Execution tab cell E1.
        """
        active = [u for u, s in statuses.items() if s == "Active"]
        failed = [u for u, s in statuses.items() if s != "Active"]
        msg    = (f"⚠️ LOGIN NEEDED: {', '.join(failed)}"
                  if failed else f"✅ ALL ACTIVE: {', '.join(active)}")
        self._tab(TAB_EXECUTION).update(CELL_AUTH_STATUS, [[msg]])
        log.info("E1 ← %s", msg)

    def write_holdings(self, holdings: list[dict]) -> None:
        """
        Plan Phase 3: "kite.holdings() → format → write to Execution tab C4:G16"
        Cols: C=symbol, D=avg_price, E=ltp, F=value(=E*G formula), G=qty

        Note: value column uses a formula in the Sheet (=E*G).
        Lambda writes symbol, avg_price, ltp, qty — Sheet calculates value.
        """
        ws   = self._tab(TAB_EXECUTION)
        rows = []

        # Group holdings by symbol (multiple accounts may hold same symbol)
        by_symbol = {}
        for h in holdings:
            sym = h["symbol"]
            if sym not in by_symbol:
                by_symbol[sym] = h
            # TODO: handle multiple accounts — expand columns per account

        for i, (sym, h) in enumerate(sorted(by_symbol.items())):
            rows.append([
                h["symbol"],                          # C = symbol
                round(float(h.get("avg_price", 0)), 2),  # D = avg buy price
                round(float(h.get("ltp", 0)), 2),    # E = LTP (yfinance)
                int(h.get("qty", 0)),                 # G = quantity
            ])

        if rows:
            # Plan: "write to Execution tab C4:G16"
            # Writing C:D:E and G (F is a formula, skip it)
            start = 4
            end   = start + len(rows) - 1
            # Write symbol + avg_price + ltp in C:E
            ws.update(f"C{start}:E{end}",
                      [[r[0], r[1], r[2]] for r in rows],
                      value_input_option="USER_ENTERED")
            # Write qty in G
            ws.update(f"G{start}:G{end}",
                      [[r[3]] for r in rows],
                      value_input_option="USER_ENTERED")

        # Update summary line
        now = datetime.now().strftime("%H:%M:%S")
        ws.update("B2", [[f"Holdings: {len(rows)} symbols | Updated: {now}"]])
        log.info("Wrote %d holdings to Execution tab", len(rows))

    def write_positions(self, username: str, positions: list) -> None:
        """Write open positions to Execution tab starting at POSITIONS_START_ROW (Account, Symbol, Qty, Product, Avg Price, LTP, P&L)."""
        ws = self._tab(TAB_EXECUTION)
        start = POSITIONS_START_ROW
        # Clear existing position rows (keep header row)
        if ws.get_last_row() >= start + 1:
            ws.batch_clear([f"A{start+1}:G{ws.get_last_row()}"])
        header = [["Account", "Symbol", "Qty", "Product", "Avg Price", "LTP", "P&L"]]
        ws.update(f"A{start}:G{start}", header)
        if not positions:
            log.info("Wrote 0 positions to Execution tab")
            return
        rows = []
        for p in positions:
            sym = p.get("tradingsymbol", p.get("symbol", ""))
            qty = int(p.get("quantity", p.get("qty", 0)))
            prod = p.get("product", "")
            avg = round(float(p.get("average_price", p.get("avg_price", 0))), 2)
            ltp = round(float(p.get("last_price", p.get("ltp", 0))), 2)
            pnl = round(float(p.get("pnl", 0)), 2)
            rows.append([username, sym, qty, prod, avg, ltp, pnl])
        end = start + len(rows)
        ws.update(f"A{start+1}:G{end}", rows)
        log.info("Wrote %d positions to Execution tab", len(rows))

    def write_funds(self, username: str, funds: dict) -> None:
        """
        Plan Phase 3: "Lambda: kite.margins() → write available funds to ledger cell"
        Writes available cash to Execution tab F18.
        """
        cash = funds.get("available_cash", 0)
        self._tab(TAB_EXECUTION).update(CELL_FUNDS, [[cash]])
        log.info("Funds written for %s: ₹%.2f", username, cash)

    # ── OrderLog tab ─────────────────────────────────────────────────

    def log_order(
        self,
        account: str, broker: str, symbol: str, transaction: str,
        qty: int, price: Optional[float], order_id: str, status: str, notes: str = "",
    ) -> None:
        """
        Plan Phase 4: "Lambda: write order_id + SUCCESS/FAILED to Order Log tab"
        Appends one row to OrderLog tab.
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._tab(TAB_ORDER_LOG).append_row(
            [now, account, broker, symbol, transaction,
             qty, price or "MARKET", order_id, status, notes],
            value_input_option="USER_ENTERED",
        )
        log.info("Logged: %s %s %s × %s → %s", status, transaction, qty, symbol, order_id)

    # ── Triggers tab ─────────────────────────────────────────────────

    def get_active_triggers(self) -> list[dict]:
        """
        Plan Phase 5: "Apps Script: read Active rows from Triggers tab → call Lambda"
        Returns all Triggers rows where status == 'Active'.
        Each dict includes '_row' for updating status later.
        """
        ws      = self._tab(TAB_TRIGGERS)
        records = ws.get_all_records(head=1)
        active  = []
        for i, row in enumerate(records, start=2):
            if str(row.get("status", "")).strip().lower() == "active":
                active.append({**row, "_row": i})
        return active

    def update_trigger_status(self, row: int, status: str, fired_at: str = "") -> None:
        """
        Plan Phase 5: "Lambda: update trigger row status: Active → Fired / Expired"
        Updates cols I (status) and J (fired_at) of the Triggers tab.
        """
        self._tab(TAB_TRIGGERS).update(f"I{row}:J{row}", [[status, fired_at]])
        log.info("Trigger row %d → %s", row, status)
