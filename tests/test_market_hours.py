from datetime import datetime, timezone
import pytest

from forex_signal_bot.market_hours import market_group, market_is_open


def at(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_fx_market_weekly_open_and_close_boundaries():
    assert not market_is_open("EURUSD", at(2026, 12, 6, 21, 59))
    assert market_is_open("EURUSD", at(2026, 12, 6, 22, 0))
    assert market_is_open("GBPUSD", at(2026, 12, 11, 21, 59))
    assert not market_is_open("GBPUSD", at(2026, 12, 11, 22, 0))
    assert not market_is_open("USDJPY", at(2026, 12, 12, 12, 0))


def test_gold_futures_daily_maintenance_and_weekend():
    assert not market_is_open("GOLD_FUTURES", at(2026, 12, 8, 22, 30))
    assert market_is_open("GOLD_FUTURES", at(2026, 12, 8, 23, 0))
    assert not market_is_open("GOLD_FUTURES", at(2026, 12, 6, 22, 59))
    assert market_is_open("GOLD_FUTURES", at(2026, 12, 6, 23, 0))


def test_market_helpers_validate_inputs():
    with pytest.raises(ValueError, match="timezone-aware"):
        market_is_open("EURUSD", datetime(2026, 12, 8))
    with pytest.raises(ValueError, match="unsupported"):
        market_is_open("UNKNOWN", at(2026, 12, 8, 12))
    assert market_group("EURUSD") == "FOREX"
    assert market_group("GOLD_FUTURES") == "GOLD_FUTURES"

def test_gold_futures_closes_friday_at_1700_new_york():
    # 2026-12-11 is Friday; 17:00 New York is 22:00 UTC (standard time).
    assert market_is_open("GOLD_FUTURES", at(2026, 12, 11, 21, 59))
    assert not market_is_open("GOLD_FUTURES", at(2026, 12, 11, 22, 0))
    assert not market_is_open("GOLD_FUTURES", at(2026, 12, 12, 12, 0))
