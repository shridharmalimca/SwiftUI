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
        # TC/BC excluded — CPR levels removed from signal conditions
        return {
            "prev_high":  round(self.high,  2),
            "prev_low":   round(self.low,   2),
            "prev_close": round(self.close, 2),
            "H7": round(self.h7, 2),
            "H6": round(self.h6, 2),
            "H5": round(self.h5, 2),
            "H4": round(self.h4, 2),
            "H3": round(self.h3, 2),
            "PP": round(self.pp, 2),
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


def fib_levels(levels: CamarillaLevels) -> dict:
    """
    Fibonacci 50% and 61.8% golden levels between each pair of ADJACENT
    Camarilla levels only (H3-H4, H4-H5, H5-H6, H6-H7 and mirror S-side).
    These are fixed for the day (same as Camarilla levels).

    fib_50  = lower + 0.500 × (upper - lower)
    fib_618 = lower + 0.618 × (upper - lower)
    """
    pairs = [
        # Central zone (PP ↔ H3/S3)
        ("PP_H3", levels.pp, levels.h3),
        ("S3_PP", levels.s3, levels.pp),
        # Resistance side (H zones)
        ("H3_H4", levels.h3, levels.h4),
        ("H4_H5", levels.h4, levels.h5),
        ("H5_H6", levels.h5, levels.h6),
        ("H6_H7", levels.h6, levels.h7),
        # Support side (S zones)
        ("S4_S3", levels.s4, levels.s3),
        ("S5_S4", levels.s5, levels.s4),
        ("S6_S5", levels.s6, levels.s5),
        ("S7_S6", levels.s7, levels.s6),
    ]
    result = {}
    for name, lo, hi in pairs:
        rng = hi - lo
        result[name] = {
            "low":     round(lo,  2),
            "high":    round(hi,  2),
            "fib_50":  round(lo + 0.500 * rng, 2),
            "fib_618": round(lo + 0.618 * rng, 2),
        }
    return result


def fib_signal(levels: CamarillaLevels, candles: list, idx: int) -> str:
    """
    Fibonacci golden-level signal — Camarilla levels + Fibonacci golden levels.

    Touch detection:
      Candle range (low–high) intersects the level.  ±0.05% float tolerance.

    Trend structure (HH/HL for uptrend, LL/LH for downtrend):
      After a Buy/Sell signal, track swing highs/lows.  If price continues
      making HH/HL (up) or LL/LH (down) and pullback stays above/below the
      golden fib level → Buy Continue / Sell Continue.

    Consolidation:
      Only when price stays in a tight range around the level (no directional
      movement) — consecutive candles whose closes stay within a narrow band.

    Signals:
      🟢 Buy / 🔴 Sell             — first touch / rejection / follow-through
      🟢 Buy Continue / 🔴 Sell Continue — trend continuation (HH/HL or LL/LH)
      🟡 Consolidation              — sideways range, no direction
      🔴 S/R Flip Sell / 🟢 R/S Flip Buy — level role reversal
    """
    if idx < 0 or idx >= len(candles):
        return ""

    fibs  = fib_levels(levels)
    c     = candles[idx]
    close = c.get("close", 0)
    high  = c.get("high",  close)
    low   = c.get("low",   close)
    opn   = c.get("open",  close)
    vol   = c.get("volume", 0)

    # Rolling avg of ALL prior candles in the session (dynamic N)
    prior_vols = [candles[i].get("volume", 0) for i in range(idx)]
    avg_vol = sum(prior_vols) / len(prior_vols) if prior_vols else 0
    is_vol_spike = avg_vol > 0 and vol >= avg_vol * 1.5

    # Resistance / support level lists (used by proximity filter + check_levels)
    cam_res = [
        (levels.h3, "H3"), (levels.h4, "H4"), (levels.h5, "H5"),
        (levels.h6, "H6"), (levels.h7, "H7"),
    ]
    cam_sup = [
        (levels.s3, "S3"), (levels.s4, "S4"), (levels.s5, "S5"),
        (levels.s6, "S6"), (levels.s7, "S7"),
    ]
    pp_price = levels.pp

    # ── PP Chop Zone detector ─────────────────────────────────────────
    # If price has crossed PP 3+ times in last 10 candles and the range
    # is tight (<0.3%), we're in a chop zone → suppress directional signals.
    def _pp_chop_zone() -> bool:
        if idx < 3:
            return False
        lookback = min(idx, 10)
        crossings = 0
        closes = []
        for i in range(idx - lookback, idx + 1):
            closes.append(candles[i].get("close", 0))
        for i in range(1, len(closes)):
            if (closes[i - 1] < pp_price and closes[i] > pp_price) or \
               (closes[i - 1] > pp_price and closes[i] < pp_price):
                crossings += 1
        if crossings < 3:
            return False
        price_range = max(closes) - min(closes)
        return price_range < close * 0.003  # tight range = chop

    # ── Continue reversal check ───────────────────────────────────────
    # If last 2 candles both closed against the Continue direction,
    # the trend has reversed — don't issue Continue.
    def _continue_reversed(direction: str) -> bool:
        if idx < 2:
            return False
        c1 = candles[idx - 2]
        c2 = candles[idx - 1]
        if direction == "buy":
            # Both red (close < open) = reversal against Buy
            return c1["close"] < c1["open"] and c2["close"] < c2["open"]
        else:
            # Both green (close > open) = reversal against Sell
            return c1["close"] > c1["open"] and c2["close"] > c2["open"]

    def _safe_continue(signal: str) -> str:
        """Return Continue signal only if not in chop zone, not reversed, and not conflicting with level_signal."""
        if _pp_chop_zone():
            return "\U0001f7e1 Consolidation"
        direction = "buy" if "Buy" in signal else "sell"
        if _continue_reversed(direction):
            return _fallback_continue()
        if _level_signal_conflicts(signal):
            return _fallback_continue()
        return signal

    def _fallback_continue() -> str:
        """Return Continue in the prior direction, or '' if no direction yet."""
        prior = find_prior_signal_direction(0)
        if prior == "buy":
            return "\U0001f7e2 Buy Continue"
        if prior == "sell":
            return "\U0001f534 Sell Continue"
        return ""

    def _level_signal_conflicts(signal: str) -> bool:
        """Return True if the candle's level_signal contradicts the fib signal.
        False BO (SELL) contradicts Buy; False BD (BUY) contradicts Sell.
        Sell Rej contradicts Buy; Buy Rej contradicts Sell.
        Rej Fail(SELL) contradicts Buy; Rej Fail(BUY) contradicts Sell.
        """
        ls = c.get("level_signal", "")
        if not ls:
            return False
        is_buy = "Buy" in signal and "Sell" not in signal
        is_sell = "Sell" in signal
        if is_buy:
            if "False BO" in ls and "SELL" in ls:
                return True
            if "Sell Rej" in ls:
                return True
            if "Rej Fail" in ls and "SELL" in ls:
                return True
            if "Breakdown" in ls:
                return True
        if is_sell:
            if "False BD" in ls and "BUY" in ls:
                return True
            if "Buy Rej" in ls:
                return True
            if "Rej Fail" in ls and "BUY" in ls:
                return True
            if "Breakout" in ls:
                return True
        return False

    def _exhaustion_candle() -> bool:
        """Return True if entry candle has body > 60% of range (exhaustion, not rejection)."""
        rng = high - low
        if rng <= 0:
            return False
        body = abs(close - opn)
        return (body / rng) > 0.60

    def _counter_momentum(signal: str) -> bool:
        """Return True if last 3 candles moved > 30 pts against the signal direction.
        Buy after a 30+ pt drop = catching falling knife. Sell after 30+ pt rise = fighting momentum.
        """
        if idx < 3:
            return False
        mom = close - candles[idx - 3].get("close", close)
        is_buy = "Buy" in signal and "Sell" not in signal
        is_sell = "Sell" in signal
        if is_buy and mom < -30:
            return True
        if is_sell and mom > 30:
            return True
        return False

    def _pend(signal: str) -> str:
        """Return a fresh Buy/Sell signal immediately (no confirmation needed).
        Still applies quality filters: proximity, level conflict, exhaustion,
        and counter-momentum.
        """
        if _level_signal_conflicts(signal):
            return _fallback_continue()
        if _near_opposing_level(signal):
            return _fallback_continue()
        if _exhaustion_candle():
            return _fallback_continue()
        if _counter_momentum(signal):
            return _fallback_continue()
        return signal

    def _near_opposing_level(signal: str) -> bool:
        """Return True if price is too close to an opposing Camarilla level.
        Buy near resistance → suppress.  Sell near support → suppress.
        Only checks major levels (H3-H7, S3-S7, PP) — fib sub-levels are
        intermediate targets, not hard barriers.
        'Too close' = within 0.3% of the nearest opposing major level.
        """
        proximity = close * 0.003  # 0.3%

        # Major Camarilla resistance and support prices only
        res_prices = [p for p, lbl in cam_res]
        sup_prices = [p for p, lbl in cam_sup]
        # PP: dynamic role
        if close < pp_price:
            res_prices.append(pp_price)
        else:
            sup_prices.append(pp_price)

        if "Buy" in signal and "Sell" not in signal:
            # Check nearest resistance ABOVE close
            above = [r for r in res_prices if r > close]
            if above and (min(above) - close) < proximity:
                return True
        elif "Sell" in signal:
            # Check nearest support BELOW close
            below = [s for s in sup_prices if s < close]
            if below and (close - max(below)) < proximity:
                return True
        return False

    # Minor tolerance for range intersection (0.05% to catch floating-point gaps)
    _TOL = close * 0.0005

    def touches(fib_price: float) -> bool:
        """Candle range (low–high) intersects the fib level."""
        return (low - _TOL) <= fib_price <= (high + _TOL)

    def consol_count(fib_price: float) -> int:
        """Count consecutive prior candles whose range intersected this fib level."""
        count = 0
        for i in range(idx - 1, -1, -1):
            pc    = candles[i]
            pc_lo = pc.get("low",  pc.get("close", 0))
            pc_hi = pc.get("high", pc.get("close", 0))
            tol   = pc.get("close", fib_price) * 0.0005
            if (pc_lo - tol) <= fib_price <= (pc_hi + tol):
                count += 1
            else:
                break
        return count

    def is_sideways(fib_price: float, n: int) -> bool:
        """
        True consolidation = price staying in a tight range around the level
        with no directional drift.
        Checks: closes within narrow band AND no consistent slope.
        """
        if n < 2 or idx + 1 < n:
            return False
        closes = [candles[idx - i].get("close", 0) for i in range(n)]
        if not closes:
            return False
        band = close * 0.003  # 0.3% band
        mn, mx = min(closes), max(closes)
        if (mx - mn) > band:
            return False
        # Check slope: allow up to 1 counter-trend candle
        ups = sum(1 for i in range(len(closes) - 1) if closes[i] > closes[i + 1])
        downs = sum(1 for i in range(len(closes) - 1) if closes[i] < closes[i + 1])
        total = ups + downs
        # Directional if >= 60% same direction (tolerates 1-2 counter candles)
        if total > 0 and (ups / total >= 0.6 or downs / total >= 0.6):
            return False  # directional bias present
        return True

    def detect_trend_continuation(lvl_price: float, direction: str) -> str:
        """
        After a prior Buy/Sell, check if price is continuing the trend:
          - Buy Continue: making higher highs/lows, pullback stays above level
          - Sell Continue: making lower lows/highs, pullback stays below level
        Compares first-half vs second-half of recent candles for HH/HL or LL/LH.
        """
        if idx < 2:
            return ""

        lookback = min(idx, 10)
        recent_candles = [candles[idx - lookback + i] for i in range(lookback + 1)]

        highs = [rc.get("high", 0) for rc in recent_candles]
        lows  = [rc.get("low",  0) for rc in recent_candles]

        mid = len(highs) // 2
        if mid < 1:
            return ""

        first_highs  = highs[:mid]
        second_highs = highs[mid:]
        first_lows   = lows[:mid]
        second_lows  = lows[mid:]

        if direction == "buy":
            hh = max(second_highs) >= max(first_highs)
            hl = min(second_lows) >= min(first_lows)
            pullback_shallow = min(second_lows) > lvl_price
            if (hh or hl) and pullback_shallow:
                return "\U0001f7e2 Buy Continue"

        if direction == "sell":
            ll = min(second_lows) <= min(first_lows)
            lh = max(second_highs) <= max(first_highs)
            pullback_shallow = max(second_highs) < lvl_price
            if (ll or lh) and pullback_shallow:
                return "\U0001f534 Sell Continue"

        return ""

    def detect_sr_flip(fib_price: float) -> str:
        """
        S/R Flip: price was on one side, crossed through, comes back to retest
        and gets rejected.
        Cooldown: skip if a Flip was already signaled near this level within 3 candles.
        Minimum separation: away candle must be meaningfully away from the level.
        """
        if idx < 2:
            return ""
        # Cooldown: check if a recent Flip already fired near this price
        for i in range(idx - 1, max(idx - 3, -1), -1):
            fs = candles[i].get("fib_signal", "")
            if "Flip" in fs:
                pc = candles[i].get("close", 0)
                if abs(pc - fib_price) < fib_price * 0.003:
                    return ""
        away_idx = -1
        for i in range(idx - 1, -1, -1):
            pc    = candles[i]
            pc_lo = pc.get("low",  pc.get("close", 0))
            pc_hi = pc.get("high", pc.get("close", 0))
            tol   = pc.get("close", fib_price) * 0.0005
            if not ((pc_lo - tol) <= fib_price <= (pc_hi + tol)):
                away_idx = i
                break
        if away_idx < 0:
            return ""
        away_close = candles[away_idx].get("close", 0)
        # Require meaningful separation (0.15%) from level
        min_sep = fib_price * 0.0015
        if abs(away_close - fib_price) < min_sep:
            return ""
        if away_close > fib_price and close < fib_price and high >= fib_price - _TOL:
            return "\U0001f534 S/R Flip Sell"
        if away_close < fib_price and close > fib_price and low <= fib_price + _TOL:
            return "\U0001f7e2 R/S Flip Buy"
        return ""

    def find_prior_signal_direction(lvl_price: float) -> str:
        """
        Walk backwards to find the most recent Buy/Sell fib_signal on any
        candle near this level.  Returns 'buy', 'sell', or ''.
        """
        for i in range(idx - 1, max(idx - 15, -1), -1):
            fs = candles[i].get("fib_signal", "")
            if not fs:
                continue
            if "Buy" in fs and "Sell" not in fs:
                return "buy"
            if "Sell" in fs and "Buy" not in fs:
                return "sell"
        return ""

    # Build list of ALL price levels to check
    check_levels = []  # (price, is_resistance, label)

    for price, lbl in cam_res:
        check_levels.append((price, True, lbl))
    for price, lbl in cam_sup:
        check_levels.append((price, False, lbl))

    # PP: dynamic role — resistance when price below, support when price above
    pp_is_res = close < pp_price
    check_levels.append((pp_price, pp_is_res, "PP"))

    for zone_name, zone_data in fibs.items():
        # PP_H3 = resistance (above PP), S3_PP/S* = support, H* = resistance
        is_res = zone_name.startswith("H") or zone_name.startswith("PP_H")
        check_levels.append((zone_data["fib_50"],  is_res, zone_name + " 50%"))
        check_levels.append((zone_data["fib_618"], is_res, zone_name + " 61.8%"))

    def _wick_reversal(lvl_price: float, is_res: bool) -> str:
        """Detect exact reversal candle via wick rejection at a level.
        Conditions (all must be true on the SAME candle):
          1. Candle high/low touches the level (already checked by caller)
          2. Wick into the level is > 40% of candle range
          3. Close is on the rejection side (opposite side of the level)
        Returns immediate Buy/Sell signal (no pending confirmation needed
        because the wick itself IS the confirmation).
        """
        if idx < 2:
            return ""  # need context, skip first 2 candles
        candle_range = high - low
        if candle_range <= 0:
            return ""

        if is_res:
            # Resistance: high poked into/above level, should close below
            upper_wick = high - max(opn, close)
            wick_pct = upper_wick / candle_range
            if wick_pct < 0.40:
                return ""
            # Close must be below the level (rejected)
            if close >= lvl_price:
                return ""
            # Must be bearish close (close < open) or very small body (doji)
            body_pct = abs(close - opn) / candle_range
            if close > opn and body_pct > 0.25:
                return ""  # solid green body = not a rejection
            return "\U0001f534 Sell"
        else:
            # Support: low poked into/below level, should close above
            lower_wick = min(opn, close) - low
            wick_pct = lower_wick / candle_range
            if wick_pct < 0.40:
                return ""
            if close <= lvl_price:
                return ""
            body_pct = abs(close - opn) / candle_range
            if close < opn and body_pct > 0.25:
                return ""  # solid red body = not a rejection
            return "\U0001f7e2 Buy"

    def has_follow_through(lvl_price: float, direction: str) -> bool:
        """Previous candle broke through + current confirms."""
        if idx < 1:
            return False
        prev = candles[idx - 1]
        prev_close = prev.get("close", 0)
        prev_hi    = prev.get("high", prev_close)
        prev_lo    = prev.get("low",  prev_close)
        tol        = prev_close * 0.0005
        if not ((prev_lo - tol) <= lvl_price <= (prev_hi + tol)):
            return False
        if direction == "up":
            return prev_close > lvl_price and close > lvl_price
        else:
            return prev_close < lvl_price and close < lvl_price

    for lvl_price, is_res, lvl_label in check_levels:
        if not touches(lvl_price):
            continue

        # S/R flip check first (highest priority) — only on major levels (not fib sub-levels)
        if "%" not in lvl_label:
            flip = detect_sr_flip(lvl_price)
            if flip:
                return flip

        # Wick rejection reversal — exact reversal candle at level
        # High priority: detects the precise candle where price rejects
        # Note: counter-momentum is NOT checked here because price must move
        # toward a level to produce a wick rejection (the rejection IS the reversal).
        wick_rev = _wick_reversal(lvl_price, is_res)
        if wick_rev:
            if not _pp_chop_zone() and not _level_signal_conflicts(wick_rev) and not _exhaustion_candle():
                return wick_rev

        # If there's an active trend and price is moving through this level
        # in the same direction → Continue (applies to all levels incl fib 50/618)
        prior_dir = find_prior_signal_direction(lvl_price)
        if prior_dir == "buy" and close > lvl_price:
            result = _safe_continue("\U0001f7e2 Buy Continue")
            if result:
                return result
        if prior_dir == "sell" and close < lvl_price:
            result = _safe_continue("\U0001f534 Sell Continue")
            if result:
                return result

        # Is price closing on the "breakout" side (through the level)?
        is_break = (is_res and close > lvl_price) or (not is_res and close < lvl_price)

        if is_break:
            # Breakout/breakdown — no active trend matched above, require follow-through
            direction = "up" if close > lvl_price else "down"
            if has_follow_through(lvl_price, direction):
                # In chop zone, suppress fresh Buy/Sell → Consolidation
                if _pp_chop_zone():
                    return "\U0001f7e1 Consolidation"
                sig = "\U0001f7e2 Buy" if close > lvl_price else "\U0001f534 Sell"
                return _pend(sig)
            consol = consol_count(lvl_price)
            if consol > 0 and is_vol_spike:
                result = _safe_continue("\U0001f7e2 Buy Continue" if close > lvl_price else "\U0001f534 Sell Continue")
                if result:
                    return result
            continue  # try other levels before falling to continuation fallback
        else:
            # Rejection side — price touched level, closed on expected side
            # Failed breakout/breakdown check
            if idx >= 1:
                prev_close = candles[idx - 1].get("close", 0)
                if is_res and prev_close > lvl_price and close <= lvl_price:
                    if _pp_chop_zone():
                        return "\U0001f7e1 Consolidation"
                    return _pend("\U0001f534 Sell")
                if not is_res and prev_close < lvl_price and close >= lvl_price:
                    if _pp_chop_zone():
                        return "\U0001f7e1 Consolidation"
                    return _pend("\U0001f7e2 Buy")

            consol = consol_count(lvl_price)
            if consol > 0:
                # Check prior signal direction — continuation vs consolidation
                prior_dir = find_prior_signal_direction(lvl_price)
                if prior_dir:
                    cont = detect_trend_continuation(lvl_price, prior_dir)
                    if cont:
                        result = _safe_continue(cont)
                        if result:
                            return result
                # No trend structure or no prior signal — check if truly sideways
                if is_sideways(lvl_price, consol + 1):
                    return "\U0001f7e1 Consolidation"
                # Consol candles present but price drifting in a direction
                if close > lvl_price:
                    result = _safe_continue("\U0001f7e2 Buy Continue")
                    if result:
                        return result
                else:
                    result = _safe_continue("\U0001f534 Sell Continue")
                    if result:
                        return result
            else:
                # First touch (no consolidation) — check for trend continuation
                prior_dir = find_prior_signal_direction(lvl_price)
                if prior_dir:
                    cont = detect_trend_continuation(lvl_price, prior_dir)
                    if cont:
                        result = _safe_continue(cont)
                        if result:
                            return result
                if _pp_chop_zone():
                    return "\U0001f7e1 Consolidation"
                return _pend("\U0001f534 Sell") if is_res else _pend("\U0001f7e2 Buy")

    # No level touched (or breakout without follow-through on all levels).
    # Once a direction is established, persist it as Continue until reversed.
    # Buy → Buy Continue → ... → Sell → Sell Continue → ... → Buy
    prior_dir = find_prior_signal_direction(0)
    if prior_dir == "buy":
        return "\U0001f7e2 Buy Continue"
    if prior_dir == "sell":
        return "\U0001f534 Sell Continue"

    return ""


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
