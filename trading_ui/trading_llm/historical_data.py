"""
Historical Data Fetcher + Cache

Fetches intraday and daily OHLCV candles from KiteConnect,
caches them in a local SQLite database to avoid repeated API calls.
"""

import datetime
import json
import os
import sqlite3
from typing import List, Optional

_CACHE_DB = os.path.join(os.path.dirname(__file__), ".historical_cache.db")


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_CACHE_DB)
    conn.row_factory = sqlite3.Row
    return conn


def _init_cache():
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS candle_cache (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol      TEXT NOT NULL,
            exchange    TEXT NOT NULL,
            interval    TEXT NOT NULL,
            date        TEXT NOT NULL,
            time        TEXT NOT NULL,
            open        REAL NOT NULL,
            high        REAL NOT NULL,
            low         REAL NOT NULL,
            close       REAL NOT NULL,
            volume      INTEGER DEFAULT 0,
            UNIQUE(symbol, exchange, interval, date, time)
        );
        CREATE INDEX IF NOT EXISTS idx_candle_lookup
            ON candle_cache(symbol, exchange, interval, date);
    """)
    conn.commit()
    conn.close()


def _cache_candles(symbol: str, exchange: str, interval: str,
                   candles: List[dict]) -> None:
    """Store fetched candles in cache."""
    _init_cache()
    conn = _get_conn()
    for c in candles:
        dt = c["date"]
        if hasattr(dt, "strftime"):
            date_str = dt.strftime("%Y-%m-%d")
            time_str = dt.strftime("%H:%M")
        else:
            date_str = str(dt)[:10]
            time_str = str(dt)[11:16] if len(str(dt)) > 10 else "00:00"
        try:
            conn.execute("""
                INSERT OR REPLACE INTO candle_cache
                    (symbol, exchange, interval, date, time, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (symbol, exchange, interval, date_str, time_str,
                  c["open"], c["high"], c["low"], c["close"], c.get("volume", 0)))
        except Exception:
            pass
    conn.commit()
    conn.close()


def _load_cached(symbol: str, exchange: str, interval: str,
                 from_date: str, to_date: str) -> Optional[List[dict]]:
    """Load candles from cache. Returns None if cache miss."""
    _init_cache()
    conn = _get_conn()
    rows = conn.execute("""
        SELECT date, time, open, high, low, close, volume
        FROM candle_cache
        WHERE symbol = ? AND exchange = ? AND interval = ?
          AND date >= ? AND date <= ?
        ORDER BY date, time
    """, (symbol, exchange, interval, from_date, to_date)).fetchall()
    conn.close()
    if not rows:
        return None
    return [dict(r) for r in rows]


def fetch_intraday(kite, instrument_token: int, symbol: str, exchange: str,
                   date: datetime.date, interval_mins: int = 15,
                   use_cache: bool = True) -> List[dict]:
    """
    Fetch intraday candles for a specific date.
    Returns list of dicts with: date, time, open, high, low, close, volume
    """
    interval_str = f"{interval_mins}minute"
    date_str = date.strftime("%Y-%m-%d")

    # Try cache first (don't cache today — incomplete)
    if use_cache and date < datetime.date.today():
        cached = _load_cached(symbol, exchange, interval_str, date_str, date_str)
        if cached:
            return cached

    raw = kite.historical_data(
        instrument_token=instrument_token,
        from_date=date_str,
        to_date=date_str,
        interval=interval_str,
    )

    candles = []
    for c in raw:
        dt = c["date"]
        candle = {
            "date": dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10],
            "time": dt.strftime("%H:%M") if hasattr(dt, "strftime") else str(dt)[11:16],
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": c.get("volume", 0),
        }
        candles.append(candle)

    # Cache (only for past dates)
    if candles and date < datetime.date.today():
        _cache_candles(symbol, exchange, interval_str, raw)

    return candles


def fetch_daily(kite, instrument_token: int, symbol: str, exchange: str,
                days: int = 60, use_cache: bool = True) -> List[dict]:
    """
    Fetch daily OHLCV candles for the last N trading days.
    Returns list of dicts with: date, open, high, low, close, volume
    """
    today = datetime.date.today()
    from_date = today - datetime.timedelta(days=days + 10)  # buffer for weekends/holidays
    from_str = from_date.strftime("%Y-%m-%d")
    to_str = today.strftime("%Y-%m-%d")

    # Try cache (exclude today)
    if use_cache:
        cached = _load_cached(symbol, exchange, "day", from_str, to_str)
        if cached and len(cached) >= days * 0.7:
            return cached[-days:]

    raw = kite.historical_data(
        instrument_token=instrument_token,
        from_date=from_str,
        to_date=to_str,
        interval="day",
    )

    candles = []
    for c in raw:
        dt = c["date"]
        candle = {
            "date": dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10],
            "time": "00:00",
            "open": c["open"],
            "high": c["high"],
            "low": c["low"],
            "close": c["close"],
            "volume": c.get("volume", 0),
        }
        candles.append(candle)

    # Cache all except today
    past_raw = [c for c in raw if hasattr(c["date"], "date") and c["date"].date() < today]
    if past_raw:
        _cache_candles(symbol, exchange, "day", past_raw)

    return candles[-days:] if len(candles) > days else candles


def fetch_multi_day_intraday(kite, instrument_token: int, symbol: str, exchange: str,
                             days: int = 5, interval_mins: int = 15,
                             from_date: Optional[datetime.date] = None,
                             to_date: Optional[datetime.date] = None) -> List[dict]:
    """
    Fetch intraday candles for a date range or last N trading days.
    If from_date/to_date are provided, they take priority over `days`.
    """
    all_candles = []
    today = datetime.date.today()

    if from_date and to_date:
        d = from_date
        while d <= to_date:
            if d.weekday() < 5:  # Skip weekends
                try:
                    day_candles = fetch_intraday(kite, instrument_token, symbol, exchange,
                                                 d, interval_mins)
                    all_candles.extend(day_candles)
                except Exception:
                    pass
            d += datetime.timedelta(days=1)
    else:
        for offset in range(days, -1, -1):
            d = today - datetime.timedelta(days=offset)
            if d.weekday() >= 5:
                continue
            try:
                day_candles = fetch_intraday(kite, instrument_token, symbol, exchange,
                                             d, interval_mins)
                all_candles.extend(day_candles)
            except Exception:
                continue

    return all_candles
