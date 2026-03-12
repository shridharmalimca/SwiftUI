"""
LLM Trading Signal Generator — Entry Point

Usage:
    python main.py RELIANCE
    python main.py NIFTY50 --exchange NSE
    python main.py INFY --demo           # offline demo with dummy data
"""

import argparse
import json
import sys

import camarilla
import ollama_agent


def print_signal(signal: dict) -> None:
    s = signal.get("signal", "N/A")
    colors = {"BUY": "\033[92m", "SELL": "\033[91m", "HOLD": "\033[93m"}
    reset = "\033[0m"
    color = colors.get(s, "")

    print("\n" + "=" * 55)
    print(f"  {color}▶  {s}  Signal  —  {signal.get('symbol', '')} @ {signal.get('ltp', 'N/A')}{reset}")
    print("=" * 55)
    print(f"  Strategy   : {signal.get('strategy', 'N/A')}")
    print(f"  Entry      : {signal.get('entry', 'N/A')}")
    print(f"  Target     : {signal.get('target', 'N/A')}")
    print(f"  Stop-Loss  : {signal.get('stop_loss', 'N/A')}")
    print(f"  Risk/Reward: {signal.get('risk_reward', 'N/A')}")
    print(f"  Reasoning  : {signal.get('reasoning', 'N/A')}")
    print("=" * 55 + "\n")


def run_live(symbol: str, exchange: str) -> None:
    from kite_data import fetch_market_data

    print(f"Fetching market data for {symbol} ({exchange})...")
    data = fetch_market_data(symbol, exchange)

    prev = data["prev_day"]
    levels = camarilla.calculate(prev["high"], prev["low"], prev["close"])
    current_price = data["current_ltp"]

    print(f"Previous Day: H={prev['high']}  L={prev['low']}  C={prev['close']}")
    print(f"Current LTP : {current_price}")
    print("\nCamarilla Levels:")
    for k, v in levels.as_dict().items():
        print(f"  {k:12s}: {v}")

    print("\nQuerying Ollama (llama3) for trading signal...")
    signal = ollama_agent.generate_signal(symbol, current_price, levels)
    print_signal(signal)


def run_demo(symbol: str = "RELIANCE") -> None:
    """Offline demo using hardcoded OHLC — no Kite credentials needed."""
    print(f"[DEMO MODE] Using dummy OHLC for {symbol}")
    high, low, close = 2950.00, 2870.00, 2920.00
    current_price = 2955.00   # above R4 → breakout zone

    levels = camarilla.calculate(high, low, close)
    print(f"\nDummy OHLC: H={high}  L={low}  C={close}")
    print(f"Current LTP: {current_price}")
    print("\nCamarilla Levels:")
    for k, v in levels.as_dict().items():
        print(f"  {k:12s}: {v}")

    print("\nQuerying Ollama (llama3) for trading signal...")
    signal = ollama_agent.generate_signal(symbol, current_price, levels)
    print_signal(signal)


def main():
    parser = argparse.ArgumentParser(description="LLM Trading Signal Generator (Camarilla + Ollama)")
    parser.add_argument("symbol", nargs="?", default="RELIANCE", help="NSE/BSE trading symbol")
    parser.add_argument("--exchange", default="NSE", help="Exchange (NSE/BSE/NFO/MCX)")
    parser.add_argument("--demo", action="store_true", help="Run in offline demo mode (no Kite needed)")
    parser.add_argument("--login", action="store_true", help="Force a fresh Kite login and refresh the access token")
    args = parser.parse_args()

    try:
        if args.login:
            from kite_auth import login_and_get_access_token
            login_and_get_access_token()
            return
        if args.demo:
            run_demo(args.symbol)
        else:
            run_live(args.symbol, args.exchange)
    except Exception as e:
        print(f"\n\033[91mError: {e}\033[0m", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
