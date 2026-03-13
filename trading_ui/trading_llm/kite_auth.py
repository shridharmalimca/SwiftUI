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
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from kiteconnect import KiteConnect

import config

_TOKEN_FILE = os.path.join(os.path.dirname(__file__), ".kite_token")


def login_and_get_access_token() -> str:
    """Auto-capture request_token via local HTTP server, then exchange for access_token."""
    kite = KiteConnect(api_key=config.KITE_API_KEY)
    login_url = kite.login_url()

    captured = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            params = parse_qs(urlparse(self.path).query)
            if "request_token" in params:
                captured["request_token"] = params["request_token"][0]
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h2>Login successful! You can close this tab.</h2>")
            else:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Missing request_token.")

        def log_message(self, format, *args):
            pass  # suppress server logs

    server = HTTPServer(("127.0.0.1", 8080), Handler)
    thread = threading.Thread(target=server.handle_request)
    thread.daemon = True
    thread.start()

    print("\n" + "=" * 60)
    print("  Kite Connect — Login Required")
    print("=" * 60)
    print(f"\n  Opening:\n  {login_url}\n")
    print("  Log in and the token will be captured automatically...")
    print("  (Make sure redirect URL in Kite app is: http://127.0.0.1:8080/)")
    webbrowser.open(login_url)

    thread.join(timeout=120)
    server.server_close()

    if not captured.get("request_token"):
        raise RuntimeError("Login timed out or request_token not received.")

    request_token = captured["request_token"]
    print(f"  ✅  Captured request_token: {request_token[:8]}...")

    data = kite.generate_session(request_token, api_secret=config.KITE_API_SECRET)
    access_token: str = data["access_token"]

    with open(_TOKEN_FILE, "w") as f:
        f.write(access_token)

    print(f"  ✅  Access token saved to {_TOKEN_FILE}")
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
