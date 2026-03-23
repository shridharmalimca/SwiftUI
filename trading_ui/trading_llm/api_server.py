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

# ── NFO Instrument Cache ──────────────────────────────────────────────────────
_nfo_cache = {
    "instruments": [],       # full list from kite.instruments("NFO")
    "fetched_date": None,    # date when cache was populated
    "lock": threading.Lock(),
}

# ── Trade Positions ───────────────────────────────────────────────────────────
_trade_id_counter = 0
_positions: list[dict] = []  # open + closed positions

# ── Live-enriched candle cache (keyed by symbol_date) ─────────────────────────
# Stores enriched candles from WS live sessions to ensure consistency on reload.
_live_candle_cache: dict[str, list[dict]] = {}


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


# ── NFO Instrument Helpers ────────────────────────────────────────────────────

def _get_nfo_instruments(force: bool = False) -> list:
    """Return cached NFO instrument list, refresh once per day."""
    today = datetime.date.today()
    with _nfo_cache["lock"]:
        if not force and _nfo_cache["fetched_date"] == today and _nfo_cache["instruments"]:
            return _nfo_cache["instruments"]
    kite = _kite()
    instruments = kite.instruments("NFO")
    with _nfo_cache["lock"]:
        _nfo_cache["instruments"] = instruments
        _nfo_cache["fetched_date"] = today
    return instruments


def _option_expiries(instruments: list, underlying: str) -> list:
    """Return sorted list of unique expiry dates for CE options of underlying."""
    today = datetime.date.today()
    expiries = sorted({
        inst["expiry"] for inst in instruments
        if inst["name"].upper() == underlying.upper()
        and inst["instrument_type"] == "CE"
        and inst["expiry"] >= today
    })
    return expiries


def _get_lot_size(instruments: list, underlying: str) -> int:
    """Return lot size for the underlying from instrument master."""
    for inst in instruments:
        if (inst["name"].upper() == underlying.upper()
                and inst["instrument_type"] in ("CE", "PE")
                and inst.get("lot_size", 0) > 0):
            return inst["lot_size"]
    return 1


def _strike_gap(underlying: str) -> int:
    """Return standard strike gap for underlying."""
    gaps = {"NIFTY": 50, "BANKNIFTY": 100, "FINNIFTY": 50, "MIDCPNIFTY": 25}
    return gaps.get(underlying.upper(), 50)


def _compute_otm_strikes(spot: float, underlying: str, otm_count: int = 6):
    """Compute OTM CE and PE strikes around spot."""
    gap = _strike_gap(underlying)
    atm = round(spot / gap) * gap
    ce_strikes = [atm + gap * i for i in range(1, otm_count + 1)]
    pe_strikes = [atm - gap * i for i in range(1, otm_count + 1)]
    return {"atm": atm, "ce_strikes": ce_strikes, "pe_strikes": pe_strikes, "gap": gap}


# ── Options Config Endpoint ──────────────────────────────────────────────────

@app.get("/options/config")
def options_config(underlying: str = "NIFTY"):
    """Return available expiries, lot size, and strike info for an underlying."""
    _require_auth()
    try:
        instruments = _get_nfo_instruments()
        expiries = _option_expiries(instruments, underlying)
        lot_size = _get_lot_size(instruments, underlying)
        gap = _strike_gap(underlying)
        expiry_strs = [e.isoformat() for e in expiries]
        return {
            "underlying": underlying.upper(),
            "expiries": expiry_strs,
            "lot_size": lot_size,
            "strike_gap": gap,
            "available_indices": ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"],
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/options/strikes/{underlying}")
def options_strikes(underlying: str, expiry: str, otm_count: int = 6):
    """Return OTM strikes + premiums for a given expiry."""
    _require_auth()
    try:
        kite = _kite()
        instruments = _get_nfo_instruments()
        exp_date = datetime.date.fromisoformat(expiry)
        # Get spot price
        if not any(c.isdigit() for c in underlying):
            fut = get_near_month_futures(kite, underlying)
            spot = kite.ltp([f"NFO:{fut['tradingsymbol']}"])[f"NFO:{fut['tradingsymbol']}"]["last_price"]
        else:
            spot = kite.ltp([f"NFO:{underlying}"])[f"NFO:{underlying}"]["last_price"]

        otm = _compute_otm_strikes(spot, underlying, otm_count)

        # Build instrument lookup for this expiry
        inst_map = {}
        for inst in instruments:
            if (inst["name"].upper() == underlying.upper()
                    and inst["expiry"] == exp_date
                    and inst["instrument_type"] in ("CE", "PE")):
                key = (inst["strike"], inst["instrument_type"])
                inst_map[key] = inst

        # Collect tokens for batch quote
        tokens_to_query = []
        strike_info = []
        for s in otm["ce_strikes"]:
            inst = inst_map.get((s, "CE"))
            if inst:
                tokens_to_query.append(f"NFO:{inst['tradingsymbol']}")
                strike_info.append({"strike": s, "type": "CE", "symbol": inst["tradingsymbol"], "token": inst["instrument_token"]})
        for s in otm["pe_strikes"]:
            inst = inst_map.get((s, "PE"))
            if inst:
                tokens_to_query.append(f"NFO:{inst['tradingsymbol']}")
                strike_info.append({"strike": s, "type": "PE", "symbol": inst["tradingsymbol"], "token": inst["instrument_token"]})

        # Batch quote (max ~200 at once)
        quotes = kite.quote(tokens_to_query) if tokens_to_query else {}

        results = []
        for si in strike_info:
            q = quotes.get(f"NFO:{si['symbol']}", {})
            results.append({
                "strike": si["strike"],
                "type": si["type"],
                "symbol": si["symbol"],
                "token": si["token"],
                "ltp": q.get("last_price", 0),
                "oi": q.get("oi", 0),
                "volume": q.get("volume", 0),
            })

        return {
            "spot": spot,
            "atm": otm["atm"],
            "gap": otm["gap"],
            "expiry": expiry,
            "strikes": results,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _find_hedge_strike(kite, instruments, underlying: str, option_type: str,
                       exp_date, spot: float, max_price: float = 10.0):
    """Find a far OTM strike whose LTP is below max_price (≤₹10) for hedging.

    For CE hedge: look for strikes far above spot.
    For PE hedge: look for strikes far below spot.
    Returns dict with strike, symbol, token, ltp or None.
    """
    gap = _strike_gap(underlying)
    base = underlying.upper()
    # Collect candidate instruments sorted by distance from ATM
    candidates = []
    for inst in instruments:
        if (inst["name"].upper() == base
                and inst["expiry"] == exp_date
                and inst["instrument_type"] == option_type
                and inst.get("lot_size", 0) > 0):
            dist = abs(inst["strike"] - spot)
            if option_type == "CE" and inst["strike"] > spot + gap * 6:
                candidates.append((dist, inst))
            elif option_type == "PE" and inst["strike"] < spot - gap * 6:
                candidates.append((dist, inst))
    candidates.sort(key=lambda x: x[0])  # nearest far-OTM first
    if not candidates:
        print(f"[Hedge] No {option_type} candidates found for {base} spot={spot} gap={gap} (need {'>'+str(spot+gap*6) if option_type=='CE' else '<'+str(spot-gap*6)})", flush=True)
        return None

    # Batch quote up to 15 candidates
    batch = candidates[:15]
    tokens_q = [f"NFO:{c[1]['tradingsymbol']}" for c in batch]
    try:
        quotes = kite.quote(tokens_q)
    except Exception as e:
        print(f"[Hedge] Quote fetch failed for {option_type}: {e}", flush=True)
        return None

    # Find cheapest option ₹0.05-max_price (prefer cheapest for least cost)
    best = None
    best_ltp = float("inf")
    for _, inst in batch:
        q = quotes.get(f"NFO:{inst['tradingsymbol']}", {})
        ltp = q.get("last_price", 0)
        if ltp < 0.05 or ltp > max_price:
            continue
        if ltp < best_ltp:
            best_ltp = ltp
            best = {
                "strike": int(inst["strike"]),
                "symbol": inst["tradingsymbol"],
                "token": inst["instrument_token"],
                "ltp": ltp,
            }
    if best is None:
        prices = []
        for _, inst in batch[:5]:
            q = quotes.get(f"NFO:{inst['tradingsymbol']}", {})
            prices.append(f"{inst['tradingsymbol']}=₹{q.get('last_price', 0)}")
        print(f"[Hedge] No {option_type} in ₹0.05-{max_price} range. Top 5: {', '.join(prices)}", flush=True)
    return best


@app.get("/options/live-strikes/{underlying}")
def options_live_strikes(underlying: str, otm: int = 3):
    """Return dynamic CE/PE strikes + live option LTP based on current spot price."""
    _require_auth()
    try:
        kite = _kite()
        instruments = _get_nfo_instruments()
        # Get spot price
        if not any(c.isdigit() for c in underlying):
            fut = get_near_month_futures(kite, underlying)
            spot = kite.ltp([f"NFO:{fut['tradingsymbol']}"])[f"NFO:{fut['tradingsymbol']}"]["last_price"]
        else:
            spot = kite.ltp([f"NFO:{underlying}"])[f"NFO:{underlying}"]["last_price"]

        # Compute OTM strikes
        gaps = {"BANKNIFTY": 100, "NIFTY": 50, "FINNIFTY": 50, "MIDCPNIFTY": 25}
        gap = gaps.get(underlying.upper(), 50)
        atm = round(spot / gap) * gap
        ce_strike = int(atm + gap * otm)
        pe_strike = int(atm - gap * otm)

        # Find nearest expiry
        today = datetime.date.today()
        expiries = sorted(set(
            inst["expiry"] for inst in instruments
            if inst["name"].upper() == underlying.upper()
            and inst["instrument_type"] in ("CE", "PE")
            and inst["expiry"] >= today
        ))
        if not expiries:
            raise HTTPException(status_code=404, detail="No expiries found")
        exp_date = expiries[0]

        # Find option instruments
        ce_inst = pe_inst = None
        for inst in instruments:
            if (inst["name"].upper() == underlying.upper()
                    and inst["expiry"] == exp_date
                    and inst["strike"] == ce_strike
                    and inst["instrument_type"] == "CE"):
                ce_inst = inst
            if (inst["name"].upper() == underlying.upper()
                    and inst["expiry"] == exp_date
                    and inst["strike"] == pe_strike
                    and inst["instrument_type"] == "PE"):
                pe_inst = inst

        # Get live LTP for both
        tokens = []
        if ce_inst:
            tokens.append(f"NFO:{ce_inst['tradingsymbol']}")
        if pe_inst:
            tokens.append(f"NFO:{pe_inst['tradingsymbol']}")
        quotes = kite.quote(tokens) if tokens else {}

        ce_ltp = 0.0
        pe_ltp = 0.0
        ce_token = 0
        pe_token = 0
        ce_symbol = ""
        pe_symbol = ""
        if ce_inst:
            q = quotes.get(f"NFO:{ce_inst['tradingsymbol']}", {})
            ce_ltp = q.get("last_price", 0)
            ce_token = ce_inst["instrument_token"]
            ce_symbol = ce_inst["tradingsymbol"]
        if pe_inst:
            q = quotes.get(f"NFO:{pe_inst['tradingsymbol']}", {})
            pe_ltp = q.get("last_price", 0)
            pe_token = pe_inst["instrument_token"]
            pe_symbol = pe_inst["tradingsymbol"]

        return {
            "spot": spot,
            "atm": atm,
            "gap": gap,
            "expiry": exp_date.isoformat(),
            "ce_strike": ce_strike,
            "pe_strike": pe_strike,
            "ce_ltp": ce_ltp,
            "pe_ltp": pe_ltp,
            "ce_token": ce_token,
            "pe_token": pe_token,
            "ce_symbol": ce_symbol,
            "pe_symbol": pe_symbol,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Trade Execution Endpoints ─────────────────────────────────────────────────

class PlaceTradeRequest(BaseModel):
    underlying: str = "NIFTY"
    expiry: str
    strike: int
    option_type: str   # CE or PE
    lots: int = 1
    tp_pct: float = 20.0
    sl_pct: float = 20.0

class CloseTradeRequest(BaseModel):
    exit_reason: str = "MANUAL"  # MANUAL, SL, TP, SL_TRAIL, SIGNAL_FLIP


@app.post("/trade/place")
def place_trade(body: PlaceTradeRequest):
    """Sell an option and track the position."""
    _require_auth()
    global _trade_id_counter
    try:
        kite = _kite()
        instruments = _get_nfo_instruments()
        exp_date = datetime.date.fromisoformat(body.expiry)

        # Find the instrument
        target = None
        for inst in instruments:
            if (inst["name"].upper() == body.underlying.upper()
                    and inst["expiry"] == exp_date
                    and inst["strike"] == body.strike
                    and inst["instrument_type"] == body.option_type.upper()):
                target = inst
                break

        if not target:
            raise HTTPException(status_code=404, detail="Option instrument not found")

        symbol = target["tradingsymbol"]
        token = target["instrument_token"]
        lot_size = target.get("lot_size", 1)
        qty = body.lots * lot_size

        # Get current premium
        q = kite.quote([f"NFO:{symbol}"])
        entry_price = q[f"NFO:{symbol}"]["last_price"]

        # Place sell order
        order_id = kite.place_order(
            variety="regular",
            exchange="NFO",
            tradingsymbol=symbol,
            transaction_type="SELL",
            quantity=qty,
            product="MIS",
            order_type="MARKET",
        )

        tp_price = round(entry_price * (1 - body.tp_pct / 100), 2)
        sl_price = round(entry_price * (1 + body.sl_pct / 100), 2)

        _trade_id_counter += 1
        position = {
            "id": _trade_id_counter,
            "underlying": body.underlying.upper(),
            "symbol": symbol,
            "token": token,
            "strike": body.strike,
            "option_type": body.option_type.upper(),
            "lots": body.lots,
            "lot_size": lot_size,
            "qty": qty,
            "entry_price": entry_price,
            "current_price": entry_price,
            "exit_price": None,
            "pnl": 0.0,
            "pnl_total": 0.0,
            "tp_pct": body.tp_pct,
            "sl_pct": body.sl_pct,
            "tp_price": tp_price,
            "sl_price": sl_price,
            "status": "OPEN",
            "entry_time": datetime.datetime.now().isoformat(),
            "exit_time": None,
            "exit_reason": None,
            "order_id": str(order_id),
        }
        _positions.append(position)
        return position
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/trade/close/{trade_id}")
def close_trade(trade_id: int, body: CloseTradeRequest):
    """Close an open position."""
    _require_auth()
    try:
        pos = None
        for p in _positions:
            if p["id"] == trade_id and p["status"] == "OPEN":
                pos = p
                break
        if not pos:
            raise HTTPException(status_code=404, detail="Open position not found")

        kite = _kite()
        symbol = pos["symbol"]

        # Get exit price
        q = kite.quote([f"NFO:{symbol}"])
        exit_price = q[f"NFO:{symbol}"]["last_price"]

        # Place buy order to close
        kite.place_order(
            variety="regular",
            exchange="NFO",
            tradingsymbol=symbol,
            transaction_type="BUY",
            quantity=pos["qty"],
            product="MIS",
            order_type="MARKET",
        )

        pnl_per_unit = pos["entry_price"] - exit_price  # sell - buy for option selling
        pos["exit_price"] = exit_price
        pos["current_price"] = exit_price
        pos["pnl"] = round(pnl_per_unit, 2)
        pos["pnl_total"] = round(pnl_per_unit * pos["qty"], 2)
        pos["status"] = "CLOSED"
        pos["exit_time"] = datetime.datetime.now().isoformat()
        pos["exit_reason"] = body.exit_reason
        return pos
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/trade/positions")
def get_positions(status: str = ""):
    """Return positions. ?status=OPEN or ?status=CLOSED or all."""
    if status:
        return {"positions": [p for p in _positions if p["status"] == status.upper()]}
    return {"positions": _positions}


@app.post("/trade/simulate")
def simulate_trades(body: PlaceTradeRequest, date: str = ""):
    """Simulate option selling on historical data — returns position-like entries with P&L."""
    _require_auth()
    try:
        kite = _kite()
        instruments = _get_nfo_instruments()
        exp_date = datetime.date.fromisoformat(body.expiry)

        # Find CE and PE instruments
        target_ce = target_pe = None
        for inst in instruments:
            if (inst["name"].upper() == body.underlying.upper()
                    and inst["expiry"] == exp_date
                    and inst["strike"] == body.strike):
                if inst["instrument_type"] == "CE":
                    target_ce = inst
                elif inst["instrument_type"] == "PE":
                    target_pe = inst

        target = target_ce if body.option_type.upper() == "CE" else target_pe
        if not target:
            raise HTTPException(status_code=404, detail="Option instrument not found")

        lot_size = target.get("lot_size", 1)
        date_str = date or datetime.date.today().isoformat()
        # Get intraday data for the option
        raw = kite.historical_data(
            target["instrument_token"],
            date_str, date_str,
            "15minute"
        )
        if not raw:
            return {"positions": [], "message": "No data for this date"}

        entry = raw[0]
        entry_price = entry["open"]
        tp_price = round(entry_price * (1 - body.tp_pct / 100), 2)
        sl_price = round(entry_price * (1 + body.sl_pct / 100), 2)

        sim_positions = []
        global _trade_id_counter
        _trade_id_counter += 1
        pos = {
            "id": _trade_id_counter,
            "underlying": body.underlying.upper(),
            "symbol": target["tradingsymbol"],
            "token": target["instrument_token"],
            "strike": body.strike,
            "option_type": body.option_type.upper(),
            "lots": body.lots,
            "lot_size": lot_size,
            "qty": body.lots * lot_size,
            "entry_price": entry_price,
            "current_price": entry_price,
            "exit_price": None,
            "pnl": 0.0,
            "pnl_total": 0.0,
            "tp_pct": body.tp_pct,
            "sl_pct": body.sl_pct,
            "tp_price": tp_price,
            "sl_price": sl_price,
            "status": "OPEN",
            "entry_time": str(entry.get("date", date_str)),
            "exit_time": None,
            "exit_reason": None,
            "order_id": "SIM",
        }

        # Walk through candles to check TP/SL
        for candle in raw[1:]:
            high = candle["high"]
            low = candle["low"]
            close = candle["close"]

            # SL hit (price went above sl_price for sell position)
            if high >= sl_price:
                pos["exit_price"] = sl_price
                pos["current_price"] = sl_price
                pnl = entry_price - sl_price
                pos["pnl"] = round(pnl, 2)
                pos["pnl_total"] = round(pnl * pos["qty"], 2)
                pos["status"] = "CLOSED"
                pos["exit_time"] = str(candle.get("date", ""))
                pos["exit_reason"] = "SL"
                break

            # TP hit (price went below tp_price for sell position)
            if low <= tp_price:
                pos["exit_price"] = tp_price
                pos["current_price"] = tp_price
                pnl = entry_price - tp_price
                pos["pnl"] = round(pnl, 2)
                pos["pnl_total"] = round(pnl * pos["qty"], 2)
                pos["status"] = "CLOSED"
                pos["exit_time"] = str(candle.get("date", ""))
                pos["exit_reason"] = "TP"
                break

            # Update current price
            pos["current_price"] = close
            pnl = entry_price - close
            pos["pnl"] = round(pnl, 2)
            pos["pnl_total"] = round(pnl * pos["qty"], 2)

        # If still open at end of day, close at last candle
        if pos["status"] == "OPEN" and raw:
            last = raw[-1]
            pos["exit_price"] = last["close"]
            pos["current_price"] = last["close"]
            pnl = entry_price - last["close"]
            pos["pnl"] = round(pnl, 2)
            pos["pnl_total"] = round(pnl * pos["qty"], 2)
            pos["status"] = "CLOSED"
            pos["exit_time"] = str(last.get("date", ""))
            pos["exit_reason"] = "EOD"

        sim_positions.append(pos)
        return {"positions": sim_positions}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


class StepTradesRequest(BaseModel):
    underlying: str = "NIFTY"
    expiry: Optional[str] = None
    strike_ce: int = 0
    strike_pe: int = 0
    exchange: str = "NFO"
    interval: int = 15
    date: Optional[str] = None
    lots: int = 1
    tp_pct: float = 20.0
    sl_pct: float = 20.0
    otm_level: int = 3


@app.post("/candles/{symbol}/step-trades")
def step_trades(symbol: str, body: StepTradesRequest):
    """Return underlying candles with aligned CE/PE option prices per candle for step-through trading."""
    _require_auth()
    try:
        kite = _kite()
        instruments = _get_nfo_instruments()
        date_str = body.date or datetime.date.today().isoformat()
        interval_str = f"{body.interval}minute"

        # Get underlying candles
        if body.exchange.upper() == "NFO" and not any(c.isdigit() for c in symbol):
            fut = get_near_month_futures(kite, symbol)
            tok = fut["instrument_token"]
        else:
            from kite_data import get_instrument_token
            tok = get_instrument_token(kite, symbol, body.exchange)

        raw = kite.historical_data(tok, date_str, date_str, interval_str)
        if not raw:
            return {"candles": [], "message": "No data"}

        # Auto-detect expiry if not provided: nearest expiry >= date
        if body.expiry:
            exp_date = datetime.date.fromisoformat(body.expiry)
        else:
            ref_date = datetime.date.fromisoformat(date_str)
            expiries = sorted({
                inst["expiry"] for inst in instruments
                if inst["name"].upper() == symbol.upper()
                and inst["instrument_type"] == "CE"
                and inst["expiry"] >= ref_date
            })
            if not expiries:
                return {"candles": [], "message": "No expiry found for date"}
            exp_date = expiries[0]

        # Compute all unique OTM strikes needed across all candles
        gap = _strike_gap(symbol)
        otm = body.otm_level
        all_strikes = set()  # (type, strike)
        for c in raw:
            spot = c.get("close", 0)
            atm = round(spot / gap) * gap
            all_strikes.add(("CE", int(atm + gap * otm)))
            all_strikes.add(("PE", int(atm - gap * otm)))

        # Find and fetch historical data for each unique option instrument
        option_data = {}  # "CE_25200" -> {sym, lot_size, by_time}
        lot_size = 1
        for opt_type, strike in all_strikes:
            for inst in instruments:
                if (inst["name"].upper() == symbol.upper()
                        and inst["expiry"] == exp_date
                        and inst["instrument_type"] == opt_type
                        and inst["strike"] == strike):
                    hist = kite.historical_data(
                        inst["instrument_token"], date_str, date_str, interval_str) or []
                    by_time = {}
                    for h in hist:
                        t = str(h.get("date", ""))[:16]
                        by_time[t] = h
                    key = f"{opt_type}_{strike}"
                    option_data[key] = {
                        "tradingsymbol": inst["tradingsymbol"],
                        "lot_size": inst.get("lot_size", 1),
                        "by_time": by_time,
                    }
                    lot_size = inst.get("lot_size", 1)
                    break

        # Build strikes_info for frontend
        strikes_info = {}
        for key, od in option_data.items():
            strikes_info[key] = {
                "tradingsymbol": od["tradingsymbol"],
                "lot_size": od["lot_size"],
            }

        result = []
        for c in raw:
            t = str(c.get("date", ""))[:16]
            spot = c.get("close", 0)
            atm = round(spot / gap) * gap
            ce_strike = int(atm + gap * otm)
            pe_strike = int(atm - gap * otm)

            # Dynamic strike option prices
            ce_key = f"CE_{ce_strike}"
            pe_key = f"PE_{pe_strike}"
            ce = option_data.get(ce_key, {}).get("by_time", {}).get(t, {})
            pe = option_data.get(pe_key, {}).get("by_time", {}).get(t, {})

            # All available option prices for this timestamp
            opts = {}
            for okey, od in option_data.items():
                cd = od["by_time"].get(t)
                if cd:
                    opts[okey] = {
                        "open": cd.get("open", 0),
                        "high": cd.get("high", 0),
                        "low": cd.get("low", 0),
                        "close": cd.get("close", 0),
                    }

            result.append({
                "time": t,
                "open": c.get("open", 0),
                "high": c.get("high", 0),
                "low": c.get("low", 0),
                "close": c.get("close", 0),
                "volume": c.get("volume", 0),
                "ce_strike": ce_strike,
                "pe_strike": pe_strike,
                "ce_open": ce.get("open", 0),
                "ce_high": ce.get("high", 0),
                "ce_low": ce.get("low", 0),
                "ce_close": ce.get("close", 0),
                "pe_open": pe.get("open", 0),
                "pe_high": pe.get("high", 0),
                "pe_low": pe.get("low", 0),
                "pe_close": pe.get("close", 0),
                "options": opts,
            })

        return {
            "candles": result,
            "expiry": exp_date.isoformat(),
            "lot_size": lot_size,
            "strikes_info": strikes_info,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Margin Calculation ────────────────────────────────────────────────────────

class MarginRequest(BaseModel):
    tradingsymbol: str
    exchange: str = "NFO"
    transaction_type: str = "SELL"
    order_type: str = "MARKET"
    quantity: int = 1
    price: float = 0
    product: str = "MIS"
    variety: str = "regular"

@app.post("/margins/order")
def get_order_margin(body: MarginRequest):
    """Calculate margin required for an order using Kite API."""
    _require_auth()
    try:
        kite = _kite()
        params = [{
            "tradingsymbol": body.tradingsymbol,
            "exchange": body.exchange,
            "transaction_type": body.transaction_type,
            "order_type": body.order_type,
            "quantity": body.quantity,
            "price": body.price,
            "product": body.product,
            "variety": body.variety,
        }]
        result = kite.order_margins(params)
        if result and len(result) > 0:
            m = result[0]
            return {
                "total": m.get("total", 0),
                "type": m.get("type", ""),
                "tradingsymbol": body.tradingsymbol,
                "charges": {
                    "total": m.get("charges", {}).get("total_charges", 0) if isinstance(m.get("charges"), dict) else 0,
                },
                "pnl": m.get("pnl", {}),
            }
        return {"total": 0, "error": "No margin data returned"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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


def _candle_pattern(c: dict, prev: dict, lv: camarilla.CamarillaLevels) -> str:
    """Detect candlestick patterns (engulfing, shooting star, hammer) near Camarilla levels.
    Returns pattern label or empty string."""
    if prev is None:
        return ""
    high  = c.get("high", 0)
    low   = c.get("low", 0)
    close = c.get("close", 0)
    opn   = c.get("open", 0)
    p_close = prev.get("close", 0)
    p_opn   = prev.get("open", 0)
    body = abs(close - opn)
    rng  = high - low
    if rng <= 0:
        return ""
    upper_wick = high - max(close, opn)
    lower_wick = min(close, opn) - low
    p_body_top = max(p_close, p_opn)
    p_body_bot = min(p_close, p_opn)
    cur_body_top = max(close, opn)
    cur_body_bot = min(close, opn)

    # Check if candle is near any Camarilla level (within 0.1% of close)
    lvls = lv.as_dict()
    threshold = close * 0.001 if close > 0 else 10
    near_support = False
    near_resist  = False
    near_name    = ""
    support_keys = {"S3", "S4", "S5", "S6", "S7", "PP"}
    resist_keys  = {"H3", "H4", "H5", "H6", "H7"}
    # Drop PP from consideration if it overlaps a Camarilla level (0.15%)
    pp_val = lvls.get("PP", 0)
    if pp_val and pp_val > 0:
        pp_tol = pp_val * 0.0015
        cam_vals = [v for k, v in lvls.items()
                    if k != "PP" and isinstance(v, (int, float)) and v > 0
                    and k not in ("prev_high", "prev_low", "prev_close")]
        if any(abs(pp_val - cv) <= pp_tol for cv in cam_vals):
            support_keys = support_keys - {"PP"}
    for k, v in lvls.items():
        if not isinstance(v, (int, float)) or v <= 0:
            continue
        if abs(close - v) <= threshold or abs(low - v) <= threshold or abs(high - v) <= threshold:
            kup = k.upper()
            if kup in resist_keys or (kup.startswith("H") and kup[1:].isdigit()):
                near_resist = True
                near_name = k.upper()
            elif kup in support_keys or (kup.startswith("S") and kup[1:].isdigit()):
                near_support = True
                near_name = k.upper()

    if not near_support and not near_resist:
        return ""

    patterns = []

    # Shooting Star: small body at bottom, long upper wick (≥2x body), near resistance
    if near_resist and upper_wick >= body * 2 and lower_wick < body * 0.5 and body > 0:
        patterns.append("🔴 Shooting Star %s" % near_name)

    # Hammer: small body at top, long lower wick (≥2x body), near support
    if near_support and lower_wick >= body * 2 and upper_wick < body * 0.5 and body > 0:
        patterns.append("🟢 Hammer %s" % near_name)

    # Bearish Engulfing: current bearish body fully engulfs previous bullish body, near resistance
    if (near_resist and close < opn and p_close > p_opn
            and cur_body_top >= p_body_top and cur_body_bot <= p_body_bot
            and body > abs(p_close - p_opn) * 0.5):
        patterns.append("🔴 Bear Engulf %s" % near_name)

    # Bullish Engulfing: current bullish body fully engulfs previous bearish body, near support
    if (near_support and close > opn and p_close < p_opn
            and cur_body_top >= p_body_top and cur_body_bot <= p_body_bot
            and body > abs(p_close - p_opn) * 0.5):
        patterns.append("🟢 Bull Engulf %s" % near_name)

    return patterns[0] if patterns else ""


def _vol_signal(vol: int, avg_vol: float, is_bullish: bool) -> str:
    """Classify volume as buying/selling pressure with strength."""
    if vol <= 0:
        return "—"
    if avg_vol <= 0:
        # avg not available — show raw volume
        if vol >= 1_000_000:
            return "%.1fM" % (vol / 1_000_000)
        if vol >= 1_000:
            return "%dK" % (vol // 1_000)
        return str(vol)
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
    Returns (score, label, breakdown) where breakdown is a dict of raw pts per factor."""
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

    # Track per-factor contributions: positive = sell bias, negative = buy bias
    bd = {}  # breakdown

    # 1. Buy/Sell pressure (max 30)
    b1, s1 = 0, 0
    if bp >= 70: b1 += 20
    elif bp >= 50: b1 += 10
    if sp >= 70: s1 += 20
    elif sp >= 50: s1 += 10
    if bp <= 30: s1 += 10
    if sp <= 30: b1 += 10
    buy_pts += b1; sell_pts += s1
    bd["pressure"] = s1 - b1  # +ve = sell, -ve = buy

    # 2. Volume side + strength (max 20)
    b2, s2 = 0, 0
    if "▲▲" in vol_sig:
        if "BUY" in vol_sig: b2 += 20
        elif "SELL" in vol_sig: s2 += 20
    elif "▲" in vol_sig:
        if "BUY" in vol_sig: b2 += 15
        elif "SELL" in vol_sig: s2 += 15
    elif "LOW" in vol_sig:
        pass
    else:
        if "BUY" in vol_sig: b2 += 5
        elif "SELL" in vol_sig: s2 += 5
    buy_pts += b2; sell_pts += s2
    bd["volume"] = s2 - b2

    # 3. Flow (max 15)
    b3, s3 = 0, 0
    if "CONT ↑" in flow: b3 += 15
    elif "CONT ↓" in flow: s3 += 15
    elif "REV ↑" in flow: b3 += 15
    elif "REV ↓" in flow: s3 += 15
    elif "PULL ↑" in flow: b3 -= 5
    elif "PULL ↓" in flow: s3 -= 5
    elif "INSIDE" in flow:
        pass
    buy_pts += b3; sell_pts += s3
    bd["flow"] = s3 - b3

    # 4. Trend + RSI (max 10 each, combined max 15)
    b4, s4 = 0, 0
    if trend == "UP": b4 += 5
    elif trend == "DOWN": s4 += 5
    rsi_sig = c.get("rsi_signal", "")
    if "Overbought" in rsi_sig or rsi_sig == "OB Strong": s4 += 10
    elif "Oversold" in rsi_sig or rsi_sig == "OS Strong": b4 += 10
    elif rsi_sig == "Bullish": b4 += 5
    elif rsi_sig == "Bearish": s4 += 5
    buy_pts += b4; sell_pts += s4
    bd["trend"] = s4 - b4

    # 5. Zone position (max 15)
    b5, s5 = 0, 0
    sell_zones = {"BELOW_S7", "S7_S6", "S6_S5", "S5_S4", "S4_S3"}
    buy_zones = {"ABOVE_H7", "H6_H7", "H5_H6", "H4_H5", "H3_H4"}
    if zone in sell_zones: s5 += 15
    elif zone in buy_zones: b5 += 15
    elif zone == "CENTRAL":
        b5 += 3; s5 += 3
    buy_pts += b5; sell_pts += s5
    bd["zone"] = s5 - b5

    # 6. Strategy type (max 10)
    b6, s6 = 0, 0
    if strat == "BREAKOUT":
        if sig == "BUY": b6 += 10
        elif sig == "SELL": s6 += 10
    elif strat == "REVERSAL":
        if sig == "BUY": b6 += 5
        elif sig == "SELL": s6 += 5
    buy_pts += b6; sell_pts += s6
    bd["strat"] = s6 - b6

    # 7. S/R flip detection (max 15)
    b7, s7 = 0, 0
    if prev and lv:
        prev_close = prev.get("close", 0)
        if prev_close < lv.s3 and high >= lv.s3 * 0.999 and close < lv.s3:
            s7 += 15
        if prev_close > lv.h3 and low <= lv.h3 * 1.001 and close > lv.h3:
            b7 += 15
        if prev_close < lv.s4 and high >= lv.s4 * 0.999 and close < lv.s4:
            s7 += 10
        if prev_close > lv.h4 and low <= lv.h4 * 1.001 and close > lv.h4:
            b7 += 10
    buy_pts += b7; sell_pts += s7
    bd["flip"] = s7 - b7

    # 8. Level break quality (max 15)
    b8, s8 = 0, 0
    if lv:
        close_to_level = False
        for lvl in [lv.s3, lv.s4, lv.h3, lv.h4]:
            if lvl > 0 and abs(close - lvl) / lvl < 0.001:
                close_to_level = True
                break
        if close_to_level:
            if sig == "BUY": b8 -= 5
            elif sig == "SELL": s8 -= 5
        if close < lv.s4:
            s8 += 10
        elif close > lv.h4:
            b8 += 10
    buy_pts += b8; sell_pts += s8
    bd["lvl_brk"] = s8 - b8

    # 9. OI activity (max 15)
    b9, s9 = 0, 0
    oi_sig = c.get("oi_signal", "—")
    if "Long Build" in oi_sig:
        b9 += 15
    elif "Short Cover" in oi_sig:
        b9 += 10
    elif "Short Build" in oi_sig:
        s9 += 15
    elif "Long Unwind" in oi_sig:
        s9 += 10
    buy_pts += b9; sell_pts += s9
    bd["oi"] = s9 - b9

    # 10. Level Signal — L.Signal (max 15, only reliable types)
    b10, s10 = 0, 0
    lvl_sig = c.get("level_signal", "")
    if lvl_sig:
        if "False BO" in lvl_sig:
            s10 += 15
        elif "False BD" in lvl_sig:
            b10 += 15
        elif "Rej Fail(SELL)" in lvl_sig:
            s10 += 12
        elif "Rej Fail(BUY)" in lvl_sig:
            b10 += 12
        elif "Sell Rej" in lvl_sig:
            s10 += 10
        elif "Buy Rej" in lvl_sig:
            b10 += 10
    buy_pts += b10; sell_pts += s10
    bd["lvl_sig"] = s10 - b10

    # Normalize to 0-100 (keep 145 base — L.Signal is a bonus booster)
    max_possible = 145
    buy_score = max(0, min(100, round(buy_pts / max_possible * 100)))
    sell_score = max(0, min(100, round(sell_pts / max_possible * 100)))

    if buy_score >= 60 and buy_score > sell_score:
        label = "STRONG BUY" if buy_score >= 80 else "BUY"
        return buy_score, "%s %d" % (label, buy_score), bd
    elif sell_score >= 60 and sell_score > buy_score:
        label = "STRONG SELL" if sell_score >= 80 else "SELL"
        return sell_score, "%s %d" % (label, sell_score), bd
    else:
        score = max(buy_score, sell_score)
        if buy_score > sell_score + 5:
            return score, "WEAK BUY %d" % score, bd
        elif sell_score > buy_score + 5:
            return score, "WEAK SELL %d" % score, bd
        else:
            return score, "WEAK — %d" % score, bd


def _ema_signal(close: float, ema1: float, ema2: float,
                ema1_period: int, ema2_period: int,
                high: float = 0, low: float = 0) -> str:
    """EMA band position signal.
    Returns: Above/Below EMA<short>, Above/Below EMA<long>, In Band,
             Above Band, Below Band.
    Touch = close within 0.02% OR candle high/low touches the EMA.
    Direction is based on close vs EMA.
    """
    if ema1 <= 0 or ema2 <= 0 or close <= 0:
        return ""
    upper = max(ema1, ema2)
    lower = min(ema1, ema2)
    close_thr = close * 0.0006   # 0.06% — close proximity (~15 pts at 25k)
    short_p = min(ema1_period, ema2_period)
    long_p  = max(ema1_period, ema2_period)
    short_v = ema1 if ema1_period <= ema2_period else ema2
    long_v  = ema1 if ema1_period > ema2_period else ema2

    def _touch(ema_val: float) -> bool:
        if abs(close - ema_val) <= close_thr:
            return True
        if high > 0 and low > 0 and low <= ema_val <= high:
            return True
        return False

    # Check In Band first — close between both EMAs
    if lower <= close <= upper:
        return "In Band"
    if _touch(short_v):
        direction = "Above" if close >= short_v else "Below"
        return "%s EMA%d" % (direction, short_p)
    if _touch(long_v):
        direction = "Above" if close >= long_v else "Below"
        return "%s EMA%d" % (direction, long_p)
    if close > upper:
        return "Above Band"
    return "Below Band"




def _compute_rsi(closes: list, period: int = 14) -> float:
    """Compute RSI for a list of closes using Wilder's smoothed method. Returns 0-100 or -1."""
    n = len(closes)
    if n < period + 1:
        return -1
    # Initial SMA for first `period` deltas
    avg_gain = 0.0
    avg_loss = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d > 0:
            avg_gain += d
        else:
            avg_loss -= d
    avg_gain /= period
    avg_loss /= period
    # Wilder's smoothing for remaining deltas
    for i in range(period + 1, n):
        d = closes[i] - closes[i - 1]
        g = d if d > 0 else 0.0
        l = -d if d < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 1)


def _rsi_signal(rsi: float) -> str:
    """Classify RSI value into a signal string."""
    if rsi < 0:
        return ""
    if rsi >= 75:
        return "OB Strong"
    if rsi >= 70:
        return "Overbought"
    if rsi <= 25:
        return "OS Strong"
    if rsi <= 30:
        return "Oversold"
    if rsi >= 60:
        return "Bullish"
    if rsi <= 40:
        return "Bearish"
    return "Neutral"


# ── Bollinger Bands ───────────────────────────────────────────────────────────

def _compute_bb(closes: list, period: int = 20, num_std: float = 2.0):
    """Compute Bollinger Band values from a list of closes.
    Returns (sma, upper, lower, bandwidth, pct_b) or None if not enough data."""
    if len(closes) < period:
        return None
    window = closes[-period:]
    sma = sum(window) / period
    variance = sum((x - sma) ** 2 for x in window) / period
    std = variance ** 0.5
    upper = round(sma + num_std * std, 2)
    lower = round(sma - num_std * std, 2)
    bandwidth = round((upper - lower) / sma * 100, 3) if sma > 0 else 0
    band_range = upper - lower
    pct_b = round((closes[-1] - lower) / band_range * 100, 1) if band_range > 0 else 50.0
    return {"sma": round(sma, 2), "upper": upper, "lower": lower,
            "bandwidth": bandwidth, "pct_b": pct_b}


def _bb_signal(bb: dict, close: float, high: float, low: float,
               prev_bb: dict = None, prev_close: float = 0) -> str:
    """Generate Bollinger Band signal.
    
    Signals:
      Squeeze       — bandwidth < 1.0% (low volatility, big move coming)
      Touch Upper   — high touched upper band, close back inside (sell exhaustion)
      Touch Lower   — low touched lower band, close back inside (buy exhaustion)
      Ride Upper    — close above upper band (strong uptrend)
      Ride Lower    — close below lower band (strong downtrend)
      Expand Up     — bandwidth expanding + close above SMA (bullish expansion)
      Expand Down   — bandwidth expanding + close below SMA (bearish expansion)
      Above Mid     — close above SMA (mild bullish)
      Below Mid     — close below SMA (mild bearish)
    """
    if not bb:
        return ""
    upper = bb["upper"]
    lower = bb["lower"]
    sma = bb["sma"]
    bw = bb["bandwidth"]
    pct_b = bb["pct_b"]
    
    # Squeeze detection: bandwidth < 1.0%
    if bw < 1.0:
        return "\U0001f7e1 Squeeze"  # yellow circle
    
    # Band touch/pierce detection
    touched_upper = high >= upper
    touched_lower = low <= lower
    close_inside = lower <= close <= upper
    
    # Riding bands (close outside)
    if close > upper:
        return "\U0001f7e2 Ride Upper"
    if close < lower:
        return "\U0001f534 Ride Lower"
    
    # Touch + reversal back inside (exhaustion)
    if touched_upper and close_inside and close < high:
        body_top = max(close, bb.get("open", close)) if "open" in bb else close
        wick_ratio = (high - body_top) / (high - low) if high > low else 0
        if wick_ratio >= 0.3 or pct_b < 85:
            return "\U0001f534 Rev Sell \u2193"  # sell reversal — rejected at upper band
    
    if touched_lower and close_inside and close > low:
        body_bot = min(close, bb.get("open", close)) if "open" in bb else close
        wick_ratio = (body_bot - low) / (high - low) if high > low else 0
        if wick_ratio >= 0.3 or pct_b > 15:
            return "\U0001f7e2 Rev Buy \u2191"  # buy reversal — rejected at lower band
    
    # Expansion detection (bandwidth increasing vs previous)
    if prev_bb and prev_bb.get("bandwidth", 0) > 0:
        bw_chg = bw - prev_bb["bandwidth"]
        if bw_chg > 0.1:  # expanding
            if close > sma:
                return "\U0001f7e2 Expand Up"
            else:
                return "\U0001f534 Expand Down"
    
    # Default: position relative to SMA
    if close > sma:
        return "Above Mid"
    else:
        return "Below Mid"


# ── Stochastic RSI ────────────────────────────────────────────────────────────

def _compute_stoch_rsi(closes: list, rsi_period: int = 14, stoch_period: int = 14,
                       k_smooth: int = 3, d_smooth: int = 3):
    """Compute Stochastic RSI %K and %D from a list of closes.
    Returns {'k': float, 'd': float} or None if not enough data.
    Needs rsi_period + stoch_period + k_smooth + d_smooth - 2 closes minimum."""
    min_len = rsi_period + stoch_period + k_smooth + d_smooth
    if len(closes) < min_len:
        return None
    # Compute RSI series for each suffix of closes
    rsi_series = []
    for end in range(rsi_period + 1, len(closes) + 1):
        rsi_series.append(_compute_rsi(closes[:end], rsi_period))
    # Need at least stoch_period RSI values
    if len(rsi_series) < stoch_period:
        return None
    # Apply stochastic formula to RSI series → raw StochRSI
    raw = []
    for i in range(stoch_period - 1, len(rsi_series)):
        window = rsi_series[i - stoch_period + 1:i + 1]
        lo = min(window)
        hi = max(window)
        if hi - lo > 0:
            raw.append((rsi_series[i] - lo) / (hi - lo) * 100)
        else:
            raw.append(50.0)
    if len(raw) < k_smooth:
        return None
    # %K = SMA of raw StochRSI
    k_vals = []
    for i in range(k_smooth - 1, len(raw)):
        k_vals.append(sum(raw[i - k_smooth + 1:i + 1]) / k_smooth)
    if len(k_vals) < d_smooth:
        return None
    # %D = SMA of %K
    d_vals = []
    for i in range(d_smooth - 1, len(k_vals)):
        d_vals.append(sum(k_vals[i - d_smooth + 1:i + 1]) / d_smooth)
    return {"k": round(k_vals[-1], 1), "d": round(d_vals[-1], 1)}


def _stoch_rsi_signal(sr: dict, prev_sr: dict = None) -> str:
    """Generate Stochastic RSI signal from %K/%D values.
    Buy:  %K crosses above %D in oversold zone (<20)
    Sell: %K crosses below %D in overbought zone (>80)
    """
    if not sr:
        return ""
    k, d = sr["k"], sr["d"]
    prev_k = prev_sr["k"] if prev_sr else None
    prev_d = prev_sr["d"] if prev_sr else None
    # Crossover detection (needs previous values)
    if prev_k is not None and prev_d is not None:
        was_below = prev_k <= prev_d
        was_above = prev_k >= prev_d
        now_above = k > d
        now_below = k < d
        if was_below and now_above and k <= 25:
            return "\U0001f7e2 Buy"
        if was_above and now_below and k >= 75:
            return "\U0001f534 Sell"
        # Near extreme zones without crossover
        if was_below and now_above and k <= 40:
            return "\U0001f7e2 Lean Buy"
        if was_above and now_below and k >= 60:
            return "\U0001f534 Lean Sell"
    # Zone-only signals (no crossover data)
    if k <= 10:
        return "Oversold"
    if k >= 90:
        return "Overbought"
    return ""


def _rsi_divergence(candles: list, idx: int, lookback: int = 5) -> str:
    """Detect RSI divergence and momentum at candle index `idx`.
    
    Divergence (lookback over last N candles):
    - Bearish: price makes higher high but RSI makes lower high → reversal down (TP signal)
    - Bullish: price makes lower low but RSI makes higher low → reversal up (TP signal)
    
    Momentum (last 3 RSI values):
    - Rising: RSI increasing for 2+ candles → momentum building
    - Falling: RSI decreasing for 2+ candles → momentum fading
    
    Returns string like "Bear Div ↓", "Bull Div ↑", "Rising ↑", "Falling ↓", or ""
    """
    if idx < 2:
        return ""
    
    # Current candle
    cur = candles[idx]
    cur_rsi = cur.get("rsi", -1)
    if cur_rsi < 0:
        return ""
    
    # ── Momentum (last 3 RSI values) ──
    start = max(0, idx - 2)
    rsi_vals = [candles[j].get("rsi", -1) for j in range(start, idx + 1)]
    rsi_vals = [r for r in rsi_vals if r >= 0]
    momentum = ""
    if len(rsi_vals) >= 3:
        if rsi_vals[-1] > rsi_vals[-2] > rsi_vals[-3]:
            momentum = "↑"
        elif rsi_vals[-1] < rsi_vals[-2] < rsi_vals[-3]:
            momentum = "↓"
    
    # ── Divergence (scan lookback window for swing highs/lows) ──
    lb_start = max(0, idx - lookback)
    if idx - lb_start < 3:
        # Not enough candles for divergence
        if momentum:
            return "Rising %s" % momentum if momentum == "↑" else "Falling %s" % momentum
        return ""
    
    window = candles[lb_start:idx + 1]
    prices_high = [c.get("high", c.get("close", 0)) for c in window]
    prices_low  = [c.get("low", c.get("close", 0)) for c in window]
    rsis = [c.get("rsi", -1) for c in window]
    
    # Find previous swing high (highest price in window except last)
    if len(prices_high) >= 2:
        prev_hi_idx = max(range(len(prices_high) - 1), key=lambda j: prices_high[j])
        prev_hi_price = prices_high[prev_hi_idx]
        prev_hi_rsi = rsis[prev_hi_idx]
        cur_hi_price = prices_high[-1]
        cur_hi_rsi = rsis[-1]
        # Bearish divergence: price higher high, RSI lower high
        if (cur_hi_price > prev_hi_price and cur_hi_rsi >= 0 and prev_hi_rsi >= 0
                and cur_hi_rsi < prev_hi_rsi - 2 and cur_hi_rsi >= 50):
            return "Bear Div ↓"
    
    # Find previous swing low (lowest price in window except last)
    if len(prices_low) >= 2:
        prev_lo_idx = min(range(len(prices_low) - 1), key=lambda j: prices_low[j])
        prev_lo_price = prices_low[prev_lo_idx]
        prev_lo_rsi = rsis[prev_lo_idx]
        cur_lo_price = prices_low[-1]
        cur_lo_rsi = rsis[-1]
        # Bullish divergence: price lower low, RSI higher low
        if (cur_lo_price < prev_lo_price and cur_lo_rsi >= 0 and prev_lo_rsi >= 0
                and cur_lo_rsi > prev_lo_rsi + 2 and cur_lo_rsi <= 50):
            return "Bull Div ↑"
    
    if momentum:
        return "Rising %s" % momentum if momentum == "↑" else "Falling %s" % momentum
    return ""


def _rsi_trade_signal(candle: dict) -> None:
    """Combine Fib + VWAP + EMA + RSI into a unified trade signal in rsi_trade_signal field.
    
    Logic:
    - Count bullish/bearish votes from each indicator
    - RSI extreme (OB/OS) counts as 2 votes
    - Divergence = strong reversal warning (overrides to TP/reversal signal)
    - Need ≥3 votes for signal, ≥4 for strong signal
    """
    fib = candle.get("fib_signal", "")
    vwap = candle.get("vwap_signal", "")
    ema = candle.get("ema_signal", "")
    rsi_sig = candle.get("rsi_signal", "")
    rsi_val = candle.get("rsi", -1)
    rsi_div = candle.get("rsi_divergence", "")

    if rsi_val < 0:
        candle["rsi_trade_signal"] = ""
        return

    # Divergence takes priority — it's a reversal/TP warning
    if "Bear Div" in rsi_div:
        candle["rsi_trade_signal"] = "⚠️ Bear Div"
        return
    if "Bull Div" in rsi_div:
        candle["rsi_trade_signal"] = "⚠️ Bull Div"
        return

    bull_votes = 0
    bear_votes = 0

    # Fib signal vote
    if "Buy" in fib and "Sell" not in fib:
        bull_votes += 1
    elif "Sell" in fib and "Buy" not in fib:
        bear_votes += 1

    # VWAP vote
    if "Above" in vwap or "BO VWAP" in vwap or "Buy Rej" in vwap:
        bull_votes += 1
    elif "Below" in vwap or "BD VWAP" in vwap or "Sell Rej" in vwap:
        bear_votes += 1

    # EMA vote
    if "Above" in ema:
        bull_votes += 1
    elif "Below" in ema or ema == "In Band":
        bear_votes += 1

    # RSI vote (extreme = 2 votes, moderate = 1)
    if rsi_sig in ("OS Strong", "Oversold"):
        bull_votes += 2
    elif rsi_sig == "Bullish":
        bull_votes += 1
    elif rsi_sig in ("OB Strong", "Overbought"):
        bear_votes += 2
    elif rsi_sig == "Bearish":
        bear_votes += 1

    # Momentum arrow suffix
    arrow = ""
    if "Rising" in rsi_div:
        arrow = " ↑"
    elif "Falling" in rsi_div:
        arrow = " ↓"

    total = bull_votes + bear_votes
    if total == 0:
        candle["rsi_trade_signal"] = ("Rising ↑" if "Rising" in rsi_div else "Falling ↓") if arrow else ""
        return

    if bull_votes >= 4:
        candle["rsi_trade_signal"] = "🟢 Strong Buy" + arrow
    elif bear_votes >= 4:
        candle["rsi_trade_signal"] = "🔴 Strong Sell" + arrow
    elif bull_votes >= 3 and bull_votes > bear_votes:
        candle["rsi_trade_signal"] = "🟢 Buy" + arrow
    elif bear_votes >= 3 and bear_votes > bull_votes:
        candle["rsi_trade_signal"] = "🔴 Sell" + arrow
    elif bull_votes > bear_votes:
        candle["rsi_trade_signal"] = "Lean Buy" + arrow
    elif bear_votes > bull_votes:
        candle["rsi_trade_signal"] = "Lean Sell" + arrow
    else:
        candle["rsi_trade_signal"] = ("Rising ↑" if "Rising" in rsi_div else "Falling ↓") if arrow else ""


def _reversal_signal(candle: dict, prev_candle: dict = None) -> str:
    """Detect high-probability reversal from confluence of Camarilla + BB + Fib + RSI + Vol + OI + VWAP + EMA.

    Returns '\U0001f7e2 Buy' or '\U0001f534 Sell' when enough signals align at a key level,
    or '' when no reversal detected.

    At key Camarilla level (S3-S5/H3-H5 or False BO/BD): need 2+ confirmations.
    Away from key level: need 4+ confirmations (very strong confluence only).
    """
    level_tag = candle.get("level_tag", "")
    level_signal = candle.get("level_signal", "")

    # Identify if price is at a key Camarilla reversal level
    at_support = False   # near support → potential buy reversal
    at_resist = False    # near resistance → potential sell reversal
    for tag in ("S3", "S4", "S5"):
        if tag in level_tag:
            at_support = True
    for tag in ("H3", "H4", "H5"):
        if tag in level_tag:
            at_resist = True
    # False breakout/breakdown = reversal at level
    if "False BO" in level_signal:
        at_resist = True
    if "False BD" in level_signal:
        at_support = True

    at_key_level = at_support or at_resist

    # Count buy/sell confluence from other indicators
    buy = 0
    sell = 0

    # BB signal
    bb = candle.get("bb_signal", "")
    if "Rev Buy" in bb or "Touch Lower" in bb:
        buy += 1
    elif "Rev Sell" in bb or "Touch Upper" in bb:
        sell += 1

    # Fib signal
    fib = candle.get("fib_signal", "")
    if "Buy" in fib and "Sell" not in fib:
        buy += 1
    elif "Sell" in fib and "Buy" not in fib:
        sell += 1

    # RSI extreme + divergence
    rsi = candle.get("rsi", -1)
    rsi_div = candle.get("rsi_divergence", "")
    if rsi >= 0:
        if rsi <= 30:
            buy += 1
        elif rsi >= 70:
            sell += 1
    if "Bull Div" in rsi_div:
        buy += 1
    elif "Bear Div" in rsi_div:
        sell += 1

    # VWAP signal
    vwap = candle.get("vwap_signal", "")
    if "Buy Rej" in vwap or "BO VWAP" in vwap:
        buy += 1
    elif "Sell Rej" in vwap or "BD VWAP" in vwap:
        sell += 1

    # OI signal
    oi = candle.get("oi_signal", "")
    if "Short Cover" in oi or "Long Build" in oi:
        buy += 1
    elif "Long Unwind" in oi or "Short Build" in oi:
        sell += 1

    # Volume divergence (price vs volume direction mismatch)
    if prev_candle:
        cur_cl = candle.get("close", 0)
        prev_cl = prev_candle.get("close", 0)
        cur_vol = candle.get("volume", 0)
        prev_vol = prev_candle.get("volume", 0)
        if prev_vol > 0 and cur_cl > prev_cl and cur_vol < prev_vol * 0.8:
            sell += 1  # price up but volume drying = sell warning
        elif prev_vol > 0 and cur_cl < prev_cl and cur_vol < prev_vol * 0.8:
            buy += 1   # price down but volume drying = buy warning

    # EMA signal
    ema = candle.get("ema_signal", "")
    if "Bull" in ema or "Cross Up" in ema or "Above" in ema:
        buy += 1
    elif "Bear" in ema or "Cross Down" in ema or "Below" in ema:
        sell += 1

    # Decision thresholds
    min_score = 2 if at_key_level else 4

    if at_support and buy >= min_score:
        return "\U0001f7e2 Buy"
    if at_resist and sell >= min_score:
        return "\U0001f534 Sell"
    # Strong confluence even without key level
    if buy >= 4:
        return "\U0001f7e2 Buy"
    if sell >= 4:
        return "\U0001f534 Sell"
    return ""


def _fib_vwap_override(candle: dict) -> None:
    """Override fib_signal when L.Signal + VWAP confirm a direction.

    Rule 1 — Price above VWAP + Level Breakdown → Sell
             Price below VWAP + Level Breakout  → Buy
    Rule 2 — Level Breakdown + VWAP BD (near/between) → Sell
             Level Breakout  + VWAP BO (near/between) → Buy
    Rule 3 — VWAP BO/BD alone → Buy/Sell
    Rule 4 — VWAP wick rejection → Buy/Sell

    Suppression — VWAP + EMA oppose a direction:
      Below VWAP + (Below Band|Near EMA) → no Buy allowed
      Above VWAP + (Above Band|Near EMA) → no Sell allowed
    This suppression applies to BOTH fresh fib signals AND override rules.
    """
    fib = candle.get("fib_signal", "")
    ls = candle.get("level_signal", "")
    vwap = candle.get("vwap_signal", "")
    ema = candle.get("ema_signal", "")

    # ── VWAP + EMA confluence — determine suppression ─────────────────
    vwap_bear = "Below" in vwap or "BD VWAP" in vwap or "Sell Rej VWAP" in vwap
    vwap_bull = "Above" in vwap or "BO VWAP" in vwap or "Buy Rej VWAP" in vwap
    ema_bear  = "Below" in ema or ema == "In Band"
    ema_bull  = "Above" in ema

    # Below EMA / In Band → no Buy (flip to Sell); Above EMA → no Sell
    suppress_buy  = ema_bear
    suppress_sell = ema_bull

    # ── Suppress fresh fib signals that contradict the confluence ─────
    has_fresh = ("Buy" in fib or "Sell" in fib) and "Continue" not in fib
    if has_fresh:
        fib_is_buy  = "Buy" in fib and "Sell" not in fib
        fib_is_sell = "Sell" in fib and "Buy" not in fib
        if fib_is_buy and suppress_buy:
            candle["fib_signal"] = "\U0001f534 Sell"  # flip Buy → Sell
        if fib_is_sell and suppress_sell:
            candle["fib_signal"] = ""   # wipe contradictory Sell
        return

    level_bd = "Breakdown" in ls and "False" not in ls
    level_bo = "Breakout" in ls and "False" not in ls
    # Distinguish S-level breakdowns (bearish) from H-level breakouts (bullish)
    level_bd_s = level_bd and any(("S%d" % n) in ls for n in range(3, 8))
    level_bo_h = level_bo and any(("H%d" % n) in ls for n in range(3, 8))
    vwap_above = vwap in ("Above",) or "Near From Above" in vwap
    vwap_below = vwap in ("Below",) or "Near From Below" in vwap
    vwap_bd = "BD VWAP" in vwap
    vwap_bo = "BO VWAP" in vwap
    vwap_rej_buy = "Rej VWAP" in vwap and "Buy" in vwap
    vwap_rej_sell = "Rej VWAP" in vwap and "Sell" in vwap

    # Rule 5: Breakdown S-level + Below VWAP + (Below Band | Near EMA) → Sell
    #         Breakout H-level + Above VWAP + (Above Band | Near EMA) → Buy
    if level_bd_s and vwap_bear and ema_bear:
        candle["fib_signal"] = "\U0001f534 Sell"
        return
    if level_bo_h and vwap_bull and ema_bull:
        candle["fib_signal"] = "\U0001f7e2 Buy"
        return

    # Rule 1: Price above VWAP but broke down a level → Sell
    #         Price below VWAP but broke out a level → Buy
    if level_bd and (vwap_above or vwap_bo) and not suppress_sell:
        candle["fib_signal"] = "\U0001f534 Sell"
    elif level_bo and (vwap_below or vwap_bd) and not suppress_buy:
        candle["fib_signal"] = "\U0001f7e2 Buy"
    # Rule 2: Near/between — both VWAP and level confirm same direction
    elif level_bd and vwap_bd and not suppress_sell:
        candle["fib_signal"] = "\U0001f534 Sell"
    elif level_bo and vwap_bo and not suppress_buy:
        candle["fib_signal"] = "\U0001f7e2 Buy"
    # Rule 3: VWAP crossover alone → Buy/Sell
    elif vwap_bo and not suppress_buy:
        candle["fib_signal"] = "\U0001f7e2 Buy"
    elif vwap_bd and not suppress_sell:
        candle["fib_signal"] = "\U0001f534 Sell"
    # Rule 4: VWAP wick rejection → Buy/Sell
    elif vwap_rej_buy and not suppress_buy:
        candle["fib_signal"] = "\U0001f7e2 Buy"
    elif vwap_rej_sell and not suppress_sell:
        candle["fib_signal"] = "\U0001f534 Sell"
    # Rule 6: Above VWAP + Above Band/Above EMA → Buy
    #         Below VWAP + Below Band/Below EMA → Sell
    elif vwap_bull and ema_bull:
        candle["fib_signal"] = "\U0001f7e2 Buy"
    elif vwap_bear and ema_bear:
        candle["fib_signal"] = "\U0001f534 Sell"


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

    # Candle pattern detection (engulfing, shooting star, hammer near levels)
    prev_c = prev_candles[-1] if prev_candles else None
    candle_pattern = _candle_pattern(c, prev_c, lv)

    trend = "—"
    return {**c, "zone": zone, "signal": sig, "strategy": strat,
            "reason": reason, "trend": trend, "vol_signal": vol_sig,
            "buy_pressure": buy_pressure, "sell_pressure": sell_pressure,
            "flow": flow, "candle_pattern": candle_pattern}


@app.get("/candles/{symbol}")
def get_candles(symbol: str, exchange: str = "NFO", interval: int = 15,
                date: Optional[str] = None, ema1: int = 5, ema2: int = 15):
    """Get candles for a symbol. Pass date=YYYY-MM-DD for historical, omit for today."""
    _require_auth()
    try:
        target_date = datetime.date.fromisoformat(date) if date else datetime.date.today()
        date_str = target_date.strftime("%Y-%m-%d")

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

        # ── VWAP computation for REST path ──
        _cum_tp_vol = 0.0
        _cum_vol = 0.0
        for i, c in enumerate(candles):
            tp = (c["high"] + c["low"] + c["close"]) / 3
            _cum_tp_vol += tp * c.get("volume", 0)
            _cum_vol += c.get("volume", 0)
            vwap_val = round(_cum_tp_vol / _cum_vol, 2) if _cum_vol > 0 else 0
            c["vwap"] = vwap_val
            c["vwap_signal"] = ""
            if vwap_val > 0 and c["close"] > 0:
                prev_close = candles[i - 1]["close"] if i > 0 else 0
                near = vwap_val * 0.001
                if prev_close > 0:
                    if prev_close < vwap_val and c["close"] > vwap_val:
                        c["vwap_signal"] = "\U0001f7e2 BO VWAP"
                    elif prev_close > vwap_val and c["close"] < vwap_val:
                        c["vwap_signal"] = "\U0001f534 BD VWAP"
                    elif abs(c["close"] - vwap_val) <= near:
                        c["vwap_signal"] = "\U0001f7e1 Near From Below" if c["close"] <= vwap_val else "\U0001f7e1 Near From Above"
                    elif c["close"] > vwap_val:
                        c["vwap_signal"] = "Above"
                    else:
                        c["vwap_signal"] = "Below"
                elif abs(c["close"] - vwap_val) <= near:
                    c["vwap_signal"] = "\U0001f7e1 Near From Below" if c["close"] <= vwap_val else "\U0001f7e1 Near From Above"
                elif c["close"] > vwap_val:
                    c["vwap_signal"] = "Above"
                else:
                    c["vwap_signal"] = "Below"
                # Wick rejection at VWAP (overrides Near signals)
                _cr = c["high"] - c["low"]
                if _cr > 0:
                    _vwap_near_thr = vwap_val * 0.002  # 0.2% proximity
                    # Support rejection: low dipped near/below VWAP, closed above
                    if c["low"] <= vwap_val + _vwap_near_thr and c["close"] > vwap_val:
                        _lw = min(c["open"], c["close"]) - c["low"]
                        if _lw / _cr >= 0.40:
                            c["vwap_signal"] = "\U0001f7e2 Buy Rej VWAP"
                    # Resistance rejection: high reached near/above VWAP, closed below
                    elif c["high"] >= vwap_val - _vwap_near_thr and c["close"] < vwap_val:
                        _uw = c["high"] - max(c["open"], c["close"])
                        if _uw / _cr >= 0.40:
                            c["vwap_signal"] = "\U0001f534 Sell Rej VWAP"

        # ── Dual EMA computation (seeded from previous day's candles) ──
        _seed_closes = []
        try:
            # Fetch previous trading days candles for EMA warm-up
            _prev_from = target_date - datetime.timedelta(days=10)
            _prev_raw = kite.historical_data(
                tok, _prev_from.strftime("%Y-%m-%d"),
                (target_date - datetime.timedelta(days=1)).strftime("%Y-%m-%d"),
                "%dminute" % interval)
            # Use ALL previous closes so EMA converges to true value
            _seed_closes = [c["close"] for c in _prev_raw]
        except Exception:
            pass  # fallback: start EMA from first candle of the day

        _m1 = 2 / (ema1 + 1)
        _m2 = 2 / (ema2 + 1)
        # Seed EMA from previous day closes
        _e1_val = _seed_closes[0] if _seed_closes else 0
        _e2_val = _seed_closes[0] if _seed_closes else 0
        for sc in _seed_closes[1:]:
            _e1_val = sc * _m1 + _e1_val * (1 - _m1)
            _e2_val = sc * _m2 + _e2_val * (1 - _m2)

        for i, c in enumerate(candles):
            cl = c["close"]
            if i == 0 and not _seed_closes:
                _e1_val = cl
                _e2_val = cl
                c["ema1"] = round(cl, 2)
                c["ema2"] = round(cl, 2)
                c["ema_signal"] = _ema_signal(cl, cl, cl, ema1, ema2, c["high"], c["low"])
            else:
                _e1_val = cl * _m1 + _e1_val * (1 - _m1)
                _e2_val = cl * _m2 + _e2_val * (1 - _m2)
                c["ema1"] = round(_e1_val, 2)
                c["ema2"] = round(_e2_val, 2)
                c["ema_signal"] = _ema_signal(cl, _e1_val, _e2_val, ema1, ema2, c["high"], c["low"])

        # ── RSI computation (uses seed closes + today closes) ──
        _rsi_closes = list(_seed_closes)  # start with previous day closes
        for i, c in enumerate(candles):
            _rsi_closes.append(c["close"])
            rsi_val = _compute_rsi(_rsi_closes, period=14)
            c["rsi"] = rsi_val
            c["rsi_signal"] = _rsi_signal(rsi_val)

        # ── Bollinger Bands (20-period SMA ± 2 std, seeded from prev days) ──
        _bb_closes = list(_seed_closes)
        for i, c in enumerate(candles):
            _bb_closes.append(c["close"])
            bb = _compute_bb(_bb_closes, period=20, num_std=2.0)
            prev_bb = None
            if i > 0:
                prev_bb = candles[i - 1].get("_bb_data")
            c["_bb_data"] = bb  # stash for next candle's prev_bb
            prev_cl = candles[i - 1]["close"] if i > 0 else 0
            c["bb_signal"] = _bb_signal(bb, c["close"], c["high"], c["low"],
                                        prev_bb=prev_bb, prev_close=prev_cl)
        # Clean up internal _bb_data
        for c in candles:
            c.pop("_bb_data", None)

        # ── Stochastic RSI (seeded from prev days + today closes) ──
        _stoch_closes = list(_seed_closes)
        _prev_stoch = None
        for i, c in enumerate(candles):
            _stoch_closes.append(c["close"])
            sr = _compute_stoch_rsi(_stoch_closes)
            c["stoch_rsi_signal"] = _stoch_rsi_signal(sr, _prev_stoch)
            c["_stoch_data"] = sr
            _prev_stoch = sr
        for c in candles:
            c.pop("_stoch_data", None)

        # RSI divergence + momentum (needs all RSI values computed first)
        for i, c in enumerate(candles):
            c["rsi_divergence"] = _rsi_divergence(candles, i, lookback=5)

        # Fibonacci golden-level signals (fixed for the day, needs full candle list)
        for i, c in enumerate(candles):
            c["fib_signal"] = camarilla.fib_signal(lv, candles, i)

        # OI activity classification (price + OI change) — must run BEFORE strong signal
        # Level midpoint position — where is close between two Camarilla levels
        sorted_lvls = sorted(
            [(k, v) for k, v in lv.as_dict().items()
             if isinstance(v, (int, float)) and v > 0
             and k not in ("prev_high", "prev_low", "prev_close")],
            key=lambda x: x[1])
        # Remove PP if it overlaps/nearly overlaps a Camarilla level (0.15% tolerance)
        pp_val = dict(sorted_lvls).get("PP", 0)
        if pp_val > 0:
            _pp_tol = pp_val * 0.0015
            cam_vals = [v for k, v in sorted_lvls if k != "PP"]
            if any(abs(pp_val - cv) <= _pp_tol for cv in cam_vals):
                sorted_lvls = [(k, v) for k, v in sorted_lvls if k != "PP"]
        # ── Level proximity + S/R flip tracking ───────────────────────────
        # For each Camarilla level (and midpoints), track:
        #   - first_touch: candle index where close first came within threshold
        #   - broken: True if close crossed through the level
        #   - side_before_break: 'above'/'below' — which side price was before breaking
        # Threshold: 0.07% of price (~16 pts on NIFTY 23000)
        lvl_history = {}  # key=level_name, val={touched, broken, side_before}
        # Also track midpoints between adjacent levels
        mid_levels = {}
        for li in range(len(sorted_lvls) - 1):
            lo_name, lo_val = sorted_lvls[li]
            hi_name, hi_val = sorted_lvls[li + 1]
            mid_name = "Mid %s-%s" % (lo_name, hi_name)
            mid_val = (lo_val + hi_val) / 2
            mid_levels[mid_name] = mid_val

        all_level_pts = [(n, v) for n, v in sorted_lvls] + [(n, v) for n, v in mid_levels.items()]
        all_level_pts.sort(key=lambda x: x[1])

        for i, c in enumerate(candles):
            cl = c.get("close", 0)
            hi = c.get("high", 0)
            lo = c.get("low", 0)
            if cl <= 0:
                c["level_tag"] = ""
                continue

            threshold = cl * 0.0007  # 0.07%
            nearest_name = ""
            nearest_dist = float("inf")
            tag = ""

            for lname, lval in all_level_pts:
                dist = abs(cl - lval)
                if dist < nearest_dist:
                    nearest_dist = dist
                    nearest_name = lname

                # Initialize history
                if lname not in lvl_history:
                    lvl_history[lname] = {"touched": False, "broken": False,
                                          "side_before": None, "touch_count": 0}
                lh = lvl_history[lname]

                # Determine if candle interacted with this level
                near = dist <= threshold
                # Check if price crossed through (wick or close)
                crossed = (lo < lval < hi) or (lo <= lval <= hi)

                if near or crossed:
                    if not lh["touched"]:
                        lh["touched"] = True
                        lh["touch_count"] = 1
                    else:
                        lh["touch_count"] += 1

                # Track breaks: close clearly on other side vs initial approach
                if i > 0 and lh["touched"]:
                    if lh["side_before"] is None:
                        # Set initial side from first candle that touched
                        prev_cl = candles[i - 1].get("close", 0)
                        if prev_cl < lval:
                            lh["side_before"] = "below"
                        elif prev_cl > lval:
                            lh["side_before"] = "above"
                    # Detect break-through
                    if lh["side_before"] == "below" and cl > lval + threshold:
                        lh["broken"] = True
                    elif lh["side_before"] == "above" and cl < lval - threshold:
                        lh["broken"] = True

            # Generate tag for nearest level if close enough
            if nearest_dist <= threshold and nearest_name:
                lh = lvl_history.get(nearest_name, {})
                tc = lh.get("touch_count", 1)
                broken = lh.get("broken", False)
                side_before = lh.get("side_before")
                is_mid = nearest_name.startswith("Mid ")

                if broken:
                    # S/R flip: was support (above), broken below → now resistance (Flip-R)
                    #           was resistance (below), broken above → now support (Flip-S)
                    if side_before == "above" and cl < all_level_pts[[x[0] for x in all_level_pts].index(nearest_name)][1]:
                        tag = "%s Flip-R" % nearest_name
                    else:
                        tag = "%s Flip-S" % nearest_name
                elif tc == 1:
                    tag = "%s Fresh" % nearest_name
                elif tc <= 3:
                    tag = "%s Retest(%d)" % (nearest_name, tc)
                else:
                    tag = "%s Weak(%d)" % (nearest_name, tc)

            c["level_tag"] = tag

        # ── Level Signal: rejection / breakout / breakdown ─────────────────
        # For each candle, check price position within band and previous candle direction.
        # Rejection: price within 30% of band edge + candle reverses.
        # Breakout/Breakdown: price crossed into a different band than previous candle.
        for i, c in enumerate(candles):
            c["level_signal"] = ""
            cl = c.get("close", 0)
            opn = c.get("open", 0)
            if i < 1 or cl <= 0:
                continue
            prev = candles[i - 1]
            prev_cl = prev.get("close", 0)
            # Find band for current candle
            cur_below = cur_above = None
            for name, val in sorted_lvls:
                if val <= cl:
                    cur_below = (name, val)
                if val >= cl and cur_above is None:
                    cur_above = (name, val)
            # Find band for previous candle
            prev_below = prev_above = None
            for name, val in sorted_lvls:
                if val <= prev_cl:
                    prev_below = (name, val)
                if val >= prev_cl and prev_above is None:
                    prev_above = (name, val)
            # Direction from previous candle
            was_rising = prev_cl > prev.get("open", prev_cl)
            was_falling = prev_cl < prev.get("open", prev_cl)
            cur_bullish = cl > opn
            cur_bearish = cl < opn

            # Breakout / Breakdown: price moved to a higher/lower band
            if cur_above and prev_above and cur_below and prev_below:
                if cur_below[1] > prev_below[1] and cur_above[1] > prev_above[1]:
                    c["level_signal"] = "🟢 Breakout %s" % prev_above[0]
                    continue
                elif cur_below[1] < prev_below[1] and cur_above[1] < prev_above[1]:
                    c["level_signal"] = "🔴 Breakdown %s" % prev_below[0]
                    continue

            # False BO/BD: previous candle broke out/down, this candle reversed back
            prev_sig = prev.get("level_signal", "")
            if prev_sig and "Breakout" in prev_sig:
                # Previous broke above a level; if current closes back below it → False BO
                bo_level_name = prev_sig.split()[-1] if prev_sig.split() else ""
                bo_level_val = dict(sorted_lvls).get(bo_level_name, 0)
                if bo_level_val > 0 and cl < bo_level_val:
                    c["level_signal"] = "🔴 False BO %s(SELL)" % bo_level_name
                    continue
            if prev_sig and "Breakdown" in prev_sig and "False" not in prev_sig:
                # Previous broke below a level; if current closes back above it → False BD
                bd_level_name = prev_sig.split()[-1] if prev_sig.split() else ""
                bd_level_val = dict(sorted_lvls).get(bd_level_name, 0)
                if bd_level_val > 0 and cl > bd_level_val:
                    c["level_signal"] = "🟢 False BD %s(BUY)" % bd_level_name
                    continue

            # Rejection follow-through: check if price closed above/below the rejected level
            if prev_sig and ("Buy Rej" in prev_sig or "Sell Rej" in prev_sig):
                # Extract level name from signal (e.g., "🟢 Buy Rej S3" → "S3")
                rej_level_name = prev_sig.split()[-1] if prev_sig.split() else ""
                rej_level_val = dict(sorted_lvls).get(rej_level_name, 0)
                if rej_level_val > 0:
                    if cl < rej_level_val:
                        c["level_signal"] = "🔴 Rej Fail(SELL)"
                        continue
                    elif cl > rej_level_val:
                        c["level_signal"] = "🟢 Rej Fail(BUY)"
                        continue

            # Rejection within same band
            # Confirmation: current candle must engulf previous candle body
            # Buy Rej: close > prev body top; Sell Rej: close < prev body bottom
            hi = c.get("high", cl)
            lo = c.get("low", cl)
            prev_cl = prev.get("close", cl)
            prev_opn = prev.get("open", prev_cl)
            prev_body_top = max(prev_opn, prev_cl)
            prev_body_bot = min(prev_opn, prev_cl)
            threshold = cl * 0.0007  # 0.07% — same as level proximity
            if cur_below and cur_above and cur_below[0] != cur_above[0]:
                rng = cur_above[1] - cur_below[1]
                if rng > 0:
                    band_pct = (cl - cur_below[1]) / rng * 100
                    wick_touched_upper = abs(hi - cur_above[1]) <= threshold
                    wick_touched_lower = abs(lo - cur_below[1]) <= threshold
                    # Sell rejection: engulfs prev body (close < prev body bottom)
                    if cur_bearish and cl < prev_body_bot and (wick_touched_upper or (was_rising and band_pct >= 70)):
                        c["level_signal"] = "🔴 Sell Rej %s" % cur_above[0]
                    # Buy rejection: engulfs prev body (close > prev body top)
                    elif cur_bullish and cl > prev_body_top and (wick_touched_lower or (was_falling and band_pct <= 30)):
                        c["level_signal"] = "🟢 Buy Rej %s" % cur_below[0]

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
            score, label, bd = _strong_signal(c, prev=prev_c, lv=lv)
            c["strong_score"] = score
            c["strong_signal"] = label
            c["score_bd"] = bd
            _fib_vwap_override(c)  # L.Signal + VWAP → override fib_signal (after level_signal is set)
            _rsi_trade_signal(c)  # Combined Fib+VWAP+EMA+RSI signal
            prev_c_rev = candles[i - 1] if i > 0 else None
            c["reversal_signal"] = _reversal_signal(c, prev_c_rev)

        return {"symbol": sym, "interval": interval, "date": date_str, "candles": candles, "levels": lv.as_dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Session Analyser ─────────────────────────────────────────────────────────
# Accepts a completed stepper session (candles + trades) and returns
# per-candle findings + overall scoring observations — no LLM, pure rule-based.

class SessionAnalyseRequest(BaseModel):
    candles: list        # enriched candle dicts (as returned by /candles/{symbol})
    trades:  list = []   # stepTrades from the Flutter viewmodel
    symbol:  str  = ""
    date:    str  = ""


@app.post("/session/analyse")
def analyse_session(body: SessionAnalyseRequest):
    """Deep rule-based session analysis.
    Checks signal quality, score consistency, exit quality,
    and generates concrete rule improvement suggestions from loss patterns."""
    candles = body.candles
    trades  = body.trades
    if not candles:
        return {"findings": [], "summary": "No candles provided."}

    findings = []

    def _flag(ci, cat, msg, severity="warn"):
        findings.append({"candle_index": ci,
                          "time": candles[ci].get("time", ""),
                          "category": cat,
                          "message": msg,
                          "severity": severity})

    buy_zones  = {"ABOVE_H7","H6_H7","H5_H6","H4_H5","H3_H4"}
    sell_zones = {"BELOW_S7","S7_S6","S6_S5","S5_S4","S4_S3"}

    # ── Per-candle signal quality checks ──────────────────────────────────────
    for i, c in enumerate(candles):
        score    = c.get("strong_score", 0)
        signal   = c.get("strong_signal", "")
        action   = c.get("trade_action", "")
        zone     = c.get("zone", "")
        oi_sig   = c.get("oi_signal", "—")
        lvl_sig  = c.get("level_signal", "")
        vol_sig  = c.get("vol_signal", "—")
        trend    = c.get("trend", "—")
        vol_num  = c.get("volume", 0)
        bd       = c.get("score_bd", {})
        prev     = candles[i - 1] if i > 0 else None

        # 1. Score vs Action mismatch
        if action in ("BUY", "SELL") and score < 40:
            _flag(i, "Score", "Action=%s but score only %d — threshold too low or factor mismatch" % (action, score), "warn")

        # 2. Zone vs signal conflict
        if action == "BUY"  and zone in sell_zones:
            _flag(i, "Zone", "BUY in sell zone %s — likely false signal" % zone, "error")
        if action == "SELL" and zone in buy_zones:
            _flag(i, "Zone", "SELL in buy zone %s — likely false signal" % zone, "error")
        if action in ("BUY","SELL") and zone == "CENTRAL":
            _flag(i, "Zone", "%s in CENTRAL zone — no Camarilla edge" % action, "warn")

        # 3. Volume confirmation
        if action in ("BUY","SELL") and vol_num == 0 and "—" in vol_sig:
            _flag(i, "Volume", "%s signal on zero volume — unconfirmed move" % action, "warn")
        if action == "BUY"  and "SELL" in vol_sig and "▲" in vol_sig:
            _flag(i, "Volume", "BUY but strong SELL volume (%s)" % vol_sig, "error")
        if action == "SELL" and "BUY"  in vol_sig and "▲" in vol_sig:
            _flag(i, "Volume", "SELL but strong BUY volume (%s)" % vol_sig, "error")

        # 5. OI contradiction
        if action == "BUY"  and "Short Build" in oi_sig:
            _flag(i, "OI", "BUY but Short Build OI — institutional selling" , "error")
        if action == "SELL" and "Long Build"  in oi_sig:
            _flag(i, "OI", "SELL but Long Build OI — institutional buying", "error")
        if action == "BUY"  and "Long Unwind" in oi_sig:
            _flag(i, "OI", "BUY but Long Unwind OI — longs exiting, not entering", "warn")
        if action == "SELL" and "Short Cover" in oi_sig:
            _flag(i, "OI", "SELL but Short Cover OI — shorts closing, not new shorts", "warn")

        # 6. Level Signal contradiction
        if action == "BUY"  and ("False BO" in lvl_sig or "Sell Rej" in lvl_sig):
            _flag(i, "LevelSig", "BUY but L.Signal='%s' — trap risk" % lvl_sig, "error")
        if action == "SELL" and ("False BD" in lvl_sig or "Buy Rej" in lvl_sig):
            _flag(i, "LevelSig", "SELL but L.Signal='%s' — trap risk" % lvl_sig, "error")

        # 7. Trend conflict
        if action == "SELL" and trend == "UP":
            _flag(i, "Trend", "SELL against UP trend — 3-candle downtrend not confirmed", "warn")
        if action == "BUY"  and trend == "DOWN":
            _flag(i, "Trend", "BUY against DOWN trend — 3-candle uptrend not confirmed", "warn")

        # 8. Single-factor dominance
        if bd:
            dom = max(bd.items(), key=lambda x: abs(x[1]))
            if abs(dom[1]) >= 20 and score >= 50:
                _flag(i, "ScoreBD", "Score %d driven mainly by '%s' (+%dpt) — fragile one-factor signal" % (score, dom[0], dom[1]), "info")

        # 9. Consecutive same-direction signals
        if prev and prev.get("trade_action") == action and action in ("BUY","SELL"):
            _flag(i, "Repeat", "Consecutive %s signals — overtrading risk or strong trend" % action, "info")

    # ── Deep trade loss analysis ───────────────────────────────────────────────
    trade_analysis = []
    loss_patterns  = {}   # pattern -> count
    win_patterns   = {}

    for t in trades:
        if t.get("is_hedge"):
            continue
        status     = t.get("status", "")
        pnl_total  = float(t.get("pnl_total", 0) or 0)
        pnl_pct    = float(t.get("pnl", 0) or 0)
        action     = t.get("action", "")
        entry      = float(t.get("entry_price", 0) or 0)
        exit_price = float(t.get("exit_price", 0) or 0) if t.get("exit_price") is not None else None
        exit_reason= t.get("exit_reason", "")
        entry_time = t.get("entry_time", "")
        exit_time  = t.get("exit_time", "")
        candle_i   = t.get("candle_index")
        c_ref      = candles[candle_i] if candle_i is not None and 0 <= int(candle_i) < len(candles) else None

        is_loss    = (status == "CLOSED" and pnl_total < 0)
        is_win     = (status == "CLOSED" and pnl_total > 0)
        is_open    = (status == "OPEN")

        ta = {
            "action": action,
            "entry_time": entry_time,
            "exit_time": exit_time,
            "entry": entry,
            "exit": exit_price,
            "exit_reason": exit_reason,
            "pnl_pct": pnl_pct,
            "pnl_total": pnl_total,
            "status": status,
            "causes": [],
            "what_went_wrong": [],
            "rule_suggestions": [],
        }

        if c_ref:
            zone     = c_ref.get("zone", "")
            oi_sig   = c_ref.get("oi_signal", "—")
            lvl_sig  = c_ref.get("level_signal", "")
            vol_sig  = c_ref.get("vol_signal", "—")
            trend    = c_ref.get("trend", "—")
            score    = c_ref.get("strong_score", 0)
            bd       = c_ref.get("score_bd", {})
            opt_type = "CE" if "CE" in action else ("PE" if "PE" in action else "")
            direction = "SELL" if "CE" in action else ("BUY" if "PE" in action else "")

            # ── Root cause analysis for losses ──
            if is_loss:
                # A. Zone mismatch
                if direction == "SELL" and zone in buy_zones:
                    ta["causes"].append("traded in BUY zone (%s)" % zone)
                    ta["what_went_wrong"].append("Camarilla zone was bullish (%s) — selling CE was counter-trend" % zone)
                    ta["rule_suggestions"].append("Block CE sells when zone is in %s" % zone)
                    loss_patterns["zone_conflict"] = loss_patterns.get("zone_conflict", 0) + 1
                if direction == "BUY" and zone in sell_zones:
                    ta["causes"].append("traded in SELL zone (%s)" % zone)
                    ta["what_went_wrong"].append("Camarilla zone was bearish (%s) — buying PE was counter-trend" % zone)
                    ta["rule_suggestions"].append("Block PE sells when zone is in %s" % zone)
                    loss_patterns["zone_conflict"] = loss_patterns.get("zone_conflict", 0) + 1

                # B. OI contradiction at entry
                if direction == "SELL" and "Long Build" in oi_sig:
                    ta["causes"].append("OI showed Long Build at CE sell entry")
                    ta["what_went_wrong"].append("Institutions were building longs — CE premium expanded instead of decaying")
                    ta["rule_suggestions"].append("Add OI filter: block CE sells when OI = Long Build")
                    loss_patterns["oi_conflict"] = loss_patterns.get("oi_conflict", 0) + 1
                if direction == "BUY" and "Short Build" in oi_sig:
                    ta["causes"].append("OI showed Short Build at PE sell entry")
                    ta["what_went_wrong"].append("Institutions were building shorts — PE premium expanded instead of decaying")
                    ta["rule_suggestions"].append("Add OI filter: block PE sells when OI = Short Build")
                    loss_patterns["oi_conflict"] = loss_patterns.get("oi_conflict", 0) + 1

                # C. Level signal trap
                if direction == "SELL" and ("False BD" in lvl_sig or "Buy Rej" in lvl_sig):
                    ta["causes"].append("L.Signal was '%s' at CE sell — bullish trap" % lvl_sig)
                    ta["what_went_wrong"].append("Level signal suggested bullish move — CE should not have been sold")
                    ta["rule_suggestions"].append("Block CE sells when L.Signal is False BD or Buy Rej")
                    loss_patterns["lvlsig_trap"] = loss_patterns.get("lvlsig_trap", 0) + 1
                if direction == "BUY" and ("False BO" in lvl_sig or "Sell Rej" in lvl_sig):
                    ta["causes"].append("L.Signal was '%s' at PE sell — bearish trap" % lvl_sig)
                    ta["what_went_wrong"].append("Level signal suggested bearish move — PE should not have been sold")
                    ta["rule_suggestions"].append("Block PE sells when L.Signal is False BO or Sell Rej")
                    loss_patterns["lvlsig_trap"] = loss_patterns.get("lvlsig_trap", 0) + 1

                # E. Trend conflict
                if direction == "SELL" and trend == "UP":
                    ta["causes"].append("3-candle trend was UP at CE sell entry")
                    ta["what_went_wrong"].append("Short-term trend was up — CE premium kept rising (SL hit)")
                    ta["rule_suggestions"].append("Require trend=DOWN or FLAT before entering CE sell")
                    loss_patterns["trend_conflict"] = loss_patterns.get("trend_conflict", 0) + 1
                if direction == "BUY" and trend == "DOWN":
                    ta["causes"].append("3-candle trend was DOWN at PE sell entry")
                    ta["what_went_wrong"].append("Short-term trend was down — PE premium kept rising (SL hit)")
                    ta["rule_suggestions"].append("Require trend=UP or FLAT before entering PE sell")
                    loss_patterns["trend_conflict"] = loss_patterns.get("trend_conflict", 0) + 1

                # F. Score was low at entry
                if score < 45:
                    ta["causes"].append("score was only %d at entry (below reliable threshold)" % score)
                    ta["what_went_wrong"].append("Low confidence signal — score %d means factors were conflicting" % score)
                    ta["rule_suggestions"].append("Raise minimum score threshold to 50+ to avoid weak signals")
                    loss_patterns["low_score"] = loss_patterns.get("low_score", 0) + 1

                # G. Volume was absent
                if "—" in vol_sig and t.get("volume", 0) == 0:
                    ta["causes"].append("no volume confirmation at entry")
                    ta["what_went_wrong"].append("Trade entered without volume confirmation — move lacked conviction")
                    ta["rule_suggestions"].append("Require vol_signal != '—' for high-confidence entries")
                    loss_patterns["no_volume"] = loss_patterns.get("no_volume", 0) + 1

                # H. Early exit analysis
                if exit_reason == "SL" and exit_price and entry:
                    loss_pct = abs((exit_price - entry) / entry * 100)
                    ta["what_went_wrong"].append("Hit SL at %.1f%% loss (entry=%.1f exit=%.1f)" % (loss_pct, entry, exit_price))
                    if loss_pct < 5:
                        ta["what_went_wrong"].append("SL was very tight (< 5%%) — normal premium fluctuation triggered exit")
                        ta["rule_suggestions"].append("Consider wider SL (15-25%%) or ATR-based SL for option premium volatility")
                        loss_patterns["tight_sl"] = loss_patterns.get("tight_sl", 0) + 1
                    elif loss_pct > 25:
                        ta["rule_suggestions"].append("SL of %.1f%% is wide — consider tighter SL with better entry timing" % loss_pct)

                if exit_reason == "TRAIL SL":
                    ta["what_went_wrong"].append("Trailing SL triggered — trade was profitable but gave back gains")
                    ta["rule_suggestions"].append("Review trailing SL parameters — consider locking more profit at 10%% gain")
                    loss_patterns["trail_sl"] = loss_patterns.get("trail_sl", 0) + 1

                if exit_reason == "OPP SIGNAL":
                    ta["what_went_wrong"].append("Closed by opposite signal — check if closing was premature")
                    ta["rule_suggestions"].append("Evaluate if 'close on opposite signal' is giving up profitable trades early")
                    loss_patterns["opp_exit"] = loss_patterns.get("opp_exit", 0) + 1

                if not ta["causes"]:
                    ta["causes"].append("no specific rule violation detected — may be normal market noise")

            elif is_win:
                win_patterns["exit_reason_" + exit_reason] = win_patterns.get("exit_reason_" + exit_reason, 0) + 1
                if zone in (buy_zones if direction == "BUY" else sell_zones):
                    win_patterns["zone_aligned"] = win_patterns.get("zone_aligned", 0) + 1
                if score >= 60:
                    win_patterns["high_score"] = win_patterns.get("high_score", 0) + 1

        trade_analysis.append(ta)

    # ── Global improvement suggestions ────────────────────────────────────────
    improvements = []
    total_trades  = len([t for t in trades if not t.get("is_hedge")])
    loss_trades   = len([t for t in trade_analysis if t["status"] == "CLOSED" and t["pnl_total"] < 0])
    win_trades    = len([t for t in trade_analysis if t["status"] == "CLOSED" and t["pnl_total"] > 0])
    open_trades   = len([t for t in trade_analysis if t["status"] == "OPEN"])

    if total_trades > 0:
        # Top loss patterns → concrete rule suggestions
        sorted_patterns = sorted(loss_patterns.items(), key=lambda x: x[1], reverse=True)
        for pat, cnt in sorted_patterns:
            pct = round(cnt / max(loss_trades, 1) * 100)
            if pat == "oi_conflict":
                improvements.append({
                    "priority": "HIGH",
                    "pattern": "OI Contradiction (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Add OI guard: skip CE sell when oi_signal=Long Build; skip PE sell when oi_signal=Short Build. This is the most reliable institutional footprint.",
                    "code_hint": "if (action=='SELL_CE' and 'Long Build' in oi_signal) or (action=='SELL_PE' and 'Short Build' in oi_signal): skip_trade()"
                })
            elif pat == "zone_conflict":
                improvements.append({
                    "priority": "HIGH",
                    "pattern": "Zone Conflict (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Strengthen zone filter: CE sells only in CENTRAL or sell zones (S3-S7). PE sells only in CENTRAL or buy zones (H3-H7). Current score already penalises this but action still fires.",
                    "code_hint": "if direction=='CE_SELL' and zone in buy_zones: block; if direction=='PE_SELL' and zone in sell_zones: block"
                })
            elif pat == "trend_conflict":
                improvements.append({
                    "priority": "MEDIUM",
                    "pattern": "Trend Conflict (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Add trend alignment gate: CE sells require trend != UP; PE sells require trend != DOWN. A 3-candle trend against you is early warning.",
                    "code_hint": "if direction=='CE_SELL' and trend=='UP': require extra confirmation (OI + Level signal)"
                })
            elif pat == "lvlsig_trap":
                improvements.append({
                    "priority": "MEDIUM",
                    "pattern": "Level Signal Trap (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "L.Signal shows False BO/BD or rejection — these are reversal signals. Never trade in the opposite direction when these appear.",
                    "code_hint": "if lvl_signal in ['False BO', 'Buy Rej'] and action=='CE_SELL': block"
                })
            elif pat == "low_score":
                improvements.append({
                    "priority": "MEDIUM",
                    "pattern": "Low Score Entry (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Raise minimum score threshold from current to 50. Low-score trades have conflicting factors and are essentially coin-flips.",
                    "code_hint": "if strong_score < 50: skip trade (current minScore slider controls this)"
                })
            elif pat == "tight_sl":
                improvements.append({
                    "priority": "MEDIUM",
                    "pattern": "SL Too Tight (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Options premium fluctuates 5-10%% intracandle even without directional move. Use 20-25%% SL minimum or set SL based on option delta * underlying move.",
                    "code_hint": "slPct = max(20, calculated_sl) — avoid < 15%%"
                })
            elif pat == "opp_exit":
                improvements.append({
                    "priority": "LOW",
                    "pattern": "Opposite Signal Early Exit (%d/%d loss trades = %d%%)" % (cnt, loss_trades, pct),
                    "suggestion": "Review 'close on opposite signal' — check if those trades would have been profitable if held to TP. Consider only closing if new signal score >= 65.",
                    "code_hint": "if closeOnOpposite: only close if new_signal_score >= 65"
                })

        # Win pattern observations
        win_obs = []
        if win_patterns.get("zone_aligned", 0) > 0:
            win_obs.append("Wins correlated with correct-zone trades (%d wins)" % win_patterns["zone_aligned"])
        if win_patterns.get("high_score", 0) > 0:
            win_obs.append("Wins correlated with score >= 60 (%d wins)" % win_patterns["high_score"])
        tp_exits = win_patterns.get("exit_reason_TP", 0)
        if tp_exits > 0:
            win_obs.append("%d trades hit TP — these are the clean setups to replicate" % tp_exits)
    else:
        win_obs = []

    # ── Summary ───────────────────────────────────────────────────────────────
    n_errors = sum(1 for f in findings if f["severity"] == "error")
    n_warns  = sum(1 for f in findings if f["severity"] == "warn")
    n_info   = sum(1 for f in findings if f["severity"] == "info")
    categories = {}
    for f in findings:
        categories[f["category"]] = categories.get(f["category"], 0) + 1

    wr = round(win_trades / max(win_trades + loss_trades, 1) * 100)
    summary = (
        "%d candles, %d trades (W:%d L:%d O:%d WR:%d%%) — "
        "%d finding(s) (%d error, %d warn). "
        "%d improvement suggestion(s)."
    ) % (len(candles), total_trades, win_trades, loss_trades, open_trades, wr,
         n_errors + n_warns, n_errors, n_warns, len(improvements))

    return {
        "total_candles":    len(candles),
        "total_trades":     total_trades,
        "win_trades":       win_trades,
        "loss_trades":      loss_trades,
        "open_trades":      open_trades,
        "win_rate":         wr,
        "total_findings":   len(findings),
        "errors":           n_errors,
        "warnings":         n_warns,
        "info":             n_info,
        "findings":         findings,
        "trade_analysis":   trade_analysis,
        "improvements":     improvements,
        "win_observations": win_obs,
        "loss_patterns":    loss_patterns,
        "summary":          summary,
        "category_counts":  categories,
    }


# ── WebSocket Live Feed ───────────────────────────────────────────────────────

@app.websocket("/ws/live/{symbol}")
async def ws_live(websocket: WebSocket, symbol: str, exchange: str = "NFO", interval: int = 15, ema1: int = 5, ema2: int = 15):
    await websocket.accept()
    await asyncio.sleep(0)  # flush 101 upgrade response before blocking Kite API calls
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

        # ── Resolve CE/PE option tokens for real-time option price streaming ──
        opt_state = {"ce_token": 0, "pe_token": 0, "ce_ltp": 0.0, "pe_ltp": 0.0,
                     "ce_symbol": "", "pe_symbol": "", "ce_strike": 0, "pe_strike": 0}
        try:
            instruments = _get_nfo_instruments()
            base_sym = symbol.upper()
            gaps = {"BANKNIFTY": 100, "NIFTY": 50, "FINNIFTY": 50, "MIDCPNIFTY": 25}
            gap = gaps.get(base_sym, 50)
            spot = kite.ltp([f"NFO:{sym}"])[f"NFO:{sym}"]["last_price"]
            atm = round(spot / gap) * gap
            default_otm = 3
            ce_strike = int(atm + gap * default_otm)
            pe_strike = int(atm - gap * default_otm)
            today = datetime.date.today()
            expiries = sorted(set(
                inst["expiry"] for inst in instruments
                if inst["name"].upper() == base_sym
                and inst["instrument_type"] in ("CE", "PE")
                and inst["expiry"] >= today
            ))
            exp_date = expiries[0] if expiries else None
            if exp_date:
                for inst in instruments:
                    if inst["name"].upper() == base_sym and inst["expiry"] == exp_date:
                        if inst["strike"] == ce_strike and inst["instrument_type"] == "CE":
                            opt_state["ce_token"] = inst["instrument_token"]
                            opt_state["ce_symbol"] = inst["tradingsymbol"]
                            opt_state["ce_strike"] = ce_strike
                        if inst["strike"] == pe_strike and inst["instrument_type"] == "PE":
                            opt_state["pe_token"] = inst["instrument_token"]
                            opt_state["pe_symbol"] = inst["tradingsymbol"]
                            opt_state["pe_strike"] = pe_strike
        except Exception as e:
            print(f"[WS] Could not resolve option tokens: {e}")

        # Fetch initial option LTPs so first candle trade can use them
        try:
            ltp_tokens = []
            if opt_state["ce_symbol"]:
                ltp_tokens.append(f"NFO:{opt_state['ce_symbol']}")
            if opt_state["pe_symbol"]:
                ltp_tokens.append(f"NFO:{opt_state['pe_symbol']}")
            if ltp_tokens:
                ltp_quotes = kite.ltp(ltp_tokens)
                if opt_state["ce_symbol"]:
                    opt_state["ce_ltp"] = ltp_quotes.get(f"NFO:{opt_state['ce_symbol']}", {}).get("last_price", 0)
                if opt_state["pe_symbol"]:
                    opt_state["pe_ltp"] = ltp_quotes.get(f"NFO:{opt_state['pe_symbol']}", {}).get("last_price", 0)
        except Exception as e:
            print(f"[WS] Could not fetch initial option LTPs: {e}")

        # Get lot size from instruments
        ws_lot_size = 1
        try:
            ws_lot_size = _get_lot_size(instruments, symbol.upper())
        except Exception:
            pass

        # Find hedge strikes (far OTM ~₹3-4 for margin benefit)
        hedge_ce = hedge_pe = None
        try:
            hedge_ce = _find_hedge_strike(kite, instruments, symbol.upper(), "CE", exp_date, spot)
            hedge_pe = _find_hedge_strike(kite, instruments, symbol.upper(), "PE", exp_date, spot)
            if hedge_ce:
                print(f"[WS] Hedge CE: {hedge_ce['strike']} @ ₹{hedge_ce['ltp']}", flush=True)
            else:
                print(f"[WS] Hedge CE: NOT FOUND (no suitable far OTM CE)", flush=True)
            if hedge_pe:
                print(f"[WS] Hedge PE: {hedge_pe['strike']} @ ₹{hedge_pe['ltp']}", flush=True)
            else:
                print(f"[WS] Hedge PE: NOT FOUND (no suitable far OTM PE)", flush=True)
        except Exception as e:
            print(f"[WS] Could not find hedge strikes: {e}", flush=True)

        print("[WS] Sending init message...", flush=True)
        await websocket.send_text(json.dumps({
            "type": "init",
            "symbol": sym,
            "levels": lv.as_dict(),
            "prev_day": prev,
            "ce_strike": opt_state["ce_strike"],
            "pe_strike": opt_state["pe_strike"],
            "ce_symbol": opt_state["ce_symbol"],
            "pe_symbol": opt_state["pe_symbol"],
            "ce_token": opt_state["ce_token"],
            "pe_token": opt_state["pe_token"],
            "ce_ltp": opt_state["ce_ltp"],
            "pe_ltp": opt_state["pe_ltp"],
            "lot_size": ws_lot_size,
            "hedge_ce": hedge_ce,
            "hedge_pe": hedge_pe,
        }))
        print("[WS] Init sent, loading historical candles...", flush=True)
        state = {"current": None, "closed_candles": [], "total_vol": 0,
                 "vol_at_candle_start": 0, "vwap_cum_tp_vol": 0, "vwap_cum_vol": 0,
                 "ema1_val": 0.0, "ema2_val": 0.0, "ema_count": 0,
                 "rsi_closes": [], "bb_closes": [], "last_bb": None,
                 "last_stoch_rsi": None}

        # Seed EMA from previous days' candles for warm start
        try:
            _prev_from = datetime.date.today() - datetime.timedelta(days=10)
            _prev_to = datetime.date.today() - datetime.timedelta(days=1)
            _prev_raw = kite.historical_data(
                tok, _prev_from.strftime("%Y-%m-%d"),
                _prev_to.strftime("%Y-%m-%d"),
                "%dminute" % interval)
            # Use ALL previous closes so EMA converges to true value
            _seed_closes = [c["close"] for c in _prev_raw]
            if _seed_closes:
                _sm1 = 2 / (ema1 + 1)
                _sm2 = 2 / (ema2 + 1)
                state["ema1_val"] = _seed_closes[0]
                state["ema2_val"] = _seed_closes[0]
                for _sc in _seed_closes[1:]:
                    state["ema1_val"] = _sc * _sm1 + state["ema1_val"] * (1 - _sm1)
                    state["ema2_val"] = _sc * _sm2 + state["ema2_val"] * (1 - _sm2)
                state["ema_count"] = len(_seed_closes)
                state["rsi_closes"] = list(_seed_closes)
                state["bb_closes"] = list(_seed_closes)
        except Exception:
            pass  # fallback: start EMA from first candle

        # ── Load today's historical candles and send to frontend ──
        # Note: _ws_enrich_full must be defined first (it's defined below),
        # so we define the helper inline and call after _ws_enrich_full is defined.
        _hist_candles_to_send = []
        try:
            today_str = datetime.date.today().strftime("%Y-%m-%d")
            hist_raw = kite.historical_data(tok, today_str, today_str,
                                            "%dminute" % interval, oi=True)
            for c in hist_raw:
                candle = {
                    "time": c["date"].strftime("%H:%M") if hasattr(c["date"], "strftime") else str(c["date"])[11:16],
                    "open": c["open"], "high": c["high"],
                    "low": c["low"], "close": c["close"],
                    "volume": c["volume"], "oi": c.get("oi", 0),
                }
                _hist_candles_to_send.append(candle)
            if _hist_candles_to_send:
                state["total_vol"] = sum(c["volume"] for c in _hist_candles_to_send)
                state["n_hist"] = len(_hist_candles_to_send)
        except Exception as e:
            print(f"[WS] Could not load historical candles: {e}")
            import traceback; traceback.print_exc()

        def bucket(ts, mins):
            total = ts.hour * 60 + ts.minute
            b = (total // mins) * mins
            return ts.replace(hour=b // 60, minute=b % 60, second=0, microsecond=0)

        def on_tick(ltp, ts, vol_traded=0, oi=0):
            b = bucket(ts, interval)
            cur = state["current"]
            closed = None
            if cur is None:
                state["current"] = {"time": b, "open": ltp, "high": ltp, "low": ltp,
                                    "close": ltp, "volume": 0, "oi": oi}
                state["vol_at_candle_start"] = vol_traded
            elif b == cur["time"]:
                cur["high"]  = max(cur["high"], ltp)
                cur["low"]   = min(cur["low"], ltp)
                cur["close"] = ltp
                cur["volume"] = max(0, vol_traded - state["vol_at_candle_start"])
                if oi:
                    cur["oi"] = oi
            else:
                closed = dict(cur)
                state["current"] = {"time": b, "open": ltp, "high": ltp, "low": ltp,
                                    "close": ltp, "volume": 0, "oi": oi}
                state["vol_at_candle_start"] = vol_traded
            return closed

        def _ws_enrich_full(candle, commit=True):
            """Enrich a candle with all signal data. If commit=False, don't modify state (for forming candle)."""
            n = len(state["closed_candles"])
            n_denom = max(state.get("n_hist", 1), n + 1)
            avg_vol = state["total_vol"] / n_denom if state["total_vol"] > 0 else 0
            prev = state["closed_candles"][-20:] if state["closed_candles"] else None
            enriched = _enrich_candle(candle, lv, prev_candles=prev, avg_vol=avg_vol)
            prev_enriched = state["closed_candles"][-1] if state["closed_candles"] else None
            # OI classification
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
            # ── VWAP computation + signal ─────────────────────────────────
            _v_high = enriched.get("high", 0)
            _v_low  = enriched.get("low", 0)
            _v_close = enriched.get("close", 0)
            _v_vol  = enriched.get("volume", 0)
            _v_tp   = (_v_high + _v_low + _v_close) / 3 if (_v_high + _v_low + _v_close) > 0 else 0
            if commit:
                state["vwap_cum_tp_vol"] += _v_tp * _v_vol
                state["vwap_cum_vol"]    += _v_vol
            _vwap_val = 0
            _cum_tv = state["vwap_cum_tp_vol"] + (0 if commit else _v_tp * _v_vol)
            _cum_v  = state["vwap_cum_vol"]    + (0 if commit else _v_vol)
            if _cum_v > 0:
                _vwap_val = round(_cum_tv / _cum_v, 2)
            enriched["vwap"] = _vwap_val
            # VWAP signal: breakout/breakdown/near
            enriched["vwap_signal"] = ""
            if _vwap_val > 0 and _v_close > 0:
                _v_prev = prev_enriched.get("close", 0) if prev_enriched else 0
                _v_near = _vwap_val * 0.001  # 0.1% threshold for "near"
                if _v_prev > 0:
                    if _v_prev < _vwap_val and _v_close > _vwap_val:
                        enriched["vwap_signal"] = "\U0001f7e2 BO VWAP"
                    elif _v_prev > _vwap_val and _v_close < _vwap_val:
                        enriched["vwap_signal"] = "\U0001f534 BD VWAP"
                    elif abs(_v_close - _vwap_val) <= _v_near:
                        enriched["vwap_signal"] = "\U0001f7e1 Near From Below" if _v_close <= _vwap_val else "\U0001f7e1 Near From Above"
                    elif _v_close > _vwap_val:
                        enriched["vwap_signal"] = "Above"
                    else:
                        enriched["vwap_signal"] = "Below"
                elif abs(_v_close - _vwap_val) <= _v_near:
                    enriched["vwap_signal"] = "\U0001f7e1 Near From Below" if _v_close <= _vwap_val else "\U0001f7e1 Near From Above"
                elif _v_close > _vwap_val:
                    enriched["vwap_signal"] = "Above"
                else:
                    enriched["vwap_signal"] = "Below"
                # Wick rejection at VWAP (overrides Near signals)
                _v_hi = enriched.get("high", 0)
                _v_lo = enriched.get("low", 0)
                _v_op = enriched.get("open", 0)
                _v_cr = _v_hi - _v_lo
                if _v_cr > 0:
                    _vwap_near_thr = _vwap_val * 0.002
                    if _v_lo <= _vwap_val + _vwap_near_thr and _v_close > _vwap_val:
                        _lw = min(_v_op, _v_close) - _v_lo
                        if _lw / _v_cr >= 0.40:
                            enriched["vwap_signal"] = "\U0001f7e2 Buy Rej VWAP"
                    elif _v_hi >= _vwap_val - _vwap_near_thr and _v_close < _vwap_val:
                        _uw = _v_hi - max(_v_op, _v_close)
                        if _uw / _v_cr >= 0.40:
                            enriched["vwap_signal"] = "\U0001f534 Sell Rej VWAP"
            # ── Dual EMA computation ──
            _e_close = enriched.get("close", 0)
            _e_m1 = 2 / (ema1 + 1)
            _e_m2 = 2 / (ema2 + 1)
            if commit:
                if state["ema_count"] == 0:
                    state["ema1_val"] = _e_close
                    state["ema2_val"] = _e_close
                else:
                    state["ema1_val"] = _e_close * _e_m1 + state["ema1_val"] * (1 - _e_m1)
                    state["ema2_val"] = _e_close * _e_m2 + state["ema2_val"] * (1 - _e_m2)
                state["ema_count"] += 1
                _e1 = round(state["ema1_val"], 2)
                _e2 = round(state["ema2_val"], 2)
            else:
                if state["ema_count"] == 0:
                    _e1 = round(_e_close, 2)
                    _e2 = round(_e_close, 2)
                else:
                    _e1 = round(_e_close * _e_m1 + state["ema1_val"] * (1 - _e_m1), 2)
                    _e2 = round(_e_close * _e_m2 + state["ema2_val"] * (1 - _e_m2), 2)
            enriched["ema1"] = _e1
            enriched["ema2"] = _e2
            _e_hi = enriched.get("high", 0)
            _e_lo = enriched.get("low", 0)
            enriched["ema_signal"] = _ema_signal(_e_close, _e1, _e2, ema1, ema2, _e_hi, _e_lo)
            # RSI computation
            if commit:
                state["rsi_closes"].append(_e_close)
            _rsi_cl = state["rsi_closes"] + ([_e_close] if not commit else [])
            _rsi_val = _compute_rsi(_rsi_cl, period=14)
            enriched["rsi"] = _rsi_val
            enriched["rsi_signal"] = _rsi_signal(_rsi_val)
            # RSI divergence + trade signal only on candle close (expensive for every tick)
            if commit:
                _div_candles = state["closed_candles"] + [enriched]
                enriched["rsi_divergence"] = _rsi_divergence(_div_candles, len(_div_candles) - 1, lookback=5)
                state["last_rsi_div"] = enriched["rsi_divergence"]
            else:
                enriched["rsi_divergence"] = state.get("last_rsi_div", "")
            # ── Bollinger Bands computation ──
            if commit:
                state["bb_closes"].append(enriched["close"])
            _bb_cl = state["bb_closes"] + ([enriched["close"]] if not commit else [])
            _bb = _compute_bb(_bb_cl, period=20, num_std=2.0)
            _prev_bb = state.get("last_bb")
            enriched["bb_signal"] = _bb_signal(
                _bb, enriched["close"], enriched.get("high", 0),
                enriched.get("low", 0), prev_bb=_prev_bb,
                prev_close=(state["closed_candles"][-1].get("close", 0) if state["closed_candles"] else 0))
            if commit:
                state["last_bb"] = _bb
            # ── Stochastic RSI computation ──
            # Uses rsi_closes (same source as RSI) — read-only for forming candles
            _stoch_cl = state["rsi_closes"] + ([enriched["close"]] if not commit else [])
            _sr = _compute_stoch_rsi(_stoch_cl)
            _prev_sr = state.get("last_stoch_rsi")
            enriched["stoch_rsi_signal"] = _stoch_rsi_signal(_sr, _prev_sr)
            if commit:
                state["last_stoch_rsi"] = _sr
            # Level proximity + S/R flip (skip for forming candles — expensive and only meaningful on close)
            if not commit:
                _last_committed = state["closed_candles"][-1] if state["closed_candles"] else {}
                enriched["level_tag"] = _last_committed.get("level_tag", "")
                enriched["level_signal"] = _last_committed.get("level_signal", "")
            if commit:
              cl_ws = enriched.get("close", 0)
              ws_lvls = sorted(
                  [(k, v) for k, v in lv.as_dict().items()
                   if isinstance(v, (int, float)) and v > 0
                   and k not in ("prev_high", "prev_low", "prev_close")],
                  key=lambda x: x[1])
              # Remove PP if it overlaps/nearly overlaps a Camarilla level (0.15% tolerance)
              _ws_pp = dict(ws_lvls).get("PP", 0)
              if _ws_pp > 0:
                  _ws_pp_tol = _ws_pp * 0.0015
                  _ws_cam = [v for k, v in ws_lvls if k != "PP"]
                  if any(abs(_ws_pp - cv) <= _ws_pp_tol for cv in _ws_cam):
                      ws_lvls = [(k, v) for k, v in ws_lvls if k != "PP"]
              all_closed = state["closed_candles"]
              enriched["level_tag"] = ""
              if cl_ws > 0:
                  ws_threshold = cl_ws * 0.0007
                  ws_all_lvls = list(ws_lvls)
                  ws_mid_lvls = []
                  for li in range(len(ws_lvls) - 1):
                      lo_n, lo_v = ws_lvls[li]
                      hi_n, hi_v = ws_lvls[li + 1]
                      ws_mid_lvls.append(("Mid %s-%s" % (lo_n, hi_n), (lo_v + hi_v) / 2))
                  ws_all_pts = ws_all_lvls + ws_mid_lvls
                  ws_all_pts.sort(key=lambda x: x[1])
                  if "lvl_history" not in state:
                      state["lvl_history"] = {}
                  ws_lh = state["lvl_history"]
                  nearest_n = ""
                  nearest_d = float("inf")
                  for ln, lv_val in ws_all_pts:
                      d = abs(cl_ws - lv_val)
                      if d < nearest_d:
                          nearest_d = d
                          nearest_n = ln
                      # Only update level history on committed (closed) candles
                      if commit:
                          if ln not in ws_lh:
                              ws_lh[ln] = {"touched": False, "broken": False, "side_before": None, "touch_count": 0}
                          lhi = ws_lh[ln]
                          near = d <= ws_threshold
                          crossed = enriched.get("low", 0) < lv_val < enriched.get("high", 0)
                          if near or crossed:
                              if not lhi["touched"]:
                                  lhi["touched"] = True
                                  lhi["touch_count"] = 1
                              else:
                                  lhi["touch_count"] += 1
                          if lhi["touched"]:
                              if lhi["side_before"] is None and all_closed:
                                  pc = all_closed[-1].get("close", 0)
                                  if pc < lv_val:
                                      lhi["side_before"] = "below"
                                  elif pc > lv_val:
                                      lhi["side_before"] = "above"
                              if lhi["side_before"] == "below" and cl_ws > lv_val + ws_threshold:
                                  lhi["broken"] = True
                              elif lhi["side_before"] == "above" and cl_ws < lv_val - ws_threshold:
                                  lhi["broken"] = True
                  if nearest_d <= ws_threshold and nearest_n:
                      lhi = ws_lh.get(nearest_n, {})
                      tc = lhi.get("touch_count", 1)
                      broken = lhi.get("broken", False)
                      if broken:
                          side_b = lhi.get("side_before")
                          lv_val_n = dict(ws_all_pts).get(nearest_n, 0)
                          if side_b == "above" and cl_ws < lv_val_n:
                              enriched["level_tag"] = "%s Flip-R" % nearest_n
                          else:
                              enriched["level_tag"] = "%s Flip-S" % nearest_n
                      elif tc == 1:
                          enriched["level_tag"] = "%s Fresh" % nearest_n
                      elif tc <= 3:
                          enriched["level_tag"] = "%s Retest(%d)" % (nearest_n, tc)
                      else:
                          enriched["level_tag"] = "%s Weak(%d)" % (nearest_n, tc)
              # Level Signal
              enriched["level_signal"] = ""
              if all_closed:
                  ws_prev_c = all_closed[-1]
                  ws_prev_cl = ws_prev_c.get("close", 0)
                  ws_cur_below = ws_cur_above = None
                  for nm, vl in ws_lvls:
                      if vl <= cl_ws:
                          ws_cur_below = (nm, vl)
                      if vl >= cl_ws and ws_cur_above is None:
                          ws_cur_above = (nm, vl)
                  ws_prev_below = ws_prev_above = None
                  for nm, vl in ws_lvls:
                      if vl <= ws_prev_cl:
                          ws_prev_below = (nm, vl)
                      if vl >= ws_prev_cl and ws_prev_above is None:
                          ws_prev_above = (nm, vl)
                  ws_was_rising = ws_prev_cl > ws_prev_c.get("open", ws_prev_cl)
                  ws_was_falling = ws_prev_cl < ws_prev_c.get("open", ws_prev_cl)
                  ws_cur_bull = cl_ws > enriched.get("open", cl_ws)
                  ws_cur_bear = cl_ws < enriched.get("open", cl_ws)
                  if ws_cur_above and ws_prev_above and ws_cur_below and ws_prev_below:
                      if ws_cur_below[1] > ws_prev_below[1] and ws_cur_above[1] > ws_prev_above[1]:
                          enriched["level_signal"] = "🟢 Breakout %s" % ws_prev_above[0]
                      elif ws_cur_below[1] < ws_prev_below[1] and ws_cur_above[1] < ws_prev_above[1]:
                          enriched["level_signal"] = "🔴 Breakdown %s" % ws_prev_below[0]
                  # False BO/BD: previous candle broke out/down, this candle reversed back
                  if not enriched["level_signal"]:
                      ws_prev_sig = ws_prev_c.get("level_signal", "")
                      if ws_prev_sig and "Breakout" in ws_prev_sig:
                          bo_lvl_name = ws_prev_sig.split()[-1] if ws_prev_sig.split() else ""
                          bo_lvl_val = dict(ws_lvls).get(bo_lvl_name, 0)
                          if bo_lvl_val > 0 and cl_ws < bo_lvl_val:
                              enriched["level_signal"] = "🔴 False BO %s(SELL)" % bo_lvl_name
                      elif ws_prev_sig and "Breakdown" in ws_prev_sig and "False" not in ws_prev_sig:
                          bd_lvl_name = ws_prev_sig.split()[-1] if ws_prev_sig.split() else ""
                          bd_lvl_val = dict(ws_lvls).get(bd_lvl_name, 0)
                          if bd_lvl_val > 0 and cl_ws > bd_lvl_val:
                              enriched["level_signal"] = "🟢 False BD %s(BUY)" % bd_lvl_name
                  if not enriched["level_signal"]:
                      ws_prev_sig = ws_prev_c.get("level_signal", "")
                      if ws_prev_sig and ("Buy Rej" in ws_prev_sig or "Sell Rej" in ws_prev_sig):
                          ws_rej_name = ws_prev_sig.split()[-1] if ws_prev_sig.split() else ""
                          ws_rej_val = dict(ws_lvls).get(ws_rej_name, 0)
                          if ws_rej_val > 0:
                              if cl_ws < ws_rej_val:
                                  enriched["level_signal"] = "🔴 Rej Fail(SELL)"
                              elif cl_ws > ws_rej_val:
                                  enriched["level_signal"] = "🟢 Rej Fail(BUY)"
                  if not enriched["level_signal"] and ws_cur_below and ws_cur_above and ws_cur_below[0] != ws_cur_above[0]:
                      ws_rng = ws_cur_above[1] - ws_cur_below[1]
                      ws_hi = enriched.get("high", cl_ws)
                      ws_lo = enriched.get("low", cl_ws)
                      ws_thr = cl_ws * 0.0007
                      ws_p_cl = prev_enriched.get("close", cl_ws) if prev_enriched else cl_ws
                      ws_p_opn = prev_enriched.get("open", ws_p_cl) if prev_enriched else cl_ws
                      ws_prev_body_top = max(ws_p_opn, ws_p_cl)
                      ws_prev_body_bot = min(ws_p_opn, ws_p_cl)
                      if ws_rng > 0:
                          ws_bp = (cl_ws - ws_cur_below[1]) / ws_rng * 100
                          ws_wick_upper = abs(ws_hi - ws_cur_above[1]) <= ws_thr
                          ws_wick_lower = abs(ws_lo - ws_cur_below[1]) <= ws_thr
                          if ws_cur_bear and cl_ws < ws_prev_body_bot and (ws_wick_upper or (ws_was_rising and ws_bp >= 70)):
                              enriched["level_signal"] = "🔴 Sell Rej %s" % ws_cur_above[0]
                          elif ws_cur_bull and cl_ws > ws_prev_body_top and (ws_wick_lower or (ws_was_falling and ws_bp <= 30)):
                              enriched["level_signal"] = "🟢 Buy Rej %s" % ws_cur_below[0]
            # Strong signal + trade action
            # Compute trend from last 3 closes (same as historical path)
            all_cl = state["closed_candles"]
            if len(all_cl) >= 2:
                cl3 = [all_cl[-2]["close"], all_cl[-1]["close"], enriched["close"]]
                if cl3[2] > cl3[1] > cl3[0]:
                    enriched["trend"] = "UP"
                elif cl3[2] < cl3[1] < cl3[0]:
                    enriched["trend"] = "DOWN"
                else:
                    enriched["trend"] = "FLAT"
            # For forming candles (commit=False), skip expensive scoring/fib/override
            # and carry forward signals from the last committed candle
            if not commit:
                _last_committed = state["closed_candles"][-1] if state["closed_candles"] else {}
                enriched["strong_score"] = _last_committed.get("strong_score", 0)
                enriched["strong_signal"] = _last_committed.get("strong_signal", "")
                enriched["score_bd"] = _last_committed.get("score_bd", {})
                enriched["fib_signal"] = _last_committed.get("fib_signal", "")
                enriched["rsi_trade_signal"] = _last_committed.get("rsi_trade_signal", "")
                enriched["reversal_signal"] = _last_committed.get("reversal_signal", "")
                return enriched
            score, label, bd = _strong_signal(enriched, prev=prev_enriched, lv=lv)
            enriched["strong_score"] = score
            enriched["strong_signal"] = label
            enriched["score_bd"] = bd
            # Fibonacci golden-level signal (needs full closed list + current candle)
            all_candles_so_far = state["closed_candles"] + [enriched]
            enriched["fib_signal"] = camarilla.fib_signal(lv, all_candles_so_far, len(all_candles_so_far) - 1)
            _fib_vwap_override(enriched)  # L.Signal + VWAP → override fib_signal
            _rsi_trade_signal(enriched)  # Combined Fib+VWAP+EMA+RSI signal
            _prev_for_rev = state["closed_candles"][-1] if state["closed_candles"] else None
            enriched["reversal_signal"] = _reversal_signal(enriched, _prev_for_rev)
            return enriched

        # ── Send historical candles using _ws_enrich_full ──
        print(f"[WS] Enriching {len(_hist_candles_to_send)} historical candles...", flush=True)
        for i, candle in enumerate(_hist_candles_to_send):
            try:
                enriched = _ws_enrich_full(candle, commit=True)
            except Exception as _enr_err:
                print(f"[WS] ERROR enriching candle {i} ({candle.get('time','')}): {_enr_err}", flush=True)
                import traceback; traceback.print_exc()
                raise
            state["closed_candles"].append(enriched)
            await websocket.send_text(json.dumps(
                {"type": "candle_close", "candle": enriched}, default=str))
        if _hist_candles_to_send:
            print(f"[WS] Sent {len(_hist_candles_to_send)} historical candles", flush=True)

        # Store enriched candles in cache for consistency on reload
        _cache_key = f"{symbol.upper()}_{datetime.date.today().strftime('%Y-%m-%d')}"
        _live_candle_cache[_cache_key] = list(state["closed_candles"])

        # ── Run KiteTicker in a subprocess to avoid Twisted reactor reuse issue ──
        import subprocess as _sp, os as _os
        loop = asyncio.get_event_loop()

        tokens_to_sub = [tok]
        if opt_state["ce_token"] and opt_state["ce_token"] not in tokens_to_sub:
            tokens_to_sub.append(opt_state["ce_token"])
        if opt_state["pe_token"] and opt_state["pe_token"] not in tokens_to_sub:
            tokens_to_sub.append(opt_state["pe_token"])
        for pos in _positions:
            if pos["status"] == "OPEN" and pos["token"] not in tokens_to_sub:
                tokens_to_sub.append(pos["token"])

        worker_path = _os.path.join(_os.path.dirname(__file__), "kws_worker.py")
        token_str = ",".join(str(t) for t in tokens_to_sub)
        kws_proc = _sp.Popen(
            ["python3", worker_path, _state["api_key"], _state["access_token"], token_str],
            stdin=_sp.PIPE, stdout=_sp.PIPE, stderr=_sp.DEVNULL,
            text=True, bufsize=1)
        print(f"[KWS] Started worker pid={kws_proc.pid} for {len(tokens_to_sub)} tokens", flush=True)

        _kws_stop = False

        async def _poll_ticks():
            while not _kws_stop and kws_proc.poll() is None:
                try:
                    line = await loop.run_in_executor(None, kws_proc.stdout.readline)
                except Exception:
                    break
                if not line:
                    break
                try:
                    tick = json.loads(line)
                except Exception:
                    continue

                # Handle status messages from worker
                if "status" in tick:
                    print(f"[KWS] {tick}", flush=True)
                    continue
                if "error" in tick:
                    print(f"[KWS] error: {tick['error']}", flush=True)
                    continue

                try:
                    itok = tick["instrument_token"]
                    tick_price = tick.get("last_price", 0)
                    if not tick_price:
                        continue

                    # Option tick → update tracked option LTPs
                    if itok == opt_state["ce_token"]:
                        opt_state["ce_ltp"] = tick_price
                    if itok == opt_state["pe_token"]:
                        opt_state["pe_ltp"] = tick_price

                    # Only process underlying token for candle building
                    if itok != tok:
                        for pos in _positions:
                            if pos["status"] == "OPEN" and pos["token"] == itok:
                                pos["current_price"] = tick_price
                                pnl = pos["entry_price"] - tick_price
                                pos["pnl"] = round(pnl, 2)
                                pos["pnl_total"] = round(pnl * pos["qty"], 2)
                                pnl_event = {
                                    "type": "position_update",
                                    "id": pos["id"],
                                    "current_price": tick_price,
                                    "pnl": pos["pnl"],
                                    "pnl_total": pos["pnl_total"],
                                }
                                await websocket.send_text(json.dumps(pnl_event))
                                if tick_price >= pos["sl_price"]:
                                    pos["exit_price"] = tick_price
                                    pos["status"] = "CLOSED"
                                    ts_now = datetime.datetime.now()
                                    pos["exit_time"] = ts_now.isoformat()
                                    pos["exit_reason"] = "SL"
                                    await websocket.send_text(json.dumps({"type": "position_closed", "position": pos}))
                                elif tick_price <= pos["tp_price"]:
                                    pos["exit_price"] = tick_price
                                    pos["status"] = "CLOSED"
                                    ts_now = datetime.datetime.now()
                                    pos["exit_time"] = ts_now.isoformat()
                                    pos["exit_reason"] = "TP"
                                    await websocket.send_text(json.dumps({"type": "position_closed", "position": pos}))
                        continue

                    price = tick_price
                    ts_str = tick.get("timestamp")
                    if ts_str:
                        ts = datetime.datetime.fromisoformat(ts_str)
                    else:
                        ts = datetime.datetime.now()
                    vol_traded = tick.get("volume_traded", 0) or tick.get("volume", 0) or 0
                    tick_oi = tick.get("oi", 0) or 0

                    closed = on_tick(price, ts, vol_traded, tick_oi)

                    # LTP update with fully enriched forming candle + option LTPs
                    # Throttle full enrichment to once per second (ticks arrive multiple times/sec)
                    zone = camarilla.signal_from_price(lv, price)
                    cur_candle = state["current"]
                    enriched_live = None
                    _now_ms = int(ts.timestamp() * 1000) if ts else 0
                    _last_enrich = state.get("last_enrich_ms", 0)
                    _do_enrich = (_now_ms - _last_enrich) >= 1000  # max 1 enrichment/sec
                    if cur_candle and _do_enrich:
                        c_time = cur_candle["time"].strftime("%H:%M") if hasattr(cur_candle["time"], "strftime") else str(cur_candle["time"])
                        live_dict = {**cur_candle, "time": c_time}
                        try:
                            enriched_live = _ws_enrich_full(live_dict, commit=False)
                            state["last_enriched_live"] = enriched_live
                            state["last_enrich_ms"] = _now_ms
                        except Exception:
                            enriched_live = {**live_dict, "zone": zone, "signal": "", "strategy": "",
                                             "reason": "", "trend": "—", "vol_signal": "—",
                                             "buy_pressure": 50, "sell_pressure": 50, "flow": "—",
                                             "level_tag": "", "level_signal": "", "oi_signal": "—",
                                             "strong_score": 0, "strong_signal": "", "trade_action": "",
                                             "ema_signal": "", "rsi": -1, "rsi_signal": "", "rsi_divergence": "", "rsi_trade_signal": "", "bb_signal": "", "stoch_rsi_signal": "", "reversal_signal": ""}
                    elif cur_candle:
                        # Reuse last enriched candle but update OHLCV from current forming candle
                        enriched_live = state.get("last_enriched_live")
                        if enriched_live:
                            enriched_live = {**enriched_live,
                                             "close": cur_candle.get("close", price),
                                             "high": cur_candle.get("high", price),
                                             "low": cur_candle.get("low", price),
                                             "volume": cur_candle.get("volume", 0)}
                    ltp_event = {
                        "type": "ltp", "ltp": price, "zone": zone,
                        "time": ts.strftime("%H:%M:%S"),
                        "ce_ltp": opt_state["ce_ltp"],
                        "pe_ltp": opt_state["pe_ltp"],
                    }
                    # Only include full candle when freshly enriched (max 1x/sec)
                    if cur_candle and _do_enrich and enriched_live:
                        ltp_event["current_candle"] = enriched_live
                    try:
                        ltp_json = json.dumps(ltp_event, default=str)
                    except Exception:
                        ltp_json = json.dumps({"type": "ltp", "ltp": price, "zone": zone, "time": ts.strftime("%H:%M:%S"),
                                               "current_candle": None, "ce_ltp": opt_state["ce_ltp"], "pe_ltp": opt_state["pe_ltp"]})
                    await websocket.send_text(ltp_json)

                    if closed:
                        c_time = closed["time"].strftime("%H:%M") if hasattr(closed["time"], "strftime") else str(closed["time"])
                        candle = {**closed, "time": c_time}
                        state["total_vol"] += candle.get("volume", 0)
                        enriched = _ws_enrich_full(candle, commit=True)
                        state["closed_candles"].append(enriched)
                        _live_candle_cache[_cache_key] = list(state["closed_candles"])
                        print(f"[WS] Candle close {enriched.get('time')} fib_signal={enriched.get('fib_signal','')!r} trade_action={enriched.get('trade_action','')!r}")
                        candle_event = {"type": "candle_close", "candle": enriched}
                        await websocket.send_text(json.dumps(candle_event, default=str))
                except Exception as e:
                    import traceback
                    traceback.print_exc()

        tick_task = asyncio.ensure_future(_poll_ticks())

        # Keep WS alive until client disconnects
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}))
            except WebSocketDisconnect:
                break

        _kws_stop = True
        tick_task.cancel()
        try:
            kws_proc.stdin.write("STOP\n")
            kws_proc.stdin.flush()
            kws_proc.wait(timeout=3)
        except Exception:
            kws_proc.terminate()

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
