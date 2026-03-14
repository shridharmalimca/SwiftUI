"""
Seed demo historical signals + outcomes into the DB.
Run once to bootstrap few-shot learning before real data accumulates.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import signal_db

# 30 synthetic NIFTY/RELIANCE setups with outcomes
# Based on realistic Camarilla trading patterns
SEED_DATA = [
    # zone, symbol, ltp, r4, r3, s3, s4, signal, strategy, entry, target, stop_loss, rr, reasoning, result, pnl
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 22150, 22100, 21980, 21620, 21500, "BUY", "BREAKOUT", 22150, 22400, 22080, "1:3.5", "Price broke above R4 with momentum", "hit_target", 250),
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 21900, 21850, 21730, 21370, 21250, "BUY", "BREAKOUT", 21900, 22150, 21830, "1:3.5", "Strong breakout above R4", "hit_target", 250),
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "BANKNIFTY", 47200, 47100, 46800, 46100, 45800, "BUY", "BREAKOUT", 47200, 47800, 47050, "1:4.0", "Breakout confirmed above R4", "hit_stop", -150),
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 23500, 23450, 23300, 22900, 22750, "BUY", "BREAKOUT", 23500, 23800, 23420, "1:3.75", "Price ABOVE R4 breakout zone", "hit_target", 300),
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 22800, 22750, 22600, 22200, 22050, "BUY", "BREAKOUT", 22800, 23100, 22700, "1:3.0", "Breakout above R4", "hit_target", 300),

    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 22050, 22100, 21980, 21620, 21500, "SELL", "REVERSAL", 21980, 21620, 22100, "1:3.0", "Near R3 reversal zone", "hit_target", 360),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 21750, 21800, 21680, 21320, 21200, "SELL", "REVERSAL", 21680, 21320, 21800, "1:3.0", "R3 reversal sell", "hit_target", 360),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "BANKNIFTY", 46850, 47100, 46800, 46100, 45800, "SELL", "REVERSAL", 46800, 46100, 47100, "1:2.3", "Approaching R3 resistance", "hit_stop", -300),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 23300, 23450, 23300, 22900, 22750, "SELL", "REVERSAL", 23300, 22900, 23450, "1:2.67", "R3 reversal zone sell", "hit_target", 400),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 24050, 24100, 23950, 23550, 23400, "SELL", "REVERSAL", 23950, 23550, 24100, "1:2.67", "Near R3, reversal expected", "hit_target", 400),

    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 21630, 22100, 21980, 21620, 21500, "BUY", "REVERSAL", 21620, 21980, 21500, "1:3.0", "S3 reversal buy zone", "hit_target", 360),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 21330, 21800, 21680, 21320, 21200, "BUY", "REVERSAL", 21320, 21680, 21200, "1:3.0", "Near S3 support reversal", "hit_target", 360),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "BANKNIFTY", 46150, 47100, 46800, 46100, 45800, "BUY", "REVERSAL", 46100, 46800, 45800, "1:2.3", "S3 support bounce", "hit_stop", -300),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 22920, 23450, 23300, 22900, 22750, "BUY", "REVERSAL", 22900, 23300, 22750, "1:2.67", "S3 reversal zone buy", "hit_target", 400),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 23570, 24100, 23950, 23550, 23400, "BUY", "REVERSAL", 23550, 23950, 23400, "1:2.67", "Bounce from S3 expected", "hit_target", 400),

    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "NIFTY", 21450, 22100, 21980, 21620, 21500, "SELL", "BREAKOUT", 21450, 21200, 21520, "1:3.5", "Breakdown below S4", "hit_target", 250),
    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "NIFTY", 21150, 21800, 21680, 21320, 21200, "SELL", "BREAKOUT", 21150, 20900, 21220, "1:3.5", "Strong breakdown below S4", "hit_stop", -70),
    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "BANKNIFTY", 45750, 47100, 46800, 46100, 45800, "SELL", "BREAKOUT", 45750, 45200, 45820, "1:7.8", "Below S4 breakdown sell", "hit_target", 550),
    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "NIFTY", 22700, 23450, 23300, 22900, 22750, "SELL", "BREAKOUT", 22700, 22450, 22770, "1:3.5", "Breakdown below S4 confirmed", "hit_target", 250),
    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "NIFTY", 23350, 24100, 23950, 23550, 23400, "SELL", "BREAKOUT", 23350, 23100, 23420, "1:3.57", "S4 breakdown sell signal", "hit_target", 250),

    ("Price between S1 and R1 — neutral/sideways zone", "NIFTY", 21800, 22100, 21980, 21620, 21500, "HOLD", "NEUTRAL", None, None, None, None, "Price in neutral zone between S1 and R1", "expired", 0),
    ("Price between S1 and R1 — neutral/sideways zone", "NIFTY", 21560, 21800, 21680, 21320, 21200, "HOLD", "NEUTRAL", None, None, None, None, "No edge, price sideways", "expired", 0),
    ("Price between S1 and R1 — neutral/sideways zone", "BANKNIFTY", 46450, 47100, 46800, 46100, 45800, "HOLD", "NEUTRAL", None, None, None, None, "Neutral zone, no signal", "expired", 0),

    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 24200, 24100, 23950, 23550, 23400, "BUY", "BREAKOUT", 24200, 24500, 24080, "1:3.75", "Breakout above R4", "hit_target", 300),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 23420, 24100, 23950, 23550, 23400, "BUY", "REVERSAL", 23550, 23950, 23400, "1:2.67", "S3 zone reversal buy", "hit_target", 400),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 23960, 24100, 23950, 23550, 23400, "SELL", "REVERSAL", 23950, 23550, 24100, "1:2.67", "R3 resistance reversal", "hit_stop", -150),
    ("Price BELOW S4 — potential BREAKDOWN SELL zone", "NIFTY", 23370, 24100, 23950, 23550, 23400, "SELL", "BREAKOUT", 23370, 23100, 23420, "1:3.86", "Breakdown sell below S4", "hit_target", 270),
    ("Price ABOVE R4 — potential BREAKOUT BUY zone", "NIFTY", 23780, 23700, 23560, 23160, 23020, "BUY", "BREAKOUT", 23780, 24050, 23670, "1:2.45", "Breakout zone buy", "hit_target", 270),
    ("Price between S3 and S4 — approaching support, watch for reversal BUY", "NIFTY", 23185, 23700, 23560, 23160, 23020, "BUY", "REVERSAL", 23160, 23560, 23020, "1:2.86", "S3 reversal opportunity", "hit_target", 400),
    ("Price between R3 and R4 — approaching resistance, watch for reversal SELL", "NIFTY", 23575, 23700, 23560, 23160, 23020, "SELL", "REVERSAL", 23560, 23160, 23700, "1:2.86", "R3 reversal sell", "hit_target", 400),
]

def seed():
    signal_db.init_db()
    import sqlite3, os
    db = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".trading_signals.db")
    conn = sqlite3.connect(db)

    count = 0
    for row in SEED_DATA:
        (zone, symbol, ltp, r4, r3, s3, s4,
         sig, strategy, entry, target, sl, rr, reasoning, result, pnl) = row

        cur = conn.execute("""
            INSERT INTO signals
              (timestamp, symbol, exchange, ltp, zone,
               prev_high, prev_low, prev_close, r4, r3, s3, s4,
               signal, strategy, entry, target, stop_loss, risk_reward, reasoning)
            VALUES (datetime('now', ?), ?, 'NFO', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            f"-{count} days", symbol, ltp, zone,
            ltp * 1.03, ltp * 0.97, ltp * 1.0,
            r4, r3, s3, s4,
            sig, strategy, entry, target, sl, rr, reasoning
        ))
        sid = cur.lastrowid
        conn.execute("""
            INSERT INTO outcomes (signal_id, recorded_at, result, pnl_points, notes)
            VALUES (?, datetime('now'), ?, ?, 'seeded demo data')
        """, (sid, result, pnl))
        count += 1

    conn.commit()
    conn.close()
    print(f"✅  Seeded {count} historical signals with outcomes into DB")

if __name__ == "__main__":
    seed()
