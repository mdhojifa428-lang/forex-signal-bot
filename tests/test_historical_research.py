from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from forex_signal_bot.historical_research import (
    BREAKOUT_PERIODS, MIN_HISTORY_BARS, research_two_years,
)
from forex_signal_bot.quality import Candle


def daily_series(count=740):
    start = datetime.now(timezone.utc) - timedelta(days=count)
    price = D("1.1000")
    rows = []
    for index in range(count):
        change = D("0.0004") if (index // 35) % 2 == 0 else D("-0.00025")
        previous = price
        price += change
        rows.append(Candle(
            opened_at=start + timedelta(days=index),
            open=previous,
            high=max(previous, price) + D("0.001"),
            low=min(previous, price) - D("0.001"),
            close=price,
        ))
    return rows


def test_ai02_researches_daily_history_and_ranks_bounded_candidates():
    results = research_two_years(daily_series())
    assert len(results) == len(BREAKOUT_PERIODS)
    assert {item.breakout_period for item in results} == set(BREAKOUT_PERIODS)
    assert all(item.trades >= 0 for item in results)
    assert all("out-of-sample" in item.rationale for item in results)


def test_ai02_requires_substantial_historical_sample():
    with pytest.raises(ValueError, match="at least"):
        research_two_years(daily_series(MIN_HISTORY_BARS - 1))


def test_ai02_rejects_history_shorter_than_two_calendar_years():
    with pytest.raises(ValueError, match="at least 700 days"):
        research_two_years(daily_series(400))
