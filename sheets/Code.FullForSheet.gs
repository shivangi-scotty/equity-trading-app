const SERVER_URL = 'http://127.0.0.1:5000/';
const DEFAULT_ACCOUNT = 'GTJ171';

function jsonResponse_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
function sheet_() {
  return SpreadsheetApp.getActiveSpreadsheet();
}
function masters_() {
  return sheet_().getSheetByName('Masters');
}
function execution_() {
  return sheet_().getSheetByName('Execution');
}

// GET endpoint
function doGet(e) {
  try {
    const action = (e.parameter.action || '').trim();
    if (action === 'get_all_accounts') {
      const ws = masters_();
      const values = ws.getDataRange().getValues();
      const headers = values[0];
      const rows = values.slice(1).filter(r => r.join('').trim() !== '');
      const accounts = rows.map(r => {
        const obj = {};
        headers.forEach((h, i) => obj[String(h).trim()] = r[i]);
        return obj;
      });
      return jsonResponse_({ accounts });
    }
    if (action === 'get_account') {
      const username = (e.parameter.account || '').trim();
      if (!username) return jsonResponse_({ error: 'Missing account' });
      const ws = masters_();
      const values = ws.getDataRange().getValues();
      const headers = values[0];
      const rows = values.slice(1);
      for (let idx = 0; idx < rows.length; idx++) {
        const row = rows[idx];
        const obj = {};
        headers.forEach((h, i) => obj[String(h).trim()] = row[i]);
        if (String(obj.username || '').trim() === username) {
          return jsonResponse_({ account: obj });
        }
      }
      return jsonResponse_({ error: `Account '${username}' not found` });
    }
    if (action === 'get_pending_login_account') {
      const ws = execution_();
      const account = (ws.getRange('C1').getValue() || '').toString().trim();
      return jsonResponse_({ account: account || '' });
    }
    return jsonResponse_({ error: `Unknown action '${action}'` });
  } catch (err) {
    return jsonResponse_({ error: String(err) });
  }
}

// POST endpoint
function doPost(e) {
  try {
    const body = JSON.parse(e.postData.contents || '{}');
    const action = (body.action || '').trim();
    if (action === 'save_access_token') {
      const username = String(body.account || '').trim();
      const token = String(body.access_token || '').trim();
      if (!username || !token) return jsonResponse_({ error: 'Missing account or access_token' });
      const ws = masters_();
      const values = ws.getDataRange().getValues();
      const headers = values[0].map(h => String(h).trim());
      const colAccess = headers.indexOf('access_token') + 1;
      const colDate   = headers.indexOf('token_date') + 1;
      const colStatus = headers.indexOf('status') + 1;
      const colUser   = headers.indexOf('username') + 1;
      if (!colAccess || !colDate || !colStatus || !colUser) {
        return jsonResponse_({ error: 'Masters headers missing (username/access_token/token_date/status)' });
      }
      const today = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd');
      for (let r = 2; r <= ws.getLastRow(); r++) {
        const u = String(ws.getRange(r, colUser).getValue()).trim();
        if (u === username) {
          ws.getRange(r, colAccess).setValue(token);
          ws.getRange(r, colDate).setValue(today);
          ws.getRange(r, colStatus).setValue('Active');
          return jsonResponse_({ ok: true });
        }
      }
      return jsonResponse_({ error: `Account '${username}' not found` });
    }
    if (action === 'write_pending_login_account') {
      const account = String(body.account || '').trim();
      const ws = execution_();
      ws.getRange('C1').setValue(account);
      return jsonResponse_({ ok: true });
    }
    if (action === 'write_auth_status') {
      const statuses = body.statuses || {};
      const ws = execution_();
      ws.getRange('E1').setValue(JSON.stringify(statuses));
      return jsonResponse_({ ok: true });
    }
    if (action === 'write_holdings') {
      const holdings = body.holdings || [];
      const ws = execution_();
      ws.getRange('C4:E200').clearContent();
      ws.getRange('G4:G200').clearContent();
      if (holdings.length > 0) {
        const rows = holdings.map(h => [h.symbol, h.avg_price, h.ltp, h.qty]);
        ws.getRange(4, 3, 3 + rows.length, 5).setValues(rows.map(r => [r[0], r[1], r[2]]));
        ws.getRange(4, 7, 3 + rows.length, 7).setValues(rows.map(r => [r[3]]));
      }
      ws.getRange('E1').setValue('✅ Holdings updated: ' + holdings.length);
      return jsonResponse_({ ok: true, count: holdings.length });
    }
    return jsonResponse_({ error: `Unknown action '${action}'` });
  } catch (err) {
    return jsonResponse_({ error: String(err) });
  }
}

function callServer(payload) {
  const options = {
    method: 'post',
    contentType: 'application/json',
    payload: JSON.stringify(payload),
    muteHttpExceptions: true,
    headers: { 'ngrok-skip-browser-warning': 'true' },
  };
  try {
    const res = UrlFetchApp.fetch(SERVER_URL, options);
    const code = res.getResponseCode();
    const body = JSON.parse(res.getContentText());
    if (code !== 200) Logger.log('Server error ' + code + ': ' + JSON.stringify(body));
    return body;
  } catch (e) {
    Logger.log('Network error: ' + e.message);
    return { error: 'Network error: ' + e.message };
  }
}

function getExecutionSheet_() {
  return SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Execution');
}

function getCell(addr) {
  return getExecutionSheet_().getRange(addr).getValue();
}

function setCell(addr, val) {
  getExecutionSheet_().getRange(addr).setValue(val);
}

function onOpen() {
  checkAuthStatus();
  SpreadsheetApp.getUi()
    .createMenu('Trading')
    .addItem('Check Login Status', 'checkAuthStatus')
    .addItem('Refresh Holdings', 'refreshHoldings')
    .addSeparator()
    .addItem('Show Login URL', 'showLoginUrl')
    .addToUi();
}

function checkAuthStatus() {
  setCell('E1', 'Checking login status...');
  const result = callServer({ action: 'auth_status' });
  if (result.error) setCell('E1', 'ERROR: ' + result.error);
}

function refreshHoldings() {
  setCell('E1', 'Loading holdings...');
  const result = callServer({ action: 'holdings' });
  if (result.error) {
    setCell('E1', 'ERROR: ' + result.error);
    SpreadsheetApp.getUi().alert('Holdings Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }
  setCell('E1', 'OK: ' + result.count + ' holdings loaded');
}

function showLoginUrl() {
  const account = getCell('F34') || DEFAULT_ACCOUNT;
  const result = callServer({ action: 'auth_login', account: account });
  if (result.error) {
    SpreadsheetApp.getUi().alert('Error', result.error, SpreadsheetApp.getUi().ButtonSet.OK);
    return;
  }
  SpreadsheetApp.getUi().alert(
    'Login URL for ' + account,
    result.login_url,
    SpreadsheetApp.getUi().ButtonSet.OK
  );
}
