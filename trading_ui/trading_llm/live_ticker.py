"""
Live Tick Engine — WebSocket candle builder + Camarilla signal on candle close

Flow:
  1. Subscribe to Kite WebSocket tick feed for NIFTY future
  2. Aggregate ticks into configurable candles (default 15-min)
  3. On every candle CLOSE → evaluate Camarilla zone + signal
  4. Print live tabular output with timestamp, OHLCV, zone, signal, reason

Usage:
  python3 live_ticker.py                        # NIFTY 15-min candles
  python3 live_ticker.py --symbol BANKNIFTY --interval 5
  python3 live_ticker.py --symbol NIFTY --interval 1
"""

import argparse
import datetime
import sys
import threading
import time

from kiteconnect import KiteTicker

import camarilla
import config
from kite_auth import get_access_token
from kite_data import get_kite_client, get_near_month_futures, get_prev_day_ohlc

# ── ANSI colours ──────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

ZONE_LABELS = {
    "ABOVE_H7": "ABOVE H7",
    "H6_H7":    "H6->H7  ",
    "H5_H6":    "H5->H6  ",
    "H4_H5":    "H4->H5  ",
    "H3_H4":    "H3->H4  ",
    "CENTRAL":  "CENTRAL ",
    "S4_S3":    "S4->S3  ",
    "S5_S4":    "S5->S4  ",
    "S6_S5":    "S6->S5  ",
    "S7_S6":    "S7->S6  ",
    "BELOW_S7": "BELOW S7",
}


def get_signal_and_reason(zone: str, lv: camarilla.CamarillaLevels, close: float):
    """Returns (signal, color, strategy, reason) for a candle close."""
    if zone in ("H4_H5", "H5_H6", "H6_H7", "ABOVE_H7"):
        return ("BUY", GREEN, "BREAKOUT",
                "Close above H4 (%.2f) — upside breakout confirmed" % lv.h4)
    if zone == "H3_H4":
        return ("SELL", RED, "REVERSAL",
                "Close near H3 (%.2f) — resistance reversal zone" % lv.h3)
    if zone == "S4_S3":
        return ("BUY", GREEN, "REVERSAL",
                "Close near S3 (%.2f) — support reversal zone" % lv.s3)
    if zone in ("S5_S4", "S6_S5", "S7_S6", "BELOW_S7"):
        return ("SELL", RED, "BREAKOUT",
                "Close below S4 (%.2f) — downside breakdown confirmed" % lv.s4)
    return ("HOLD", YELLOW, "NEUTRAL",
            "Close inside CENTRAL zone (S3=%.2f to H3=%.2f)" % (lv.s3, lv.h3))


def trend_label(candles: list) -> str:
    """Simple trend from last 3 closes."""
    if len(candles) < 3:
        return "—"
    c = [x["close"] for x in candles[-3:]]
    if c[2] > c[1] > c[0]:
        return GREEN + "UP   " + RESET
    if c[2] < c[1] < c[0]:
        return RED   + "DOWN " + RESET
    return YELLOW + "FLAT " + RESET


# ── Candle aggregator ─────────────────────────────────────────────────────────

class CandleBuilder:
    """Aggregates raw ticks into fixed-interval candles."""

    def __init__(self, interval_minutes: int):
        self.interval = interval_minutes
        self.current: dict | None = None
        self.closed_candles: list = []
        self._lock = threading.Lock()

    def _bucket(self, ts: datetime.datetime) -> datetime.datetime:
        """Floor timestamp to interval bucket."""
        total = ts.hour * 60 + ts.minute
        bucket = (total // self.interval) * self.interval
        return ts.replace(hour=bucket // 60, minute=bucket % 60, second=0, microsecond=0)

    def on_tick(self, ltp: float, ts: datetime.datetime) -> dict | None:
        """Feed a tick. Returns closed candle dict if a candle just closed, else None."""
        bucket = self._bucket(ts)
        with self._lock:
            if self.current is None:
                self.current = {"time": bucket, "open": ltp, "high": ltp,
                                "low": ltp, "close": ltp, "ticks": 1, "volume": 0}
                return None

            if bucket == self.current["time"]:
                # Same candle — update OHLC
                self.current["high"]  = max(self.current["high"], ltp)
                self.current["low"]   = min(self.current["low"],  ltp)
                self.current["close"] = ltp
                self.current["ticks"] += 1
                return None
            else:
                # New bucket → close current candle
                closed = dict(self.current)
                self.closed_candles.append(closed)
                self.current = {"time": bucket, "open": ltp, "high": ltp,
                                "low": ltp, "close": ltp, "ticks": 1, "volume": 0}
                return closed


# ── Live ticker ───────────────────────────────────────────────────────────────

def run(symbol: str, interval: int):
    kite   = get_kite_client()
    fut    = get_near_month_futures(kite, symbol)
    sym    = fut["tradingsymbol"]
    tok    = fut["instrument_token"]
    exp    = fut["expiry"]

    prev   = get_prev_day_ohlc(kite, tok)
    lv     = camarilla.calculate(prev["high"], prev["low"], prev["close"])
    d      = lv.as_dict()

    # Print Camarilla level table
    print()
    print(BOLD + "  CONTRACT : %s   Expiry : %s   Interval : %d min" % (sym, exp, interval) + RESET)
    print(BOLD + "  PREV DAY : H=%.2f   L=%.2f   C=%.2f" % (prev["high"], prev["low"], prev["close"]) + RESET)
    print()
    sep = "=" * 50
    print(sep)
    print(BOLD + "         CAMARILLA LEVELS" + RESET)
    print(sep)
    level_rows = [
        ("H7", d["H7"], "Extreme Resistance"),
        ("H6", d["H6"], "Extended Resistance"),
        ("H5", d["H5"], "Ratio Resistance"),
        ("H4", d["H4"], RED    + "Breakout BUY above" + RESET),
        ("H3", d["H3"], RED    + "Reversal SELL zone" + RESET),
        ("TC", d["TC"], "CPR Top"),
        ("PP", d["PP"], "Classic Pivot"),
        ("BC", d["BC"], "CPR Bottom"),
        ("S3", d["S3"], GREEN  + "Reversal BUY zone"  + RESET),
        ("S4", d["S4"], GREEN  + "Breakdown SELL below" + RESET),
        ("S5", d["S5"], "Extended Support"),
        ("S6", d["S6"], "Extended Support 2"),
        ("S7", d["S7"], "Extreme Support"),
    ]
    for lvl, price, note in level_rows:
        print("  %-4s  %10.2f   %s" % (lvl, price, note))
    print(sep)
    print()

    # Header for live candle table
    hdr = ("  %-5s  %9s %9s %9s %9s %6s  %-10s %-8s %-10s  %s"
           % ("Time","Open","High","Low","Close","Ticks","Zone","Signal","Strategy","Trend  | Reason"))
    bar = "-" * 110
    print(BOLD + "=" * 110 + RESET)
    print(BOLD + ("  LIVE %d-MIN CANDLES  |  %s  |  %s"
          % (interval, sym, datetime.date.today().strftime("%d-%b-%Y"))).center(110) + RESET)
    print(BOLD + "=" * 110 + RESET)
    print(BOLD + hdr + RESET)
    print(bar)

    builder = CandleBuilder(interval)
    printed_candles: list = []

    def _print_candle(c: dict, is_live: bool = False):
        zone = camarilla.signal_from_price(lv, c["close"])
        sig, col, strat, reason = get_signal_and_reason(zone, lv, c["close"])
        zl   = ZONE_LABELS.get(zone, zone)
        tr   = trend_label(printed_candles + [c])
        tag  = " [LIVE]" if is_live else ""
        candle_color = GREEN if c["close"] >= c["open"] else RED
        print("  %-5s  %9.2f %9.2f %9.2f %s%9.2f%s %6d  %-10s %s%-8s%s %-10s  %s  %s%s"
              % (c["time"].strftime("%H:%M"),
                 c["open"], c["high"], c["low"],
                 candle_color, c["close"], RESET,
                 c["ticks"], zl,
                 col, sig, RESET, strat,
                 tr, reason, tag))
        printed_candles.append(c)

    # ── Load today's historical candles first ─────────────────────────────
    today = datetime.date.today()
    hist  = kite.historical_data(tok, today.strftime("%Y-%m-%d"),
                                 today.strftime("%Y-%m-%d"), "%dminute" % interval)
    # Exclude last candle (may be incomplete — WebSocket will update it)
    if hist:
        for h in hist[:-1]:
            fake = {
                "time":   h["date"],
                "open":   h["open"],
                "high":   h["high"],
                "low":    h["low"],
                "close":  h["close"],
                "ticks":  h["volume"],
                "volume": h["volume"],
            }
            _print_candle(fake)
        print(bar)
        print(CYAN + "  ── WebSocket live feed starting... ──" + RESET)
        print(bar)

    # ── WebSocket callbacks ───────────────────────────────────────────────
    access_token = get_access_token()
    kws = KiteTicker(config.KITE_API_KEY, access_token)

    def on_ticks(ws, ticks):
        for tick in ticks:
            if tick["instrument_token"] != tok:
                continue
            ltp = tick.get("last_price", 0)
            if not ltp:
                continue
            ts  = tick.get("timestamp") or datetime.datetime.now()
            if isinstance(ts, str):
                ts = datetime.datetime.fromisoformat(ts)

            closed = builder.on_tick(ltp, ts)
            if closed:
                _print_candle(closed)
                print(bar)

            # Live LTP update on same line
            cur = builder.current
            if cur:
                zone = camarilla.signal_from_price(lv, ltp)
                sig, col, _, _ = get_signal_and_reason(zone, lv, ltp)
                zl = ZONE_LABELS.get(zone, zone)
                sys.stdout.write("\r  LTP: %s%.2f%s  Zone: %-10s  Signal: %s%-4s%s   "
                                 % (CYAN, ltp, RESET, zl, col, sig, RESET))
                sys.stdout.flush()

    def on_connect(ws, response):
        print("\n" + GREEN + "  ✅  WebSocket connected. Subscribing to %s (%d)..." % (sym, tok) + RESET)
        ws.subscribe([tok])
        ws.set_mode(ws.MODE_FULL, [tok])

    def on_close(ws, code, reason):
        print("\n" + YELLOW + "  WebSocket closed: %s %s" % (code, reason) + RESET)

    def on_error(ws, code, reason):
        print("\n" + RED + "  WebSocket error: %s %s" % (code, reason) + RESET)

    def on_reconnect(ws, attempts):
        print("\n" + YELLOW + "  Reconnecting... attempt %d" % attempts + RESET)

    kws.on_ticks      = on_ticks
    kws.on_connect    = on_connect
    kws.on_close      = on_close
    kws.on_error      = on_error
    kws.on_reconnect  = on_reconnect

    print()
    print("  Press Ctrl+C to stop.\n")
    kws.connect(threaded=False)   # blocks until disconnected


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Live Camarilla Signal via WebSocket")
    parser.add_argument("--symbol",   default="NIFTY",  help="Underlying (NIFTY / BANKNIFTY / etc)")
    parser.add_argument("--interval", default=15, type=int, help="Candle interval in minutes (1/3/5/15/30)")
    args = parser.parse_args()

    try:
        run(args.symbol.upper(), args.interval)
    except KeyboardInterrupt:
        print("\n\n  Stopped.\n")
    except Exception as e:
        print("\n" + RED + "  Error: %s" % e + RESET, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
