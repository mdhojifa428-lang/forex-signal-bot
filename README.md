# Forex Signal Bot

A separate, free-first Forex research and Telegram signal project. This repository is independent of NAFI.

## Current features
- Signal-only: no broker login, order placement, or automatic trading.
- Watchlist: EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, XAUUSD.
- Experimental Yahoo Finance chart adapter for indicative OHLC candles (not broker Bid/Ask).
- Candle quality and freshness checks, EMA 20/50 trend filter, 20-candle breakout, ATR-based Entry/SL/TP1–TP3 levels.
- Rule-alignment score (not a probability).
- Optional Telegram publishing and periodic polling (default 300 seconds).
- SQLite paper journal: deduplicates signals and tracks three partial targets or stop-loss outcomes. Ambiguous same-candle stop/target touches are treated conservatively as stop-first.
- Starter backtester for initial strategy research.

## Important limitations
No strategy can guarantee an 80–95% win rate or fixed daily profit. This project has not established profitability. The Yahoo chart endpoint is unofficial, may be delayed, rate-limited, unavailable, or changed without notice. It does not provide executable broker Bid/Ask quotes or reliable spread data. XAUUSD symbol availability may vary. Backtest results require broker-matched data, realistic spread/slippage, larger samples, out-of-sample testing, and forward paper testing. Do not treat research signals as trade instructions.

## Setup
Python 3.11 or newer:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env`, then fill in Telegram credentials if publishing to a channel. Keep `.env` private; never commit tokens. The local SQLite journal defaults to `data/paper_trades.sqlite3` and is excluded from Git.

Run the polling monitor:

```bash
python -m forex_signal_bot
```

The monitor prints signals when Telegram credentials are absent. Set `POLL_INTERVAL_SECONDS` to at least 60; default is 300. Set `PAPER_DB_PATH` to change the journal location. This is periodic polling, not tick-by-tick monitoring. Stop with Ctrl+C.

## Safety and development status
The bot does not execute trades. Validate every market-data feed and signal against the intended broker before considering any use. Automated tests run on GitHub Actions, but a green CI run is not a performance validation.
