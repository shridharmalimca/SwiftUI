"""
Zerodha Kite Connect authentication helper.

Flow:
  1. Generates a login URL using your API key.
  2. User opens the URL in a browser, logs in, and is redirected to
     a URL that contains a `request_token` query parameter.
  3. This module exchanges the request_token + API secret for an
     access_token and optionally persists it to a local file.

Usage (interactive):
    from kite_auth import get_access_token
    access_token = get_access_token()

Usage (CLI):
    python kite_auth.py
"""

import hashlib
import os
import webbrowser

from kiteconnect import KiteConnect

import config

# File where the access token is cached between runs (same day only).
_TOKEN_FILE = os.path.join(os.path.dirname(__file__), ".kite_token")


def _checksum(request_token: str) -> str:
    """SHA-256 checksum required by Kite to generate a session."""
    raw = config.KITE_API_KEY + request_token + config.KITE_API_SECRET
    return hashlib.sha256(raw.encode()).hexdigest()


def login_and_get_access_token() -> str:
    """
    Opens the Kite login URL in the default browser, prompts the user
    to paste back the redirected URL (or just the request_token),
    then exchanges it for an access_token.

    Returns the access_token string.
    """
    kite = KiteConnect(api_key=config.KITE_API_KEY)
    login_url = kite.login_url()

    print("\n" + "=" * 60)
    print("  Kite Connect Login")
    print("=" * 60)
    print(f"  Opening login URL:\n  {login_url}\n")
    webbrowser.open(login_url)

    print("  After login, Zerodha redirects you to a URL like:")
    print("  https://127.0.0.1/?request_token=XXXXXXXX&action=login&status=success")
    print()

    raw = input("  Paste the full redirect URL (or just the request_token): ").strip()

    # Accept either the full URL or just the token
    if "request_token=" in raw:
        request_token = raw.split("request_token=")[1].split("&")[0]
    else:
        request_token = raw

    data = kite.generate_session(request_token, api_secret=config.KITE_API_SECRET)
    access_token: str = data["access_token"]

    # Cache the token locally for the rest of the day
    with open(_TOKEN_FILE, "w") as f:
        f.write(access_token)

    print(f"\n  ✅  Access token obtained and cached in {_TOKEN_FILE}")
    print("=" * 60 + "\n")
    return access_token


def get_access_token() -> str:
    """
    Returns a valid access token.

    Priority:
      1. config.KITE_ACCESS_TOKEN (if set by the user)
      2. Cached token in .kite_token file
      3. Interactive login flow
    """
    if config.KITE_ACCESS_TOKEN:
        return config.KITE_ACCESS_TOKEN

    if os.path.exists(_TOKEN_FILE):
        with open(_TOKEN_FILE) as f:
            token = f.read().strip()
        if token:
            return token

    return login_and_get_access_token()


if __name__ == "__main__":
    token = get_access_token()
    print(f"Access token: {token}")
