# AI-01 / AI-02 Practice Strategy workflow

## Roles

- **AI-01 (strategy executor):** applies a supplied, explicit strategy definition to the latest completed candles. It does not invent a live strategy or place orders.
- **AI-02 (research proposer):** a deterministic, auditable research component. It observes the market-regime context and proposes a small bounded set of breakout-window variants (for example 10/20/30 bars in directional/transition regimes, or slower windows in a range regime). It does not use a paid LLM/API and does not claim predictive intelligence.
- Every candidate is labelled **Practice Strategy** and stored separately from the main signal journal.

## 14-day practice

Each symbol/timeframe receives a separate candidate batch. Candidate trades are opened only from the latest available candle during the running monitor; historical candles are not replayed into the candidate journal. Candidate parameters are frozen for the trial. The trial runs for 14 calendar days; any already-open paper position is allowed to resolve before the candidate is marked complete.

At completion, the bot reports closed trades, wins/losses, win rate (when measurable), net R, and a conservative assessment. Fewer than 30 closed trades is explicitly labelled insufficient sample. A positive result is not a promotion or a win-rate guarantee.

The completion report is sent to the configured Telegram chat (or printed locally when Telegram is not configured). Inspect current trials with:

```sh
python -m forex_signal_bot --practice-report
```

## Limitations and safety

- This is bounded parameter research, not an autonomous general-purpose AI model.
- Yahoo indicative OHLC candles are not broker Bid/Ask execution prices; spread, slippage, commission, swaps, outages, and provider differences are not fully represented.
- The trial's duration is calendar-based, while the number of trades depends on market conditions and signal frequency.
- A completed trial remains research-only. No candidate is automatically promoted to the main strategy, and no broker orders can be placed.
- Review by symbol/timeframe and use independent out-of-sample validation before considering any strategy further.
