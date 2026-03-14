"""
Technical Indicators — Camarilla Pivot Levels + VWAP

Only these two indicators are used for the price action engine.
Camarilla: delegates to the existing camarilla.py module.
VWAP: computed from intraday OHLCV candles.
"""

from typing import List
import camarilla as _cam


def camarilla_levels(prev_high: float, prev_low: float, prev_close: float) -> dict:
    """Compute Camarilla pivot levels from previous day OHLC. Returns flat dict."""
    lv = _cam.calculate(prev_high, prev_low, prev_close)
    return lv.as_dict()


def camarilla_levels_obj(prev_high: float, prev_low: float, prev_close: float):
    """Return the CamarillaLevels dataclass for zone classification."""
    return _cam.calculate(prev_high, prev_low, prev_close)


def vwap(candles: List[dict]) -> List[float]:
    """
    Compute running VWAP from intraday OHLCV candles.

    Each candle must have: high, low, close, volume.
    Returns list of VWAP values (same length as candles).
    If volume is 0 for all candles, falls back to simple average of typical price.
    """
    vwap_values = []
    cum_tp_vol = 0.0
    cum_vol = 0

    for c in candles:
        typical_price = (c["high"] + c["low"] + c["close"]) / 3.0
        vol = c.get("volume", 0) or 0
        cum_tp_vol += typical_price * vol
        cum_vol += vol
        if cum_vol > 0:
            vwap_values.append(round(cum_tp_vol / cum_vol, 2))
        else:
            # No volume data — use simple running mean of typical price
            vwap_values.append(round(typical_price, 2))

    return vwap_values


def current_vwap(candles: List[dict]) -> float:
    """Return the latest VWAP value for the current session."""
    vals = vwap(candles)
    return vals[-1] if vals else 0.0
