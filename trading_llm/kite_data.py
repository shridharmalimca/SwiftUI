"""
Zerodha Kite Connect data fetcher.

Fetches previous day's OHLC (for Camarilla calculations)
and current day's LTP (last traded price).
"""

import datetime
from typing import Optional
from kiteconnect import KiteConnect

import config
from kite_auth import get_access_token


def get_kite_client() -> KiteConnect:
    kite = KiteConnect(api_key=config.KITE_API_KEY)
    kite.set_access_token(get_access_token())
    return kite


def get_instrument_token(kite: KiteConnect, symbol: str, exchange: str = config.DEFAULT_EXCHANGE) -> int:
    """Lookup instrument token for a given symbol."""
    instruments = kite.instruments(exchange)
    for inst in instruments:
        if inst["tradingsymbol"] == symbol.upper():
            return inst["instrument_token"]
    raise ValueError(f"Symbol '{symbol}' not found on {exchange}")


def get_prev_day_ohlc(kite: KiteConnect, instrument_token: int) -> dict:
    """
    Returns previous trading day's OHLC as:
      {"open": ..., "high": ..., "low": ..., "close": ...}
    """
    today = datetime.date.today()
    from_date = today - datetime.timedelta(days=5)   # buffer for weekends/holidays

    candles = kite.historical_data(
        instrument_token=instrument_token,
        from_date=from_date.strftime("%Y-%m-%d"),
        to_date=today.strftime("%Y-%m-%d"),
        interval="day",
    )

    if len(candles) < 2:
        raise RuntimeError("Not enough historical data — market may be closed or symbol invalid")

    # candles[-1] is today's incomplete candle; candles[-2] is the last completed day
    prev = candles[-2]
    return {
        "date": str(prev["date"]),
        "open": prev["open"],
        "high": prev["high"],
        "low": prev["low"],
        "close": prev["close"],
        "volume": prev["volume"],
    }


def get_ltp(kite: KiteConnect, exchange: str, symbol: str) -> float:
    """Returns the Last Traded Price for a symbol."""
    quote_key = f"{exchange}:{symbol.upper()}"
    ltp_data = kite.ltp([quote_key])
    return ltp_data[quote_key]["last_price"]


def fetch_market_data(symbol: str, exchange: str = config.DEFAULT_EXCHANGE) -> dict:
    """
    High-level helper: returns a dict with prev OHLC + current LTP.
    """
    kite = get_kite_client()
    token = get_instrument_token(kite, symbol, exchange)
    ohlc = get_prev_day_ohlc(kite, token)
    ltp = get_ltp(kite, exchange, symbol)

    return {
        "symbol": symbol.upper(),
        "exchange": exchange,
        "prev_day": ohlc,
        "current_ltp": ltp,
    }
