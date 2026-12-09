"""Rule-based research signals. Scores are not win probabilities or guarantees."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

from .quality import Candle, QualityConfig, check_candles
from .research import analyze_market, diagnose_candles

D = Decimal
SUPPORTED_TIMEFRAMES = ("5m", "15m")


@dataclass(frozen=True)
class Signal:
    symbol: str
    direction: str
    entry: Decimal
    stop_loss: Decimal
    take_profits: tuple[Decimal, Decimal, Decimal]
    risk_distance: Decimal
    score: int
    reasons: tuple[str, ...]
    generated_at: datetime
    candle_time: datetime
    timeframe: str = "5m"
    market_regime: str = "UNKNOWN"
    momentum_context: str = "UNKNOWN"
    rsi: Decimal | None = None
    trend_strength_atr: Decimal | None = None
    median_candle_interval_seconds: int | None = None
    irregular_intervals: int = 0
    zero_range_candles: int = 0


def _ema(values: Sequence[Decimal], period: int) -> Decimal:
    if len(values) < period:
        raise ValueError("not enough values for EMA")
    alpha = D("2") / D(period + 1)
    result = sum(values[:period], D("0")) / D(period)
    for value in values[period:]:
        result = value * alpha + result * (D("1") - alpha)
    return result


def _atr(candles: Sequence[Candle], period: int = 14) -> Decimal:
    if len(candles) < period + 1:
        raise ValueError("not enough candles for ATR")
    ranges: list[Decimal] = []
    for previous, current in zip(candles[-period-1:-1], candles[-period:]):
        ranges.append(max(
            current.high - current.low,
            abs(current.high - previous.close),
            abs(current.low - previous.close),
        ))
    return sum(ranges, D("0")) / D(period)


def generate_signal(
    symbol: str,
    candles: Sequence[Candle],
    *,
    now: datetime,
    quality_config: QualityConfig = QualityConfig(min_candles=60),
    breakout_period: int = 20,
    max_candle_age_seconds: int = 900,
    timeframe: str = "5m",
) -> Signal | None:
    """Return a signal only on a confirmed close beyond prior range + EMA trend."""
    if breakout_period < 5:
        raise ValueError("breakout_period must be at least 5")
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise ValueError(f"timeframe must be one of: {', '.join(SUPPORTED_TIMEFRAMES)}")
    quality = check_candles(candles, config=quality_config)
    if not quality.accepted or len(candles) < max(60, breakout_period + 2):
        return None
    if max_candle_age_seconds < 1 or now.tzinfo is None:
        return None
    age = (now.astimezone(timezone.utc) - candles[-1].opened_at.astimezone(timezone.utc)).total_seconds()
    if age < 0 or age > max_candle_age_seconds:
        return None

    closes = [c.close for c in candles]
    ema_fast, ema_slow = _ema(closes, 20), _ema(closes, 50)
    atr = _atr(candles)
    if atr <= 0:
        return None

    last = candles[-1]
    prior = candles[-breakout_period-1:-1]
    ceiling = max(c.high for c in prior)
    floor = min(c.low for c in prior)
    direction: str | None = None
    if last.close > ceiling and ema_fast > ema_slow and last.close > ema_fast:
        direction = "BUY"
    elif last.close < floor and ema_fast < ema_slow and last.close < ema_fast:
        direction = "SELL"
    if direction is None:
        return None

    entry = last.close
    risk = atr * D("1.5")
    if direction == "BUY":
        stop = entry - risk
        targets = (entry + risk, entry + risk * 2, entry + risk * 3)
    else:
        stop = entry + risk
        targets = (entry - risk, entry - risk * 2, entry - risk * 3)

    # Active skill-derived context: descriptive only; it does not alter BUY/SELL rules.
    market = analyze_market(candles)
    data = diagnose_candles(candles)

    # This is a rule-alignment score, deliberately not a probability.
    separation = abs(ema_fast - ema_slow) / atr
    score = min(95, 60 + int(min(separation, D("3")) * D("10")))
    return Signal(
        symbol=symbol.upper(), direction=direction, entry=entry,
        stop_loss=stop, take_profits=targets, risk_distance=risk,
        score=score,
        reasons=("20/50 EMA trend alignment", f"{breakout_period}-candle close breakout",
                 "ATR-based risk levels"),
        generated_at=now, candle_time=last.opened_at, timeframe=timeframe,
        market_regime=market.regime, momentum_context=market.momentum,
        rsi=market.rsi, trend_strength_atr=market.trend_strength_atr,
        median_candle_interval_seconds=data.median_interval_seconds,
        irregular_intervals=data.irregular_intervals,
        zero_range_candles=data.zero_range_candles,
    )

def explain_no_signal(
    candles: Sequence[Candle], *, breakout_period: int = 20
) -> str:
    """Explain which confirmed-breakout gates are not satisfied.

    This is diagnostic-only: it never changes signal eligibility or risk rules.
    """
    if len(candles) < max(60, breakout_period + 2):
        return f"insufficient candles ({len(candles)}; need {max(60, breakout_period + 2)})"
    closes = [c.close for c in candles]
    ema_fast, ema_slow = _ema(closes, 20), _ema(closes, 50)
    last = candles[-1]
    prior = candles[-breakout_period-1:-1]
    ceiling = max(c.high for c in prior)
    floor = min(c.low for c in prior)
    buy_gates = []
    sell_gates = []
    if last.close <= ceiling:
        buy_gates.append("BUY breakout not confirmed")
    if ema_fast <= ema_slow:
        buy_gates.append("BUY EMA20 is not above EMA50")
    if last.close <= ema_fast:
        buy_gates.append("BUY close is not above EMA20")
    if last.close >= floor:
        sell_gates.append("SELL breakout not confirmed")
    if ema_fast >= ema_slow:
        sell_gates.append("SELL EMA20 is not below EMA50")
    if last.close >= ema_fast:
        sell_gates.append("SELL close is not below EMA20")
    return (
        f"BUY gates: {', '.join(buy_gates) or 'all passed'}; "
        f"SELL gates: {', '.join(sell_gates) or 'all passed'}"
    )

