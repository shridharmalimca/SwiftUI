# Zerodha Kite API credentials
# Generate from: https://developers.kite.trade/
KITE_API_KEY    = "your_api_key_here"
KITE_API_SECRET = "your_api_secret_here"

# Zerodha login credentials (used for headless auto-login)
KITE_USER_ID  = "your_zerodha_user_id"   # e.g. "AB1234"
KITE_PASSWORD = "your_zerodha_password"
KITE_TOTP_SECRET = "your_totp_secret"    # Base32 seed from the Zerodha TOTP setup QR code

# Access token cache — filled automatically after first login each day.
# You can also hard-code a token here to skip the login flow entirely.
KITE_ACCESS_TOKEN = ""

# Ollama settings
OLLAMA_HOST = "http://localhost:11434"
OLLAMA_MODEL = "llama3"

# Trading settings
DEFAULT_EXCHANGE = "NSE"          # NSE | BSE | NFO | MCX
CANDLE_INTERVAL = "day"           # minute | 3minute | 5minute | 15minute | 30minute | 60minute | day
LOOKBACK_DAYS = 2                 # days of historical data to fetch (need prev day OHLC)
