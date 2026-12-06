"""Fail-closed market-data quality checks; these do not predict direction."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Sequence


@dataclass(frozen=True)
class Quote:
    symbol: str
    bid: Decimal
    ask: Decimal
    observed_at: datetime


@dataclass(frozen=True)
class Candle:
    opened_at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None


@dataclass(frozen=True)
class QualityConfig:
    max_quote_age_seconds: int = 120
    max_spread_percent: Decimal = Decimal("0.20")
    min_candles: int = 50


@dataclass(frozen=True)
class QualityResult:
    accepted: bool
    reasons: tuple[str, ...]


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return value.astimezone(timezone.utc)


def _finite(*values: Decimal) -> bool:
    return all(value.is_finite() for value in values)


def check_quote(
    quote: Quote, *, now: datetime, config: QualityConfig = QualityConfig()
) -> QualityResult:
    reasons: list[str] = []
    try:
        observed_at, current = _utc(quote.observed_at), _utc(now)
    except ValueError as exc:
        return QualityResult(False, (str(exc),))

    age = (current - observed_at).total_seconds()
    if age < 0:
        reasons.append("quote timestamp is in the future")
    elif age > config.max_quote_age_seconds:
        reasons.append("quote is stale")

    if not _finite(quote.bid, quote.ask):
        reasons.append("bid and ask must be finite")
    elif quote.bid <= 0 or quote.ask <= 0:
        reasons.append("bid and ask must be positive")
    elif quote.ask < quote.bid:
        reasons.append("ask is below bid")
    else:
        midpoint = (quote.ask + quote.bid) / Decimal("2")
        spread_percent = (quote.ask - quote.bid) / midpoint * Decimal("100")
        if spread_percent > config.max_spread_percent:
            reasons.append("spread exceeds configured limit")

    return QualityResult(not reasons, tuple(reasons))


def check_candles(
    candles: Sequence[Candle], *, config: QualityConfig = QualityConfig()
) -> QualityResult:
    reasons: list[str] = []
    if len(candles) < config.min_candles:
        reasons.append("not enough candles")

    previous_time: datetime | None = None
    for index, candle in enumerate(candles):
        try:
            opened_at = _utc(candle.opened_at)
        except ValueError:
            reasons.append(f"candle {index} timestamp has no timezone")
            continue

        if previous_time is not None and opened_at <= previous_time:
            reasons.append("candle timestamps are not strictly increasing")
            break
        previous_time = opened_at

        prices = (candle.open, candle.high, candle.low, candle.close)
        if not _finite(*prices):
            reasons.append(f"candle {index} has a non-finite price")
            break
        if min(prices) <= 0:
            reasons.append(f"candle {index} has a non-positive price")
            break
        if candle.high < max(candle.open, candle.close, candle.low):
            reasons.append(f"candle {index} high is inconsistent")
            break
        if candle.low > min(candle.open, candle.close, candle.high):
            reasons.append(f"candle {index} low is inconsistent")
            break
        if candle.volume is not None:
            if not candle.volume.is_finite():
                reasons.append(f"candle {index} has non-finite volume")
                break
            if candle.volume < 0:
                reasons.append(f"candle {index} has negative volume")
                break

    return QualityResult(not reasons, tuple(reasons))
