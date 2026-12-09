# Signal diagnostics

The monitor logs a diagnostic explanation whenever the confirmed strategy returns
no signal. The explanation lists the BUY and SELL gates independently:

- breakout close beyond the prior 20-candle high/low;
- EMA 20 above/below EMA 50;
- close above/below EMA 20.

These messages are explanatory only. They do not loosen entry conditions,
increase signal frequency, bypass the paper risk guard, or place broker orders.
A candidate rejected by the risk guard is logged separately with the exact
guard reason (daily realized loss or maximum concurrent open paper signals).

A low signal count can be a valid result of strict confirmed-breakout rules.
Do not lower thresholds based on a short sample; evaluate a sufficiently large
forward-paper sample first.
