"""Small, conservative research backtester; not a promise of future performance."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Sequence

from .quality import Candle, QualityConfig
from .strategy import generate_signal

D = Decimal


@dataclass(frozen=True)
class TradeResult:
    symbol: str
    direction: str
    entry: Decimal
    exit_price: Decimal
    outcome: str
    r_multiple: Decimal


@dataclass(frozen=True)
class BacktestReport:
    trades: tuple[TradeResult, ...]
    total_trades: int
    wins: int
    losses: int
    win_rate_percent: Decimal
    expectancy_r: Decimal
    max_drawdown_r: Decimal


def run_backtest(
    symbol: str,
    candles: Sequence[Candle],
    *,
    quality_config: QualityConfig = QualityConfig(min_candles=60),
    warmup: int = 60,
    max_holding_bars: int = 48,
    slippage: Decimal = D("0"),
) -> BacktestReport:
    """Enter next bar open; if SL and TP touched in one bar, conservatively count SL."""
    if slippage < 0 or max_holding_bars < 1:
        raise ValueError("slippage must be non-negative and holding bars positive")
    results: list[TradeResult] = []
    equity = peak = drawdown = D("0")
    i = max(warmup, 60)
    while i < len(candles) - 1:
        history = candles[:i + 1]
        signal = generate_signal(
            symbol, history, now=candles[i].opened_at,
            quality_config=quality_config,
        )
        if signal is None:
            i += 1
            continue

        entry = candles[i + 1].open
        risk = signal.risk_distance
        if signal.direction == "BUY":
            entry += slippage
            stop = entry - risk
            targets = (entry + risk, entry + 2*risk, entry + 3*risk)
        else:
            entry -= slippage
            stop = entry + risk
            targets = (entry - risk, entry - 2*risk, entry - 3*risk)

        outcome, exit_price, r_value = "TIME_EXIT", candles[min(i+max_holding_bars, len(candles)-1)].close, D("0")
        end = min(i + max_holding_bars, len(candles)-1)
        for bar in candles[i+1:end+1]:
            if signal.direction == "BUY":
                hit_stop = bar.low <= stop
                hit_target = bar.high >= targets[0]
                if hit_stop:
                    outcome, exit_price, r_value = "SL", stop, D("-1")
                    break
                if hit_target:
                    outcome, exit_price, r_value = "TP1", targets[0], D("1")
                    break
            else:
                hit_stop = bar.high >= stop
                hit_target = bar.low <= targets[0]
                if hit_stop:
                    outcome, exit_price, r_value = "SL", stop, D("-1")
                    break
                if hit_target:
                    outcome, exit_price, r_value = "TP1", targets[0], D("1")
                    break

        results.append(TradeResult(symbol, signal.direction, entry, exit_price, outcome, r_value))
        equity += r_value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
        i = end + 1

    total = len(results)
    wins = sum(t.r_multiple > 0 for t in results)
    losses = sum(t.r_multiple < 0 for t in results)
    expectancy = sum((t.r_multiple for t in results), D("0")) / total if total else D("0")
    win_rate = D(wins) / total * 100 if total else D("0")
    return BacktestReport(tuple(results), total, wins, losses, win_rate, expectancy, drawdown)
