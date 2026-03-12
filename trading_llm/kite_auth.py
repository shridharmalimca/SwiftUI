"""
Zerodha Kite Connect authentication.

Flow (runs only once per day):
  1. Opens the Kite login page in your browser.
  2. You log in; Zerodha redirects to a URL containing a request_token.
  3. Paste that redirect URL (or just the token) back here.
  4. The app exchanges it for an access_token and saves it to .kite_token.

On every subsequent run the cached token is reused automatically.
Run `python kite_auth.py` to force a fresh login at any time.
"""

import os
import webbrowser

from kiteconnect import KiteConnect

import config

_TOKEN_FILE = os.path.join(os.path.dirname(__file__), ".kite_token")


def login_and_get_access_token() -> str:
    """Open login page → user pastes redirect URL → return & cache access_token."""
    kite = KiteConnect(api_key=config.KITE_API_KEY)
    login_url = kite.login_url()

    print("\n" + "=" * 60)
    print("  Kite Connect — Login Required")
    print("=" * 60)
    print(f"\n  Opening:\n  {login_url}\n")
    webbrowser.open(login_url)

    print("  After logging in, Zerodha redirects you to a URL like:")
    print("  https://127.0.0.1/?request_token=XXXXXXXX&action=login&status=success")
    print()

    raw = input("  Paste the full redirect URL (or just the request_token): ").strip()

    request_token = (
        raw.split("request_token=")[1].split("&")[0]
        if "request_token=" in raw
        else raw
    )

    data = kite.generate_session(request_token, api_secret=config.KITE_API_SECRET)
    access_token: str = data["access_token"]

    with open(_TOKEN_FILE, "w") as f:
        f.write(access_token)

    print(f"\n  ✅  Access token saved to {_TOKEN_FILE}")
    print("=" * 60 + "\n")
    return access_token


def get_access_token() -> str:
    """
    Returns a valid access token using this priority:
      1. config.KITE_ACCESS_TOKEN  (hard-coded override)
      2. .kite_token cache file     (reused within the same day)
      3. Interactive browser login   (fetches a fresh token)
    """
    if config.KITE_ACCESS_TOKEN:
        return config.KITE_ACCESS_TOKEN

    if os.path.exists(_TOKEN_FILE):
        token = open(_TOKEN_FILE).read().strip()
        if token:
            return token

    return login_and_get_access_token()


if __name__ == "__main__":
    token = login_and_get_access_token()
    print(f"Access token: {token}")
