"""Research utilities inspired by data, day-trading and validation skill workflows.

These are deterministic diagnostics, not predictions or profitability claims.
All windows are chronological; no future bars enter a market snapshot.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence

from .quality import Candle

D = Decimal


@dataclass(frozen=True)
class MarketSnapshot:
    regime: str
    momentum: str
    ema_fast: Decimal
    ema_slow: Decimal
    atr: Decimal
    atr_percent: Decimal
    rsi: Decimal
    trend_strength_atr: Decimal
    notes: tuple[str, ...]


@dataclass(frozen=True)
class DataDiagnostics:
    candle_count: int
    median_interval_seconds: int | None
    irregular_intervals: int
    largest_gap_seconds: int
    zero_range_candles: int


@dataclass(frozen=True)
class WalkForwardWindow:
    train_start: int
    train_end: int
    test_start: int
    test_end: int


@dataclass(frozen=True)
class BarrierLabel:
    label: str
    bars_to_resolution: int | None


def _ema(values: Sequence[Decimal], period: int) -> Decimal:
    if period < 1 or len(values) < period:
        raise ValueError("not enough values for EMA")
    alpha = D("2") / D(period + 1)
    result = sum(values[:period], D("0")) / D(period)
    for value in values[period:]:
        result = value * alpha + result * (D("1") - alpha)
    return result


def _atr(candles: Sequence[Candle], period: int = 14) -> Decimal:
    if period < 1 or len(candles) < period + 1:
        raise ValueError("not enough candles for ATR")
    ranges = []
    for prev, cur in zip(candles[-period - 1:-1], candles[-period:]):
        ranges.append(max(cur.high - cur.low, abs(cur.high - prev.close),
                          abs(cur.low - prev.close)))
    return sum(ranges, D("0")) / D(period)


def _rsi(closes: Sequence[Decimal], period: int = 14) -> Decimal:
    if len(closes) < period + 1:
        raise ValueError("not enough closes for RSI")
    changes = [b - a for a, b in zip(closes[-period - 1:-1], closes[-period:])]
    gains = sum((max(x, D("0")) for x in changes), D("0")) / D(period)
    losses = sum((max(-x, D("0")) for x in changes), D("0")) / D(period)
    if losses == 0:
        return D("100") if gains > 0 else D("50")
    rs = gains / losses
    return D("100") - D("100") / (D("1") + rs)


def analyze_market(candles: Sequence[Candle]) -> MarketSnapshot:
    """Describe trend/range and momentum from the supplied closed-bar history."""
    if len(candles) < 60:
        raise ValueError("at least 60 candles are required")
    closes = [c.close for c in candles]
    fast, slow = _ema(closes, 20), _ema(closes, 50)
    atr = _atr(candles)
    if atr <= 0:
        raise ValueError("ATR must be positive")
    rsi = _rsi(closes)
    strength = abs(fast - slow) / atr
    if strength < D("0.35"):
        regime = "RANGE"
    elif fast > slow and closes[-1] > fast:
        regime = "UPTREND"
    elif fast < slow and closes[-1] < fast:
        regime = "DOWNTREND"
    else:
        regime = "TRANSITION"
    if rsi >= D("70"):
        momentum = "OVERBOUGHT"
    elif rsi <= D("30"):
        momentum = "OVERSOLD"
    elif rsi > D("55"):
        momentum = "BULLISH"
    elif rsi < D("45"):
        momentum = "BEARISH"
    else:
        momentum = "NEUTRAL"
    notes = [f"EMA separation: {strength:.2f} ATR"]
    if rsi >= D("70") or rsi <= D("30"):
        notes.append("Momentum is extended; avoid treating RSI as a reversal signal.")
    return MarketSnapshot(regime, momentum, fast, slow, atr,
                          atr / closes[-1] * D("100"), rsi, strength, tuple(notes))


def diagnose_candles(candles: Sequence[Candle]) -> DataDiagnostics:
    """Summarize timestamp cadence and zero-range bars without repairing data."""
    if not candles:
        return DataDiagnostics(0, None, 0, 0, 0)
    intervals = [
        int((b.opened_at - a.opened_at).total_seconds())
        for a, b in zip(candles, candles[1:])
    ]
    positive = sorted(x for x in intervals if x > 0)
    median = positive[len(positive) // 2] if positive else None
    irregular = sum(x <= 0 or (median is not None and x != median) for x in intervals)
    return DataDiagnostics(
        len(candles), median, irregular, max(intervals, default=0),
        sum(c.high == c.low for c in candles),
    )


def walk_forward_windows(
    candle_count: int, *, train_bars: int, test_bars: int, step_bars: int | None = None
) -> tuple[WalkForwardWindow, ...]:
    """Create expanding chronological train/test folds; never shuffle time series."""
    step = test_bars if step_bars is None else step_bars
    if candle_count < 1 or train_bars < 1 or test_bars < 1 or step < 1:
        raise ValueError("all window sizes and candle_count must be positive")
    windows = []
    train_end = train_bars
    while train_end + test_bars <= candle_count:
        windows.append(WalkForwardWindow(0, train_end, train_end, train_end + test_bars))
        train_end += step
    return tuple(windows)


def triple_barrier_label(
    candles: Sequence[Candle], *, start_index: int, direction: str,
    stop_distance: Decimal, target_distance: Decimal, max_holding_bars: int,
) -> BarrierLabel:
    """Label a historical setup using only bars after its start; stop wins ambiguous bars."""
    if direction not in {"BUY", "SELL"}:
        raise ValueError("direction must be BUY or SELL")
    if stop_distance <= 0 or target_distance <= 0 or max_holding_bars < 1:
        raise ValueError("barrier distances and holding period must be positive")
    if start_index < 0 or start_index >= len(candles):
        raise ValueError("start_index is outside candle history")
    entry = candles[start_index].close
    end = min(len(candles), start_index + 1 + max_holding_bars)
    for offset, bar in enumerate(candles[start_index + 1:end], start=1):
        if direction == "BUY":
            stop_hit = bar.low <= entry - stop_distance
            target_hit = bar.high >= entry + target_distance
        else:
            stop_hit = bar.high >= entry + stop_distance
            target_hit = bar.low <= entry - target_distance
        if stop_hit:
            return BarrierLabel("STOP", offset)
        if target_hit:
            return BarrierLabel("TARGET", offset)
    return BarrierLabel("TIMEOUT", None)
