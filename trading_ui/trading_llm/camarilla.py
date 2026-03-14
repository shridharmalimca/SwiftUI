"""
Camarilla Pivot Point Calculator (Pine Script standard)

Formulae (H1-H4 / S1-S4 — standard linear):
  H1 = C + (H - L) × 1.1 / 12
  H2 = C + (H - L) × 1.1 / 6
  H3 = C + (H - L) × 1.1 / 4   ← key resistance (reversal zone)
  H4 = C + (H - L) × 1.1 / 2   ← breakout resistance
  H5 = (H / L) × C              ← ratio-based (Pine Script exact)
  H6 = H5 + 1.168 × (H5 - H4)  ← extended beyond H5
  H7 = H6 + 1.168 × (H6 - H5)  ← extreme extended

  S1 = C - (H - L) × 1.1 / 12
  S2 = C - (H - L) × 1.1 / 6
  S3 = C - (H - L) × 1.1 / 4   ← key support (reversal zone)
  S4 = C - (H - L) × 1.1 / 2   ← breakout support
  S5 = 2 × C - H5               ← mirror of H5 around close
  S6 = C - (H6 - C)             ← mirror of H6 around close
  S7 = C - (H7 - C)             ← mirror of H7 around close

  PP = (H + L + C) / 3          ← Classic pivot
  BC = (H + L) / 2              ← CPR bottom
  TC = PP - BC + PP             ← CPR top

  Where H, L, C = previous day's High, Low, Close.
"""

from dataclasses import dataclass, field


@dataclass
class CamarillaLevels:
    high: float
    low: float
    close: float
    # Core levels (H1-H4 / S1-S4)
    h1: float = 0.0
    h2: float = 0.0
    h3: float = 0.0
    h4: float = 0.0
    h5: float = 0.0
    h6: float = 0.0
    h7: float = 0.0
    s1: float = 0.0
    s2: float = 0.0
    s3: float = 0.0
    s4: float = 0.0
    s5: float = 0.0
    s6: float = 0.0
    s7: float = 0.0
    # Classic Pivot + CPR
    pp: float = 0.0
    bc: float = 0.0
    tc: float = 0.0

    # Aliases for backward-compat (R1-R4 = H1-H4, S1-S4 same)
    @property
    def r1(self): return self.h1
    @property
    def r2(self): return self.h2
    @property
    def r3(self): return self.h3
    @property
    def r4(self): return self.h4
    @property
    def r5(self): return self.h5

    def as_dict(self) -> dict:
        # H1/H2/S1/S2 excluded — too close to central PP zone, no signal value
        return {
            "prev_high":  round(self.high,  2),
            "prev_low":   round(self.low,   2),
            "prev_close": round(self.close, 2),
            "H7": round(self.h7, 2),
            "H6": round(self.h6, 2),
            "H5": round(self.h5, 2),
            "H4": round(self.h4, 2),
            "H3": round(self.h3, 2),
            "TC": round(self.tc, 2),
            "PP": round(self.pp, 2),
            "BC": round(self.bc, 2),
            "S3": round(self.s3, 2),
            "S4": round(self.s4, 2),
            "S5": round(self.s5, 2),
            "S6": round(self.s6, 2),
            "S7": round(self.s7, 2),
        }


def calculate(high: float, low: float, close: float) -> CamarillaLevels:
    """Calculate all Camarilla pivot levels from previous day OHLC (Pine Script standard)."""
    rng = high - low
    c, h, lo = close, high, low

    # H1-H4 / S1-S4 (standard linear)
    h1 = round(c + rng * 1.1 / 12, 2)
    h2 = round(c + rng * 1.1 / 6,  2)
    h3 = round(c + rng * 1.1 / 4,  2)
    h4 = round(c + rng * 1.1 / 2,  2)
    s1 = round(c - rng * 1.1 / 12, 2)
    s2 = round(c - rng * 1.1 / 6,  2)
    s3 = round(c - rng * 1.1 / 4,  2)
    s4 = round(c - rng * 1.1 / 2,  2)

    # H5 = (H/L)×C  — Pine Script ratio-based
    h5 = round((h / lo) * c, 2) if lo > 0 else round(c + rng, 2)
    h6 = round(h5 + 1.168 * (h5 - h4), 2)
    h7 = round(h6 + 1.168 * (h6 - h5), 2)

    # S5 = 2×C - H5  (mirror of H5), S6/S7 mirror accordingly
    s5 = round(2 * c - h5, 2)
    s6 = round(c - (h6 - c),  2)
    s7 = round(c - (h7 - c),  2)

    # Classic Pivot + CPR
    pp = round((h + lo + c) / 3, 2)
    bc = round((h + lo) / 2, 2)
    tc = round(pp - bc + pp, 2)

    return CamarillaLevels(
        high=high, low=low, close=close,
        h1=h1, h2=h2, h3=h3, h4=h4, h5=h5, h6=h6, h7=h7,
        s1=s1, s2=s2, s3=s3, s4=s4, s5=s5, s6=s6, s7=s7,
        pp=pp, bc=bc, tc=tc,
    )


def signal_from_price(levels: CamarillaLevels, current_price: float) -> str:
    """
    Zone classification matching reference camarilla_pivot.py exactly.
    H1/H2/S1/S2 are collapsed into CENTRAL — no signal value.
    """
    p = current_price
    if   p >= levels.h7: return "ABOVE_H7"
    elif p >= levels.h6: return "H6_H7"
    elif p >= levels.h5: return "H5_H6"
    elif p >= levels.h4: return "H4_H5"
    elif p >= levels.h3: return "H3_H4"
    elif p >= levels.s3: return "CENTRAL"   # entire S3-H3 range — no H1/H2/S1/S2
    elif p >= levels.s4: return "S4_S3"
    elif p >= levels.s5: return "S5_S4"
    elif p >= levels.s6: return "S6_S5"
    elif p >= levels.s7: return "S7_S6"
    else:                return "BELOW_S7"
