# Forward paper-testing checklist

This checklist is for validating the signal process before considering any real-money use. The bot is signal-only and does not place broker orders.

## Before starting

- [ ] Update the local checkout to the reviewed GitHub commit.
- [ ] Confirm the Telegram bot token and destination chat ID are configured privately; never paste them into chat or commit them.
- [ ] Confirm the selected symbols and timeframe are intentional.
- [ ] Keep the paper journal database backed up; do not delete it during an evaluation.
- [ ] Verify each symbol's Yahoo indicative candles against the intended broker's chart. Record quote type, timezone, candle close time, and any price difference.
- [ ] Record realistic broker spread, commission, swap/financing, and likely slippage separately. Yahoo candles do not supply executable Bid/Ask quotes.

## During the forward test

- [ ] Run the bot in paper mode only for at least 4 weeks and preferably 100 or more completed paper trades before drawing conclusions.
- [ ] Do not change strategy parameters mid-sample. If a change is necessary, start a separately labelled evaluation period.
- [ ] Save the daily Telegram report and occasional `--status`, `--report`, and `--performance` outputs.
- [ ] Record outages, stale-data suppressions, missed scans, duplicate notifications, and broker/Yahoo price mismatches.
- [ ] Review results by symbol and timeframe; do not combine unlike instruments into one headline number.
- [ ] Treat ambiguous candle stop/target touches using the documented conservative stop-first assumption.

## Review after the sample

Review completed trades using `python -m forex_signal_bot --performance` and the detailed journal. Consider:

- Closed-trade count and win rate together, never win rate alone.
- Net R, average R, profit factor, and maximum closed-trade drawdown.
- Results by symbol and timeframe, including whether a few outliers dominate.
- Whether performance remains positive after realistic spread, commission, swap, and slippage assumptions.
- Whether broker-matched data changes signal frequency or trade outcomes.

## Do not promote to live trading unless

- The feed is reliable and demonstrably matches the intended broker's tradable quotes.
- A sufficiently large, pre-defined out-of-sample and forward-paper sample has been reviewed.
- Costs and execution assumptions are independently verified.
- Drawdown and risk limits are acceptable to the account owner.
- The strategy has been reviewed independently and all limitations are understood.

A green test suite verifies software behavior, not trading profitability. No target win rate or profit is promised. Paper results are not live account P/L, and this project does not automate orders.
