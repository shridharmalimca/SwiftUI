"""
FastAPI Backend Server for Trading LLM App

Endpoints:
  GET  /                        — health check
  POST /auth/credentials        — save API key + secret
  POST /auth/login              — open Kite login browser
  POST /auth/complete           — exchange request_token → access_token
  GET  /auth/status             — current login state
  POST /auth/logout             — clear token
  GET  /levels/{symbol}         — Camarilla levels for symbol
  GET  /candles/{symbol}        — today's candles + signals
  GET  /signals/history         — past signals + outcomes
  POST /signals/{id}/outcome    — record outcome for a signal
  WS   /ws/live/{symbol}        — live tick + candle-close events

Start:
  python3 api_server.py
  (auto-started by Flutter app via subprocess)
"""

import asyncio
import datetime
import json
import os
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Add trading_llm to path
sys.path.insert(0, os.path.dirname(__file__))
import camarilla
import config
import signal_db
from kite_data import get_kite_client, get_near_month_futures, get_prev_day_ohlc
import indicators
import historical_data
import price_action
import ollama_agent
import fine_tune

app = FastAPI(title="Trading LLM API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── In-memory state ───────────────────────────────────────────────────────────
_state = {
    "api_key": config.KITE_API_KEY,
    "api_secret": config.KITE_API_SECRET,
    "access_token": "",
    "user_name": "",
    "logged_in": False,
}
# Shared token file in home dir (avoids per-worktree mismatch)
_TOKEN_FILE = os.path.join(os.path.expanduser("~"), ".trading_llm_token")
_LOCAL_TOKEN_FILE = os.path.join(os.path.dirname(__file__), ".kite_token")
_ws_clients: list[WebSocket] = []


def _save_token(token: str):
    """Save token to shared location and local fallback."""
    with open(_TOKEN_FILE, "w") as f:
        f.write(token)
    with open(_LOCAL_TOKEN_FILE, "w") as f:
        f.write(token)


def _clear_token():
    """Clear token from all storage locations."""
    for path in (_TOKEN_FILE, _LOCAL_TOKEN_FILE):
        if os.path.exists(path):
            os.remove(path)


# Load token from shared file on startup (fall back to local)
_startup_token = ""
for _tf in (_TOKEN_FILE, _LOCAL_TOKEN_FILE):
    if os.path.exists(_tf):
        _tok = open(_tf).read().strip()
        if _tok:
            _startup_token = _tok
            break

if _startup_token:
    # Validate token before trusting it
    try:
        from kiteconnect import KiteConnect as _KC
        _k = _KC(api_key=_state["api_key"], timeout=5)
        _k.set_access_token(_startup_token)
        _profile = _k.profile()
        _state["access_token"] = _startup_token
        _state["user_name"] = _profile.get("user_name", "")
        _state["logged_in"] = True
        _save_token(_startup_token)  # sync to both locations
        print(f"[Auth] Startup: logged in as {_state['user_name']}")
    except Exception as _e:
        print(f"[Auth] Startup: stored token invalid ({_e}), clearing")
        _clear_token()
        _state["access_token"] = ""
        _state["logged_in"] = False


# ── Pydantic models ───────────────────────────────────────────────────────────

class Credentials(BaseModel):
    api_key: str
    api_secret: str
    access_token: Optional[str] = None

class CompleteLogin(BaseModel):
    request_token: str

class OutcomeRequest(BaseModel):
    result: str        # hit_target | hit_stop | expired | partial_target
    pnl_points: Optional[float] = None
    notes: Optional[str] = None

class StrategyConfig(BaseModel):
    symbol: str = "NIFTY"
    exchange: str = "NFO"
    interval: int = 15


# ── Helpers ───────────────────────────────────────────────────────────────────

def _kite():
    from kiteconnect import KiteConnect
    k = KiteConnect(api_key=_state["api_key"], timeout=7)
    k.set_access_token(_state["access_token"])
    return k


def _require_auth():
    if not _state["logged_in"] or not _state["access_token"]:
        raise HTTPException(status_code=401, detail="Not authenticated. Please login first.")


async def _broadcast(event: dict):
    dead = []
    for ws in _ws_clients:
        try:
            await ws.send_text(json.dumps(event))
        except Exception:
            dead.append(ws)
    for ws in dead:
        _ws_clients.remove(ws)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/")
def health():
    return {"status": "ok", "version": "1.0.0"}


# ── Auth ──────────────────────────────────────────────────────────────────────

@app.get("/auth/credentials")
def get_credentials():
    return {
        "api_key": _state["api_key"],
        "api_secret": _state["api_secret"],
        "access_token": _state["access_token"],
    }


@app.post("/auth/credentials")
def save_credentials(creds: Credentials):
    _state["api_key"] = creds.api_key
    _state["api_secret"] = creds.api_secret
    if creds.access_token is not None:
        _state["access_token"] = creds.access_token
        _state["logged_in"] = bool(creds.access_token)
        _save_token(creds.access_token)
    # Persist to config.py
    cfg_path = os.path.join(os.path.dirname(__file__), "config.py")
    lines = open(cfg_path).readlines()
    with open(cfg_path, "w") as f:
        for line in lines:
            if line.split("=")[0].strip() == "KITE_API_KEY":
                f.write('KITE_API_KEY = "%s"\n' % creds.api_key)
            elif line.split("=")[0].strip() == "KITE_API_SECRET":
                f.write('KITE_API_SECRET = "%s"\n' % creds.api_secret)
            elif line.split("=")[0].strip() == "KITE_ACCESS_TOKEN" and creds.access_token is not None:
                f.write('KITE_ACCESS_TOKEN = "%s"\n' % creds.access_token)
            else:
                f.write(line)
    return {"status": "saved"}


@app.post("/auth/login")
def open_login():
    from kiteconnect import KiteConnect
    k = KiteConnect(api_key=_state["api_key"])
    url = k.login_url()
    webbrowser.open(url)
    return {"status": "browser_opened", "url": url}


@app.post("/auth/complete")
def complete_login(body: CompleteLogin):
    from kiteconnect import KiteConnect
    k = KiteConnect(api_key=_state["api_key"])
    try:
        data = k.generate_session(body.request_token, api_secret=_state["api_secret"])
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))
    token = data["access_token"]
    profile = data.get("user_name", "") or data.get("user_id", "")
    _state["access_token"] = token
    _state["user_name"] = profile
    _state["logged_in"] = True
    _save_token(token)
    return {"status": "logged_in", "user_name": profile, "access_token": token}


@app.get("/auth/status")
def auth_status():
    if _state["access_token"]:
        try:
            k = _kite()
            profile = k.profile()
            _state["user_name"] = profile.get("user_name", "")
            _state["logged_in"] = True
            return {"logged_in": True, "user_name": _state["user_name"]}
        except Exception as e:
            _state["logged_in"] = False
            _state["access_token"] = ""
            _clear_token()
            return {"logged_in": False, "user_name": "", "error": "Session expired: %s" % str(e)}
    return {"logged_in": False, "user_name": ""}


@app.post("/auth/logout")
def logout():
    _state["logged_in"] = False
    _state["access_token"] = ""
    _state["user_name"] = ""
    _clear_token()
    return {"status": "logged_out"}


# ── Model Config ──────────────────────────────────────────────────────────────

class ModelConfig(BaseModel):
    ollama_host: str
    ollama_model: str

@app.get("/model/config")
def get_model_config():
    return {"ollama_host": config.OLLAMA_HOST, "ollama_model": config.OLLAMA_MODEL}


@app.post("/model/config")
def save_model_config(body: ModelConfig):
    config.OLLAMA_HOST = body.ollama_host
    config.OLLAMA_MODEL = body.ollama_model
    cfg_path = os.path.join(os.path.dirname(__file__), "config.py")
    lines = open(cfg_path).readlines()
    with open(cfg_path, "w") as f:
        for line in lines:
            if line.split("=")[0].strip() == "OLLAMA_HOST":
                f.write('OLLAMA_HOST = "%s"\n' % body.ollama_host)
            elif line.split("=")[0].strip() == "OLLAMA_MODEL":
                f.write('OLLAMA_MODEL = "%s"\n' % body.ollama_model)
            else:
                f.write(line)
    return {"status": "saved"}


# ── Camarilla Levels ──────────────────────────────────────────────────────────

@app.get("/levels/{symbol}")
def get_levels(symbol: str, exchange: str = "NFO"):
    _require_auth()
    try:
        kite = _kite()
        if exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut  = get_near_month_futures(kite, symbol)
            tok  = fut["instrument_token"]
            sym  = fut["tradingsymbol"]
            exp  = str(fut["expiry"])
        else:
            from kite_data import get_instrument_token
            sym  = symbol.upper()
            tok  = get_instrument_token(kite, symbol, exchange)
            exp  = ""
        prev   = get_prev_day_ohlc(kite, tok)
        lv     = camarilla.calculate(prev["high"], prev["low"], prev["close"])
        return {
            "symbol": sym,
            "expiry": exp,
            "prev_day": prev,
            "levels": lv.as_dict(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Candles + Signals ─────────────────────────────────────────────────────────

def _wick_analysis(c: dict, lv: camarilla.CamarillaLevels) -> str:
    """Analyse candle wicks for rejection/acceptance at key levels."""
    high  = c.get("high", 0)
    low   = c.get("low", 0)
    close = c.get("close", 0)
    opn   = c.get("open", 0)
    body  = abs(close - opn)
    upper_wick = high - max(close, opn)
    lower_wick = min(close, opn) - low
    total_range = high - low
    if total_range == 0:
        return ""

    notes = []
    # Long lower wick near support = bullish rejection
    if lower_wick > body * 1.5 and low <= lv.s3:
        notes.append("↑ wick rejection at S3 (%.0f)" % lv.s3)
    elif lower_wick > body * 1.5 and low <= lv.s4:
        notes.append("↑ wick rejection at S4 (%.0f)" % lv.s4)
    # Long upper wick near resistance = bearish rejection
    if upper_wick > body * 1.5 and high >= lv.h3:
        notes.append("↓ wick rejection at H3 (%.0f)" % lv.h3)
    elif upper_wick > body * 1.5 and high >= lv.h4:
        notes.append("↓ wick rejection at H4 (%.0f)" % lv.h4)
    return "; ".join(notes)


def _vol_signal(vol: int, avg_vol: float, is_bullish: bool) -> str:
    """Classify volume as buying/selling pressure with strength."""
    if avg_vol <= 0 or vol <= 0:
        return "—"
    ratio = vol / avg_vol
    side = "BUY" if is_bullish else "SELL"
    if ratio >= 2.0:
        return "▲▲ %s %.1fx" % (side, ratio)
    elif ratio >= 1.3:
        return "▲ %s %.1fx" % (side, ratio)
    elif ratio >= 0.7:
        return "%s %.1fx" % (side, ratio)
    else:
        return "▽ LOW %.1fx" % ratio


def _price_flow(c: dict, prev_candles: list) -> str:
    """Detect continuation / pullback / reversal from candle high/low structure."""
    if not prev_candles:
        return "—"
    p1 = prev_candles[-1]
    cur_h, cur_l, cur_c = c.get("high", 0), c.get("low", 0), c.get("close", 0)
    p1_h, p1_l, p1_c, p1_o = p1.get("high", 0), p1.get("low", 0), p1.get("close", 0), p1.get("open", 0)
    p1_body = abs(p1_c - p1_o)
    cur_o = c.get("open", 0)
    cur_body = abs(cur_c - cur_o)

    # Engulfing reversal (current body fully covers prev body in opposite direction)
    if cur_body > p1_body * 1.0 and p1_body > 0:
        p1_bull = p1_c > p1_o
        cur_bull = cur_c > cur_o
        p1_range = p1_h - p1_l
        if p1_bull and not cur_bull and cur_o >= p1_c and cur_c <= p1_o:
            rev_pct = round(cur_body / p1_range * 100) if p1_range > 0 else 0
            return "⮔ REV ↓ %d%%" % min(rev_pct, 100)
        if not p1_bull and cur_bull and cur_c >= p1_o and cur_o <= p1_c:
            rev_pct = round(cur_body / p1_range * 100) if p1_range > 0 else 0
            return "⮔ REV ↑ %d%%" % min(rev_pct, 100)

    # HH/HL or LH/LL continuation
    hh_hl = cur_h > p1_h and cur_l > p1_l  # bullish continuation
    lh_ll = cur_h < p1_h and cur_l < p1_l  # bearish continuation

    if hh_hl:
        return "→ CONT ↑"
    if lh_ll:
        return "→ CONT ↓"

    # Pullback detection: one side holds, other retraces
    if len(prev_candles) >= 2:
        p2 = prev_candles[-2]
        p2_h, p2_l = p2.get("high", 0), p2.get("low", 0)
        prev_range = p1_h - p1_l
        if prev_range > 0:
            # Bullish pullback: was in uptrend (p1 HH), now retracing but holding above p2 low
            if p1_h > p2_h and cur_h < p1_h and cur_l > p2_l:
                retrace = (p1_h - cur_l) / prev_range * 100
                depth = "shallow" if retrace < 50 else "deep"
                return "⟲ PULL ↓ %d%% %s" % (min(round(retrace), 100), depth)
            # Bearish pullback: was in downtrend (p1 LL), now retracing but holding below p2 high
            if p1_l < p2_l and cur_l > p1_l and cur_h < p2_h:
                retrace = (cur_h - p1_l) / prev_range * 100
                depth = "shallow" if retrace < 50 else "deep"
                return "⟲ PULL ↑ %d%% %s" % (min(round(retrace), 100), depth)

    # Inside bar (current range within prev range)
    if cur_h <= p1_h and cur_l >= p1_l:
        return "◇ INSIDE"

    return "—"


def _strong_signal(c: dict, prev: dict = None, lv = None) -> tuple:
    """Combine all factors into a 0-100 score and final signal label.
    Returns (score, label) e.g. (85, "STRONG SELL 85")."""
    buy_pts = 0
    sell_pts = 0
    bp = c.get("buy_pressure", 50)
    sp = c.get("sell_pressure", 50)
    flow = c.get("flow", "—")
    trend = c.get("trend", "—")
    zone = c.get("zone", "")
    strat = c.get("strategy", "")
    vol_sig = c.get("vol_signal", "")
    sig = c.get("signal", "")
    close = c.get("close", 0)
    high = c.get("high", 0)
    low = c.get("low", 0)

    # 1. Buy/Sell pressure (max 30)
    if bp >= 70: buy_pts += 20
    elif bp >= 50: buy_pts += 10
    if sp >= 70: sell_pts += 20
    elif sp >= 50: sell_pts += 10
    if bp <= 30: sell_pts += 10  # weak buyers confirm sell
    if sp <= 30: buy_pts += 10  # weak sellers confirm buy

    # 2. Volume side + strength (max 20)
    if "▲▲" in vol_sig:
        if "BUY" in vol_sig: buy_pts += 20
        elif "SELL" in vol_sig: sell_pts += 20
    elif "▲" in vol_sig:
        if "BUY" in vol_sig: buy_pts += 15
        elif "SELL" in vol_sig: sell_pts += 15
    elif "LOW" in vol_sig:
        pass  # no points — low conviction
    else:
        if "BUY" in vol_sig: buy_pts += 5
        elif "SELL" in vol_sig: sell_pts += 5

    # 3. Flow (max 15)
    if "CONT ↑" in flow: buy_pts += 15
    elif "CONT ↓" in flow: sell_pts += 15
    elif "REV ↑" in flow: buy_pts += 15
    elif "REV ↓" in flow: sell_pts += 15
    elif "PULL ↑" in flow: buy_pts -= 5  # pullback against sell
    elif "PULL ↓" in flow: sell_pts -= 5
    elif "INSIDE" in flow:
        pass  # neutral

    # 4. Trend (max 10)
    if trend == "UP": buy_pts += 10
    elif trend == "DOWN": sell_pts += 10

    # 5. Zone position (max 15)
    sell_zones = {"BELOW_S7", "S7_S6", "S6_S5", "S5_S4", "S4_S3"}
    buy_zones = {"ABOVE_H7", "H6_H7", "H5_H6", "H4_H5", "H3_H4"}
    if zone in sell_zones: sell_pts += 15
    elif zone in buy_zones: buy_pts += 15
    elif zone == "CENTRAL":
        buy_pts += 3
        sell_pts += 3

    # 6. Strategy type (max 10)
    if strat == "BREAKOUT":
        if sig == "BUY": buy_pts += 10
        elif sig == "SELL": sell_pts += 10
    elif strat == "REVERSAL":
        if sig == "BUY": buy_pts += 5
        elif sig == "SELL": sell_pts += 5

    # 7. S/R flip detection (max 15)
    if prev and lv:
        prev_close = prev.get("close", 0)
        # S3 flip: prev was above S3, now below, candle retests S3 from below
        if prev_close < lv.s3 and high >= lv.s3 * 0.999 and close < lv.s3:
            sell_pts += 15  # S3 acting as resistance
        # H3 flip: prev was above H3, now price retests from above
        if prev_close > lv.h3 and low <= lv.h3 * 1.001 and close > lv.h3:
            buy_pts += 15  # H3 acting as support
        # S4 flip
        if prev_close < lv.s4 and high >= lv.s4 * 0.999 and close < lv.s4:
            sell_pts += 10
        # H4 flip
        if prev_close > lv.h4 and low <= lv.h4 * 1.001 and close > lv.h4:
            buy_pts += 10

    # 8. Level break quality (max 15)
    if lv:
        close_to_level = False
        for lvl in [lv.s3, lv.s4, lv.h3, lv.h4]:
            if lvl > 0 and abs(close - lvl) / lvl < 0.001:
                close_to_level = True
                break
        if close_to_level:
            # Close very near level — weak break
            if sig == "BUY": buy_pts -= 5
            elif sig == "SELL": sell_pts -= 5
        # Multi-level break bonus
        if close < lv.s4:
            sell_pts += 10  # broke through S3 AND S4
        elif close > lv.h4:
            buy_pts += 10

    # 9. OI activity (max 15)
    oi_sig = c.get("oi_signal", "—")
    if "Long Build" in oi_sig:
        buy_pts += 15   # fresh buying — bullish
    elif "Short Cover" in oi_sig:
        buy_pts += 10   # shorts exiting — mildly bullish
    elif "Short Build" in oi_sig:
        sell_pts += 15  # fresh selling — bearish
    elif "Long Unwind" in oi_sig:
        sell_pts += 10  # longs exiting — mildly bearish

    # Normalize to 0-100
    max_possible = 145
    buy_score = max(0, min(100, round(buy_pts / max_possible * 100)))
    sell_score = max(0, min(100, round(sell_pts / max_possible * 100)))

    if buy_score >= 60 and buy_score > sell_score:
        label = "STRONG BUY" if buy_score >= 80 else "BUY"
        return buy_score, "%s %d" % (label, buy_score)
    elif sell_score >= 60 and sell_score > buy_score:
        label = "STRONG SELL" if sell_score >= 80 else "SELL"
        return sell_score, "%s %d" % (label, sell_score)
    else:
        score = max(buy_score, sell_score)
        if buy_score > sell_score + 5:
            return score, "WEAK BUY %d" % score
        elif sell_score > buy_score + 5:
            return score, "WEAK SELL %d" % score
        else:
            return score, "WEAK — %d" % score


def _enrich_candle(c: dict, lv: camarilla.CamarillaLevels,
                   prev_candles: list = None, avg_vol: float = 0) -> dict:
    close = c.get("close", 0)
    opn   = c.get("open", 0)
    vol   = c.get("volume", 0)
    zone  = camarilla.signal_from_price(lv, close)
    is_bearish = close < opn
    is_bullish = close > opn
    # Did the candle break through the level?
    broke_below_s3 = opn >= lv.s3 and close < lv.s3
    broke_above_h3 = opn <= lv.h3 and close > lv.h3

    signal_map = {
        "ABOVE_H7": ("BUY",  "BREAKOUT", "Close above H7 — extreme breakout"),
        "H6_H7":    ("BUY",  "BREAKOUT", "Close H6->H7 — extended breakout"),
        "H5_H6":    ("BUY",  "BREAKOUT", "Close H5->H6 — extended breakout"),
        "H4_H5":    ("BUY",  "BREAKOUT", "Close above H4 (%.2f) — breakout confirmed" % lv.h4),
        "CENTRAL":  ("HOLD", "NEUTRAL",  "Inside CENTRAL zone (S3=%.2f to H3=%.2f)" % (lv.s3, lv.h3)),
        "S5_S4":    ("SELL", "BREAKOUT", "Close below S4 (%.2f) — breakdown confirmed" % lv.s4),
        "S6_S5":    ("SELL", "BREAKOUT", "Close S5->S6 — extended breakdown"),
        "S7_S6":    ("SELL", "BREAKOUT", "Close S6->S7 — extended breakdown"),
        "BELOW_S7": ("SELL", "BREAKOUT", "Close below S7 — extreme breakdown"),
    }

    if zone == "H3_H4":
        if broke_above_h3 or is_bullish:
            sig, strat, reason = ("BUY", "BREAKOUT", "Close above H3 (%.2f) — breakout through resistance" % lv.h3)
        else:
            sig, strat, reason = ("SELL", "REVERSAL", "Close near H3 (%.2f) — resistance reversal" % lv.h3)
    elif zone == "S4_S3":
        if broke_below_s3 or is_bearish:
            sig, strat, reason = ("SELL", "BREAKOUT", "Close below S3 (%.2f) — breakdown through support" % lv.s3)
        else:
            sig, strat, reason = ("BUY", "REVERSAL", "Close near S3 (%.2f) — support reversal" % lv.s3)
    else:
        sig, strat, reason = signal_map.get(zone, ("HOLD", "NEUTRAL", ""))

    # Wick analysis
    wick = _wick_analysis(c, lv)
    if wick:
        reason += " | " + wick

    # Price flow: continuation / pullback / reversal
    flow = _price_flow(c, prev_candles)

    # Volume analysis
    vol_sig = _vol_signal(vol, avg_vol, is_bullish)

    # Buy/Sell pressure (Volume Price Analysis)
    high = c.get("high", 0)
    low  = c.get("low", 0)
    candle_range = high - low
    if candle_range > 0:
        buy_pressure  = round((close - low) / candle_range * 100)
        sell_pressure = round((high - close) / candle_range * 100)
    else:
        buy_pressure = 50
        sell_pressure = 50

    trend = "—"
    return {**c, "zone": zone, "signal": sig, "strategy": strat,
            "reason": reason, "trend": trend, "vol_signal": vol_sig,
            "buy_pressure": buy_pressure, "sell_pressure": sell_pressure,
            "flow": flow}


@app.get("/candles/{symbol}")
def get_candles(symbol: str, exchange: str = "NFO", interval: int = 15,
                date: Optional[str] = None):
    """Get candles for a symbol. Pass date=YYYY-MM-DD for historical, omit for today."""
    _require_auth()
    try:
        kite = _kite()
        if exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut  = get_near_month_futures(kite, symbol)
            tok  = fut["instrument_token"]
            sym  = fut["tradingsymbol"]
        else:
            from kite_data import get_instrument_token
            sym  = symbol.upper()
            tok  = get_instrument_token(kite, symbol, exchange)
        target_date = datetime.date.fromisoformat(date) if date else datetime.date.today()
        date_str = target_date.strftime("%Y-%m-%d")

        # For historical dates, compute levels from that date's prev day
        if date and target_date != datetime.date.today():
            lookback = target_date - datetime.timedelta(days=7)
            daily = kite.historical_data(tok, lookback.strftime("%Y-%m-%d"),
                                         date_str, "day")
            prev_days = [d for d in daily
                         if (d["date"].date() if hasattr(d["date"], "date") else d["date"]) < target_date]
            if prev_days:
                p = prev_days[-1]
                prev = {"high": p["high"], "low": p["low"], "close": p["close"]}
            else:
                prev = get_prev_day_ohlc(kite, tok)
        else:
            prev = get_prev_day_ohlc(kite, tok)

        lv = camarilla.calculate(prev["high"], prev["low"], prev["close"])
        raw     = kite.historical_data(tok, date_str, date_str, "%dminute" % interval, oi=True)

        candles = []
        candles_raw = []
        for c in raw:
            candle = {
                "time":   c["date"].strftime("%Y-%m-%d %H:%M") if hasattr(c["date"], "strftime") else str(c["date"])[:16],
                "open":   c["open"],
                "high":   c["high"],
                "low":    c["low"],
                "close":  c["close"],
                "volume": c["volume"],
                "oi":     c.get("oi", 0),
            }
            candles_raw.append(candle)

        # Compute average volume for relative comparison
        total_vol = sum(c["volume"] for c in candles_raw)
        avg_vol = total_vol / len(candles_raw) if candles_raw else 0

        for i, candle in enumerate(candles_raw):
            prev = candles_raw[:i] if i > 0 else None
            candles.append(_enrich_candle(candle, lv, prev_candles=prev, avg_vol=avg_vol))

        # Add trend field using last 3 closes
        for i, c in enumerate(candles):
            if i >= 2:
                cl = [candles[j]["close"] for j in range(i-2, i+1)]
                if cl[2] > cl[1] > cl[0]:
                    c["trend"] = "UP"
                elif cl[2] < cl[1] < cl[0]:
                    c["trend"] = "DOWN"
                else:
                    c["trend"] = "FLAT"

        # OI activity classification (price + OI change) — must run BEFORE strong signal
        for i, c in enumerate(candles):
            oi_now = c.get("oi", 0)
            if i == 0 or oi_now == 0:
                c["oi_signal"] = "—"
                continue
            oi_prev = candles[i - 1].get("oi", 0)
            if oi_prev == 0:
                c["oi_signal"] = "—"
                continue
            oi_chg = oi_now - oi_prev
            price_up = c["close"] > candles[i - 1]["close"]
            oi_pct = abs(oi_chg) / oi_prev * 100 if oi_prev > 0 else 0
            oi_tag = "%.1f%%" % oi_pct if oi_pct >= 0.1 else ""

            if oi_chg > 0 and price_up:
                c["oi_signal"] = "Long Build ↑ %s" % oi_tag
            elif oi_chg < 0 and price_up:
                c["oi_signal"] = "Short Cover ↑ %s" % oi_tag
            elif oi_chg > 0 and not price_up:
                c["oi_signal"] = "Short Build ↓ %s" % oi_tag
            elif oi_chg < 0 and not price_up:
                c["oi_signal"] = "Long Unwind ↓ %s" % oi_tag
            else:
                c["oi_signal"] = "—"

        # Compute strong signal (needs all fields including trend + OI)
        for i, c in enumerate(candles):
            prev_c = candles[i - 1] if i > 0 else None
            score, label = _strong_signal(c, prev=prev_c, lv=lv)
            c["strong_score"] = score
            c["strong_signal"] = label

        return {"symbol": sym, "interval": interval, "date": date_str, "candles": candles, "levels": lv.as_dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── LLM Signal Analysis on Historical Candles ─────────────────────────────────

class AnalyseRequest(BaseModel):
    exchange: str = "NFO"
    interval: int = 15
    date: Optional[str] = None
    candle_indices: Optional[list[int]] = None   # analyse specific candles; None = auto-pick key candles


@app.post("/candles/{symbol}/analyse")
def analyse_candles_with_llm(symbol: str, body: AnalyseRequest):
    """Run Ollama LLM analysis on selected candles (BUY/SELL zone candles)."""
    _require_auth()
    try:
        kite = _kite()
        if body.exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut = get_near_month_futures(kite, symbol)
            tok = fut["instrument_token"]
            sym = fut["tradingsymbol"]
        else:
            from kite_data import get_instrument_token
            sym = symbol.upper()
            tok = get_instrument_token(kite, symbol, body.exchange)

        target_date = datetime.date.fromisoformat(body.date) if body.date else datetime.date.today()
        date_str = target_date.strftime("%Y-%m-%d")

        # For historical dates, compute levels from that date's prev day
        if body.date and target_date != datetime.date.today():
            lookback = target_date - datetime.timedelta(days=7)
            daily = kite.historical_data(tok, lookback.strftime("%Y-%m-%d"),
                                         date_str, "day")
            prev_days = [d for d in daily
                         if (d["date"].date() if hasattr(d["date"], "date") else d["date"]) < target_date]
            if prev_days:
                p = prev_days[-1]
                prev = {"high": p["high"], "low": p["low"], "close": p["close"]}
            else:
                prev = get_prev_day_ohlc(kite, tok)
        else:
            prev = get_prev_day_ohlc(kite, tok)

        lv = camarilla.calculate(prev["high"], prev["low"], prev["close"])
        raw = kite.historical_data(tok, date_str, date_str, "%dminute" % body.interval)

        if not raw:
            return {"symbol": sym, "date": date_str, "llm_signals": [], "message": "No candles found"}

        # Build enriched candles
        candles = []
        for c in raw:
            candle = {
                "time": c["date"].strftime("%Y-%m-%d %H:%M") if hasattr(c["date"], "strftime") else str(c["date"])[:16],
                "open": c["open"], "high": c["high"], "low": c["low"],
                "close": c["close"], "volume": c["volume"],
            }
            candles.append(_enrich_candle(candle, lv))

        # Pick which candles to analyse with LLM
        if body.candle_indices:
            indices = [i for i in body.candle_indices if 0 <= i < len(candles)]
        else:
            # Auto-pick: candles with BUY or SELL signal (skip HOLD)
            indices = [i for i, c in enumerate(candles) if c.get("signal") in ("BUY", "SELL")]
            # Limit to max 10 to avoid excessive Ollama calls
            if len(indices) > 10:
                indices = indices[-10:]

        # Run price action analysis for context
        import datetime as _dt
        fd = target_date
        td = target_date
        hist_candles = historical_data.fetch_multi_day_intraday(
            kite, tok, sym, body.exchange, days=1, interval_mins=body.interval,
            from_date=fd, to_date=td)
        levels_dict = indicators.camarilla_levels(prev["high"], prev["low"], prev["close"])
        today_candles = hist_candles if hist_candles else []
        vwap_values = indicators.vwap(today_candles) if today_candles else None
        pa_result = price_action.analyse(today_candles, levels_dict, vwap_values) if today_candles else {}

        pa_ctx = {
            "labels": pa_result.get("labels", []),
            "zone_stats": pa_result.get("zone_stats", {}),
            "vwap": pa_result.get("vwap", 0),
            "atr": pa_result.get("atr", 0),
            "summary": pa_result.get("summary", ""),
        }

        # Run Ollama on each selected candle
        llm_signals = []
        for idx in indices:
            c = candles[idx]
            try:
                sig = ollama_agent.generate_signal(
                    sym, c["close"], lv,
                    exchange=body.exchange,
                    price_action_ctx=pa_ctx,
                )
                llm_signals.append({
                    "candle_index": idx,
                    "candle_time": c["time"],
                    "close": c["close"],
                    "zone": c.get("zone", ""),
                    "llm_signal": sig.get("signal", ""),
                    "strategy": sig.get("strategy", ""),
                    "entry": sig.get("entry"),
                    "target": sig.get("target"),
                    "stop_loss": sig.get("stop_loss"),
                    "risk_reward": sig.get("risk_reward"),
                    "confidence": sig.get("confidence", 0),
                    "reasoning": sig.get("reasoning", ""),
                    "signal_id": sig.get("id"),
                })
            except Exception as ex:
                llm_signals.append({
                    "candle_index": idx,
                    "candle_time": c["time"],
                    "close": c["close"],
                    "error": str(ex),
                })

        return {
            "symbol": sym,
            "date": date_str,
            "total_candles": len(candles),
            "analysed_count": len(indices),
            "llm_signals": llm_signals,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Batch LLM Analysis (single Ollama call) ─────────────────────────────────

@app.post("/candles/{symbol}/analyse-batch")
def analyse_candles_batch(symbol: str, body: AnalyseRequest):
    """Run a single Ollama LLM call to analyse all candles for the day."""
    _require_auth()
    try:
        kite = _kite()
        if body.exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut = get_near_month_futures(kite, symbol)
            tok = fut["instrument_token"]
            sym = fut["tradingsymbol"]
        else:
            from kite_data import get_instrument_token
            sym = symbol.upper()
            tok = get_instrument_token(kite, symbol, body.exchange)

        target_date = datetime.date.fromisoformat(body.date) if body.date else datetime.date.today()
        date_str = target_date.strftime("%Y-%m-%d")

        # Compute levels from prev day
        if body.date and target_date != datetime.date.today():
            lookback = target_date - datetime.timedelta(days=7)
            daily = kite.historical_data(tok, lookback.strftime("%Y-%m-%d"),
                                         date_str, "day")
            prev_days = [d for d in daily
                         if (d["date"].date() if hasattr(d["date"], "date") else d["date"]) < target_date]
            if prev_days:
                p = prev_days[-1]
                prev = {"high": p["high"], "low": p["low"], "close": p["close"]}
            else:
                prev = get_prev_day_ohlc(kite, tok)
        else:
            prev = get_prev_day_ohlc(kite, tok)

        lv = camarilla.calculate(prev["high"], prev["low"], prev["close"])
        raw = kite.historical_data(tok, date_str, date_str, "%dminute" % body.interval)

        if not raw:
            return {"symbol": sym, "date": date_str, "llm_signals": [], "message": "No candles found"}

        candles = []
        for c in raw:
            candle = {
                "time": c["date"].strftime("%Y-%m-%d %H:%M") if hasattr(c["date"], "strftime") else str(c["date"])[:16],
                "open": c["open"], "high": c["high"], "low": c["low"],
                "close": c["close"], "volume": c["volume"],
            }
            candles.append(_enrich_candle(candle, lv))

        # Get price action context
        import datetime as _dt
        fd = target_date
        td = target_date
        hist_candles = historical_data.fetch_multi_day_intraday(
            kite, tok, sym, body.exchange, days=1, interval_mins=body.interval,
            from_date=fd, to_date=td)
        levels_dict = indicators.camarilla_levels(prev["high"], prev["low"], prev["close"])
        today_candles = hist_candles if hist_candles else []
        vwap_values = indicators.vwap(today_candles) if today_candles else None
        pa_result = price_action.analyse(today_candles, levels_dict, vwap_values) if today_candles else {}

        pa_ctx = {
            "labels": pa_result.get("labels", []),
            "zone_stats": pa_result.get("zone_stats", {}),
            "vwap": pa_result.get("vwap", 0),
            "atr": pa_result.get("atr", 0),
            "summary": pa_result.get("summary", ""),
        }

        # Single Ollama call for batch analysis
        llm_signals = ollama_agent.generate_batch_signals(
            sym, candles, lv, exchange=body.exchange, price_action_ctx=pa_ctx)

        # Enrich signals with candle data
        for sig in llm_signals:
            idx = sig.get("candle_index")
            if idx is not None and 0 <= idx < len(candles):
                sig["candle_time"] = candles[idx]["time"]
                sig["close"] = candles[idx]["close"]
                sig["zone"] = candles[idx].get("zone", "")

        return {
            "symbol": sym,
            "date": date_str,
            "total_candles": len(candles),
            "analysed_count": len(llm_signals),
            "llm_signals": llm_signals,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Fine-Tune Model ──────────────────────────────────────────────────────────

class FineTuneRequest(BaseModel):
    base_model: Optional[str] = None
    model_name: Optional[str] = None


@app.post("/model/fine-tune")
def fine_tune_model(body: FineTuneRequest):
    """Build a custom Ollama model from confirmed training labels."""
    try:
        result = fine_tune.create_custom_model(
            base_model=body.base_model,
            model_name=body.model_name,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/model/fine-tune/preview")
def fine_tune_preview():
    """Preview the Modelfile that would be generated."""
    try:
        labels = fine_tune.get_confirmed_labels()
        if not labels:
            return {"num_examples": 0, "modelfile": "", "message": "No confirmed labels"}
        modelfile = fine_tune.generate_modelfile(labels=labels)
        return {
            "num_examples": len(labels),
            "num_correct": sum(1 for l in labels if l.get("user_correct") == 1),
            "num_incorrect": sum(1 for l in labels if l.get("user_correct") == 0),
            "modelfile": modelfile,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Signal History ────────────────────────────────────────────────────────────

@app.get("/signals/history")
def signals_history():
    signal_db.init_db()
    import sqlite3
    db = os.path.join(os.path.dirname(__file__), ".trading_signals.db")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT s.id, s.timestamp, s.symbol, s.exchange, s.ltp, s.zone,
               s.signal, s.strategy, s.entry, s.target, s.stop_loss,
               s.risk_reward, s.reasoning,
               o.result, o.pnl_points, o.notes
        FROM signals s
        LEFT JOIN outcomes o ON o.signal_id = s.id
        ORDER BY s.timestamp DESC LIMIT 100
    """).fetchall()
    conn.close()
    return {"signals": [dict(r) for r in rows]}


@app.post("/signals/{signal_id}/outcome")
def record_outcome(signal_id: int, body: OutcomeRequest):
    try:
        signal_db.record_outcome(signal_id, body.result, body.pnl_points, body.notes or "")
        return {"status": "recorded"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/signals/{signal_id}/outcome")
def update_outcome(signal_id: int, body: OutcomeRequest):
    """Update an existing outcome (re-mark, change PnL, add notes)."""
    try:
        signal_db.update_outcome(signal_id, body.result, body.pnl_points, body.notes)
        return {"status": "updated"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Price Action Analysis ─────────────────────────────────────────────────────

class LabelConfirmation(BaseModel):
    correct: bool
    notes: Optional[str] = ""


@app.get("/price-action/{symbol}")
def get_price_action(symbol: str, exchange: str = "NFO", interval: int = 15,
                     days: int = 5, from_date: Optional[str] = None, to_date: Optional[str] = None):
    """Run price action analysis on recent candles + Camarilla levels."""
    _require_auth()
    try:
        kite = _kite()
        if exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut = get_near_month_futures(kite, symbol)
            tok = fut["instrument_token"]
            sym = fut["tradingsymbol"]
        else:
            from kite_data import get_instrument_token
            sym = symbol.upper()
            tok = get_instrument_token(kite, symbol, exchange)

        # Get prev day OHLC for Camarilla levels
        # When analysing historical dates, use the prev day relative to from_date
        import datetime as _dt
        fd = _dt.date.fromisoformat(from_date) if from_date else None
        td = _dt.date.fromisoformat(to_date) if to_date else None

        if fd:
            # Fetch daily candles around from_date to get the previous trading day
            lookback = fd - _dt.timedelta(days=7)
            daily = kite.historical_data(tok, lookback.strftime("%Y-%m-%d"),
                                         fd.strftime("%Y-%m-%d"), "day")
            # Find the last completed day BEFORE from_date
            prev_days = [d for d in daily
                         if (d["date"].date() if hasattr(d["date"], "date") else d["date"]) < fd]
            if not prev_days:
                raise HTTPException(status_code=400,
                    detail=f"No previous day data found before {from_date}")
            p = prev_days[-1]
            prev = {"high": p["high"], "low": p["low"], "close": p["close"],
                     "open": p["open"], "volume": p["volume"],
                     "date": str(p["date"])}
        else:
            prev = get_prev_day_ohlc(kite, tok)

        levels = indicators.camarilla_levels(prev["high"], prev["low"], prev["close"])

        # Fetch candles
        candles = historical_data.fetch_multi_day_intraday(
            kite, tok, sym, exchange, days=days, interval_mins=interval,
            from_date=fd, to_date=td)

        if not candles:
            return {"symbol": sym, "labels": [], "zone_stats": {},
                    "summary": "No candle data available", "vwap": 0, "atr": 0}

        # Compute VWAP on the target date's candles (or today if no date specified)
        target_date_str = fd.strftime("%Y-%m-%d") if fd else _dt.date.today().strftime("%Y-%m-%d")
        target_candles = [c for c in candles if c.get("date") == target_date_str]
        # If no candles match the target date, use the last date's candles
        if not target_candles and candles:
            last_date = candles[-1].get("date", "")
            target_candles = [c for c in candles if c.get("date") == last_date]
        vwap_values = indicators.vwap(target_candles) if target_candles else None

        # For analysis, use full vwap across all candles (padded for non-today)
        full_vwap = None
        if vwap_values:
            older_count = len(candles) - len(target_candles)
            full_vwap = [0.0] * older_count + vwap_values

        # Run price action analysis
        result = price_action.analyse(candles, levels, full_vwap)

        # Save labels to DB
        if result["labels"]:
            timeframe = f"{interval}min"
            label_ids = signal_db.save_price_action_labels(
                sym, exchange, timeframe, result["labels"])
            for label, lid in zip(result["labels"], label_ids):
                label["id"] = lid

        result["symbol"] = sym
        result["levels"] = levels
        result["prev_day"] = prev
        # Include raw candles for verification
        result["candles"] = candles
        return result

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/price-action/{symbol}/labels")
def get_labels(symbol: str):
    """Get recent price action labels for a symbol."""
    try:
        labels = signal_db.get_recent_labels(symbol)
        return {"labels": labels}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/price-action/labels/{label_id}/confirm")
def confirm_label(label_id: int, body: LabelConfirmation):
    """User confirms or rejects a detected price action label."""
    try:
        signal_db.confirm_label(label_id, body.correct, body.notes or "")
        return {"status": "confirmed"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


class LabelUpdate(BaseModel):
    label_type: Optional[str] = None
    confidence: Optional[float] = None
    direction: Optional[str] = None
    description: Optional[str] = None
    user_correct: Optional[bool] = None
    user_notes: Optional[str] = None


@app.get("/price-action/labels/all")
def get_all_labels(symbol: str = "", confirmed_only: bool = False,
                   label_type: str = "", limit: int = 200):
    """Get all price action labels with filters."""
    try:
        labels = signal_db.get_all_labels(symbol, confirmed_only, label_type, limit)
        stats = signal_db.get_label_stats(symbol)
        return {"labels": labels, "stats": stats}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/price-action/labels/{label_id}")
def update_label(label_id: int, body: LabelUpdate):
    """Edit a price action label's fields."""
    try:
        signal_db.update_label(
            label_id,
            label_type=body.label_type,
            confidence=body.confidence,
            direction=body.direction,
            description=body.description,
            user_correct=body.user_correct,
            user_notes=body.user_notes,
        )
        return {"status": "updated"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/price-action/labels/{label_id}")
def delete_label(label_id: int):
    """Delete a price action label."""
    try:
        signal_db.delete_label(label_id)
        return {"status": "deleted"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── WebSocket Live Feed ───────────────────────────────────────────────────────

@app.websocket("/ws/live/{symbol}")
async def ws_live(websocket: WebSocket, symbol: str, exchange: str = "NFO", interval: int = 15):
    await websocket.accept()
    _ws_clients.append(websocket)

    try:
        try:
            _require_auth()
        except HTTPException as e:
            await websocket.send_text(json.dumps({
                "type": "error",
                "message": f"Not authenticated: {e.detail}",
            }))
            await websocket.close(code=4001, reason="Not authenticated")
            return
        kite = _kite()
        if exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut  = get_near_month_futures(kite, symbol)
            tok  = fut["instrument_token"]
            sym  = fut["tradingsymbol"]
        else:
            from kite_data import get_instrument_token
            sym = symbol.upper()
            tok = get_instrument_token(kite, symbol, exchange)

        prev = get_prev_day_ohlc(kite, tok)
        lv   = camarilla.calculate(prev["high"], prev["low"], prev["close"])

        await websocket.send_text(json.dumps({
            "type": "init",
            "symbol": sym,
            "levels": lv.as_dict(),
            "prev_day": prev,
        }))

        # Candle builder state + volume context
        state = {"current": None, "closed_candles": [], "total_vol": 0}

        def bucket(ts, mins):
            total = ts.hour * 60 + ts.minute
            b = (total // mins) * mins
            return ts.replace(hour=b // 60, minute=b % 60, second=0, microsecond=0)

        def on_tick(ltp, ts):
            b = bucket(ts, interval)
            cur = state["current"]
            closed = None
            if cur is None:
                state["current"] = {"time": b, "open": ltp, "high": ltp, "low": ltp, "close": ltp, "volume": 0}
            elif b == cur["time"]:
                cur["high"]  = max(cur["high"], ltp)
                cur["low"]   = min(cur["low"], ltp)
                cur["close"] = ltp
            else:
                closed = dict(cur)
                state["current"] = {"time": b, "open": ltp, "high": ltp, "low": ltp, "close": ltp, "volume": 0}
            return closed

        from kiteconnect import KiteTicker
        access_token = _state["access_token"]
        kws = KiteTicker(_state["api_key"], access_token)
        loop = asyncio.get_event_loop()

        def _on_ticks(ws, ticks):
            for tick in ticks:
                if tick["instrument_token"] != tok:
                    continue
                price = tick.get("last_price", 0)
                if not price:
                    continue
                ts = tick.get("timestamp") or datetime.datetime.now()
                if isinstance(ts, str):
                    ts = datetime.datetime.fromisoformat(ts)

                closed = on_tick(price, ts)

                # LTP update
                zone = camarilla.signal_from_price(lv, price)
                ltp_event = {"type": "ltp", "ltp": price, "zone": zone, "time": ts.strftime("%H:%M:%S")}
                asyncio.run_coroutine_threadsafe(websocket.send_text(json.dumps(ltp_event)), loop)

                if closed:
                    c_time = closed["time"].strftime("%H:%M") if hasattr(closed["time"], "strftime") else str(closed["time"])
                    candle = {**closed, "time": c_time}
                    n = len(state["closed_candles"])
                    state["total_vol"] += candle.get("volume", 0)
                    avg_vol = state["total_vol"] / (n + 1) if n >= 0 else 0
                    prev = state["closed_candles"][-1:] if state["closed_candles"] else None
                    enriched = _enrich_candle(candle, lv, prev_candles=prev, avg_vol=avg_vol)
                    # OI classification before strong signal
                    prev_enriched = state["closed_candles"][-1] if state["closed_candles"] else None
                    oi_now = candle.get("oi", 0)
                    if prev_enriched and oi_now:
                        oi_prev = prev_enriched.get("oi", 0)
                        if oi_prev:
                            oi_chg = oi_now - oi_prev
                            price_up = enriched["close"] > prev_enriched["close"]
                            oi_pct = abs(oi_chg) / oi_prev * 100 if oi_prev > 0 else 0
                            oi_tag = "%.1f%%" % oi_pct if oi_pct >= 0.1 else ""
                            if oi_chg > 0 and price_up:
                                enriched["oi_signal"] = "Long Build ↑ %s" % oi_tag
                            elif oi_chg < 0 and price_up:
                                enriched["oi_signal"] = "Short Cover ↑ %s" % oi_tag
                            elif oi_chg > 0 and not price_up:
                                enriched["oi_signal"] = "Short Build ↓ %s" % oi_tag
                            elif oi_chg < 0 and not price_up:
                                enriched["oi_signal"] = "Long Unwind ↓ %s" % oi_tag
                            else:
                                enriched["oi_signal"] = "—"
                        else:
                            enriched["oi_signal"] = "—"
                    else:
                        enriched["oi_signal"] = "—"
                    score, label = _strong_signal(enriched, prev=prev_enriched, lv=lv)
                    enriched["strong_score"] = score
                    enriched["strong_signal"] = label
                    state["closed_candles"].append(enriched)
                    candle_event = {"type": "candle_close", "candle": enriched}
                    asyncio.run_coroutine_threadsafe(websocket.send_text(json.dumps(candle_event)), loop)

        def _on_connect(ws, resp):
            ws.subscribe([tok])
            ws.set_mode(ws.MODE_FULL, [tok])

        def _on_error(ws, code, reason):
            asyncio.run_coroutine_threadsafe(
                websocket.send_text(json.dumps({"type": "error", "message": str(reason)})), loop)

        kws.on_ticks   = _on_ticks
        kws.on_connect = _on_connect
        kws.on_error   = _on_error

        t = threading.Thread(target=kws.connect, kwargs={"threaded": False}, daemon=True)
        t.start()

        # Keep WS alive until client disconnects
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}))
            except WebSocketDisconnect:
                break

        kws.close()

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_text(json.dumps({"type": "error", "message": str(e)}))
        except Exception:
            pass
    finally:
        if websocket in _ws_clients:
            _ws_clients.remove(websocket)


# ── Start ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run("api_server:app", host="127.0.0.1", port=args.port, reload=False, log_level="info")
