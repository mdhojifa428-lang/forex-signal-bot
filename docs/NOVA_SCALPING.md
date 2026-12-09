# NOVA-style scalping experiment (paper only)

## What the screenshots support

The supplied MetaTrader history shows XAUUSD BUY/SELL positions using a 0.15
price-unit target and an initial stop at the entry price in the displayed
records. Some profitable BUY examples show the stop moved 0.02 beyond entry.
The screenshots do not reveal the original entry rule, initial stop before it
was moved, broker spread, slippage, commission, or whether every trade used
identical settings.

## Current experiment design

- Keep the existing entry engine unchanged (EMA 20/50 alignment plus the
  existing confirmed 20-candle breakout).
- Apply fixed 0.15 price-unit stop and 0.15 target to the entry it produces.
- Treat the three existing paper-journal target slots as one full-position
  target by setting all three to the same price.
- After a favorable move of 0.10, the stop may be tightened to entry +0.02
  for BUY or entry -0.02 for SELL. Stops must never be loosened.
- No broker connection or order placement. This is not enabled for live orders.

## Important instrument caveat

The repository's free Yahoo gold symbol is GC=F (Gold Futures), not spot
XAUUSD. A 0.15 price move on GC=F is not necessarily equivalent to a 0.15
move on a broker's XAUUSD quote. The screenshot's 0.20 lot size is not copied:
lot/contract specifications vary by broker and are not established by the
screenshots.

## Missing evidence and validation

The screenshots show outcomes and exit levels, not the entry logic. The
experiment therefore reuses the repository's existing signal direction rather
than claiming to have reverse-engineered NOVA's entry strategy. Before
interpreting results, model spread, slippage, commission, and candle ambiguity
conservatively, and collect a sufficiently large forward-paper sample. A
14-day calendar period alone does not guarantee enough trades. No win rate or
profit is guaranteed.
