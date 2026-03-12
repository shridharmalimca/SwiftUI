"""
Camarilla Pivot Point Calculator

Levels derived from previous day's OHLC:
  R4 = Close + (H - L) × 1.1 / 2
  R3 = Close + (H - L) × 1.1 / 4
  R2 = Close + (H - L) × 1.1 / 6
  R1 = Close + (H - L) × 1.1 / 12
  S1 = Close - (H - L) × 1.1 / 12
  S2 = Close - (H - L) × 1.1 / 6
  S3 = Close - (H - L) × 1.1 / 4
  S4 = Close - (H - L) × 1.1 / 2
  R5 = High  + 2 × (Close - Low)   (extended level)
  S5 = Low   - 2 × (High - Close)  (extended level)
"""

from dataclasses import dataclass


@dataclass
class CamarillaLevels:
    high: float
    low: float
    close: float
    r5: float
    r4: float
    r3: float
    r2: float
    r1: float
    s1: float
    s2: float
    s3: float
    s4: float
    s5: float

    def as_dict(self) -> dict:
        return {
            "prev_high": round(self.high, 2),
            "prev_low": round(self.low, 2),
            "prev_close": round(self.close, 2),
            "R5": round(self.r5, 2),
            "R4": round(self.r4, 2),
            "R3": round(self.r3, 2),
            "R2": round(self.r2, 2),
            "R1": round(self.r1, 2),
            "S1": round(self.s1, 2),
            "S2": round(self.s2, 2),
            "S3": round(self.s3, 2),
            "S4": round(self.s4, 2),
            "S5": round(self.s5, 2),
        }


def calculate(high: float, low: float, close: float) -> CamarillaLevels:
    """Calculate all Camarilla pivot levels from previous day OHLC."""
    spread = high - low
    multiplier = 1.1

    r1 = close + (spread * multiplier / 12)
    r2 = close + (spread * multiplier / 6)
    r3 = close + (spread * multiplier / 4)
    r4 = close + (spread * multiplier / 2)
    r5 = high + 2 * (close - low)

    s1 = close - (spread * multiplier / 12)
    s2 = close - (spread * multiplier / 6)
    s3 = close - (spread * multiplier / 4)
    s4 = close - (spread * multiplier / 2)
    s5 = low - 2 * (high - close)

    return CamarillaLevels(
        high=high, low=low, close=close,
        r5=r5, r4=r4, r3=r3, r2=r2, r1=r1,
        s1=s1, s2=s2, s3=s3, s4=s4, s5=s5,
    )


def signal_from_price(levels: CamarillaLevels, current_price: float) -> str:
    """
    Return a quick rule-based context hint for the LLM.
    The LLM makes the final call; this is just positional context.
    """
    p = current_price
    if p > levels.r4:
        return "Price ABOVE R4 — potential BREAKOUT BUY zone"
    elif p > levels.r3:
        return "Price between R3 and R4 — approaching resistance, watch for reversal SELL"
    elif p > levels.r2:
        return "Price between R2 and R3 — mild resistance zone"
    elif p > levels.r1:
        return "Price between R1 and R2 — slight bullish bias"
    elif p > levels.s1:
        return "Price between S1 and R1 — neutral/sideways zone"
    elif p > levels.s2:
        return "Price between S1 and S2 — slight bearish bias"
    elif p > levels.s3:
        return "Price between S2 and S3 — mild support zone"
    elif p > levels.s4:
        return "Price between S3 and S4 — approaching support, watch for reversal BUY"
    else:
        return "Price BELOW S4 — potential BREAKDOWN SELL zone"
