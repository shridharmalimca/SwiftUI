"""
Price Action Engine — Detect Patterns at Camarilla Levels

Analyses intraday candles against Camarilla pivot levels to detect:
  - BREAKOUT / BREAKDOWN (sustained move through a level)
  - RETEST (price returns to a broken level, holds or fails)
  - FALSE_BREAKOUT / FALSE_BREAKDOWN (breaks level, reverses quickly)
  - SR_FLIP (resistance becomes support, or support becomes resistance)
  - CONSOLIDATION (price ranges near a level for several candles)
  - PULLBACK (retracement in trend before continuation)
  - TOUCH_REVERSAL (price wicks into a level but closes away — reversal signal)
  - MOMENTUM_BREAK (3-candle confirmation: prev momentum + level break + continuation)

Each detected pattern is returned as a structured label with:
  type, level_name, level_price, candle_index, confidence, description

These labels are fed to the Ollama LLM for context-aware signal generation,
and displayed in the Flutter UI for user confirmation.
"""

from dataclasses import dataclass, field, asdict
from typing import List, Optional
import indicators


@dataclass
class PriceActionLabel:
    type: str               # BREAKOUT, BREAKDOWN, RETEST, FALSE_BREAKOUT, FALSE_BREAKDOWN,
                            # SR_FLIP, CONSOLIDATION, PULLBACK, TOUCH_REVERSAL, MOMENTUM_BREAK
    level_name: str         # e.g. "S4", "H3", "VWAP"
    level_price: float      # the actual price of the level
    candle_index: int       # index in the candles list where pattern was detected
    candle_time: str        # human-readable time
    price_at_detection: float
    confidence: float       # 0.0 to 1.0
    description: str        # human-readable explanation
    direction: str = ""     # UP or DOWN (for breakout/breakdown direction)

    def to_dict(self) -> dict:
        return asdict(self)


def _candle_datetime(c: dict) -> str:
    """Return full 'YYYY-MM-DD HH:MM' from a candle dict."""
    d = c.get("date", "")
    t = c.get("time", "")
    if d and t:
        return f"{d} {t}"
    return t or d or ""


def _get_level_map(levels: dict) -> List[tuple]:
    """
    Returns sorted list of (level_name, level_price) from Camarilla levels dict.
    Ordered from highest to lowest for iteration.
    """
    keys = ["H7", "H6", "H5", "H4", "H3", "TC", "PP", "BC", "S3", "S4", "S5", "S6", "S7"]
    result = []
    for k in keys:
        if k in levels and levels[k]:
            result.append((k, levels[k]))
    return result


def _atr(candles: List[dict], period: int = 14) -> float:
    """Simple ATR (Average True Range) from candle list."""
    if len(candles) < 2:
        return 0.0
    trs = []
    for i in range(1, len(candles)):
        h = candles[i]["high"]
        l = candles[i]["low"]
        pc = candles[i - 1]["close"]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        trs.append(tr)
    if not trs:
        return 0.0
    n = min(period, len(trs))
    return sum(trs[-n:]) / n


def detect_breakouts(candles: List[dict], levels: dict,
                     atr_val: float, min_hold: int = 2) -> List[PriceActionLabel]:
    """
    Detect sustained breakouts ABOVE resistance levels or breakdowns BELOW support levels.
    A breakout/breakdown is confirmed when price closes beyond a level for `min_hold` consecutive candles.
    """
    labels = []
    level_map = _get_level_map(levels)
    buffer = atr_val * 0.1  # 10% of ATR as noise filter

    for lname, lprice in level_map:
        is_resistance = lname.startswith("H") or lname == "TC"
        is_support = lname.startswith("S") or lname == "BC"

        consec_above = 0
        consec_below = 0

        for i, c in enumerate(candles):
            close = c["close"]

            if close > lprice + buffer:
                consec_above += 1
                consec_below = 0
            elif close < lprice - buffer:
                consec_below += 1
                consec_above = 0
            else:
                consec_above = 0
                consec_below = 0

            # Breakout above resistance
            if is_resistance and consec_above == min_hold:
                conf = min(0.5 + (consec_above - min_hold) * 0.1 + (close - lprice) / atr_val * 0.3, 0.95)
                labels.append(PriceActionLabel(
                    type="BREAKOUT",
                    level_name=lname,
                    level_price=lprice,
                    candle_index=i,
                    candle_time=_candle_datetime(candles[i]),
                    price_at_detection=close,
                    confidence=round(max(0.4, conf), 2),
                    description=f"Breakout above {lname} ({lprice:.2f}) — {min_hold} consecutive closes above",
                    direction="UP",
                ))

            # Breakdown below support
            if is_support and consec_below == min_hold:
                conf = min(0.5 + (consec_below - min_hold) * 0.1 + (lprice - close) / atr_val * 0.3, 0.95)
                labels.append(PriceActionLabel(
                    type="BREAKDOWN",
                    level_name=lname,
                    level_price=lprice,
                    candle_index=i,
                    candle_time=_candle_datetime(candles[i]),
                    price_at_detection=close,
                    confidence=round(max(0.4, conf), 2),
                    description=f"Breakdown below {lname} ({lprice:.2f}) — {min_hold} consecutive closes below",
                    direction="DOWN",
                ))

    return labels


def detect_retests(candles: List[dict], breakout_labels: List[PriceActionLabel],
                   atr_val: float, max_candles_after: int = 8) -> List[PriceActionLabel]:
    """
    After a breakout/breakdown, detect if price returns to the broken level (retest).
    A retest HOLD means price touches the level and bounces in the breakout direction.
    A retest FAIL means price crosses back through the level.
    """
    labels = []
    buffer = atr_val * 0.15

    for bl in breakout_labels:
        start_idx = bl.candle_index + 1
        end_idx = min(start_idx + max_candles_after, len(candles))

        for i in range(start_idx, end_idx):
            close = candles[i]["close"]
            low = candles[i]["low"]
            high = candles[i]["high"]

            if bl.type == "BREAKOUT" and bl.direction == "UP":
                # Price dips back near the level from above
                if low <= bl.level_price + buffer:
                    if close > bl.level_price:
                        labels.append(PriceActionLabel(
                            type="RETEST",
                            level_name=bl.level_name,
                            level_price=bl.level_price,
                            candle_index=i,
                            candle_time=_candle_datetime(candles[i]),
                            price_at_detection=close,
                            confidence=round(0.6 + (close - bl.level_price) / atr_val * 0.2, 2),
                            description=f"Retest of {bl.level_name} ({bl.level_price:.2f}) — level held as support",
                            direction="UP",
                        ))
                    else:
                        labels.append(PriceActionLabel(
                            type="FALSE_BREAKOUT",
                            level_name=bl.level_name,
                            level_price=bl.level_price,
                            candle_index=i,
                            candle_time=_candle_datetime(candles[i]),
                            price_at_detection=close,
                            confidence=round(0.55 + (bl.level_price - close) / atr_val * 0.2, 2),
                            description=f"False breakout at {bl.level_name} ({bl.level_price:.2f}) — price fell back below",
                            direction="DOWN",
                        ))
                    break

            elif bl.type == "BREAKDOWN" and bl.direction == "DOWN":
                # Price rallies back near the level from below
                if high >= bl.level_price - buffer:
                    if close < bl.level_price:
                        labels.append(PriceActionLabel(
                            type="RETEST",
                            level_name=bl.level_name,
                            level_price=bl.level_price,
                            candle_index=i,
                            candle_time=_candle_datetime(candles[i]),
                            price_at_detection=close,
                            confidence=round(0.6 + (bl.level_price - close) / atr_val * 0.2, 2),
                            description=f"Retest of {bl.level_name} ({bl.level_price:.2f}) — level held as resistance",
                            direction="DOWN",
                        ))
                    else:
                        labels.append(PriceActionLabel(
                            type="FALSE_BREAKDOWN",
                            level_name=bl.level_name,
                            level_price=bl.level_price,
                            candle_index=i,
                            candle_time=_candle_datetime(candles[i]),
                            price_at_detection=close,
                            confidence=round(0.55 + (close - bl.level_price) / atr_val * 0.2, 2),
                            description=f"False breakdown at {bl.level_name} ({bl.level_price:.2f}) — price recovered above",
                            direction="UP",
                        ))
                    break

    return labels


def detect_sr_flips(retest_labels: List[PriceActionLabel]) -> List[PriceActionLabel]:
    """
    Detect S/R flips: when a retest holds, the level has flipped.
    e.g., S4 was support → broken down → retested from below → now acts as resistance = SR_FLIP.
    """
    labels = []
    for rt in retest_labels:
        if rt.type == "RETEST":
            flip_desc = ""
            if rt.direction == "UP":
                flip_desc = f"{rt.level_name} flipped: resistance → now support"
            else:
                flip_desc = f"{rt.level_name} flipped: support → now resistance"

            labels.append(PriceActionLabel(
                type="SR_FLIP",
                level_name=rt.level_name,
                level_price=rt.level_price,
                candle_index=rt.candle_index,
                candle_time=rt.candle_time,
                price_at_detection=rt.price_at_detection,
                confidence=round(min(rt.confidence + 0.1, 0.95), 2),
                description=flip_desc,
                direction=rt.direction,
            ))

    return labels


def detect_consolidation(candles: List[dict], levels: dict,
                         atr_val: float, min_bars: int = 4) -> List[PriceActionLabel]:
    """
    Detect consolidation: price ranges within a tight band near a level for several candles.
    The band is defined as ±0.3 × ATR around the level.
    """
    labels = []
    level_map = _get_level_map(levels)
    band = atr_val * 0.3

    for lname, lprice in level_map:
        consec = 0
        range_high = 0.0
        range_low = float("inf")

        for i, c in enumerate(candles):
            close = c["close"]
            if abs(close - lprice) <= band:
                consec += 1
                range_high = max(range_high, c["high"])
                range_low = min(range_low, c["low"])

                if consec == min_bars:
                    labels.append(PriceActionLabel(
                        type="CONSOLIDATION",
                        level_name=lname,
                        level_price=lprice,
                        candle_index=i,
                        candle_time=_candle_datetime(candles[i]),
                        price_at_detection=close,
                        confidence=round(0.5 + consec * 0.05, 2),
                        description=f"Consolidation near {lname} ({lprice:.2f}) — "
                                    f"{consec} bars, range {range_low:.2f}-{range_high:.2f}",
                        direction="",
                    ))
            else:
                consec = 0
                range_high = 0.0
                range_low = float("inf")

    return labels


def detect_pullbacks(candles: List[dict], atr_val: float,
                     min_trend_bars: int = 3, retrace_pct: float = 0.38) -> List[PriceActionLabel]:
    """
    Detect pullbacks within a trend:
    - Identify impulse moves (3+ consecutive directional candles)
    - When a retracement of 30-50% of the impulse occurs, label as pullback
    """
    labels = []
    if len(candles) < min_trend_bars + 2:
        return labels

    for i in range(min_trend_bars, len(candles)):
        # Check for bearish impulse before this candle
        impulse_start = i - min_trend_bars
        bearish = all(candles[j]["close"] < candles[j]["open"] for j in range(impulse_start, i))
        bullish = all(candles[j]["close"] > candles[j]["open"] for j in range(impulse_start, i))

        if not bearish and not bullish:
            continue

        if bearish:
            impulse_high = max(candles[j]["high"] for j in range(impulse_start, i))
            impulse_low = min(candles[j]["low"] for j in range(impulse_start, i))
            impulse_range = impulse_high - impulse_low
            if impulse_range < atr_val * 0.5:
                continue

            # Check if current candle is a pullback (bullish candle in bearish trend)
            c = candles[i]
            if c["close"] > c["open"]:
                retrace = c["high"] - impulse_low
                if retrace_pct * 0.8 * impulse_range <= retrace <= retrace_pct * 1.5 * impulse_range:
                    labels.append(PriceActionLabel(
                        type="PULLBACK",
                        level_name=f"IMPULSE_LOW",
                        level_price=round(impulse_low, 2),
                        candle_index=i,
                        candle_time=_candle_datetime(c),
                        price_at_detection=c["close"],
                        confidence=round(0.55 + retrace / impulse_range * 0.2, 2),
                        description=f"Pullback in bearish trend — "
                                    f"retraced {retrace:.0f} of {impulse_range:.0f} pts "
                                    f"({retrace/impulse_range*100:.0f}%)",
                        direction="BEAR_PULLBACK",
                    ))

        if bullish:
            impulse_high = max(candles[j]["high"] for j in range(impulse_start, i))
            impulse_low = min(candles[j]["low"] for j in range(impulse_start, i))
            impulse_range = impulse_high - impulse_low
            if impulse_range < atr_val * 0.5:
                continue

            c = candles[i]
            if c["close"] < c["open"]:
                retrace = impulse_high - c["low"]
                if retrace_pct * 0.8 * impulse_range <= retrace <= retrace_pct * 1.5 * impulse_range:
                    labels.append(PriceActionLabel(
                        type="PULLBACK",
                        level_name=f"IMPULSE_HIGH",
                        level_price=round(impulse_high, 2),
                        candle_index=i,
                        candle_time=_candle_datetime(c),
                        price_at_detection=c["close"],
                        confidence=round(0.55 + retrace / impulse_range * 0.2, 2),
                        description=f"Pullback in bullish trend — "
                                    f"retraced {retrace:.0f} of {impulse_range:.0f} pts "
                                    f"({retrace/impulse_range*100:.0f}%)",
                        direction="BULL_PULLBACK",
                    ))

    return labels


def detect_touch_reversals(candles: List[dict], levels: dict,
                           atr_val: float) -> List[PriceActionLabel]:
    """
    Detect candles where price WICKS INTO a Camarilla level but CLOSES AWAY.

    Resistance touch-reverse: candle high reaches/exceeds H-level, but close is below it.
    Support touch-reverse: candle low reaches/dips below S-level, but close is above it.

    Stronger signal when:
      - Wick is long relative to body (rejection wick)
      - Close is far from the touched level
      - Next candle confirms the reversal direction
    """
    labels = []
    level_map = _get_level_map(levels)
    touch_buffer = atr_val * 0.05  # tight touch zone

    for lname, lprice in level_map:
        is_resistance = lname.startswith("H") or lname == "TC"
        is_support = lname.startswith("S") or lname == "BC"

        for i, c in enumerate(candles):
            high = c["high"]
            low = c["low"]
            open_ = c["open"]
            close = c["close"]
            body = abs(close - open_)
            candle_range = high - low
            if candle_range == 0:
                continue

            # --- Resistance touch & reverse DOWN ---
            if is_resistance and high >= lprice - touch_buffer and close < lprice:
                upper_wick = high - max(open_, close)
                # Wick must be meaningful (at least 30% of candle range)
                if upper_wick < candle_range * 0.25:
                    continue
                # Rejection strength: how far close is below the level
                rejection = lprice - close
                wick_ratio = upper_wick / candle_range

                # Check next candle for confirmation
                confirmed = False
                if i + 1 < len(candles):
                    nc = candles[i + 1]
                    if nc["close"] < close:
                        confirmed = True

                conf = 0.45 + wick_ratio * 0.25 + (rejection / atr_val) * 0.15
                if confirmed:
                    conf += 0.1
                conf = round(min(max(conf, 0.4), 0.95), 2)

                labels.append(PriceActionLabel(
                    type="TOUCH_REVERSAL",
                    level_name=lname,
                    level_price=lprice,
                    candle_index=i,
                    candle_time=_candle_datetime(c),
                    price_at_detection=close,
                    confidence=conf,
                    description=(
                        f"Touch & reverse at {lname} ({lprice:.2f}) — "
                        f"high {high:.2f} wicked into resistance, "
                        f"closed {rejection:.1f}pts below"
                        f"{' ✓ confirmed' if confirmed else ''}"
                    ),
                    direction="DOWN",
                ))

            # --- Support touch & reverse UP ---
            if is_support and low <= lprice + touch_buffer and close > lprice:
                lower_wick = min(open_, close) - low
                if lower_wick < candle_range * 0.25:
                    continue
                rejection = close - lprice
                wick_ratio = lower_wick / candle_range

                confirmed = False
                if i + 1 < len(candles):
                    nc = candles[i + 1]
                    if nc["close"] > close:
                        confirmed = True

                conf = 0.45 + wick_ratio * 0.25 + (rejection / atr_val) * 0.15
                if confirmed:
                    conf += 0.1
                conf = round(min(max(conf, 0.4), 0.95), 2)

                labels.append(PriceActionLabel(
                    type="TOUCH_REVERSAL",
                    level_name=lname,
                    level_price=lprice,
                    candle_index=i,
                    candle_time=_candle_datetime(c),
                    price_at_detection=close,
                    confidence=conf,
                    description=(
                        f"Touch & reverse at {lname} ({lprice:.2f}) — "
                        f"low {low:.2f} wicked into support, "
                        f"closed {rejection:.1f}pts above"
                        f"{' ✓ confirmed' if confirmed else ''}"
                    ),
                    direction="UP",
                ))

    return labels


def detect_momentum_breaks(candles: List[dict], levels: dict,
                           atr_val: float) -> List[PriceActionLabel]:
    """
    Detect high-probability momentum continuation at Camarilla levels.

    SELL signal: prev candle bearish + current closes below S-level + next candle continues down.
    BUY signal:  prev candle bullish + current closes above H-level + next candle continues up.

    Signal triggers on the confirming (3rd) candle close.
    Confidence based on candle body sizes, distance from level, and consistency.
    """
    labels = []
    level_map = _get_level_map(levels)
    buffer = atr_val * 0.05
    # Track which levels have already triggered to avoid repetition
    triggered_sell = set()  # level names already triggered as SELL
    triggered_buy = set()   # level names already triggered as BUY

    for lname, lprice in level_map:
        is_resistance = lname.startswith("H") or lname == "TC"
        is_support = lname.startswith("S") or lname == "BC"

        for i in range(2, len(candles)):
            prev = candles[i - 2]
            brk  = candles[i - 1]  # the candle that breaks the level
            conf = candles[i]      # confirming candle

            prev_body = prev["close"] - prev["open"]
            brk_body  = brk["close"] - brk["open"]
            conf_body = conf["close"] - conf["open"]
            prev_bearish = prev["close"] < prev["open"]
            prev_bullish = prev["close"] > prev["open"]
            brk_bearish  = brk["close"] < brk["open"]
            brk_bullish  = brk["close"] > brk["open"]

            # ── SELL: bearish momentum through support ──
            if is_support and lname not in triggered_sell and prev_bearish and brk["close"] < lprice - buffer:
                # Confirming candle must continue lower
                if conf["close"] < brk["close"] and conf["close"] < conf["open"]:
                    dist_from_level = lprice - conf["close"]
                    score = 0.65
                    # Bigger body on break candle → more conviction
                    if abs(brk_body) > atr_val * 0.3:
                        score += 0.05
                    # Bigger body on confirming candle
                    if abs(conf_body) > atr_val * 0.25:
                        score += 0.05
                    # Larger distance from level
                    if dist_from_level > atr_val * 0.3:
                        score += 0.05
                    # Previous candle also had strong body
                    if abs(prev_body) > atr_val * 0.25:
                        score += 0.05
                    # All 3 candles closing progressively lower
                    if conf["close"] < brk["close"] < prev["close"]:
                        score += 0.05
                    score = round(min(max(score, 0.6), 0.95), 2)

                    pct_from_level = abs(dist_from_level / lprice) * 100

                    labels.append(PriceActionLabel(
                        type="MOMENTUM_BREAK",
                        level_name=lname,
                        level_price=lprice,
                        candle_index=i,
                        candle_time=_candle_datetime(conf),
                        price_at_detection=conf["close"],
                        confidence=score,
                        description=(
                            f"SELL — 3-candle bearish momentum through {lname} ({lprice:.2f}): "
                            f"prev bearish → broke below → confirmed. "
                            f"Price {dist_from_level:.1f}pts ({pct_from_level:.2f}%) below level"
                        ),
                        direction="DOWN",
                    ))
                    triggered_sell.add(lname)

            # ── BUY: bullish momentum through resistance ──
            if is_resistance and lname not in triggered_buy and prev_bullish and brk["close"] > lprice + buffer:
                if conf["close"] > brk["close"] and conf["close"] > conf["open"]:
                    dist_from_level = conf["close"] - lprice
                    score = 0.65
                    if abs(brk_body) > atr_val * 0.3:
                        score += 0.05
                    if abs(conf_body) > atr_val * 0.25:
                        score += 0.05
                    if dist_from_level > atr_val * 0.3:
                        score += 0.05
                    if abs(prev_body) > atr_val * 0.25:
                        score += 0.05
                    if conf["close"] > brk["close"] > prev["close"]:
                        score += 0.05
                    score = round(min(max(score, 0.6), 0.95), 2)

                    pct_from_level = abs(dist_from_level / lprice) * 100

                    labels.append(PriceActionLabel(
                        type="MOMENTUM_BREAK",
                        level_name=lname,
                        level_price=lprice,
                        candle_index=i,
                        candle_time=_candle_datetime(conf),
                        price_at_detection=conf["close"],
                        confidence=score,
                        description=(
                            f"BUY — 3-candle bullish momentum through {lname} ({lprice:.2f}): "
                            f"prev bullish → broke above → confirmed. "
                            f"Price {dist_from_level:.1f}pts ({pct_from_level:.2f}%) above level"
                        ),
                        direction="UP",
                    ))
                    triggered_buy.add(lname)

    return labels


def compute_zone_stats(candles: List[dict], levels: dict,
                       atr_val: float) -> dict:
    """
    Calculate historical statistics per Camarilla zone:
    - How many times price touched each level
    - Continuation rate vs reversal rate
    - Average move after touching the level
    """
    level_map = _get_level_map(levels)
    buffer = atr_val * 0.15
    stats = {}

    for lname, lprice in level_map:
        touches = 0
        continuations = 0
        reversals = 0
        moves_after = []

        for i, c in enumerate(candles):
            # Price touches the level
            if c["low"] <= lprice + buffer and c["high"] >= lprice - buffer:
                touches += 1
                # Check next candle for direction
                if i + 1 < len(candles):
                    next_close = candles[i + 1]["close"]
                    move = next_close - c["close"]
                    moves_after.append(move)

                    # If level is resistance, continuation = price goes up, reversal = drops
                    if lname.startswith("H") or lname == "TC":
                        if next_close > lprice:
                            continuations += 1
                        else:
                            reversals += 1
                    else:
                        if next_close < lprice:
                            continuations += 1
                        else:
                            reversals += 1

        if touches > 0:
            avg_move = sum(moves_after) / len(moves_after) if moves_after else 0
            stats[lname] = {
                "level_price": lprice,
                "touches": touches,
                "continuations": continuations,
                "reversals": reversals,
                "continuation_rate": round(continuations / touches * 100, 1) if touches else 0,
                "avg_move_after": round(avg_move, 2),
            }

    return stats


# ── Main Analysis Function ──────────────────────────────────────────────────

def analyse(candles: List[dict], levels: dict,
            vwap_values: Optional[List[float]] = None) -> dict:
    """
    Run full price action analysis on a set of candles + Camarilla levels.

    Returns:
        {
            "labels": [PriceActionLabel, ...],
            "zone_stats": {...},
            "vwap": <current VWAP value>,
            "atr": <ATR value>,
            "summary": "<human-readable summary>"
        }
    """
    atr_val = _atr(candles)
    if atr_val == 0:
        atr_val = 20.0  # fallback for thin data

    # Add VWAP as a level if provided
    augmented_levels = dict(levels)
    if vwap_values and len(vwap_values) == len(candles):
        current_vwap = vwap_values[-1]
        augmented_levels["VWAP"] = current_vwap

    # Detect patterns
    breakouts = detect_breakouts(candles, augmented_levels, atr_val)
    retests = detect_retests(candles, breakouts, atr_val)
    sr_flips = detect_sr_flips(retests)
    consolidations = detect_consolidation(candles, augmented_levels, atr_val)
    pullbacks = detect_pullbacks(candles, atr_val)
    touch_reversals = detect_touch_reversals(candles, augmented_levels, atr_val)
    momentum_breaks = detect_momentum_breaks(candles, augmented_levels, atr_val)

    all_labels = breakouts + retests + sr_flips + consolidations + pullbacks + touch_reversals + momentum_breaks
    # Sort by candle index (chronological)
    all_labels.sort(key=lambda l: l.candle_index)

    # Zone stats
    zone_stats = compute_zone_stats(candles, levels, atr_val)

    # Summary
    summary_parts = []
    n_breakouts = sum(1 for l in all_labels if l.type in ("BREAKOUT", "BREAKDOWN"))
    n_retests = sum(1 for l in all_labels if l.type == "RETEST")
    n_false = sum(1 for l in all_labels if l.type in ("FALSE_BREAKOUT", "FALSE_BREAKDOWN"))
    n_flips = sum(1 for l in all_labels if l.type == "SR_FLIP")
    n_consol = sum(1 for l in all_labels if l.type == "CONSOLIDATION")
    n_pullbacks = sum(1 for l in all_labels if l.type == "PULLBACK")
    n_touch_rev = sum(1 for l in all_labels if l.type == "TOUCH_REVERSAL")
    n_momentum = sum(1 for l in all_labels if l.type == "MOMENTUM_BREAK")

    if n_breakouts:
        summary_parts.append(f"{n_breakouts} breakout/breakdown(s)")
    if n_retests:
        summary_parts.append(f"{n_retests} retest(s)")
    if n_false:
        summary_parts.append(f"{n_false} false breakout(s)")
    if n_flips:
        summary_parts.append(f"{n_flips} S/R flip(s)")
    if n_consol:
        summary_parts.append(f"{n_consol} consolidation(s)")
    if n_pullbacks:
        summary_parts.append(f"{n_pullbacks} pullback(s)")
    if n_touch_rev:
        summary_parts.append(f"{n_touch_rev} touch reversal(s)")
    if n_momentum:
        summary_parts.append(f"{n_momentum} momentum break(s)")

    summary = f"Detected {len(all_labels)} patterns: " + ", ".join(summary_parts) if summary_parts else "No significant patterns detected"

    return {
        "labels": [l.to_dict() for l in all_labels],
        "zone_stats": zone_stats,
        "vwap": vwap_values[-1] if vwap_values else 0,
        "atr": round(atr_val, 2),
        "summary": summary,
    }
