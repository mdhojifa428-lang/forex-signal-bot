from datetime import datetime, timedelta, timezone
from decimal import Decimal

from forex_signal_bot.quality import Candle, QualityConfig, Quote, check_candles, check_quote

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def test_accepts_fresh_reasonable_quote():
    q = Quote("EURUSD", Decimal("1.1000"), Decimal("1.1002"), NOW)
    assert check_quote(q, now=NOW).accepted


def test_rejects_stale_quote():
    q = Quote("EURUSD", Decimal("1.1000"), Decimal("1.1002"), NOW - timedelta(minutes=5))
    assert "quote is stale" in check_quote(q, now=NOW).reasons


def test_rejects_wide_spread():
    q = Quote("EURUSD", Decimal("1.10"), Decimal("1.11"), NOW)
    assert not check_quote(q, now=NOW).accepted


def test_rejects_naive_timestamp():
    q = Quote("EURUSD", Decimal("1.1"), Decimal("1.1001"), datetime(2026, 1, 1))
    assert not check_quote(q, now=NOW).accepted


def test_rejects_future_quote():
    q = Quote("EURUSD", Decimal("1.1"), Decimal("1.1001"), NOW + timedelta(seconds=5))
    assert not check_quote(q, now=NOW).accepted


def test_rejects_non_finite_quote_prices():
    q = Quote("EURUSD", Decimal("NaN"), Decimal("1.1001"), NOW)
    result = check_quote(q, now=NOW)
    assert not result.accepted
    assert "bid and ask must be finite" in result.reasons


def test_candle_count_is_checked():
    result = check_candles([], config=QualityConfig(min_candles=3))
    assert not result.accepted
    assert "not enough candles" in result.reasons


def test_accepts_ordered_valid_candles():
    candles = [
        Candle(NOW + timedelta(minutes=i), Decimal("1.10"), Decimal("1.12"),
               Decimal("1.09"), Decimal("1.11"))
        for i in range(3)
    ]
    assert check_candles(candles, config=QualityConfig(min_candles=3)).accepted


def test_rejects_duplicate_candle_times():
    c = Candle(NOW, Decimal("1.1"), Decimal("1.2"), Decimal("1.0"), Decimal("1.1"))
    result = check_candles([c, c], config=QualityConfig(min_candles=1))
    assert not result.accepted
    assert "candle timestamps are not strictly increasing" in result.reasons


def test_rejects_non_finite_candle_price():
    c = Candle(NOW, Decimal("1.1"), Decimal("Infinity"), Decimal("1.0"), Decimal("1.1"))
    result = check_candles([c], config=QualityConfig(min_candles=1))
    assert not result.accepted
    assert "candle 0 has a non-finite price" in result.reasons


def test_rejects_non_finite_candle_volume():
    c = Candle(NOW, Decimal("1.1"), Decimal("1.2"), Decimal("1.0"),
               Decimal("1.1"), Decimal("NaN"))
    result = check_candles([c], config=QualityConfig(min_candles=1))
    assert not result.accepted
    assert "candle 0 has non-finite volume" in result.reasons
