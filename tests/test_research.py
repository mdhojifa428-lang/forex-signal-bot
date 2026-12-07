from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from forex_signal_bot.quality import Candle
from forex_signal_bot.research import (
    analyze_market, diagnose_candles, triple_barrier_label, walk_forward_windows,
)


def candles(count=90, trend="up"):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = []
    price = D("1.1000")
    for i in range(count):
        price += D("0.0002") if trend == "up" else D("-0.0002")
        rows.append(Candle(start + timedelta(minutes=5*i), price, price + D("0.0003"),
                           price - D("0.0003"), price))
    return rows


def test_market_snapshot_reports_uptrend():
    result = analyze_market(candles())
    assert result.regime == "UPTREND"
    assert result.atr > 0
    assert D("0") <= result.rsi <= D("100")


def test_market_snapshot_requires_sufficient_history():
    with pytest.raises(ValueError):
        analyze_market(candles(30))


def test_diagnostics_detect_irregular_intervals_and_flat_bars():
    rows = candles(4)
    rows[2] = Candle(rows[2].opened_at + timedelta(minutes=2), rows[2].open,
                     rows[2].open, rows[2].open, rows[2].open)
    result = diagnose_candles(rows)
    assert result.candle_count == 4
    assert result.irregular_intervals == 2
    assert result.zero_range_candles == 1


def test_walk_forward_folds_are_chronological_and_disjoint():
    result = walk_forward_windows(100, train_bars=50, test_bars=20, step_bars=10)
    assert result[0].train_end == result[0].test_start
    assert result[0].test_end == 70
    assert result[1].train_end == 60
    assert result[-1].test_end <= 100


def test_walk_forward_rejects_invalid_sizes():
    with pytest.raises(ValueError):
        walk_forward_windows(100, train_bars=0, test_bars=20)


def test_triple_barrier_stop_wins_ambiguous_bar():
    rows = candles(3)
    entry = rows[0].close
    rows[1] = Candle(rows[1].opened_at, entry, entry + D("0.01"),
                     entry - D("0.01"), entry)
    result = triple_barrier_label(rows, start_index=0, direction="BUY",
                                  stop_distance=D("0.005"), target_distance=D("0.005"),
                                  max_holding_bars=2)
    assert result.label == "STOP"
    assert result.bars_to_resolution == 1


def test_triple_barrier_times_out_without_future_hit():
    rows = candles(5)
    result = triple_barrier_label(rows, start_index=0, direction="SELL",
                                  stop_distance=D("1"), target_distance=D("1"),
                                  max_holding_bars=2)
    assert result.label == "TIMEOUT"
