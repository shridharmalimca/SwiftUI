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

def _classify_zone(c: dict, lv: camarilla.CamarillaLevels):
    """Classify candle zone and base signal (direction-aware)."""
    close = c.get("close", 0)
    opn   = c.get("open", 0)
    zone  = camarilla.signal_from_price(lv, close)
    is_bearish = close < opn
    broke_below_s3 = opn >= lv.s3 and close < lv.s3
    broke_above_h3 = opn <= lv.h3 and close > lv.h3

    signal_map = {
        "ABOVE_H7": ("BUY",  "BREAKOUT", "Close above H7 — extreme breakout"),
        "H6_H7":    ("BUY",  "BREAKOUT", "Close H6→H7 — extended breakout"),
        "H5_H6":    ("BUY",  "BREAKOUT", "Close H5→H6 — extended breakout"),
        "H4_H5":    ("BUY",  "BREAKOUT", "Close above H4 (%.2f) — breakout confirmed" % lv.h4),
        "CENTRAL":  ("HOLD", "NEUTRAL",  "Inside CENTRAL zone (S3=%.2f–H3=%.2f)" % (lv.s3, lv.h3)),
        "S5_S4":    ("SELL", "BREAKOUT", "Close below S4 (%.2f) — breakdown confirmed" % lv.s4),
        "S6_S5":    ("SELL", "BREAKOUT", "Close S5→S6 — extended breakdown"),
        "S7_S6":    ("SELL", "BREAKOUT", "Close S6→S7 — extended breakdown"),
        "BELOW_S7": ("SELL", "BREAKOUT", "Close below S7 — extreme breakdown"),
    }

    if zone == "H3_H4":
        if broke_above_h3 or not is_bearish:
            sig, strat, reason = ("BUY", "BREAKOUT", "Close above H3 (%.2f) — breakout" % lv.h3)
        else:
            sig, strat, reason = ("SELL", "REVERSAL", "Close near H3 (%.2f) — reversal" % lv.h3)
    elif zone == "S4_S3":
        if broke_below_s3 or is_bearish:
            sig, strat, reason = ("SELL", "BREAKOUT", "Close below S3 (%.2f) — breakdown" % lv.s3)
        else:
            sig, strat, reason = ("BUY", "REVERSAL", "Close near S3 (%.2f) — support bounce" % lv.s3)
    else:
        sig, strat, reason = signal_map.get(zone, ("HOLD", "NEUTRAL", ""))

    return zone, sig, strat, reason


def _enrich_candle(c: dict, lv: camarilla.CamarillaLevels,
                   prev_candles: list = None, vwap_val: float = 0,
                   avg_vol: float = 0) -> dict:
    """Enrich candle with VWAP, trend, and volume confirmation filters."""
    close = c.get("close", 0)
    vol   = c.get("volume", 0)

    zone, sig, strat, base_reason = _classify_zone(c, lv)

    # ── Trend from last 2 candles + current ──
    trend = "—"
    if prev_candles and len(prev_candles) >= 2:
        cl = [prev_candles[-2]["close"], prev_candles[-1]["close"], close]
        if cl[2] > cl[1] > cl[0]:
            trend = "UP"
        elif cl[2] < cl[1] < cl[0]:
            trend = "DOWN"
        else:
            trend = "FLAT"

    # ── Confidence scoring (only for actionable signals) ──
    confidence = 0
    filters = []

    if sig in ("BUY", "SELL"):
        confidence = 50  # base

        # 1. Distance-aware VWAP filter
        #    Near VWAP (<0.3%): neutral, moderate (0.3-1%): best directional,
        #    Far (>1%): overextended — mean reversion likely
        if vwap_val > 0:
            vwap_dist_pct = abs(close - vwap_val) / vwap_val * 100
            above_vwap = close > vwap_val
            aligned = (sig == "BUY" and above_vwap) or (sig == "SELL" and not above_vwap)
            tag = "above" if above_vwap else "below"

            if vwap_dist_pct < 0.3:
                # Too close to VWAP — no meaningful bias
                confidence += 0
                filters.append(f"~ near VWAP ({vwap_val:.0f}, {vwap_dist_pct:.1f}%)")
            elif vwap_dist_pct <= 1.0:
                # Sweet spot — moderate distance
                if aligned:
                    confidence += 15
                    filters.append(f"✓ {tag} VWAP ({vwap_val:.0f}, {vwap_dist_pct:.1f}%)")
                else:
                    confidence -= 15
                    filters.append(f"✗ {tag} VWAP ({vwap_val:.0f}, {vwap_dist_pct:.1f}%)")
            else:
                # Overextended — mean reversion risk
                if aligned:
                    # BUY far above VWAP or SELL far below → risky, reduce boost
                    confidence -= 5
                    filters.append(f"⚠ stretched {tag} VWAP ({vwap_val:.0f}, {vwap_dist_pct:.1f}%)")
                else:
                    # BUY far below VWAP or SELL far above → reversal setup, less penalty
                    confidence -= 5
                    filters.append(f"⚠ {tag} VWAP ({vwap_val:.0f}, {vwap_dist_pct:.1f}%) snap-back risk")

        # 2. Trend alignment (+15 / -10)
        if trend == "UP" and sig == "BUY":
            confidence += 15
            filters.append("✓ trend UP")
        elif trend == "DOWN" and sig == "SELL":
            confidence += 15
            filters.append("✓ trend DOWN")
        elif trend in ("UP", "DOWN"):
            confidence -= 10
            filters.append(f"✗ trend {trend}")

        # 3. Volume confirmation (+10 / -10)
        if avg_vol > 0 and vol > 0:
            vol_ratio = vol / avg_vol
            if vol_ratio >= 1.5:
                confidence += 10
                filters.append(f"✓ vol {vol_ratio:.1f}x")
            elif vol_ratio >= 0.8:
                confidence += 5
                filters.append(f"~ vol ok")
            elif vol_ratio < 0.5:
                confidence -= 10
                filters.append(f"✗ low vol {vol_ratio:.1f}x")

        confidence = max(0, min(100, confidence))

        # Demote weak signals
        if confidence < 35:
            sig = "HOLD"
            strat = "WEAK"

    # Build full reason
    reason = base_reason
    if filters:
        reason += " | " + ", ".join(filters)
    if confidence > 0:
        reason += f" [{confidence}%]"

    return {**c, "zone": zone, "signal": sig, "strategy": strat,
            "reason": reason, "trend": trend, "confidence": confidence,
            "vwap": round(vwap_val, 2)}


def _enrich_candles_batch(candles_raw: list, lv: camarilla.CamarillaLevels) -> list:
    """Batch-enrich all candles with VWAP, trend, and volume context."""
    import indicators
    vwap_values = indicators.vwap(candles_raw) if candles_raw else []
    total_vol = sum(c.get("volume", 0) for c in candles_raw)
    avg_vol = total_vol / len(candles_raw) if candles_raw else 0

    enriched = []
    for i, c in enumerate(candles_raw):
        prev = candles_raw[:i] if i > 0 else []
        vwap_val = vwap_values[i] if i < len(vwap_values) else 0
        enriched.append(_enrich_candle(c, lv, prev_candles=prev,
                                       vwap_val=vwap_val, avg_vol=avg_vol))
    return enriched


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
        raw     = kite.historical_data(tok, date_str, date_str, "%dminute" % interval)

        candles_raw = []
        for c in raw:
            candles_raw.append({
                "time":   c["date"].strftime("%Y-%m-%d %H:%M") if hasattr(c["date"], "strftime") else str(c["date"])[:16],
                "open":   c["open"],
                "high":   c["high"],
                "low":    c["low"],
                "close":  c["close"],
                "volume": c["volume"],
            })

        candles = _enrich_candles_batch(candles_raw, lv)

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

        # Candle builder state + rolling context for robust signals
        state = {"current": None, "closed_candles": [], "cum_vol": 0}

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
                    # Rolling context for robust signals
                    prev_list = state["closed_candles"]
                    n_closed = len(prev_list)
                    state["cum_vol"] += candle.get("volume", 0)
                    avg_vol = state["cum_vol"] / (n_closed + 1) if n_closed >= 0 else 0
                    import indicators as _ind
                    all_candles = prev_list + [candle]
                    vwap_vals = _ind.vwap(all_candles)
                    vwap_now = vwap_vals[-1] if vwap_vals else 0
                    enriched = _enrich_candle(candle, lv,
                                              prev_candles=prev_list[-3:],
                                              vwap_val=vwap_now, avg_vol=avg_vol)
                    state["closed_candles"].append(candle)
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
