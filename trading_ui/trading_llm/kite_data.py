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


def get_near_month_futures(kite: KiteConnect, underlying: str) -> dict:
    """
    Returns the near-month futures instrument for a given underlying (e.g. 'NIFTY', 'BANKNIFTY').
    Picks the contract with the nearest expiry that hasn't expired yet.
    Returns dict with keys: tradingsymbol, instrument_token, expiry
    """
    instruments = kite.instruments("NFO")
    today = datetime.date.today()

    candidates = [
        inst for inst in instruments
        if inst["name"].upper() == underlying.upper()
        and inst["instrument_type"] == "FUT"
        and inst["expiry"] >= today
    ]

    if not candidates:
        raise ValueError(f"No active futures found for '{underlying}' on NFO")

    nearest = min(candidates, key=lambda x: x["expiry"])
    return nearest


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
    If exchange is NFO and symbol has no digit (e.g. 'NIFTY', 'BANKNIFTY'),
    auto-resolves to the near-month futures contract.
    """
    kite = get_kite_client()

    if exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
        fut = get_near_month_futures(kite, symbol)
        tradingsymbol = fut["tradingsymbol"]
        token = fut["instrument_token"]
        print(f"Auto-selected futures contract: {tradingsymbol} (expiry: {fut['expiry']})")
    else:
        tradingsymbol = symbol.upper()
        token = get_instrument_token(kite, symbol, exchange)

    ohlc = get_prev_day_ohlc(kite, token)
    ltp = get_ltp(kite, exchange, tradingsymbol)

    return {
        "symbol": tradingsymbol,
        "exchange": exchange,
        "prev_day": ohlc,
        "current_ltp": ltp,
    }
