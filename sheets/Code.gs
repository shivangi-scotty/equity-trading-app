/**
 * Code.gs — Google Apps Script
 * ================================
 * Paste this file into: Google Sheet → Extensions → Apps Script
 *
 * PLAN REFERENCES (Strategy Plan v2):
 *   Sheet 3 Apps Script Setup: steps 1–6
 *   Sheet 4 Code Examples: placeOrder() function exactly as shown
 *   Sheet 2 Phase 2: "on Sheet open check token in Masters → show status in E1"
 *   Sheet 2 Phase 3: "Refresh Holdings button → UrlFetchApp.fetch(lambdaUrl)"
 *   Sheet 2 Phase 4: "Place Order button → call Lambda → write result to F40"
 *   Sheet 2 Phase 5: "time-based trigger every 1 min during market hours"
 *
 * SETUP (from Plan → Sheet 3: Apps Script Setup):
 *   Step 1: Open Apps Script (Extensions → Apps Script)
 *   Step 2: Paste this entire file, replacing any existing code
 *   Step 3: Set LAMBDA_URL below to your Lambda Function URL
 *   Step 4: Save → Run → Authorise when Google asks for permissions
 *   Step 5: Add time trigger (Triggers → Add → checkTriggers → Every 1 minute)
 *   Step 6: Add buttons in Sheet (Insert → Drawing → assign script name)
 *
 * ORDER FORM CELL MAPPING (Plan → Sheet 1: Execution tab layout):
 *   F28=symbol  F29=exchange  F30=transaction  F31=product
 *   F32=price   F33=qty       F34=account
 *   F35=stop_loss  F36=target1  F37=target2  F38=target3
 *   F40=result (written back by Apps Script after order)
 */

// ── CONFIG — set this to your Lambda Function URL ─────────────────────────────
// Plan → Sheet 3: "const LAMBDA_URL = 'https://...' — top of script"
const LAMBDA_URL = 'https://YOUR-LAMBDA-URL.lambda-url.ap-south-1.on.aws/';

const DEFAULT_ACCOUNT = 'GTJ171';   // used if F34 is blank


// ── HELPER: call Lambda via HTTP POST ─────────────────────────────────────────
// Plan → Sheet 3: "function placeOrder() { UrlFetchApp.fetch(LAMBDA_URL, opts) }"
function callLambda(payload) {
  const options = {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(payload),
    muteHttpExceptions: true,
  };
  try {
    const res  = UrlFetchApp.fetch(LAMBDA_URL, options);
    const code = res.getResponseCode();
    const body = JSON.parse(res.getContentText());
    if (code !== 200) {
      Logger.log('Lambda error ' + code + ': ' + JSON.stringify(body));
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
// 1. ON OPEN — runs automatically when Sheet is opened
//    Plan Phase 2: "Apps Script: on Sheet open check token in Masters → show status in E1"
// ════════════════════════════════════════════════════════════════════════════════
function onOpen() {
  checkAuthStatus();

  // Add Trading menu for manual access
  SpreadsheetApp.getUi()
    .createMenu('📈 Trading')
    .addItem('Check Login Status',   'checkAuthStatus')
    .addItem('Refresh Holdings',     'refreshHoldings')
    .addSeparator()
    .addItem('Place Order',          'placeOrder')
    .addItem('Cancel Order',         'cancelOrder')
    .addItem('Refresh Order Log',    'refreshOrderHistory')
    .addSeparator()
    .addItem('Check Triggers Now',   'checkTriggers')
    .addItem('Setup 1-min Trigger',  'setupTimeTrigger')
    .addSeparator()
    .addItem('Show Login URL',       'showLoginUrl')
    .addToUi();
}

function checkAuthStatus() {
  setCell('E1', '⏳ Checking login status...');
  const result = callLambda({ action: 'auth_status' });
  if (result.error) {
    setCell('E1', '❌ Cannot reach server: ' + result.error);
  }
  // Lambda also writes to E1 via Sheets API — this is belt-and-suspenders
  Logger.log('Auth: ' + JSON.stringify(result));
}


// ════════════════════════════════════════════════════════════════════════════════
// 2. REFRESH HOLDINGS — button: [Refresh Holdings]
//    Plan Phase 3: "Apps Script: Refresh Holdings button → UrlFetchApp.fetch(lambdaUrl)"
// ════════════════════════════════════════════════════════════════════════════════
function refreshHoldings() {
  setCell('E1', '⏳ Loading holdings...');
  const result = callLambda({ action: 'holdings' });

  if (result.error) {
    setCell('E1', '❌ ' + result.error);
    SpreadsheetApp.getUi().alert('Holdings Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }
  // Lambda already wrote C4:G16 via Sheets API. Show summary.
  setCell('E1', '✅ ' + result.count + ' holdings loaded');
}


// ════════════════════════════════════════════════════════════════════════════════
// 3. PLACE ORDER — button: [Place Order]
//    Plan Phase 4: "Apps Script: Place Order button → call Lambda → write result to F40"
//    Plan Code Examples: exact placeOrder() function as shown in Sheet 4
// ════════════════════════════════════════════════════════════════════════════════
function placeOrder() {
  // Plan Code Examples Sheet 4: exact cell reads
  const s = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Execution');

  const payload = {
    action:      'order',
    account:     s.getRange('F34').getValue() || DEFAULT_ACCOUNT,  // F34
    symbol:      s.getRange('F28').getValue(),   // F28
    exchange:    s.getRange('F29').getValue(),   // F29
    transaction: s.getRange('F30').getValue(),   // F30 (BUY/SELL)
    product:     s.getRange('F31').getValue(),   // F31 (CNC/MIS)
    price:       s.getRange('F32').getValue(),   // F32 (blank = MARKET)
    qty:         s.getRange('F33').getValue(),   // F33
  };

  // Validate required fields
  if (!payload.symbol || !payload.exchange || !payload.transaction || !payload.product || !payload.qty) {
    SpreadsheetApp.getUi().alert(
      'Validation Error',
      'Fill all required fields:\nF28=Symbol F29=Exchange F30=Buy/Sell F31=CNC/MIS F33=Qty',
      SpreadsheetApp.getUi().ButtonSet.OK
    );
    return;
  }

  // Confirm before placing
  const orderType = payload.price ? 'LIMIT @ ₹' + payload.price : 'MARKET';
  const ui        = SpreadsheetApp.getUi();
  const confirm   = ui.alert(
    'Confirm Order',
    payload.transaction + ' ' + payload.qty + ' × ' + payload.symbol +
    '\nType: ' + orderType + ' | Product: ' + payload.product +
    '\nAccount: ' + payload.account + '\n\nProceed?',
    ui.ButtonSet.YES_NO
  );
  if (confirm !== ui.Button.YES) return;

  s.getRange('F40').setValue('⏳ Placing...');

  // Plan Code Examples: "UrlFetchApp.fetch(LAMBDA_URL, {...})"
  const result = callLambda(payload);

  if (result.error) {
    s.getRange('F40').setValue('❌ FAILED: ' + result.error);
    ui.alert('Order Failed', result.error, ui.ButtonSet.OK);
    return;
  }

  // Plan Code Examples: "s.getRange('F40').setValue('Order ID: ' + result.order_id)"
  s.getRange('F40').setValue('✅ Order ID: ' + result.order_id);

  // Clear order form inputs for next order
  ['F28','F32','F33','F35','F36','F37','F38'].forEach(cell => s.getRange(cell).setValue(''));

  ui.alert('Order Placed ✅', result.message + '\nOrder ID: ' + result.order_id, ui.ButtonSet.OK);
}


// ════════════════════════════════════════════════════════════════════════════════
// 4. CANCEL ORDER
//    Plan Phase 4: "Lambda: kite.cancel_order() endpoint"
// ════════════════════════════════════════════════════════════════════════════════
function cancelOrder() {
  const ui      = SpreadsheetApp.getUi();
  const prompt  = ui.prompt('Cancel Order', 'Enter Order ID to cancel:', ui.ButtonSet.OK_CANCEL);
  if (prompt.getSelectedButton() !== ui.Button.OK) return;

  const result = callLambda({
    action:   'cancel_order',
    account:  getCell('F34') || DEFAULT_ACCOUNT,
    order_id: prompt.getResponseText().trim(),
  });

  if (result.error) {
    ui.alert('Cancel Failed', result.error, ui.ButtonSet.OK);
  } else {
    ui.alert('Cancelled ✅', 'Order ' + result.order_id + ' cancelled.', ui.ButtonSet.OK);
  }
}


// ════════════════════════════════════════════════════════════════════════════════
// 5. REFRESH ORDER LOG
//    Plan Phase 4: "Lambda: kite.orders() → refresh today's order book to Order Log tab"
// ════════════════════════════════════════════════════════════════════════════════
function refreshOrderHistory() {
  const account = getCell('F34') || DEFAULT_ACCOUNT;
  const result  = callLambda({ action: 'order_history', account: account });

  if (result.error) {
    SpreadsheetApp.getUi().alert('Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }

  const ss    = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = ss.getSheetByName('OrderLog');
  sheet.clearContents();

  sheet.getRange(1, 1, 1, 9).setValues([[
    'Order ID', 'Symbol', 'Transaction', 'Qty', 'Price', 'Status', 'Type', 'Product', 'Placed At'
  ]]);

  if (result.orders && result.orders.length > 0) {
    const rows = result.orders.map(o => [
      o.order_id, o.symbol, o.transaction, o.qty, o.price,
      o.status, o.order_type, o.product, o.placed_at
    ]);
    sheet.getRange(2, 1, rows.length, 9).setValues(rows);
  }
}


// ════════════════════════════════════════════════════════════════════════════════
// 6. TRIGGER ENGINE — runs every 1 min via time-based trigger
//    Plan Phase 5: "Apps Script: time-based trigger every 1 min during market hours"
//    Plan Phase 5: "Apps Script: read Active rows from Triggers tab → call Lambda"
// ════════════════════════════════════════════════════════════════════════════════
function checkTriggers() {
  // Plan Phase 5: "runs every 1 min during market hours"
  const now     = new Date();
  const utcHour = now.getUTCHours();
  const utcMin  = now.getUTCMinutes();
  const istMins = ((utcHour * 60 + utcMin) + 330) % (24 * 60);  // UTC+5:30

  const marketOpen  = 9 * 60 + 15;   // 9:15am IST
  const marketClose = 15 * 60 + 30;  // 3:30pm IST
  const dayOfWeek   = now.getUTCDay();

  if (dayOfWeek === 0 || dayOfWeek === 6 || istMins < marketOpen || istMins > marketClose) {
    return;  // outside market hours — skip silently
  }

  const result = callLambda({ action: 'check_triggers' });
  if (result.error) {
    Logger.log('Trigger check error: ' + result.error);
    return;
  }
  Logger.log('Triggers: checked=' + result.checked + ' fired=' + result.fired);
}


// ════════════════════════════════════════════════════════════════════════════════
// 7. SETUP — call once to create 1-min time trigger
//    Plan → Sheet 3: "Triggers → Add trigger → Every 1 minute"
// ════════════════════════════════════════════════════════════════════════════════
function setupTimeTrigger() {
  // Remove existing checkTriggers triggers
  ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'checkTriggers')
    .forEach(t => ScriptApp.deleteTrigger(t));

  // Create new 1-minute trigger
  ScriptApp.newTrigger('checkTriggers').timeBased().everyMinutes(1).create();

  SpreadsheetApp.getUi().alert(
    'Done',
    'checkTriggers() will now run every 1 minute automatically.',
    SpreadsheetApp.getUi().ButtonSet.OK
  );
}


// ════════════════════════════════════════════════════════════════════════════════
// 8. LOGIN URL — show Zerodha login URL for an account
//    Plan Phase 2: "Lambda endpoint: /auth/login → return login URL"
// ════════════════════════════════════════════════════════════════════════════════
function showLoginUrl() {
  const account = getCell('F34') || DEFAULT_ACCOUNT;
  const result  = callLambda({ action: 'auth_login', account: account });

  if (result.error) {
    SpreadsheetApp.getUi().alert('Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }

  SpreadsheetApp.getUi().alert(
    'Login URL for ' + account,
    'Open this URL in your browser:\n\n' + result.login_url +
    '\n\nAfter logging in, Zerodha will redirect back automatically and save your token.',
    SpreadsheetApp.getUi().ButtonSet.OK
  );
}
