/**
 * Code.AuthAndPortfolio.gs — Auth + Portfolio only (local server)
 * ================================================================
 * Hits local_server.py (Flask) — no Lambda.
 *   - Auth: login status (E1), show login URL
 *   - Portfolio: refresh holdings (C4:G16)
 *
 * Paste into: Google Sheet → Extensions → Apps Script
 *
 * SETUP:
 *   Step 1: Run local server: cd lambda/ && python local_server.py
 *   Step 2: Set SERVER_URL below to your local server (default 5000)
 *   Step 3: Paste this script → Save → Run any function once → Authorise
 *   Step 4: Add buttons in Sheet: assign checkAuthStatus, refreshHoldings, showLoginUrl
 */

// ── CONFIG — local Flask server (lambda/local_server.py) ─────────────────────
const SERVER_URL = 'http://127.0.0.1:5000/';

const DEFAULT_ACCOUNT = 'JFJ188';   // must match username in Masters tab


// ── HELPER: POST to local server ─────────────────────────────────────────────
function callServer(payload) {
  const options = {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(payload),
    muteHttpExceptions: true,
    headers: { 'ngrok-skip-browser-warning': 'true' },
  };
  try {
    const res  = UrlFetchApp.fetch(SERVER_URL, options);
    const code = res.getResponseCode();
    const body = JSON.parse(res.getContentText());
    if (code !== 200) {
      Logger.log('Server error ' + code + ': ' + JSON.stringify(body));
    }
    return body;
  } catch (e) {
    Logger.log('Network error: ' + e.message);
    return { error: 'Network error: ' + e.message };
  }
}

function getCell(addr) {
  return SpreadsheetApp.getActiveSpreadsheet()
    .getSheetByName('Execution').getRange(addr).getValue();
}

function setCell(addr, val) {
  SpreadsheetApp.getActiveSpreadsheet()
    .getSheetByName('Execution').getRange(addr).setValue(val);
}


// ════════════════════════════════════════════════════════════════════════════════
// ON OPEN — add menu (Auth + Portfolio only)
// ════════════════════════════════════════════════════════════════════════════════
function onOpen() {
  checkAuthStatus();

  SpreadsheetApp.getUi()
    .createMenu('📈 Trading')
    .addItem('Check Login Status', 'checkAuthStatus')
    .addItem('Refresh Holdings',   'refreshHoldings')
    .addSeparator()
    .addItem('Show Login URL',     'showLoginUrl')
    .addToUi();
}


// ════════════════════════════════════════════════════════════════════════════════
// AUTH — check token status, show in E1
// ════════════════════════════════════════════════════════════════════════════════
function checkAuthStatus() {
  setCell('E1', '⏳ Checking login status...');
  const result = callServer({ action: 'auth_status' });
  if (result.error) {
    setCell('E1', '❌ Cannot reach server: ' + result.error);
  }
  Logger.log('Auth: ' + JSON.stringify(result));
}


// ════════════════════════════════════════════════════════════════════════════════
// PORTFOLIO — refresh holdings → Execution C4:G16
// ════════════════════════════════════════════════════════════════════════════════
function refreshHoldings() {
  setCell('E1', '⏳ Loading holdings...');
  const result = callServer({ action: 'holdings' });

  if (result.error) {
    setCell('E1', '❌ ' + result.error);
    SpreadsheetApp.getUi().alert('Holdings Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }
  setCell('E1', '✅ ' + result.count + ' holdings loaded');
}


// ════════════════════════════════════════════════════════════════════════════════
// AUTH — show Zerodha login URL
// ════════════════════════════════════════════════════════════════════════════════
function showLoginUrl() {
  const account = getCell('F34') || DEFAULT_ACCOUNT;
  const result  = callServer({ action: 'auth_login', account: account });

  if (result.error) {
    SpreadsheetApp.getUi().alert('Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }

  SpreadsheetApp.getUi().alert(
    'Login URL for ' + account,
    'Open this URL in your browser:\n\n' + result.login_url +
    '\n\nAfter logging in, Zerodha will redirect back and save your token.',
    SpreadsheetApp.getUi().ButtonSet.OK
  );
}
