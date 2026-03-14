"""
Level 3: Export labeled signals to JSONL for fine-tuning.

Exports signals that have recorded outcomes from .trading_signals.db
into Alpaca-format JSONL — ready for LoRA fine-tuning with Unsloth/HuggingFace.

Usage:
  python3 export_training_data.py                    # outputs training_data.jsonl
  python3 export_training_data.py --out my_data.jsonl
  python3 export_training_data.py --min-outcomes 50  # only export if >= 50 samples
"""

import argparse
import json
import os
import sqlite3
import sys

_DB_FILE = os.path.join(os.path.dirname(__file__), "..", ".trading_signals.db")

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
6. Respond ONLY in valid JSON, no extra text."""


def build_input(row: dict) -> str:
    return f"""Analyze this stock for a trading signal using Camarilla Pivot strategy.

Symbol: {row['symbol']}
Current LTP: {row['ltp']}
Positional context: {row['zone']}

Camarilla Levels:
  R4 (Breakout)  : {row['r4']}
  R3 (Reversal)  : {row['r3']}
  S3 (Reversal)  : {row['s3']}
  S4 (Breakdown) : {row['s4']}

Based on the Camarilla rules, provide a trading signal in the required JSON format."""


def build_output(row: dict) -> str:
    return json.dumps({
        "signal": row["signal"],
        "strategy": row["strategy"],
        "entry": row["entry"],
        "target": row["target"],
        "stop_loss": row["stop_loss"],
        "risk_reward": row["risk_reward"],
        "reasoning": row["reasoning"],
    }, indent=2)


def export(out_path: str, min_outcomes: int) -> int:
    if not os.path.exists(_DB_FILE):
        print("No .trading_signals.db found. Run the model a few times first.")
        sys.exit(1)

    conn = sqlite3.connect(_DB_FILE)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("""
        SELECT s.symbol, s.ltp, s.zone, s.r4, s.r3, s.s3, s.s4,
               s.signal, s.strategy, s.entry, s.target, s.stop_loss,
               s.risk_reward, s.reasoning, o.result, o.pnl_points
        FROM signals s
        JOIN outcomes o ON o.signal_id = s.id
        WHERE o.result IN ('hit_target', 'hit_stop', 'partial_target', 'expired')
        ORDER BY s.timestamp DESC
    """).fetchall()
    conn.close()

    rows = [dict(r) for r in rows]
    if len(rows) < min_outcomes:
        print(f"Only {len(rows)} labeled samples found (need {min_outcomes}). Keep trading and logging outcomes!")
        sys.exit(0)

    # Boost winning signals by weighting them (simple: include hit_target twice)
    boosted = []
    for r in rows:
        boosted.append(r)
        if r["result"] == "hit_target":
            boosted.append(r)  # duplicate winners

    with open(out_path, "w") as f:
        for r in boosted:
            record = {
                "instruction": SYSTEM_PROMPT,
                "input": build_input(r),
                "output": build_output(r),
            }
            f.write(json.dumps(record) + "\n")

    print(f"✅  Exported {len(boosted)} training samples ({len(rows)} unique) → {out_path}")
    return len(boosted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="training_data.jsonl")
    parser.add_argument("--min-outcomes", type=int, default=20,
                        help="Minimum labeled outcomes required before exporting")
    args = parser.parse_args()
    export(args.out, args.min_outcomes)
