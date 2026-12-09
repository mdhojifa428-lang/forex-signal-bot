"""Independent NOVA entry engine for GOLD_FUTURES paper testing.

This engine is deliberately separate from the primary signal rules. It uses
closed candles only and emits a compatible Signal for the isolated NOVA journal.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence

from .quality import Candle, QualityConfig, check_candles
from .research import _atr, _ema, _rsi
from .strategy import Signal

D = Decimal
NOVA_MIN_CANDLES = 60
NOVA_RSI_BUY_MIN = D("54")
NOVA_RSI_BUY_MAX = D("70")
NOVA_RSI_SELL_MIN = D("30")
NOVA_RSI_SELL_MAX = D("46")
NOVA_MIN_TREND_SEPARATION_ATR = D("0.10")
NOVA_MAX_EMA20_DISTANCE_ATR = D("1.25")
NOVA_MAX_CANDLE_RANGE_ATR = D("1.80")


def generate_nova_signal(
    symbol: str,
    candles: Sequence[Candle],
    *,
    now: datetime,
    timeframe: str = "5m",
    max_candle_age_seconds: int = 900,
) -> Signal | None:
    """Create a NOVA-only trend/momentum continuation signal from closed bars.

    BUY requires EMA20 > EMA50, a rising EMA20, RSI 54..70, and a bullish
    candle closing above the previous close. SELL is the mirrored condition.
    Unlike the primary engine, this does not require a 20-bar range breakout
    or a close beyond EMA20. Distance and candle-range guards avoid chasing
    extended moves. This is a research rule, not a profitability claim.
    """
    if timeframe not in {"5m", "15m"}:
        raise ValueError("timeframe must be 5m or 15m")
    if max_candle_age_seconds < 1 or now.tzinfo is None or now.utcoffset() is None:
        return None
    quality = check_candles(
        candles, config=QualityConfig(min_candles=NOVA_MIN_CANDLES)
    )
    if not quality.accepted:
        return None
    latest = candles[-1]
    age = (
        now.astimezone(timezone.utc)
        - latest.opened_at.astimezone(timezone.utc)
    ).total_seconds()
    if age < 0 or age > max_candle_age_seconds:
        return None

    closes = [bar.close for bar in candles]
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    prior_ema20 = _ema(closes[:-3], 20)
    atr = _atr(candles)
    rsi = _rsi(closes)
    if atr <= 0:
        return None

    separation = abs(ema20 - ema50) / atr
    distance = abs(latest.close - ema20) / atr
    candle_range = (latest.high - latest.low) / atr
    if (
        separation < NOVA_MIN_TREND_SEPARATION_ATR
        or distance > NOVA_MAX_EMA20_DISTANCE_ATR
        or candle_range > NOVA_MAX_CANDLE_RANGE_ATR
    ):
        return None

    previous_close = candles[-2].close
    direction: str | None = None
    if (
        ema20 > ema50
        and ema20 > prior_ema20
        and NOVA_RSI_BUY_MIN <= rsi <= NOVA_RSI_BUY_MAX
        and latest.close > latest.open
        and latest.close > previous_close
    ):
        direction = "BUY"
    elif (
        ema20 < ema50
        and ema20 < prior_ema20
        and NOVA_RSI_SELL_MIN <= rsi <= NOVA_RSI_SELL_MAX
        and latest.close < latest.open
        and latest.close < previous_close
    ):
        direction = "SELL"
    if direction is None:
        return None

    score = min(90, 60 + int(min(separation, D("2")) * D("10")))
    risk = atr
    if direction == "BUY":
        stop, targets = latest.close - risk, (
            latest.close + risk, latest.close + risk * 2, latest.close + risk * 3
        )
        reasons = (
            "NOVA independent EMA20/EMA50 trend alignment",
            f"RSI momentum confirmation ({rsi:.1f})",
            "bullish candle closed above previous close",
            "no 20-candle breakout requirement",
        )
    else:
        stop, targets = latest.close + risk, (
            latest.close - risk, latest.close - risk * 2, latest.close - risk * 3
        )
        reasons = (
            "NOVA independent EMA20/EMA50 trend alignment",
            f"RSI momentum confirmation ({rsi:.1f})",
            "bearish candle closed below previous close",
            "no 20-candle breakout requirement",
        )

    return Signal(
        symbol=symbol.upper(),
        direction=direction,
        entry=latest.close,
        stop_loss=stop,
        take_profits=targets,
        risk_distance=risk,
        score=score,
        reasons=reasons,
        generated_at=now,
        candle_time=latest.opened_at,
        timeframe=timeframe,
        market_regime="UPTREND" if direction == "BUY" else "DOWNTREND",
        momentum_context="BULLISH" if direction == "BUY" else "BEARISH",
        rsi=rsi,
        trend_strength_atr=separation,
    )


def explain_nova_no_signal(candles: Sequence[Candle]) -> str:
    """Short diagnostic for NOVA-only entry filters."""
    if len(candles) < NOVA_MIN_CANDLES:
        return f"insufficient candles ({len(candles)}; need {NOVA_MIN_CANDLES})"
    closes = [bar.close for bar in candles]
    ema20, ema50 = _ema(closes, 20), _ema(closes, 50)
    rsi = _rsi(closes)
    last, previous = candles[-1], candles[-2]
    if ema20 > ema50:
        side = "BUY trend"
        trigger = "bullish close above previous close" if last.close > last.open and last.close > previous.close else "BUY candle trigger not confirmed"
        momentum = f"RSI {rsi:.1f} (BUY band 54–70)"
    elif ema20 < ema50:
        side = "SELL trend"
        trigger = "bearish close below previous close" if last.close < last.open and last.close < previous.close else "SELL candle trigger not confirmed"
        momentum = f"RSI {rsi:.1f} (SELL band 30–46)"
    else:
        return "EMA20/EMA50 trend is neutral"
    return f"{side}; {momentum}; {trigger}; ATR extension/range guard also applies"
