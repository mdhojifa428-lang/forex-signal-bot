"""Conservative research backtester with partial exits and execution costs.

This is a simplified OHLC simulation, not a broker execution emulator.
"""
from __future__ import annotations

from dataclasses import dataclass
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
    spread: Decimal = D("0"),
) -> BacktestReport:
    """Enter at the next bar open and scale out one-third at each target.

    spread is the full quoted spread in price units. slippage is adverse
    price movement per side, also in price units. Both are applied to entry
    and every exit. When stop and target are touched in one OHLC bar, the
    stop is assumed to occur first. This cannot determine the true intrabar
    price path. A stop gapped through at a bar open is filled at that open,
    not at the stop level, before adverse spread/slippage costs.
    """
    if (
        not slippage.is_finite() or not spread.is_finite()
        or slippage < 0 or spread < 0
        or max_holding_bars < 1 or warmup < 1
    ):
        raise ValueError(
            "costs must be finite and non-negative; holding bars and warmup must be positive"
        )

    results: list[TradeResult] = []
    equity = peak = drawdown = D("0")
    i = max(warmup, 60)
    half_spread = spread / D("2")
    while i < len(candles) - 1:
        history = candles[:i + 1]
        signal = generate_signal(
            symbol, history, now=candles[i].opened_at,
            quality_config=quality_config,
        )
        if signal is None:
            i += 1
            continue

        is_buy = signal.direction == "BUY"
        direction_sign = D("1") if is_buy else D("-1")
        entry_cost = half_spread + slippage
        entry = candles[i + 1].open + entry_cost if is_buy else candles[i + 1].open - entry_cost
        risk = signal.risk_distance
        if risk <= 0:
            i += 1
            continue

        if is_buy:
            stop = entry - risk
            targets = (entry + risk, entry + 2 * risk, entry + 3 * risk)
        else:
            stop = entry + risk
            targets = (entry - risk, entry - 2 * risk, entry - 3 * risk)

        end = min(i + max_holding_bars, len(candles) - 1)
        level = 0
        outcome = "TIME_EXIT"
        exit_price = candles[end].close
        realized_r = D("0")
        exit_cost = half_spread + slippage

        for bar in candles[i + 1:end + 1]:
            stop_hit = bar.low <= stop if is_buy else bar.high >= stop
            target_hits = [
                bar.high >= target if is_buy else bar.low <= target
                for target in targets
            ]

            # Resolve ambiguous OHLC bars against the strategy: stop first.
            if stop_hit:
                # A gap beyond the stop executes at the first available bar
                # price, not at the unavailable stop level.
                if is_buy:
                    raw_fill = min(stop, bar.open)
                    fill = raw_fill - exit_cost
                else:
                    raw_fill = max(stop, bar.open)
                    fill = raw_fill + exit_cost
                remaining_fraction = D(3 - level) / D("3")
                realized_r += remaining_fraction * direction_sign * (fill - entry) / risk
                exit_price = fill
                outcome = "SL" if level == 0 else f"SL_AFTER_TP{level}"
                break

            while level < 3 and target_hits[level]:
                target = targets[level]
                fill = target - exit_cost if is_buy else target + exit_cost
                realized_r += (D("1") / D("3")) * direction_sign * (fill - entry) / risk
                exit_price = fill
                level += 1

            if level == 3:
                outcome = "TP3"
                break

        else:
            # Close any remaining fraction at the time limit, with adverse costs.
            if level < 3:
                raw_exit = candles[end].close
                fill = raw_exit - exit_cost if is_buy else raw_exit + exit_cost
                remaining_fraction = D(3 - level) / D("3")
                realized_r += remaining_fraction * direction_sign * (fill - entry) / risk
                exit_price = fill

        results.append(TradeResult(
            symbol, signal.direction, entry, exit_price, outcome, realized_r
        ))
        equity += realized_r
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
        i = end + 1

    total = len(results)
    wins = sum(t.r_multiple > 0 for t in results)
    losses = sum(t.r_multiple < 0 for t in results)
    expectancy = sum((t.r_multiple for t in results), D("0")) / total if total else D("0")
    win_rate = D(wins) / total * 100 if total else D("0")
    return BacktestReport(tuple(results), total, wins, losses, win_rate, expectancy, drawdown)
