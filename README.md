# Equity Trading Platform

Zerodha · Google Sheets · AWS Lambda

---

## Start Here

| What you want to do | Read this |
|---|---|
| Deploy to production | `docs/DEPLOY_LAMBDA.md` |
| Test locally on laptop | `docs/TEST_LOCAL.md` |
| Understand the code | comments inside each `.py` file |

---

## File Map

```
equity_trading/
│
├── docs/
│   ├── DEPLOY_LAMBDA.md      ← 12-step deploy guide (AWS + GCP + Zerodha)
│   └── TEST_LOCAL.md         ← test all 3 phases on laptop before deploying
│
├── lambda/                   ← deploy this folder to AWS Lambda
│   ├── lambda_function.py    ← entry point (Donot change)
│   ├── router.py             ← action dispatcher
│   ├── sheet_db.py           ← Google Sheets read/write
│   ├── requirements.txt      ← Lambda layer packages
│   │
│   ├── brokers/
│   │   ├── zerodha.py
│   │   ├── dhan.py
│   │   └── angel.py
│   │
│   ├── local_server.py       ← run locally for dev (not deployed to Lambda)
│   ├── test_local.py         ← test all 3 phases directly (not deployed)
│   ├── get_login_url.py      ← print Zerodha login URL (not deployed)
│   └── .env          ← copy to .env, fill in your values
│
└── sheets/
    └── Code.gs               ← paste into Google Sheet → Extensions → Apps Script
```

---

## 3 Phases

| Phase | Action | How to test locally |
|---|---|---|
| 1: Portfolio Access | `holdings`, `positions`, `funds`, `auth_status` | `python test_local.py` |
| 2: Trade Execution | `order`, `cancel_order`, `order_history` | `python test_local.py` |
| 3: Trigger Engine | `check_triggers` | `python test_local.py` |

---

## Adding a Second Broker

1. Open `lambda/brokers/dhan.py` → implement 8 functions using dhanhq SDK
2. In `router.py` → uncomment: `"Dhan": "brokers.dhan"`
3. Add Dhan rows to Masters tab with `broker=Dhan`
4. Done — no other files change
