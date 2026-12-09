from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from forex_signal_bot.nova_scalping import advance_nova_stop, build_nova_signal
from forex_signal_bot.strategy import Signal


def sample(direction="BUY"):
    return Signal(
        symbol="GOLD_FUTURES", direction=direction, entry=D("3750.00"),
        stop_loss=D("3749.00") if direction == "BUY" else D("3751.00"),
        take_profits=(D("3751.00"), D("3752.00"), D("3753.00")),
        risk_distance=D("1.00"), score=70, reasons=("test entry",),
        generated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        candle_time=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def test_nova_buy_uses_fixed_sl_and_single_tp():
    result = build_nova_signal(sample())
    assert result.stop_loss == D("3749.85")
    assert result.take_profits == (D("3750.15"),) * 3
    assert result.risk_distance == D("0.15")


def test_nova_sell_uses_fixed_sl_and_single_tp():
    result = build_nova_signal(sample("SELL"))
    assert result.stop_loss == D("3750.15")
    assert result.take_profits == (D("3749.85"),) * 3


def test_nova_break_even_lock_for_buy_only_after_trigger():
    entry, stop = D("3750"), D("3749.85")
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=stop,
        best_favorable_price=D("3750.09"),
    ) == stop
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=stop,
        best_favorable_price=D("3750.10"),
    ) == D("3750.02")


def test_nova_break_even_lock_for_sell_only_after_trigger():
    entry, stop = D("3750"), D("3750.15")
    assert advance_nova_stop(
        direction="SELL", entry=entry, current_stop=stop,
        best_favorable_price=D("3749.91"),
    ) == stop
    assert advance_nova_stop(
        direction="SELL", entry=entry, current_stop=stop,
        best_favorable_price=D("3749.90"),
    ) == D("3749.98")


def test_nova_stop_never_loosened():
    assert advance_nova_stop(
        direction="BUY", entry=D("100"), current_stop=D("100.05"),
        best_favorable_price=D("100.20"),
    ) == D("100.05")
    assert advance_nova_stop(
        direction="SELL", entry=D("100"), current_stop=D("99.95"),
        best_favorable_price=D("99.80"),
    ) == D("99.95")


@pytest.mark.parametrize("distance", [D("0"), D("-0.1"), D("NaN"), D("Infinity")])
def test_nova_rejects_invalid_distances(distance):
    with pytest.raises(ValueError):
        build_nova_signal(sample(), stop_distance=distance)


def test_nova_rejects_unknown_direction():
    with pytest.raises(ValueError, match="direction"):
        build_nova_signal(replace(sample(), direction="SIDEWAYS"))



def test_paper_stop_is_tightened_and_persisted_after_trigger(tmp_path):
    from forex_signal_bot.nova_scalping import update_nova_stops
    from forex_signal_bot.paper import list_trades, register_signal
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova.sqlite"
    nova = build_nova_signal(sample())
    assert register_signal(path, nova)
    candle = Candle(
        opened_at=datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3750.00"), high=D("3750.10"),
        low=D("3749.95"), close=D("3750.08"),
    )
    assert update_nova_stops(path, "GOLD_FUTURES", candle) == 1
    assert D(list_trades(path)[0]["stop_loss"]) == D("3750.02")
