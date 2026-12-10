# XAUUSD Gold Grid Scalper (MT5 / MQL5)

This repository includes an optional MetaTrader 5 Expert Advisor for the XAUUSD sequential two-sided pending-order grid. It is packaged alongside the Python Forex Signal Bot, but it is a separate MT5 execution component.

## Strategy lifecycle

1. Read the broker's current XAUUSD Bid/Ask.
2. Place a Buy Stop above Ask and a Sell Stop below Bid at the configured grid distance.
3. When one side fills, cancel the opposite pending order (OCO).
4. Wait for the open position to close at TP or SL.
5. Record the completed position result, then place the next two-sided grid.
6. Stop after the configured completed-trade cap (default 150).

Only one position is allowed on the symbol at a time. A symbol-level safety hold prevents this EA from opening another trade if another position already exists on that symbol.

## Default parameters

| Parameter | Default | Description |
|---|---:|---|
| Symbol | Chart symbol | Attach to broker XAUUSD chart or set symbol explicitly |
| Fixed lot | 0.01 | Must satisfy broker volume limits |
| Grid step | 10 points | Pending entry distance from current Ask/Bid |
| Take profit | 10 points | TP distance from entry |
| Stop loss | 5 points | SL distance from entry |
| Maximum completed trades | 150 | Campaign stops at this count |
| Maximum spread | 0 | Disabled; positive value enables spread guard |
| Magic number | 15121001 | EA order identifier |

All distances are native MT5 symbol points (SYMBOL_POINT), not pips or dollars. For a 2-digit XAUUSD quote, 10 points is 0.10 in price; for a 3-digit quote, 10 points is 0.010. Confirm the broker's quote digits, contract specification, minimum stop distance, and lot step before testing. The EA refuses invalid stop distances rather than silently widening them.

## Dashboard and accounting

The chart dashboard displays symbol, Bid, fixed lot, grid/TP/SL distances, completed count, wins, losses, breakeven, win rate, net realized P/L in account currency, last result, and status. Counters are stored in MT5 terminal Global Variables for the symbol/magic-number pair. Partial closes are not counted as separate completed trades; the position is counted when it becomes flat. Net result includes profit, swap, commission, and fees from all deals for that position.

## Install and validate

1. Copy `MQL5/Experts/FOREX_SIGNAL_GOLD_GRID_SCALPER.mq5` into the MT5 data folder's `MQL5/Experts`.
2. Open it in MetaEditor and compile.
3. Run MT5 Strategy Tester with broker-specific XAUUSD settings.
4. Verify order placement, OCO cancellation, stop-level handling, partial-close accounting, restart persistence, and the 150-trade cap.
5. Forward-test on a demo account before considering any live use.

## Relationship to the Python Forex Signal Bot

The Python application remains signal-only / paper-journal software. It does not launch MetaTrader, connect to a broker, or execute these MQL5 orders. The EA runs inside a supported MetaTrader 5 desktop/VPS terminal; Android Termux alone cannot run an MT5 Expert Advisor. This folder placement makes the EA part of this repository's source distribution, not an automatic Python-to-MT5 bridge.

## Safety and validation status

This strategy is experimental and does not guarantee a win rate or positive return. A 10-point grid/TP and 5-point SL can be rejected by broker stop-level rules or be overwhelmed by spread, commission, slippage, and execution gaps. The MQL5 source has not yet been compiled in MetaEditor or run in MT5 Strategy Tester/demo in this workflow. Do not enable live Algo Trading until those checks pass. Paper/simulation results are not live account profit or loss.
