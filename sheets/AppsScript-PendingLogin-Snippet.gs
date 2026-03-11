/**
 * ADD TO YOUR EXISTING doGet(e) — inside the try, before "return jsonResponse_({ error: ... })"
 * (Add these two if-blocks so the Web App supports pending-login account for multi-account flow.)
 */
// --- ADD THIS IN doGet(e) ---
    if (action === 'get_pending_login_account') {
      const ws = execution_();
      const account = (ws.getRange('C1').getValue() || '').toString().trim();
      return jsonResponse_({ account: account || '' });
    }

/**
 * ADD TO YOUR EXISTING doPost(e) — inside the try, after save_access_token block (or with other actions)
 */
// --- ADD THIS IN doPost(e) ---
    if (action === 'write_pending_login_account') {
      const account = String(body.account || '').trim();
      const ws = execution_();
      ws.getRange('C1').setValue(account);
      return jsonResponse_({ ok: true });
    }
