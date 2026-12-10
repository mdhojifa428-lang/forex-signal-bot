# Forex Signal Bot

A separate, free-first Forex research and Telegram signal project. This repository is independent of NAFI.

## Current features
- Signal-only: no broker login, order placement, or automatic trading.
- Default watchlist: EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD, and Yahoo Gold Futures (`GC=F`); optionally select a subset with `WATCHLIST_SYMBOLS`.
- Experimental Yahoo Finance chart adapter for indicative OHLC candles (not broker Bid/Ask). The newest returned bar is conservatively discarded because it may still be forming.
- Candle quality and freshness checks, EMA 20/50 trend filter, 20-candle breakout, and ATR-based Entry/SL/TP1–TP3 levels.
- Rule-alignment score (not a probability).
- Weekly market-session guard: suppresses new signals while the regular FX or Gold Futures session is closed; sends Telegram MARKET OPEN/CLOSED notices when the observed session state changes.
- Stale-data guard: suppresses paper outcome updates and new signals when the latest completed candle is too old; an open-market status notice includes the latest completed candle timestamp.
- Paper risk guards: stop publishing new signals when the daily realized paper result reaches the configured loss limit or the maximum number of concurrent open paper signals is reached.
- Scheduled Telegram daily paper report, sent once per Bangladesh calendar day at or after the configured local time (default 21:00).
- Optional Telegram publishing and periodic polling (default 300 seconds). Failed alert deliveries remain queued in SQLite and are retried on the next scan; an ambiguous network timeout can still cause a duplicate delivery.
- SQLite paper journal: deduplicates signals and tracks three partial targets, stop-loss outcomes, and a configurable time exit. By default, any remaining position is closed at the candle close after 48 new completed candles; this prevents stale open paper records from occupying the concurrent-signal cap indefinitely. Ambiguous same-candle stop/target touches are treated conservatively as stop-first. Stop-loss gaps are filled at the first available candle open rather than the unavailable stop price.
- Broker-agnostic position-size calculator derives units from account equity, a user-supplied risk percentage, stop distance, contract value, unit step, and optional maximum units; it does not guess broker specifications.
- Research backtester enters on the next candle, scales out one-third at TP1/TP2/TP3, resolves same-bar stop/target ambiguity as stop-first, and models configurable full spread and per-side slippage in price units.
- Market research diagnostics: trend/range regime, RSI/ATR context, candle cadence checks, chronological walk-forward folds, and conservative triple-barrier labels.
- GitHub Actions test matrix for Python 3.11–3.14.

## Active runtime mode: Gold Grid only

The polling monitor is intentionally restricted to the Gold Grid campaign. It scans only
`GOLD_FUTURES`, processes the Gold Grid paper journal, and handles the Telegram START
button. The Primary EMA/Breakout engine, NOVA scalping engine, and AI-01/AI-02 Practice
Strategy lab are not executed by the monitor. Their source code, reports, and existing
SQLite journals are preserved for possible later reactivation; no historical data is deleted.
The standard monitor does not publish their pending alerts or update their paper trades.

Set `WATCHLIST_SYMBOLS=GOLD_FUTURES` in the local `.env` for clarity. Even if other
symbols are listed, the Gold Grid-only monitor skips them.

## Optional XAUUSD MT5 Gold Grid Scalper

- Includes `MQL5/Experts/FOREX_SIGNAL_GOLD_GRID_SCALPER.mq5`, an optional MT5 Expert Advisor with two-sided Buy Stop/Sell Stop OCO entries, fixed lot, broker-point grid/TP/SL, dashboard, and a 150-completed-trade campaign cap.
- Default settings: 0.01 lot, 10-point grid, 10-point TP, 5-point SL, 150 completed trades. Distances are broker symbol points, not pips or dollars.
- This EA is separate from the Python signal/paper engine: the Python bot still places no broker orders. The EA requires MetaTrader 5 desktop/VPS and MetaEditor; it cannot execute inside Android Termux.
- See [MT5 Gold Grid Scalper guide](docs/XAUUSD_GRID_SCALPER_MT5.md). Source is not yet MetaEditor-compiled or Strategy Tester/demo-validated; do not use live until verified.

## XAUUSD Gold Grid Scalper — Python paper campaign

The Python bot now has a separate OHLC paper simulator for sequential market re-entry: fixed lot setting 0.01 (metadata only), first entry at the latest completed candle close, then after each entry closes at TP or SL the next market entry opens at that closing candle's close. BUY/SELL direction follows the latest candle body (bullish = BUY, bearish = SELL; a doji retains the previous side, or defaults to BUY). It allows one open trade at a time and stops after 150 total entries. No Buy Stop/Sell Stop pending orders are used by this Python campaign.
The standard polling monitor and `--once` scan also process this independent campaign whenever `GOLD_FUTURES` is in the watchlist; the separate `--gold-grid-once` command is available for an isolated one-shot test.

Run one Gold Grid paper scan:

```bash
python -m forex_signal_bot --gold-grid-once
```

Show its independent campaign report:

```bash
python -m forex_signal_bot --gold-grid-report
```

Configuration:
- `GOLD_GRID_DB_PATH=data/gold_grid_paper.sqlite3`
- `GOLD_GRID_POINT_SIZE=0.01` (default; set this to the price increment represented by one broker point for the instrument specification you are modelling)
- `SIGNAL_TIMEFRAME=15m` (uses the bot's configured completed-candle timeframe)

Important limitations: this paper simulator uses Yahoo `GC=F` Gold Futures OHLC candles as a proxy, not broker XAUUSD Bid/Ask ticks. If one candle touches both SL and TP, it assumes SL first. The next entry is opened at the completed candle close and therefore is immediate only at the bot's candle/polling resolution, not tick-by-tick. It reports net broker points, not account-currency P/L; the 0.01 lot setting is metadata only because contract size, tick value, spread, commissions, and slippage are broker-specific. It does not send broker orders or prove profitability. For true XAUUSD order execution, use the separate MT5 EA on MT5 Desktop/VPS after MetaEditor compilation and Strategy Tester/demo validation.

## Market session and data limitations

FX weekly sessions are estimated as Sunday 17:00 through Friday 17:00 in America/New_York. Yahoo Gold Futures (`GC=F`) is treated as a Globex-style session with a daily 17:00–18:00 New York maintenance break and a Sunday 18:00 opening. Daylight-saving changes are handled by the IANA time-zone database.

This is a regular weekly schedule estimate, not a holiday calendar or broker status feed. Exchange holidays, early closes, emergency closures, broker-specific trading hours, and symbol-specific liquidity restrictions may differ. Yahoo may also be delayed, unavailable, or rate-limited. A MARKET OPEN notice means only that the estimated weekly session is open; it does not prove that executable broker quotes are available. Always verify the broker's live market status and quote.

## Paper risk guards and daily report

The default `MAX_DAILY_LOSS_R=3.0` blocks new paper signals once the day's realized paper-journal result is at or below -3R. The default `MAX_CONCURRENT_SIGNALS=3` blocks additional signals while three paper trades remain open across the whole watchlist. These are configurable software guardrails, not risk recommendations.

The daily-loss guard sums realized paper-journal R for trades closed during the current Bangladesh-local calendar day (Asia/Dhaka). Open trades' floating/unrealized results are not included. Older journal rows created before close-time tracking was added have no `closed_at` value and are excluded from this daily closed-trade calculation. The close timestamp currently uses the opening timestamp of the candle that triggered the paper close, not a broker execution timestamp. R is not account-currency profit or loss. These controls do not protect a real trading account because the bot does not connect to a broker or place orders.

The daily Telegram report is sent once per Bangladesh calendar day at or after `DAILY_REPORT_TIME=21:00`. The monitor must be running; if it is stopped at the scheduled time, the report is sent when it next runs after that time. Report content is paper-journal statistics only.

## Position sizing calculator

The `forex_signal_bot.risk.calculate_position_size` helper is a mathematical calculator, not a recommendation to risk a particular percentage. It requires the caller to provide the instrument's correct account-currency value per full price-unit move for one unit, plus the broker's valid unit step. It rounds down and can apply a maximum-units cap. If the minimum unit step is too large for the chosen budget, it returns zero units.

This helper does not infer pip value, contract size, currency conversion, leverage, margin, fees, spread, slippage, or gap risk. Its output must not be used as a live order size without independently verifying broker specifications. The project remains signal-only and does not place orders.

## Backtesting

The backtester is a simplified OHLC research tool. It enters at the next candle open after a signal, closes one-third of the position at each of TP1, TP2, and TP3, and exits any remaining fraction at the holding-time limit. If a candle touches both the stop and a target, it assumes the stop happened first. If a candle opens beyond the stop, the stop exit is filled at that candle's open (then adverse costs are applied), rather than at the unavailable stop price. A target crossed by a gap is still credited at its target level, a conservative simplification.

Pass costs in the instrument's price units: `spread` is the full quoted spread and `slippage` is adverse movement per side. Both are charged on entry and exits. For example, a spread of `0.0002` means two ten-thousandths of the quoted price, not 0.02 percent. Use costs matched to the instrument and data source; this adapter does not provide reliable broker spreads or commissions. The backtester does not model commissions, swaps, financing, partial fills, liquidity constraints, or the true intrabar price path. Its stop-gap rule is only an OHLC approximation, not a broker fill guarantee. Results are research estimates, not a forecast or proof of profitability.

## Important limitations
No strategy can guarantee an 80–95% win rate or fixed daily profit. This project has not established profitability. The Yahoo chart endpoint is unofficial, may be delayed, rate-limited, unavailable, or changed without notice. It does not provide executable broker Bid/Ask quotes or reliable spread data. `GC=F` is a Gold Futures contract, not spot XAUUSD; its contract, rollover, and session characteristics differ. Backtest results require broker-matched data, realistic spread/slippage/commission, larger samples, out-of-sample testing, and forward paper testing. Do not treat research signals as trade instructions.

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

Run a single scan and exit:

```bash
python -m forex_signal_bot --once
```

View the local paper journal and pending notification count without contacting a market-data provider:

```bash
python -m forex_signal_bot --status
```

View today's Bangladesh-time paper-trade summary, including TP1/TP2 progress, realized R, and pending alerts, without contacting a market-data provider:

```bash
python -m forex_signal_bot --report
```

View completed-trade performance overall and by symbol (closed-trade win rate, net/average R, profit factor, and maximum closed-trade drawdown) without contacting a market-data provider:

```bash
python -m forex_signal_bot --performance
```

The performance report excludes open trades from win rate and profit factor. It uses the paper journal's simplified R outcomes and is meaningful only after enough completed forward-paper trades; a small sample is not evidence of a durable edge.

View market data quality and regime context for a supported symbol (this contacts Yahoo's unofficial chart endpoint):

```bash
python -m forex_signal_bot --research EURUSD
```

The daily report groups signals by their Bangladesh-local creation date and counts trades that have reached TP1 and TP2 (including trades later stopped or completed). The daily-loss guard separately groups realized outcomes by Bangladesh-local close date. Realized R is a paper-journal measure, not account-currency profit/loss.

The monitor prints signals when Telegram credentials are absent. Set `POLL_INTERVAL_SECONDS` to at least 60; default is 300. Set `PAPER_DB_PATH` to change the journal location. Optionally set `WATCHLIST_SYMBOLS` in `.env` to a comma-separated subset, for example `EURUSD,GBPUSD,GOLD_FUTURES`; leave it blank to scan the full default watchlist. Unsupported symbols are rejected rather than silently ignored. The monitor defaults to 5-minute candles. Set `SIGNAL_TIMEFRAME=15m` in `.env` to use 15-minute candles instead; supported values are `5m` and `15m`. Set `MAX_DAILY_LOSS_R` and `MAX_CONCURRENT_SIGNALS` to adjust paper signal guardrails. `MAX_HOLDING_BARS` controls the paper time exit (default 48 completed candles; at 5m this is about four hours of candle time, and at 15m about twelve hours). Set `DAILY_REPORT_TIME` to change the Bangladesh-time daily Telegram report schedule. The selected timeframe appears on each Telegram signal card. New alerts are labeled NEW; the existing paper journal sends separate TP/SL outcome alerts as candles progress. Because the Yahoo adapter supplies indicative OHLC bars rather than broker quotes, the bot does not claim to reliably label a signal as moved-away or cancelled in real time. This is periodic polling, not tick-by-tick monitoring. Stop with Ctrl+C.

## Termux quick start

After cloning the repository and adding your Telegram bot token and destination chat ID to the private `.env` file, start the monitor with:

```bash
bash run-termux.sh
```

The launcher creates `.venv` if needed, installs the local project, checks that both Telegram settings are present without displaying them, and starts periodic signal monitoring. Stop it with Ctrl+C. The launcher does not place broker orders.

## NOVA-style scalping paper experiment

An isolated NOVA-style experiment runs only for the Yahoo Gold Futures
watchlist symbol (`GOLD_FUTURES`). NOVA has its own independent closed-candle
trend/momentum entry engine; it does not depend on the primary signal engine's
20-candle breakout and does not change AI-01 or AI-02. BUY requires EMA20 above
EMA50 with rising EMA20, RSI 54–70, and a bullish candle closing above the prior
close. SELL mirrors those conditions with RSI 30–46. Both sides use a minimum
EMA separation and ATR-based extension/range guards. The separate 150-entry
journal uses fixed 0.15 stop and 0.20 target distances, a 0.10 breakeven
trigger, and a 0.20 profit lock. Review it with
`python -m forex_signal_bot --nova-performance`. Configure
`NOVA_PAPER_DB_PATH` to change its location.

Compare the AI-01 primary journal, NOVA campaign, and AI-02-proposed / AI-01-forward-tested Practice Strategy trials with `python -m forex_signal_bot --comparison-report`. This is an offline local-journal report; it does not start the monitor or fetch market data. The samples may differ in date range, symbols, and size, so it is not a controlled head-to-head test.

The entry rules are experimental and are not reverse-engineered from the
screenshots; they have not been established as profitable. Yahoo `GC=F` is
Gold Futures, not spot XAUUSD, so identical numeric distances are not
guaranteed to have identical broker meaning. The experiment is paper-only
and does not place orders.

## AI-01 / AI-02 Practice Strategy lab

The monitor runs a separate, experimental research loop. AI-02 is a deterministic candidate proposer that compares bounded breakout-window variants using market-regime context; AI-01 evaluates each candidate in an isolated forward-only paper journal. New candidates generate a visibly labelled **PRACTICE STRATEGY** Telegram alert, run for 14 calendar days, and produce a Telegram completion report. Both proposal alerts and completion reports use retryable outboxes. Trials with fewer than 30 closed trades are marked insufficient sample. Candidates are never automatically promoted and no broker orders are placed.

Inspect the current and completed experiments with:

```sh
python -m forex_signal_bot --practice-report
```

See [docs/AI_PRACTICE_LAB.md](docs/AI_PRACTICE_LAB.md) for the workflow and limitations.

## Forward paper testing

See [docs/FORWARD_PAPER_TESTING.md](docs/FORWARD_PAPER_TESTING.md) for a practical validation checklist and minimum review criteria before considering any real-money use.

## Safety and development status
The bot does not execute trades. Validate every market-data feed and signal against the intended broker before considering any use. A green CI run confirms code tests only; it is not a performance validation.
