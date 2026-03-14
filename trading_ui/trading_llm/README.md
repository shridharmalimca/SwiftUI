# LLM Trading Signal Generator

Stock market trading signal generator using **Camarilla Pivot Points** and **Ollama (llama3)** via the Zerodha Kite Connect API.

## Architecture

```
Zerodha Kite API  →  camarilla.py  →  ollama_agent.py (llama3)  →  BUY/SELL/HOLD signal
(prev day OHLC)       (pivot levels)   (structured JSON output)
```

## Camarilla Levels Used

| Level | Formula | Signal |
|-------|---------|--------|
| R4    | Close + (H-L) × 1.1 / 2  | Breakout **BUY** above R4 |
| R3    | Close + (H-L) × 1.1 / 4  | Reversal **SELL** near R3 |
| S3    | Close − (H-L) × 1.1 / 4  | Reversal **BUY** near S3  |
| S4    | Close − (H-L) × 1.1 / 2  | Breakdown **SELL** below S4 |

## Setup

### 1. Install dependencies
```bash
cd trading_llm
pip install -r requirements.txt
```

### 2. Install & start Ollama
```bash
# Install Ollama from https://ollama.com
ollama pull llama3
ollama serve
```

### 3. Configure Kite credentials
Edit `config.py` and add your Zerodha API key and access token:
```python
KITE_API_KEY = "your_api_key"
KITE_ACCESS_TOKEN = "your_access_token"
```
> Get credentials at https://developers.kite.trade/

### 4. Run

**Live mode** (requires Kite credentials):
```bash
python main.py RELIANCE
python main.py INFY --exchange NSE
python main.py BANKNIFTY --exchange NFO
```

**Demo mode** (offline, no Kite needed — good for testing):
```bash
python main.py --demo
python main.py TATASTEEL --demo
```

## Sample Output

```
=======================================================
  ▶  BUY  Signal  —  RELIANCE @ 2955.0
=======================================================
  Strategy   : BREAKOUT
  Entry      : 2955.0
  Target     : 2995.5
  Stop-Loss  : 2940.5
  Risk/Reward: 1:2.7
  Reasoning  : Price closed above R4 (2948.8), confirming a breakout.
               Targeting R5 with stop below R4.
=======================================================
```

## Project Structure

```
trading_llm/
├── config.py          # API credentials & settings
├── camarilla.py       # Camarilla pivot calculations
├── kite_data.py       # Zerodha Kite data fetcher
├── ollama_agent.py    # LLM prompt engineering & signal parser
├── main.py            # CLI entry point
└── requirements.txt
```

## Disclaimer

> This tool is for **educational purposes only**. It does not constitute financial advice.
> Always do your own research before trading. Past performance is not indicative of future results.
