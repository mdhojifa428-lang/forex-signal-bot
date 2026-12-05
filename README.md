# Forex Signal Bot

A separate, free-first Forex market analysis and Telegram signal project. This repository is independent of NAFI.

## Current scope
- Signal-only: no broker login, order placement, or automatic trading.
- Start with major Forex pairs and XAUUSD.
- Validate quote freshness, spread, and candle data before analysis.
- Reject unsafe or incomplete market data instead of generating a signal.
- Designed for backtesting and forward paper testing before any live use.

## Important limitations
No strategy can guarantee an 80–95% win rate or a fixed daily profit. A signal score is not a probability. Public/free market data may be delayed or indicative and can differ from a broker's executable Bid/Ask prices, spread, and candles. Never trade from a signal until it has been independently validated against the intended broker's data.

## Setup
Python 3.11 or newer is recommended.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env` and add Telegram credentials only when the Telegram publisher is implemented. Never commit `.env` or API tokens.

## Project status
Foundation stage. Data-source adapters, strategy rules, backtesting, signal tracking, and Telegram publishing will be added in small tested stages.
