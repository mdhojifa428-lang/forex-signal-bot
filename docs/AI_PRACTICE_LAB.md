# AI-01 / AI-02 Practice Strategy workflow

- **AI-01:** applies explicit strategy definitions to the latest completed candles. It does not invent live strategies or place orders.
- **AI-02:** a deterministic, auditable research proposer. It observes market-regime context and proposes bounded breakout-window variants. It does not call a paid LLM/API or claim predictive intelligence.
- Every candidate is labelled **Practice Strategy** and stored separately from the main signal journal.

## 14-day forward paper trial

Each symbol/timeframe receives a separate frozen candidate batch. Candidate trades are opened only from the latest available candle during the running monitor; historical bars are not replayed into the candidate journal. The trial runs for 14 calendar days. Existing paper positions may resolve after expiry, with a 48-bar time exit to prevent indefinite open trials.

At completion, the bot reports closed trades, wins/losses, win rate (when measurable), net R, and a conservative assessment. Fewer than 30 closed trades is explicitly labelled insufficient sample. Positive results are not automatically promoted.

Each proposal is announced with a clearly labelled PRACTICE STRATEGY Telegram alert. Proposal alerts and completion reports are stored in retryable outboxes and are marked delivered only after Telegram accepts the request (or the local fallback is printed). Completion reports are sent to the configured Telegram chat (or printed locally). Inspect trials with:

```sh
python -m forex_signal_bot --practice-report
```

## Limitations

This is bounded parameter research, not a general-purpose autonomous AI model. Yahoo indicative OHLC candles are not broker Bid/Ask execution prices; spreads, slippage, commissions, swaps, and provider outages are not fully represented. Calendar duration does not guarantee a minimum trade count. All candidates remain paper-only and cannot place broker orders.
