"""
Ollama LLM agent for generating trading signals.

Uses llama3 (via Ollama) with a structured prompt built from
Camarilla pivot levels + current price context.
"""

import json
import re
import requests

import config
from camarilla import CamarillaLevels, signal_from_price
import signal_db


SYSTEM_PROMPT = """You are an expert stock market trader specializing in Camarilla Pivot Point trading strategies.
You analyze market data and Camarilla pivot levels to provide precise trading signals.

Rules you follow:
1. BREAKOUT strategy: If price is ABOVE R4 → BUY breakout. If price is BELOW S4 → SELL breakdown.
2. REVERSAL strategy: If price is near R3 (within 0.1%) → SELL reversal with S3 target. If price is near S3 (within 0.1%) → BUY reversal with R3 target.
3. HOLD when price is between S3 and R3 (no clear edge).
4. Stop-loss:
   - BUY breakout: stop-loss just below R4.
   - SELL breakdown: stop-loss just above S4.
   - BUY reversal: stop-loss just below S4.
   - SELL reversal: stop-loss just above R4.
5. Always provide exact price levels (entry, target, stop-loss).
6. Respond ONLY in valid JSON, no extra text.

JSON format:
{
  "signal": "BUY" | "SELL" | "HOLD",
  "strategy": "BREAKOUT" | "REVERSAL" | "NEUTRAL",
  "entry": <price or null>,
  "target": <price or null>,
  "stop_loss": <price or null>,
  "risk_reward": <ratio string e.g. "1:2.5" or null>,
  "reasoning": "<brief explanation>"
}"""


def build_prompt(symbol: str, current_price: float, levels: CamarillaLevels) -> str:
    d = levels.as_dict()
    context = signal_from_price(levels, current_price)

    return f"""Analyze this stock for a trading signal using Camarilla Pivot strategy.

Symbol: {symbol}
Current LTP: {current_price}
Positional context: {context}

Camarilla Levels (based on previous day OHLC):
  Previous High  : {d['prev_high']}
  Previous Low   : {d['prev_low']}
  Previous Close : {d['prev_close']}
  H7 (Extreme)   : {d['H7']}
  H6 (Extended)  : {d['H6']}
  H5 (Ratio)     : {d['H5']}
  H4 (Breakout)  : {d['H4']}
  H3 (Reversal)  : {d['H3']}
  TC (CPR Top)   : {d['TC']}
  PP (Pivot)     : {d['PP']}
  BC (CPR Bot)   : {d['BC']}
  S3 (Reversal)  : {d['S3']}
  S4 (Breakdown) : {d['S4']}
  S5             : {d['S5']}
  S6             : {d['S6']}
  S7 (Extreme)   : {d['S7']}
{signal_db.build_few_shot_block(context, symbol)}
Based on the Camarilla rules, provide a trading signal in the required JSON format."""


def query_ollama(prompt: str) -> str:
    """Send prompt to Ollama and return the raw response text."""
    payload = {
        "model": config.OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
    }

    try:
        response = requests.post(
            f"{config.OLLAMA_HOST}/api/chat",
            json=payload,
            timeout=600,
        )
        response.raise_for_status()
        return response.json()["message"]["content"]
    except requests.exceptions.ConnectionError:
        raise RuntimeError(
            f"Cannot connect to Ollama at {config.OLLAMA_HOST}. "
            "Make sure Ollama is running: `ollama serve`"
        )


def parse_signal(raw: str) -> dict:
    """Extract JSON from LLM response (handles markdown code blocks)."""
    # Strip markdown code fences if present
    match = re.search(r"```(?:json)?\s*([\s\S]+?)\s*```", raw)
    json_str = match.group(1) if match else raw.strip()

    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        # Fallback: try to find first { ... } block
        match = re.search(r"\{[\s\S]+\}", json_str)
        if match:
            return json.loads(match.group(0))
        raise ValueError(f"Could not parse JSON from LLM response:\n{raw}")


def generate_signal(symbol: str, current_price: float, levels: CamarillaLevels, exchange: str = "NSE") -> dict:
    """
    Main entry: build prompt → query Ollama → parse & return signal dict.
    Also saves the signal to the DB (Level 1) and injects past similar setups (Level 2).
    """
    prompt = build_prompt(symbol, current_price, levels)
    raw_response = query_ollama(prompt)
    signal = parse_signal(raw_response)
    signal["symbol"] = symbol
    signal["ltp"] = current_price

    # Level 1: persist signal
    zone = signal_from_price(levels, current_price)
    signal_id = signal_db.save_signal(signal, levels.as_dict(), zone, exchange)
    signal["id"] = signal_id
    print(f"  Signal #{signal_id} logged. Mark outcome later: python3 signal_db.py outcome {signal_id} hit_target|hit_stop|expired")

    return signal
