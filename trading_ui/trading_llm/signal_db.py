"""
Signal Logger & Few-Shot Retrieval — Level 1 + Level 2

Level 1: Every generated signal is saved to SQLite (.trading_signals.db).
         Outcomes (hit_target / hit_stop / expired) are recorded separately.

Level 2: retrieve_similar_setups() finds past signals in the same positional
         zone and returns them as few-shot examples for the LLM prompt.

CLI usage:
  python3 signal_db.py list                          # list recent signals
  python3 signal_db.py outcome <signal_id> <result>  # mark outcome
    result: hit_target | hit_stop | expired | partial_target
"""

import json
import os
import sqlite3
import sys
from datetime import datetime
from typing import Optional

_DB_FILE = os.path.join(os.path.dirname(__file__), ".trading_signals.db")


# ── Schema ─────────────────────────────────────────────────────────────────

def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS signals (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT    NOT NULL,
            symbol          TEXT    NOT NULL,
            exchange        TEXT    NOT NULL,
            ltp             REAL    NOT NULL,
            zone            TEXT    NOT NULL,
            prev_high       REAL,
            prev_low        REAL,
            prev_close      REAL,
            r4              REAL,
            r3              REAL,
            s3              REAL,
            s4              REAL,
            signal          TEXT    NOT NULL,
            strategy        TEXT,
            entry           REAL,
            target          REAL,
            stop_loss       REAL,
            risk_reward     TEXT,
            reasoning       TEXT
        );

        CREATE TABLE IF NOT EXISTS outcomes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_id   INTEGER NOT NULL REFERENCES signals(id),
            recorded_at TEXT    NOT NULL,
            result      TEXT    NOT NULL,
            pnl_points  REAL,
            notes       TEXT
        );

        CREATE TABLE IF NOT EXISTS price_action_labels (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT    NOT NULL,
            symbol          TEXT    NOT NULL,
            exchange        TEXT    NOT NULL,
            timeframe       TEXT    NOT NULL,
            label_type      TEXT    NOT NULL,
            level_name      TEXT    NOT NULL,
            level_price     REAL    NOT NULL,
            candle_time     TEXT,
            price_at_detect REAL,
            confidence      REAL,
            direction       TEXT,
            description     TEXT,
            user_confirmed  INTEGER DEFAULT 0,
            user_correct    INTEGER,
            user_notes      TEXT
        );
    """)
    conn.commit()
    conn.close()


# ── Level 1: Save & Record ──────────────────────────────────────────────────

def save_signal(signal: dict, levels_dict: dict, zone: str, exchange: str) -> int:
    """Persist a generated signal. Returns the new signal ID."""
    init_db()
    conn = _get_conn()
    cur = conn.execute("""
        INSERT INTO signals
          (timestamp, symbol, exchange, ltp, zone,
           prev_high, prev_low, prev_close, r4, r3, s3, s4,
           signal, strategy, entry, target, stop_loss, risk_reward, reasoning)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        datetime.now().isoformat(),
        signal.get("symbol", ""),
        exchange,
        signal.get("ltp", 0),
        zone,
        levels_dict.get("prev_high"),
        levels_dict.get("prev_low"),
        levels_dict.get("prev_close"),
        levels_dict.get("R4"),
        levels_dict.get("R3"),
        levels_dict.get("S3"),
        levels_dict.get("S4"),
        signal.get("signal", ""),
        signal.get("strategy", ""),
        signal.get("entry"),
        signal.get("target"),
        signal.get("stop_loss"),
        signal.get("risk_reward"),
        signal.get("reasoning", ""),
    ))
    signal_id = cur.lastrowid
    conn.commit()
    conn.close()
    return signal_id


def record_outcome(signal_id: int, result: str, pnl_points: Optional[float] = None, notes: str = "") -> None:
    """Record what actually happened after a signal."""
    init_db()
    valid = {"hit_target", "hit_stop", "expired", "partial_target"}
    if result not in valid:
        raise ValueError(f"result must be one of: {valid}")
    conn = _get_conn()
    conn.execute("""
        INSERT INTO outcomes (signal_id, recorded_at, result, pnl_points, notes)
        VALUES (?, ?, ?, ?, ?)
    """, (signal_id, datetime.now().isoformat(), result, pnl_points, notes))
    conn.commit()
    conn.close()
    print(f"✅  Outcome recorded for signal #{signal_id}: {result}")


def update_outcome(signal_id: int, result: str, pnl_points: Optional[float] = None, notes: Optional[str] = None) -> None:
    """Update an existing outcome for a signal (re-mark, change PnL, add notes)."""
    init_db()
    valid = {"hit_target", "hit_stop", "expired", "partial_target"}
    if result not in valid:
        raise ValueError(f"result must be one of: {valid}")
    conn = _get_conn()
    existing = conn.execute("SELECT id FROM outcomes WHERE signal_id = ?", (signal_id,)).fetchone()
    if existing:
        updates = ["result = ?", "recorded_at = ?"]
        params: list = [result, datetime.now().isoformat()]
        if pnl_points is not None:
            updates.append("pnl_points = ?")
            params.append(pnl_points)
        if notes is not None:
            updates.append("notes = ?")
            params.append(notes)
        params.append(existing["id"])
        conn.execute(f"UPDATE outcomes SET {', '.join(updates)} WHERE id = ?", params)
    else:
        conn.execute("""
            INSERT INTO outcomes (signal_id, recorded_at, result, pnl_points, notes)
            VALUES (?, ?, ?, ?, ?)
        """, (signal_id, datetime.now().isoformat(), result, pnl_points, notes or ""))
    conn.commit()
    conn.close()
    print(f"✅  Outcome updated for signal #{signal_id}: {result}")


# ── Level 2: Few-Shot Retrieval ─────────────────────────────────────────────

def retrieve_similar_setups(zone: str, symbol: str, limit: int = 5) -> list[dict]:
    """
    Return past signals in the same positional zone that have recorded outcomes.
    Used to build few-shot examples for the LLM prompt.
    """
    init_db()
    conn = _get_conn()
    rows = conn.execute("""
        SELECT s.signal, s.strategy, s.entry, s.target, s.stop_loss,
               s.risk_reward, s.reasoning, s.ltp, s.symbol,
               o.result, o.pnl_points
        FROM signals s
        JOIN outcomes o ON o.signal_id = s.id
        WHERE s.zone = ?
        ORDER BY s.timestamp DESC
        LIMIT ?
    """, (zone, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def build_few_shot_block(zone: str, symbol: str) -> str:
    """
    Returns a formatted string of past similar setups to inject into the LLM prompt.
    Empty string if no history yet.
    """
    examples = retrieve_similar_setups(zone, symbol)
    if not examples:
        return ""

    lines = ["\n--- HISTORICAL CONTEXT (similar past setups in this zone) ---"]
    for i, ex in enumerate(examples, 1):
        outcome_str = ex["result"]
        if ex["pnl_points"] is not None:
            outcome_str += f" ({ex['pnl_points']:+.1f} pts)"
        lines.append(
            f"{i}. [{ex['symbol']}] {ex['signal']} | {ex['strategy']} | "
            f"entry={ex['entry']} target={ex['target']} sl={ex['stop_loss']} | "
            f"Outcome: {outcome_str}"
        )
    lines.append("Use this history to calibrate your confidence and targets.\n")
    return "\n".join(lines)


# ── Stats ───────────────────────────────────────────────────────────────────

def print_stats() -> None:
    init_db()
    conn = _get_conn()
    total = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    with_outcome = conn.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]
    wins = conn.execute("SELECT COUNT(*) FROM outcomes WHERE result='hit_target'").fetchone()[0]
    losses = conn.execute("SELECT COUNT(*) FROM outcomes WHERE result='hit_stop'").fetchone()[0]

    print(f"\n{'='*45}")
    print(f"  📊  Signal History Stats")
    print(f"{'='*45}")
    print(f"  Total signals logged : {total}")
    print(f"  With outcomes        : {with_outcome}")
    if with_outcome:
        print(f"  Hit target (wins)    : {wins}  ({wins/with_outcome*100:.0f}%)")
        print(f"  Hit stop  (losses)   : {losses}  ({losses/with_outcome*100:.0f}%)")

    recent = conn.execute("""
        SELECT s.id, s.timestamp, s.symbol, s.signal, s.ltp, o.result
        FROM signals s
        LEFT JOIN outcomes o ON o.signal_id = s.id
        ORDER BY s.timestamp DESC LIMIT 10
    """).fetchall()
    print(f"\n  {'ID':<4} {'Time':<20} {'Symbol':<12} {'Signal':<6} {'LTP':<10} {'Outcome'}")
    print(f"  {'-'*65}")
    for r in recent:
        print(f"  {r['id']:<4} {r['timestamp'][:19]:<20} {r['symbol']:<12} {r['signal']:<6} {r['ltp']:<10} {r['result'] or '—'}")
    print(f"{'='*45}\n")
    conn.close()


# ── Price Action Labels ─────────────────────────────────────────────────────

def save_price_action_labels(symbol: str, exchange: str, timeframe: str,
                             labels: list[dict]) -> list[int]:
    """Save detected price action labels to DB. Returns list of inserted IDs."""
    init_db()
    conn = _get_conn()
    ids = []
    for l in labels:
        cur = conn.execute("""
            INSERT INTO price_action_labels
              (timestamp, symbol, exchange, timeframe, label_type, level_name,
               level_price, candle_time, price_at_detect, confidence, direction, description)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.now().isoformat(),
            symbol, exchange, timeframe,
            l.get("type", ""),
            l.get("level_name", ""),
            l.get("level_price", 0),
            l.get("candle_time", ""),
            l.get("price_at_detection", 0),
            l.get("confidence", 0),
            l.get("direction", ""),
            l.get("description", ""),
        ))
        ids.append(cur.lastrowid)
    conn.commit()
    conn.close()
    return ids


def confirm_label(label_id: int, correct: bool, notes: str = "") -> None:
    """User confirms or rejects a detected price action label."""
    init_db()
    conn = _get_conn()
    conn.execute("""
        UPDATE price_action_labels
        SET user_confirmed = 1, user_correct = ?, user_notes = ?
        WHERE id = ?
    """, (1 if correct else 0, notes, label_id))
    conn.commit()
    conn.close()


def get_recent_labels(symbol: str, limit: int = 50) -> list[dict]:
    """Get recent price action labels for a symbol."""
    init_db()
    conn = _get_conn()
    rows = conn.execute("""
        SELECT * FROM price_action_labels
        WHERE symbol = ?
        ORDER BY timestamp DESC
        LIMIT ?
    """, (symbol, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_all_labels(symbol: str = "", confirmed_only: bool = False,
                   label_type: str = "", limit: int = 200) -> list[dict]:
    """Get all price action labels, optionally filtered."""
    init_db()
    conn = _get_conn()
    where_parts = []
    params: list = []
    if symbol:
        where_parts.append("symbol = ?")
        params.append(symbol)
    if confirmed_only:
        where_parts.append("user_confirmed = 1")
    if label_type:
        where_parts.append("label_type = ?")
        params.append(label_type)
    where_clause = " WHERE " + " AND ".join(where_parts) if where_parts else ""
    params.append(limit)
    rows = conn.execute(f"""
        SELECT * FROM price_action_labels
        {where_clause}
        ORDER BY timestamp DESC
        LIMIT ?
    """, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_label(label_id: int, label_type: str = None, confidence: float = None,
                 direction: str = None, description: str = None,
                 user_correct: bool = None, user_notes: str = None) -> None:
    """Update editable fields on a price action label."""
    init_db()
    conn = _get_conn()
    updates = []
    params: list = []
    if label_type is not None:
        updates.append("label_type = ?")
        params.append(label_type)
    if confidence is not None:
        updates.append("confidence = ?")
        params.append(confidence)
    if direction is not None:
        updates.append("direction = ?")
        params.append(direction)
    if description is not None:
        updates.append("description = ?")
        params.append(description)
    if user_correct is not None:
        updates.append("user_confirmed = 1")
        updates.append("user_correct = ?")
        params.append(1 if user_correct else 0)
    if user_notes is not None:
        updates.append("user_notes = ?")
        params.append(user_notes)
    if not updates:
        return
    params.append(label_id)
    conn.execute(f"UPDATE price_action_labels SET {', '.join(updates)} WHERE id = ?", params)
    conn.commit()
    conn.close()


def delete_label(label_id: int) -> None:
    """Delete a price action label."""
    init_db()
    conn = _get_conn()
    conn.execute("DELETE FROM price_action_labels WHERE id = ?", (label_id,))
    conn.commit()
    conn.close()


def get_label_stats(symbol: str = "") -> dict:
    """Get stats for price action labels."""
    init_db()
    conn = _get_conn()
    where = "WHERE symbol = ?" if symbol else ""
    params = [symbol] if symbol else []
    total = conn.execute(f"SELECT COUNT(*) FROM price_action_labels {where}", params).fetchone()[0]
    confirmed = conn.execute(f"SELECT COUNT(*) FROM price_action_labels {where} {'AND' if where else 'WHERE'} user_confirmed = 1", params).fetchone()[0]
    correct = conn.execute(f"SELECT COUNT(*) FROM price_action_labels {where} {'AND' if where else 'WHERE'} user_correct = 1", params).fetchone()[0]
    incorrect = conn.execute(f"SELECT COUNT(*) FROM price_action_labels {where} {'AND' if where else 'WHERE'} user_confirmed = 1 AND user_correct = 0", params).fetchone()[0]
    conn.close()
    return {"total": total, "confirmed": confirmed, "correct": correct, "incorrect": incorrect}


# ── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    args = sys.argv[1:]

    if not args or args[0] == "list":
        print_stats()

    elif args[0] == "outcome":
        if len(args) < 3:
            print("Usage: python3 signal_db.py outcome <signal_id> <result> [pnl_points]")
            print("  result: hit_target | hit_stop | expired | partial_target")
            sys.exit(1)
        sid = int(args[1])
        result = args[2]
        pnl = float(args[3]) if len(args) > 3 else None
        record_outcome(sid, result, pnl)

    else:
        print(__doc__)
