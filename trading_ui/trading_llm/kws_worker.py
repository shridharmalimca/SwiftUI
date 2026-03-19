#!/usr/bin/env python3
"""KiteTicker worker — runs in a separate process to avoid Twisted reactor reuse issues.

Usage: python3 kws_worker.py <api_key> <access_token> <token1,token2,...>

Outputs JSON lines to stdout, one per tick batch.
Reads "STOP\n" from stdin to exit.
"""
import sys, json, threading

def main():
    if len(sys.argv) < 4:
        print(json.dumps({"error": "Usage: kws_worker.py <api_key> <access_token> <tokens>"}), flush=True)
        sys.exit(1)

    api_key = sys.argv[1]
    access_token = sys.argv[2]
    tokens = [int(t) for t in sys.argv[3].split(",")]

    from kiteconnect import KiteTicker
    kws = KiteTicker(api_key, access_token)

    def on_ticks(ws, ticks):
        for tick in ticks:
            try:
                # Serialize datetime objects
                t = dict(tick)
                if "timestamp" in t and t["timestamp"] is not None:
                    t["timestamp"] = t["timestamp"].isoformat()
                if "last_trade_time" in t and t["last_trade_time"] is not None:
                    t["last_trade_time"] = t["last_trade_time"].isoformat()
                if "exchange_timestamp" in t and t["exchange_timestamp"] is not None:
                    t["exchange_timestamp"] = t["exchange_timestamp"].isoformat()
                # Remove depth data to reduce payload
                t.pop("depth", None)
                print(json.dumps(t), flush=True)
            except Exception as e:
                print(json.dumps({"error": str(e)}), flush=True)

    def on_connect(ws, resp):
        print(json.dumps({"status": "connected", "tokens": tokens}), flush=True)
        ws.subscribe(tokens)
        ws.set_mode(ws.MODE_FULL, tokens)

    def on_close(ws, code, reason):
        print(json.dumps({"status": "closed", "code": code, "reason": str(reason)}), flush=True)

    def on_error(ws, code, reason):
        print(json.dumps({"status": "error", "code": code, "reason": str(reason)}), flush=True)

    kws.on_ticks = on_ticks
    kws.on_connect = on_connect
    kws.on_close = on_close
    kws.on_error = on_error

    kws.connect(threaded=True)

    # Wait for STOP on stdin
    for line in sys.stdin:
        if line.strip() == "STOP":
            break
    kws.close()

if __name__ == "__main__":
    main()
