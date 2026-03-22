# Zerodha Kite API credentials
# Generate from: https://developers.kite.trade/
KITE_API_KEY = "fut9633rs03hltza"
KITE_API_SECRET = "t88uhzr7mj9w5a6hcolg05go1yafs9rw"


# Access token — filled automatically after first login (see kite_auth.py).
# Leave empty ("") and the app will open the login page for you.
KITE_ACCESS_TOKEN = "Vxt2905A3V49GWFnck3dTnLs1fHFZyI3"

# Ollama settings
OLLAMA_HOST = "http://localhost:11434"
OLLAMA_MODEL = "llama3"

# Trading settings
DEFAULT_EXCHANGE = "NSE"          # NSE | BSE | NFO | MCX
CANDLE_INTERVAL = "day"           # minute | 3minute | 5minute | 15minute | 30minute | 60minute | day
LOOKBACK_DAYS = 2                 # days of historical data to fetch (need prev day OHLC)
