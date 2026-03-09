# DEPLOY TO AWS LAMBDA
## Complete Step-by-Step Guide

---

## Prerequisites
- AWS account (free tier)
- Python 3.11 installed locally
- Google account (for Google Sheet + GCP service account)
- Zerodha account with Personal API access

---

## STEP 1 — Create the Google Sheet

1. Go to **sheets.new** → rename the sheet to: `Equity Trading Platform`

2. Create **4 tabs** at the bottom (click the `+` button):
   - `Execution`
   - `Masters`
   - `OrderLog`
   - `Triggers`

3. In the **Masters** tab, add this header row in row 1:

   | A | B | C | D | E | F | G | H |
   |---|---|---|---|---|---|---|---|
   | account_holder | broker | username | api_key | api_secret | access_token | token_date | status |

4. Add the first account row (row 2):

   | A | B | C | D | E | F | G | H |
   |---|---|---|---|---|---|---|---|
   | Gopala Krishnan R | Zerodha | GTJ171 | zmhqq6755l51v7de | *(see Step 4)* | *(leave blank)* | *(leave blank)* | Missing |

5. In the **OrderLog** tab, add header row:
   `timestamp | account | broker | symbol | transaction | qty | price | order_id | status | notes`

6. In the **Triggers** tab, add header row:
   `symbol | type | trigger_price | transaction | qty | product | account | exchange | status | fired_at`

7. **Copy the Sheet ID** from the URL:
   ```
   https://docs.google.com/spreadsheets/d/  COPY_THIS_PART  /edit
   ```
   You will need this as `GOOGLE_SHEET_ID` env var.

---

## STEP 2 — Google Cloud Service Account (for gspread)

This gives Lambda permission to read/write your Google Sheet.

1. Go to **console.cloud.google.com**
2. Click **Select a project** → **New Project** → name: `EquityTrading` → Create
3. Go to **APIs & Services → Library**
   - Search `Google Sheets API` → Enable
   - Search `Google Drive API` → Enable
4. Go to **IAM & Admin → Service Accounts**
   - Click **Create Service Account**
   - Name: `equity-lambda` → Create and Continue → Done
5. Click on the service account you just created
6. Go to **Keys** tab → **Add Key** → **Create new key** → JSON → **Create**
   - A `.json` file downloads automatically
7. **Minify to one line** (run this in terminal):
   ```bash
   python3 -c "import json; print(json.dumps(json.load(open('your-file.json'))))"
   ```
   Copy the entire output — this is your `GOOGLE_CREDS_JSON`

8. **Share your Sheet** with the service account:
   - Open Google Sheet → Share button (top right)
   - Paste the service account email (looks like: `equity-lambda@equitytrading.iam.gserviceaccount.com`)
   - Role: **Editor** → Send

---

## STEP 3 — Create AWS Lambda Function

1. Login to **aws.amazon.com** → Services → Lambda
2. Click **Create function**
   - Author from scratch
   - Function name: `equity-trading-platform`
   - Runtime: **Python 3.11**
   - Architecture: x86_64
   - Click **Create function**

3. Enable **Function URL** (this is your HTTPS endpoint):
   - Go to **Configuration** tab → **Function URL**
   - Click **Create function URL**
   - Auth type: **NONE**
   - Click **Save**
   - **Copy the Function URL** — you will need it in Step 5 and Step 6

   Example: `https://abc123def456.lambda-url.ap-south-1.on.aws/`

---

## STEP 4 — Set Environment Variables in Lambda

1. In Lambda → **Configuration** tab → **Environment variables**
2. Click **Edit** → **Add environment variable**
3. Add these three:

   | Key | Value |
   |-----|-------|
   | `GOOGLE_SHEET_ID` | Your sheet ID from Step 1 |
   | `GOOGLE_CREDS_JSON` | Minified JSON from Step 2 (entire one-line string) |
   | `LOG_LEVEL` | `DEBUG` |

4. Click **Save**

---

## STEP 5 — Register Zerodha Personal API App

Do this for each account (GTJ171, TAB345, TB987):

1. Go to **developers.kite.trade**
2. Login with the Zerodha account credentials
3. Click **Create new app**
   - App name: `EquityDashboard`
   - App type: **Personal** (FREE — no credit card)
   - Redirect URL: *(paste your Lambda Function URL from Step 3)*
   - Click **Create**
4. Note down the **api_secret** shown
5. Fill `api_secret` into the Masters tab **column E** for that account

---

## STEP 6 — Build and Upload Lambda Layer (Python packages)

The Lambda function needs kiteconnect, gspread, yfinance installed as a Layer.

```bash
# Run on your local machine (or any Linux machine)

# Create layer folder
mkdir -p layer/python

# Install packages into layer folder
pip install kiteconnect gspread google-auth yfinance -t layer/python/

# Zip it
cd layer
zip -r ../lambda_layer.zip python/
cd ..
```

Upload the layer:
1. AWS Console → Lambda → **Layers** (left sidebar)
2. Click **Create layer**
   - Name: `equity-trading-deps`
   - Upload `lambda_layer.zip`
   - Compatible runtimes: **Python 3.11**
   - Click **Create**

Attach layer to your function:
1. Go to your Lambda function → scroll to **Layers** section
2. Click **Add a layer**
3. Custom layers → select `equity-trading-deps` → version 1
4. Click **Add**

---

## STEP 7 — Upload Lambda Code

```bash
# From the lambda/ folder
cd lambda/

# Zip all code files (NOT requirements.txt, NOT .env, NOT local_server.py, NOT test files)
zip -r ../function.zip \
    lambda_function.py \
    router.py \
    sheet_db.py \
    brokers/

# Upload to Lambda
# Option A: AWS Console
#   Lambda function → Code tab → Upload from → .zip file → upload function.zip

# Option B: AWS CLI (if installed)
aws lambda update-function-code \
    --function-name equity-trading-platform \
    --zip-file fileb://../function.zip
```

---

## STEP 8 — Test Lambda is Working

Use the **Test** button in AWS Console:

```json
{
  "body": "{\"action\": \"auth_status\"}"
}
```

Expected response:
```json
{
  "statusCode": 200,
  "body": "{\"statuses\": {\"GTJ171\": \"Missing\"}, \"active\": [], \"expired\": [\"GTJ171\"]}"
}
```

*(Shows Missing because no access_token yet — this is correct at this stage)*

Or test with curl:
```bash
curl -X POST https://YOUR-LAMBDA-URL/ \
  -H "Content-Type: application/json" \
  -d '{"action": "auth_status"}'
```

---

## STEP 9 — Paste Apps Script into Google Sheet

1. Open your Google Sheet → **Extensions** → **Apps Script**
2. Delete all existing code
3. Paste the entire contents of `sheets/Code.gs`
4. Find line 1 at the top:
   ```javascript
   const LAMBDA_URL = 'https://YOUR-LAMBDA-URL.lambda-url.ap-south-1.on.aws/';
   ```
   Replace with your actual Lambda Function URL from Step 3
5. Click **Save** (Ctrl+S)
6. Click **Run** → select `onOpen` → click **Run**
7. Google will ask for permissions → click **Review permissions** → **Allow**

---

## STEP 10 — Add Buttons to Execution Tab

1. In Google Sheet → **Insert** → **Drawing**
2. Draw a rectangle, type: `Refresh Holdings`
3. Click **Save and Close** → button appears in sheet
4. Click the 3-dot menu (⋮) on the button → **Assign script**
5. Type: `refreshHoldings` → click **OK**
6. Repeat for:
   - `Place Order` → assign `placeOrder`
   - `Show Login URL` → assign `showLoginUrl`

---

## STEP 11 — Set Up EventBridge for Morning Auto-Refresh

This automatically refreshes holdings every day at 9:15am IST without clicking anything.

1. AWS Console → **EventBridge** → **Rules** → **Create rule**
2. Name: `equity-morning-refresh`
3. Rule type: **Schedule**
4. Schedule: Cron expression:
   ```
   cron(45 3 ? * MON-FRI *)
   ```
   *(9:15am IST = 3:45am UTC, Monday–Friday)*
5. Target: **Lambda function** → select `equity-trading-platform`
6. Input: **Constant (JSON)**:
   ```json
   {"action": "holdings"}
   ```
7. Click **Create rule**

---

## STEP 12 — Daily Login (Every Morning Before 9:15am)

Zerodha tokens expire at midnight. Each account must log in each morning.

1. Open Google Sheet → **Trading** menu → **Show Login URL**
2. Copy the URL from the dialog
3. Open URL in browser → login with Zerodha credentials + TOTP
4. Zerodha redirects back → token saved automatically
5. Sheet E1 shows **✅ ALL ACTIVE**
6. Repeat for TAB345, TB987

---

## Deployment Checklist

```
[ ] Google Sheet created with 4 tabs (Execution, Masters, OrderLog, Triggers)
[ ] Masters tab has header row + GTJ171 account row
[ ] GCP service account created, JSON downloaded
[ ] Google Sheet shared with service account email (Editor)
[ ] Lambda function created (Python 3.11)
[ ] Lambda Function URL enabled and copied
[ ] Environment variables set (GOOGLE_SHEET_ID, GOOGLE_CREDS_JSON, LOG_LEVEL)
[ ] Zerodha Personal API app created for GTJ171 (free plan)
[ ] Redirect URL set to Lambda Function URL in Kite app
[ ] api_secret filled into Masters tab col E for GTJ171
[ ] Lambda layer built and attached
[ ] Lambda code uploaded (function.zip)
[ ] Lambda test passed (auth_status returns 200)
[ ] Code.gs pasted, LAMBDA_URL updated, permissions granted
[ ] Buttons added to Execution tab
[ ] EventBridge morning refresh rule created
[ ] Morning login flow tested end-to-end
```
