# Trading-skill research integration

This project adapts selected ideas from public trading-skill repositories rather than installing agent-specific prompt packages as runtime dependencies.

## Included research workflows

- **Active signal context:** every generated signal now runs the market-regime/RSI/ATR analysis and candle-cadence diagnostics. Telegram cards display regime, momentum, RSI, ATR-normalized trend strength, median candle interval, irregular intervals and flat-bar counts. These are advisory context only and do not silently change the existing BUY/SELL trigger or alignment score.

- **Data quality:** candle cadence, irregular intervals and flat-bar diagnostics. Existing `quality.py` remains the fail-closed gate for malformed prices and timestamps.
- **Market regime and momentum:** EMA trend context, ATR-normalized trend separation and RSI context. These are descriptions, not win probabilities.
- **Day-trading discipline:** chronological entry/exit barrier labeling, with stop-first handling when OHLC bars touch both barriers.
- **Validation:** expanding walk-forward folds. Time-series data is never randomly shuffled.
- **Execution-cost awareness:** existing backtester accepts spread and slippage; use realistic instrument/session costs before interpreting results.
- **Risk controls:** existing risk module requires instrument-specific pip/contract conversion and does not guess lot sizes.

## Source inspiration and adaptation

- [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill) (MIT): scanner, entry/exit planning, risk checks and historical replay concepts. Its source is primarily US-equity oriented (Nasdaq lists, SEC and House Clerk data); stock-specific workflows are intentionally not copied into this FX bot.
- [reddygopalkrishna/trading-skills](https://github.com/reddygopalkrishna/trading-skills) (MIT): market/data, chart, entry planning, odds, risk, journal and cost-aware backtesting workflow concepts. Forex symbols are explicitly in its supported market examples.
- [SKE-Labs/agent-trading-skills](https://github.com/SKE-Labs/agent-trading-skills): pattern and risk-management skill taxonomy used as research inspiration. No unverified setup is treated as a profitable strategy.
- Data-quality, leakage prevention, walk-forward validation, regime and cost-sensitivity concepts are implemented as project-native Python utilities.

## Important limitations

These utilities do not prove an edge and do not automatically increase signal accuracy. RSI and regime labels are shown on each generated signal as context only; they are not used as standalone buy/sell triggers or as a new unvalidated filter. Walk-forward windows provide fold boundaries, not a complete optimizer. Yahoo chart data may be delayed, incomplete, or unsuitable for execution. Run multi-month or multi-year out-of-sample tests with broker-realistic spread, commission, slippage and swap before considering any live use.

The bot remains signal-only and paper-trading oriented. No broker order placement or live execution adapter is added.
