"""
get_login_url.py
==================
Prints the Zerodha login URL for a given account.
Run this every morning before 9:15am to get your daily access token.

HOW TO USE:
  cd lambda/
  python get_login_url.py               ← uses DEFAULT_ACCOUNT from .env
  python get_login_url.py TAB345        ← specify a different account

WHAT HAPPENS:
  1. Reads api_key for the account from Masters tab in Google Sheet
  2. Prints a URL
  3. You open that URL in your browser
  4. Login with Zerodha username + password + TOTP (Google Authenticator)
  5. Zerodha redirects to your Lambda / local_server URL
  6. Lambda automatically saves the access_token to Masters tab
  7. Status in Masters tab changes to Active
  8. Execution tab E1 shows ✅ ALL ACTIVE
"""
