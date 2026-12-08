# AI-01 / AI-02 Practice Strategy workflow

- **AI-01:** applies explicit strategy definitions to the latest completed candles. It does not invent live strategies or place orders.
- **AI-02:** a deterministic, auditable research engine. Before proposing a new batch, it fetches up to two years of Yahoo daily OHLC history, checks candle quality, reserves the latest chronological 30% as an out-of-sample holdout, and compares five bounded breakout windows (10/20/30/40/50 bars). It ranks the top three by holdout net R, then profit factor and trade count, and records the historical context in each Practice Strategy alert. No shuffled time-series split or future-bar lookahead is used. It does not call a paid LLM/API or claim predictive intelligence.
- Every candidate is labelled **Practice Strategy** and stored separately from the main signal journal.

## Two-year historical research

AI-02 uses daily candles for historical discovery, independently of the live signal timeframe. The Yahoo adapter requests `range=2y&interval=1d`; if fewer than 300 valid daily bars spanning at least 700 days are available, or data quality checks fail, AI-02 does not create a new candidate batch. The latest 30% of the available chronological history is the holdout; earlier candles are used only for indicator warm-up. Each candidate enters on the next daily open after a confirmed breakout and is evaluated with ATR-based stop/target levels, stop-first handling for ambiguous OHLC bars, and a 30-bar maximum holding period. Candidate ranking is based on holdout net R, profit factor, and trade count. This is a simplified OHLC research simulation: it does not fully model Bid/Ask spreads, commissions, swaps, or slippage, and the Yahoo feed is indicative rather than broker execution data.

## 14-day forward paper trial

Each symbol/timeframe receives a separate frozen candidate batch. Candidate trades are opened only from the latest available candle during the running monitor; historical bars are not replayed into the candidate journal. The trial runs for 14 calendar days. Existing paper positions may resolve after expiry, with a 48-bar time exit to prevent indefinite open trials.

At completion, the bot reports closed trades, wins/losses, win rate (when measurable), net R, and a conservative assessment. Fewer than 30 closed trades is explicitly labelled insufficient sample. Positive results are not automatically promoted.

Each proposal is announced with a clearly labelled PRACTICE STRATEGY Telegram alert. Proposal alerts and completion reports are stored in retryable outboxes and are marked delivered only after Telegram accepts the request (or the local fallback is printed). Completion reports are sent to the configured Telegram chat (or printed locally). Inspect trials with:

```sh
python -m forex_signal_bot --practice-report
```

## Limitations

This is bounded parameter research, not a general-purpose autonomous AI model. Historical ranking is not a guarantee: a two-year sample can contain regime bias, the holdout is still a limited sample, and no candidate is promoted automatically. Yahoo indicative OHLC candles are not broker Bid/Ask execution prices; spreads, slippage, commissions, swaps, and provider outages are not fully represented. Calendar duration does not guarantee a minimum trade count. All candidates remain paper-only and cannot place broker orders.
