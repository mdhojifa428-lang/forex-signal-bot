"""Two-year historical strategy research for AI-02.

Uses chronological out-of-sample daily candles and conservative OHLC simulation.
Results are research diagnostics, not a profitability forecast.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from .quality import Candle, check_candles

D = Decimal
LOOKBACK_DAYS = 730
MIN_HISTORY_BARS = 300
MIN_HISTORY_SPAN_DAYS = 700
BREAKOUT_PERIODS = (10, 20, 30, 40, 50)


@dataclass(frozen=True)
class HistoricalCandidate:
    breakout_period: int
    trades: int
    wins: int
    win_rate_pct: Decimal | None
    net_r: Decimal
    profit_factor: Decimal | None
    max_drawdown_r: Decimal
    rationale: str


def _ema(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    if len(values) < period:
        return [None] * len(values)
    alpha = D("2") / D(period + 1)
    seed = sum(values[:period], D("0")) / D(period)
    output: list[Decimal | None] = [None] * (period - 1) + [seed]
    current = seed
    for value in values[period:]:
        current = value * alpha + current * (D("1") - alpha)
        output.append(current)
    return output


def _atr(candles: Sequence[Candle], period: int = 14) -> list[Decimal | None]:
    output: list[Decimal | None] = [None] * len(candles)
    ranges: list[Decimal] = []
    for index in range(1, len(candles)):
        bar, previous = candles[index], candles[index - 1]
        ranges.append(max(bar.high - bar.low, abs(bar.high - previous.close),
                          abs(bar.low - previous.close)))
        if len(ranges) >= period:
            output[index] = sum(ranges[-period:], D("0")) / D(period)
    return output


def _evaluate(candles: Sequence[Candle], period: int, *, score_start: int = 0) -> HistoricalCandidate:
    closes = [bar.close for bar in candles]
    fast, slow, atr = _ema(closes, 20), _ema(closes, 50), _atr(candles)
    results: list[Decimal] = []
    index = max(50, period, score_start) + 1
    while index < len(candles) - 1:
        bar = candles[index]
        if fast[index] is None or slow[index] is None or atr[index] is None or atr[index] <= 0:
            index += 1
            continue
        prior = candles[index - period:index]
        ceiling = max(item.high for item in prior)
        floor = min(item.low for item in prior)
        direction = None
        if bar.close > ceiling and fast[index] > slow[index] and bar.close > fast[index]:
            direction = "BUY"
        elif bar.close < floor and fast[index] < slow[index] and bar.close < fast[index]:
            direction = "SELL"
        if direction is None:
            index += 1
            continue

        # Signal at close; simulated entry is next daily open to avoid lookahead.
        entry_bar = candles[index + 1]
        entry = entry_bar.open
        risk = atr[index] * D("1.5")
        stop = entry - risk if direction == "BUY" else entry + risk
        target = entry + risk * D("2") if direction == "BUY" else entry - risk * D("2")
        outcome = D("0")
        exit_index = index + 1
        for exit_index in range(index + 1, min(len(candles), index + 31)):
            future = candles[exit_index]
            if direction == "BUY":
                if future.open <= stop or future.low <= stop:
                    fill = min(stop, future.open)
                    outcome = (fill - entry) / risk
                    break
                if future.high >= target:
                    outcome = D("2")
                    break
            else:
                if future.open >= stop or future.high >= stop:
                    fill = max(stop, future.open)
                    outcome = (entry - fill) / risk
                    break
                if future.low <= target:
                    outcome = D("2")
                    break
        else:
            last = candles[exit_index]
            outcome = ((last.close - entry) if direction == "BUY" else
                       (entry - last.close)) / risk
        results.append(outcome)
        # One position at a time; resume after the exit candle.
        index = exit_index + 1

    wins = sum(value > 0 for value in results)
    gains = sum((max(value, D("0")) for value in results), D("0"))
    losses = -sum((min(value, D("0")) for value in results), D("0"))
    net = sum(results, D("0"))
    factor = gains / losses if losses else (D("Infinity") if gains else None)
    cumulative = peak = drawdown = D("0")
    for value in results:
        cumulative += value
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    rate = D(wins) * D("100") / D(len(results)) if results else None
    return HistoricalCandidate(
        period, len(results), wins, rate, net, factor, drawdown,
        "Chronological out-of-sample daily-bar result; stop-first OHLC model",
    )


def research_two_years(candles: Sequence[Candle]) -> list[HistoricalCandidate]:
    """Evaluate fixed breakout variants on the final chronological 30% holdout."""
    if len(candles) < MIN_HISTORY_BARS:
        raise ValueError(f"AI-02 needs at least {MIN_HISTORY_BARS} daily candles; got {len(candles)}")
    span_days = (candles[-1].opened_at - candles[0].opened_at).days
    if span_days < MIN_HISTORY_SPAN_DAYS:
        raise ValueError(f"AI-02 needs at least {MIN_HISTORY_SPAN_DAYS} days of history; got {span_days}")
    quality = check_candles(candles)
    if not quality.accepted:
        raise ValueError("historical daily candles failed quality checks: " + "; ".join(quality.reasons))
    holdout_start = max(100, int(len(candles) * 0.70))
    holdout = candles[holdout_start:]
    if len(holdout) < 60:
        raise ValueError("not enough chronological holdout data for AI-02 research")
    # Include training history only as indicator warm-up; score only holdout trades.
    warmup_start = max(0, holdout_start - 100)
    warmup = candles[warmup_start:]
    score_start = holdout_start - warmup_start
    return sorted(
        (_evaluate(warmup, period, score_start=score_start) for period in BREAKOUT_PERIODS),
        key=lambda item: (item.net_r, item.profit_factor or D("0"), item.trades),
        reverse=True,
    )


def historical_research_summary(results: Sequence[HistoricalCandidate]) -> str:
    if not results:
        return "Two-year research unavailable; using conservative default candidates."
    best = results[0]
    rate = f"{best.win_rate_pct:.1f}%" if best.win_rate_pct is not None else "N/A"
    factor = ("infinite" if best.profit_factor is not None and best.profit_factor.is_infinite()
              else f"{best.profit_factor:.2f}" if best.profit_factor is not None else "N/A")
    return (f"2-year daily research holdout: top {best.breakout_period}-bar breakout; "
            f"{best.trades} trades, win rate {rate}, net {best.net_r:+.2f}R, "
            f"profit factor {factor}. Historical OHLC estimate only.")
