"""
Zerodha Kite Connect headless authentication.

Logs in programmatically (no browser needed) using:
  - API key + API secret   → from config.py
  - Zerodha user ID + password + TOTP secret → from config.py

Flow:
  1. POST /api/login      → get request_id
  2. POST /api/twofa      → get request_token via redirect URL
  3. generate_session()   → exchange for access_token
  4. Cache token in .kite_token for reuse throughout the day

The access_token Zerodha issues is valid until midnight IST.
Run `python kite_auth.py` to force a fresh login at any time.
"""

import os
import re

import pyotp
import requests
from kiteconnect import KiteConnect

import config

_TOKEN_FILE = os.path.join(os.path.dirname(__file__), ".kite_token")

_LOGIN_URL  = "https://kite.zerodha.com/api/login"
_TWOFA_URL  = "https://kite.zerodha.com/api/twofa"


def _fetch_request_token() -> str:
    """
    Perform headless login and return the request_token Zerodha
    embeds in the redirect URL after successful 2FA.
    """
    session = requests.Session()
    session.headers.update({"X-Kite-Version": "3"})

    # Step 1 — password login
    resp = session.post(
        _LOGIN_URL,
        data={"user_id": config.KITE_USER_ID, "password": config.KITE_PASSWORD},
    )
    resp.raise_for_status()
    body = resp.json()
    if body.get("status") != "success":
        raise RuntimeError(f"Kite login failed: {body.get('message', body)}")

    request_id = body["data"]["request_id"]

    # Step 2 — TOTP 2FA
    totp = pyotp.TOTP(config.KITE_TOTP_SECRET).now()
    resp = session.post(
        _TWOFA_URL,
        data={
            "user_id":    config.KITE_USER_ID,
            "request_id": request_id,
            "twofa_value": totp,
            "twofa_type": "totp",
        },
        allow_redirects=False,
    )

    # Zerodha returns a 302 redirect whose Location contains request_token
    location = resp.headers.get("Location", "")
    match = re.search(r"request_token=([^&]+)", location)
    if not match:
        # Some versions return it in the JSON body instead
        body2 = resp.json() if resp.content else {}
        token = (body2.get("data") or {}).get("request_token")
        if not token:
            raise RuntimeError(
                f"Could not extract request_token from 2FA response.\n"
                f"Status: {resp.status_code}  Location: {location}"
            )
        return token

    return match.group(1)


def login_and_get_access_token() -> str:
    """Full headless login → returns and caches the access_token."""
    print("Logging in to Zerodha Kite (headless)...")
    request_token = _fetch_request_token()

    kite = KiteConnect(api_key=config.KITE_API_KEY)
    data = kite.generate_session(request_token, api_secret=config.KITE_API_SECRET)
    access_token: str = data["access_token"]

    with open(_TOKEN_FILE, "w") as f:
        f.write(access_token)

    print(f"✅  Logged in. Access token cached in {_TOKEN_FILE}")
    return access_token


def get_access_token() -> str:
    """
    Returns a valid access token using this priority:
      1. config.KITE_ACCESS_TOKEN  (hard-coded override)
      2. .kite_token cache file     (reused within the same day)
      3. Full headless login         (fetches a fresh token)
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
