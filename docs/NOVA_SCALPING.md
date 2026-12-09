# NOVA sequential scalping campaign (paper only)

## Strategy settings

- Direction: use the existing confirmed BUY/SELL signal engine (EMA 20/50 alignment and confirmed 20-candle breakout). AI-01 and AI-02 are not changed.
- Entry: latest completed GOLD_FUTURES candle close; this is a candle-close reference, not a live bid/ask tick.
- Stop Loss: 0.15 price units from entry.
- Take Profit: 0.20 price units from entry; the three journal target slots are set to the same level so the whole paper position closes at that target.
- Break-even trigger: after a favorable move of 0.10, move the stop to entry.
- Profit lock: after the market has moved favorably by at least 0.20, move the stop to entry +/- 0.20. The stop is never placed beyond the best favorable price observed.
- Sequencing: at most one NOVA trade may be open. A new confirmed direction is eligible only after the previous NOVA trade closes.
- Campaign cap: 150 total entries. Once the 150th has been entered, no more entries are created. The final report is queued after all 150 are closed.
- Telegram: entry notice includes direction, entry, SL and TP. Each closed trade produces an immediate PROFIT / LOSS / BREAKEVEN notice with the campaign counts. A final 150-trade summary includes Win, Loss, Breakeven and net R.

## Instrument caveat

The free Yahoo symbol used by this repository is GC=F (Gold Futures), not spot XAUUSD. A 0.15 or 0.20 move on GC=F is not necessarily equivalent to the same move on a broker's XAUUSD quote. There is no broker integration, no order placement and no copied 0.20-lot sizing.

## Limitations

This is a forward paper experiment, not a profitability claim. Entry direction is inherited from the existing strategy rather than reverse-engineered from the supplied screenshots. The entry uses the latest completed candle close, and candle OHLC cannot reproduce tick-level fills, spread, slippage, commission or broker-specific execution. A 150-trade result is historical sample evidence only; it does not guarantee future performance.
