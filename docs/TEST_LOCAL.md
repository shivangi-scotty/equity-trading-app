# LOCAL TESTING GUIDE
---

## Prerequisites

- Python 3.11 installed
- Your Google Sheet set up (Masters tab has GTJ171 row with api_key)
- Zerodha Personal API app created (api_secret in Masters tab)
- ngrok installed (for testing with actual Google Sheet buttons)

---

## SETUP (Do Once)

### 1 — Install packages
```bash
cd lambda/
pip install -r requirements_dev.txt
```

### 2 — Create your .env file
```bash
cp .env.example .env
```

Open `.env` and fill in:
```
GOOGLE_SHEET_ID=your_sheet_id_here
GOOGLE_CREDS_JSON={"type":"service_account",...}   ← minified to 1 line
DEFAULT_ACCOUNT=GTJ171
LOG_LEVEL=DEBUG
```

> **Get GOOGLE_SHEET_ID**: from Sheet URL → `/d/THIS_PART/edit`
>
> **Get GOOGLE_CREDS_JSON**: download service account JSON from GCP →
> minify: `python3 -c "import json; print(json.dumps(json.load(open('creds.json'))))"`

### 3 — Get your daily login token
```bash
cd lambda/
python get_login_url.py
```
Copy the URL → open in browser → login → token saved to Masters tab automatically.

---

## METHOD A — Direct Python Test (Fastest)

No HTTP, no server, no ngrok. Calls Python functions directly.
Best for: testing logic, debugging errors, verifying Sheet reads/writes.

```bash
cd lambda/
python test_local.py
```

### What it tests:

**Phase 1 — Portfolio Access**
```
TEST: auth_status
  → reads Masters tab
  → checks if access_token exists and is active
  → writes ✅ ALL ACTIVE or ⚠️ LOGIN NEEDED to Execution tab E1
  ✅ PASS
  Response: {"statuses": {"GTJ171": "Active"}, "active": ["GTJ171"], "expired": []}

TEST: holdings
  → calls kite.holdings() for GTJ171
  → fetches LTP for each symbol via yfinance
  → writes 13 rows to Execution tab C4:G16
  ✅ PASS
  Response: {"holdings": [...], "count": 13, "errors": []}

TEST: positions
  → calls kite.positions() for open intraday trades
  ✅ PASS

TEST: funds
  → calls kite.margins() for available cash
  → writes amount to Execution tab F18
  ✅ PASS
```

**Phase 2 — Trade Execution**
```
TEST: place_order — BUY 1 × WIPRO MARKET (paper trade)
  → calls kite.place_order()
  → writes order to OrderLog tab
  ✅ PASS
  Response: {"status": "success", "order_id": "240312000123456", "message": "BUY 1 × WIPRO"}

TEST: order_history
  → calls kite.orders() for today's order book
  ✅ PASS

TEST: cancel_order
  → cancels the order placed above
  ✅ PASS
```

**Phase 3 — Trigger Engine**
```
TEST: check_triggers
  → reads Active rows from Triggers tab
  → fetches current price via yfinance
  → fires order if condition met
  ✅ PASS
  Response: {"checked": 1, "fired": 0, "errors": []}
```

### Expected output at the end:
```
══════════════════════════════════════════════
  TEST SUMMARY
══════════════════════════════════════════════
  ✅  auth_status
  ✅  holdings
  ✅  positions
  ✅  funds
  ✅  place_order
  ✅  order_history
  ✅  cancel_order
  ✅  check_triggers

  Total: 8 passed, 0 failed

  ✅  All tests passed. Ready to deploy to Lambda!
```

---

## METHOD B — Local HTTP Server + Google Sheet (Closest to Production)

Runs the Lambda code as a local Flask server. Your real Google Sheet buttons
call it via ngrok. Exactly like production except Python runs on your laptop.

### Step 1 — Start local server
```bash
cd lambda/
python local_server.py
```

You should see:
```
╔══════════════════════════════════════════════════════╗
║   Equity Trading  —  Local Dev Server                ║
╠══════════════════════════════════════════════════════╣
║   Server  :  http://localhost:5000                   ║
║   Health  :  http://localhost:5000/health            ║
║   Accounts:  http://localhost:5000/accounts          ║
╚══════════════════════════════════════════════════════╝
```

### Step 2 — Open a second terminal, start ngrok
```bash
ngrok http 5000
```

ngrok output:
```
Forwarding  https://abc123.ngrok.io → http://localhost:5000
```

Copy: `https://abc123.ngrok.io`

### Step 3 — Update Code.gs with ngrok URL
Open Google Sheet → Extensions → Apps Script
Change line 1:
```javascript
const LAMBDA_URL = 'https://abc123.ngrok.io/';   // ← your ngrok URL
```
Click Save.

### Step 4 — Test each CEO phase from the Sheet

**Phase 1 — Portfolio Access:**
- Click **[Refresh Holdings]** button in Execution tab
- Watch your terminal — you'll see the request arrive and logs for each step
- Holdings should appear in C4:G16

**Phase 2 — Trade Execution:**
- Fill in the order form:
  - F28 = `WIPRO`
  - F29 = `NSE`
  - F30 = `BUY`
  - F31 = `CNC`
  - F32 = *(leave blank for MARKET)*
  - F33 = `1`
  - F34 = `GTJ171`
- Click **[Place Order]**
- Confirm in dialog
- F40 should show: `✅ Order ID: 240312000123456`
- Check OrderLog tab — new row should appear

**Phase 3 — Trigger Engine:**
- Add a row to Triggers tab:
  ```
  WIPRO | Target | 1 | SELL | 1 | CNC | GTJ171 | NSE | Active |
  ```
  *(trigger_price=1 means condition always fires immediately — good for testing)*
- Click **Trading** menu → **Check Triggers Now**
- Terminal shows: price check → condition met → order placed → status updated

### Step 5 — Watch logs in terminal
Every request shows step-by-step:
```
10:23:01  INFO     local_server  → POST body: {"action":"holdings","account":"GTJ171"}
10:23:01  INFO     router        → holdings
10:23:01  INFO     sheet_db      Connected to Sheet: 1BxiMVs...
10:23:02  DEBUG    brokers.zerodha  kite.holdings() returned 13 items
10:23:04  INFO     sheet_db      Wrote 13 holdings to Execution tab
10:23:04  INFO     local_server  ← 200: {"holdings": [...], "count": 13}
```

---

## TROUBLESHOOTING

### ❌ "Missing env vars: ['GOOGLE_SHEET_ID']"
```bash
# Check .env file exists in lambda/ folder
ls -la lambda/.env

# Check it has the right content
cat lambda/.env
```

### ❌ "Account 'GTJ171' not found in Masters tab"
- Open Google Sheet → Masters tab
- Check row 2 has username = `GTJ171` in column C
- Check column headers in row 1 are exactly: `account_holder | broker | username | api_key | api_secret | access_token | token_date | status`

### ❌ "GTJ171 is not logged in (status: Missing)"
```bash
cd lambda/
python get_login_url.py
# Copy URL → login in browser → run test_local.py again
```

### ❌ "Token expired" or "Invalid session"
```bash
python get_login_url.py   # get fresh token
```
Token expires at midnight IST. Run this every morning.

### ❌ yfinance returns no price
- Market may be closed (outside 9:15am–3:30pm IST weekdays)
- Symbol may be wrong (try `WIPRO` instead of `WIPRO.NS`)
- yfinance is 15-min delayed — price may be None outside hours

### ❌ "paper trade" fails / order rejected
- Enable paper trading in Kite: `kite.zerodha.com` → Settings → Paper trading: ON
- For live trading, disable paper trading (only after full testing)

### ❌ ngrok URL not working in Apps Script
- ngrok free tier URL changes every restart — update Code.gs each time
- Check ngrok is still running in terminal
- Verify ngrok URL in browser: `https://abc123.ngrok.io/health` should return `{"status": "ok"}`

---

## Moving from Local to Lambda

Once all tests pass locally:

1. **Stop local_server.py** (Ctrl+C)
2. **Build and upload Lambda code**:
   ```bash
   cd lambda/
   zip -r ../function.zip lambda_function.py router.py sheet_db.py brokers/
   # Upload to Lambda → Code → Upload .zip
   ```
3. **Update Code.gs** with real Lambda URL:
   ```javascript
   const LAMBDA_URL = 'https://YOUR-REAL-LAMBDA-URL.lambda-url.ap-south-1.on.aws/';
   ```
4. **Test in Lambda** using AWS Test button with `{"body": "{\"action\": \"auth_status\"}"}`
5. **Test from Sheet** — click each button, verify responses

The code is identical between local and Lambda.
The only difference is where it runs.
