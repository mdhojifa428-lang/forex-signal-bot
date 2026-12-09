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
    assert result.take_profits == (D("3750.20"),) * 3
    assert result.risk_distance == D("0.15")


def test_nova_sell_uses_fixed_sl_and_single_tp():
    result = build_nova_signal(sample("SELL"))
    assert result.stop_loss == D("3750.15")
    assert result.take_profits == (D("3749.80"),) * 3


def test_nova_break_even_lock_for_buy_only_after_trigger():
    entry, stop = D("3750"), D("3749.85")
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=stop,
        best_favorable_price=D("3750.09"),
    ) == stop
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=stop,
        best_favorable_price=D("3750.10"),
    ) == D("3750")


def test_nova_break_even_lock_for_sell_only_after_trigger():
    entry, stop = D("3750"), D("3750.15")
    assert advance_nova_stop(
        direction="SELL", entry=entry, current_stop=stop,
        best_favorable_price=D("3749.91"),
    ) == stop
    assert advance_nova_stop(
        direction="SELL", entry=entry, current_stop=stop,
        best_favorable_price=D("3749.90"),
    ) == D("3750")


def test_nova_stop_never_loosened():
    assert advance_nova_stop(
        direction="BUY", entry=D("100"), current_stop=D("100.05"),
        best_favorable_price=D("100.20"),
    ) == D("100.20")
    assert advance_nova_stop(
        direction="SELL", entry=D("100"), current_stop=D("99.95"),
        best_favorable_price=D("99.80"),
    ) == D("99.80")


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
    assert D(list_trades(path)[0]["stop_loss"]) == D("3750")



def test_trailing_stop_result_uses_original_risk_distance(tmp_path):
    from forex_signal_bot.nova_scalping import update_nova_stops
    from forex_signal_bot.paper import list_trades, process_candle, register_signal
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-risk.sqlite"
    assert register_signal(path, build_nova_signal(sample()))
    favorable = Candle(
        opened_at=datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3750"), high=D("3750.10"), low=D("3750.05"), close=D("3750.08"),
    )
    update_nova_stops(path, "GOLD_FUTURES", favorable)
    assert D(list_trades(path)[0]["stop_loss"]) == D("3750")

    stopped = Candle(
        opened_at=datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc),
        open=D("3750.04"), high=D("3750.06"), low=D("3750"), close=D("3750"),
    )
    process_candle(path, "GOLD_FUTURES", stopped)
    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert D(trade["realized_r"]) == D("0")



def test_nova_lock_is_not_set_ahead_of_market():
    entry = D("100")
    stop = D("99.85")
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=stop,
        best_favorable_price=D("100.19"),
    ) == entry
    assert advance_nova_stop(
        direction="BUY", entry=entry, current_stop=entry,
        best_favorable_price=D("100.20"),
    ) == D("100.20")


def test_nova_sequential_entry_cap_and_current_price(tmp_path):
    from forex_signal_bot.nova_scalping import create_nova_entry
    from forex_signal_bot.paper import list_trades, process_candle
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-sequential.sqlite"
    signal = sample()
    assert create_nova_entry(path, signal, D("3760.25"))
    trade = list_trades(path)[0]
    assert D(trade["entry"]) == D("3760.25")
    assert D(trade["stop_loss"]) == D("3760.10")
    assert D(trade["tp1"]) == D("3760.45")
    assert not create_nova_entry(path, signal, D("3761.00"))

    # A completed target permits the next sequential entry.
    target = Candle(
        opened_at=datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3760.25"), high=D("3760.45"), low=D("3760.20"), close=D("3760.40"),
    )
    process_candle(path, "GOLD_FUTURES", target)
    assert create_nova_entry(path, replace(signal, candle_time=datetime(2026, 1, 1, 0, 10, tzinfo=timezone.utc)), D("3761.00"))
    assert len(list_trades(path)) == 2


def test_nova_campaign_report_counts_win_loss_breakeven(tmp_path):
    from forex_signal_bot.nova_scalping import nova_campaign_report
    from forex_signal_bot.paper import register_signal

    path = tmp_path / "nova-report.sqlite"
    register_signal(path, build_nova_signal(sample()))
    report = nova_campaign_report(path)
    assert report["total"] == 1
    assert report["open"] == 1
    assert report["closed"] == 0
    assert report["wins"] == report["losses"] == report["breakeven"] == 0
    assert not report["complete"]


def test_nova_stop_manager_ignores_pre_entry_candles(tmp_path):
    from forex_signal_bot.nova_scalping import update_nova_stops
    from forex_signal_bot.paper import list_trades, register_signal
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-pre-entry.sqlite"
    assert register_signal(path, build_nova_signal(sample()))
    earlier = Candle(
        opened_at=datetime(2025, 12, 31, 23, 55, tzinfo=timezone.utc),
        open=D("3750.00"), high=D("3751.00"),
        low=D("3749.95"), close=D("3750.90"),
    )
    assert update_nova_stops(path, "GOLD_FUTURES", earlier) == 0
    assert D(list_trades(path)[0]["stop_loss"]) == D("3749.85")



def test_same_candle_high_cannot_retroactively_move_stop_before_low(tmp_path):
    from forex_signal_bot.nova_scalping import (
        process_nova_candle_with_notifications, update_nova_stops,
    )
    from forex_signal_bot.paper import list_trades, register_signal
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-same-candle-order.sqlite"
    assert register_signal(path, build_nova_signal(sample()))
    ambiguous = Candle(
        opened_at=datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3750.00"), high=D("3750.10"),
        low=D("3749.84"), close=D("3750.02"),
    )

    # Process against the pre-existing 3749.85 stop first; only then update
    # stops for trades that survived the candle.
    process_nova_candle_with_notifications(path, "GOLD_FUTURES", ambiguous)
    update_nova_stops(path, "GOLD_FUTURES", ambiguous)

    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert D(trade["realized_r"]) == D("-1")



def test_nova_entry_notification_uses_real_line_breaks(tmp_path):
    from forex_signal_bot.nova_scalping import create_nova_entry
    from forex_signal_bot.paper import list_pending_notifications

    path = tmp_path / "nova-notification-format.sqlite"
    assert create_nova_entry(path, sample(), D("3750"))
    pending = list_pending_notifications(path, "GOLD_FUTURES")
    assert len(pending) == 1
    message = pending[0]["notification_text"]
    assert "\n" in message
    assert "\\n" not in message



def test_nova_campaign_closes_at_150_and_queues_final_report(tmp_path):
    from datetime import timedelta
    from forex_signal_bot.nova_scalping import (
        NOVA_MAX_TRADES, create_nova_entry, nova_campaign_report,
        process_nova_candle_with_notifications,
    )
    from forex_signal_bot.paper import list_pending_outcome_notifications, list_trades
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-150-cap.sqlite"
    base = sample()
    first_time = base.candle_time

    for index in range(NOVA_MAX_TRADES):
        stamp = first_time + timedelta(minutes=5 * index)
        signal = replace(base, generated_at=stamp, candle_time=stamp)
        assert create_nova_entry(path, signal, D("3750"))
        candle = Candle(
            opened_at=stamp + timedelta(minutes=5),
            open=D("3750"), high=D("3750.02"),
            low=D("3749.84"), close=D("3749.90"),
        )
        process_nova_candle_with_notifications(path, "GOLD_FUTURES", candle)

    report = nova_campaign_report(path)
    assert report["total"] == NOVA_MAX_TRADES
    assert report["closed"] == NOVA_MAX_TRADES
    assert report["open"] == 0
    assert report["complete"]
    assert report["net_r"] == D("-150")
    assert len(list_trades(path)) == NOVA_MAX_TRADES

    next_stamp = first_time + timedelta(minutes=5 * NOVA_MAX_TRADES)
    next_signal = replace(base, generated_at=next_stamp, candle_time=next_stamp)
    assert not create_nova_entry(path, next_signal, D("3750"))

    notices = list_pending_outcome_notifications(path, "GOLD_FUTURES")
    final_reports = [item for item in notices if "NOVA 150-TRADE CAMPAIGN COMPLETE" in item["notification_text"]]
    assert len(final_reports) == 1
    assert "Total trades: 150" in final_reports[0]["notification_text"]
    assert "Net result: -150.000R" in final_reports[0]["notification_text"]


def test_nova_campaign_equal_tp_records_price_based_r(tmp_path):
    from forex_signal_bot.nova_scalping import (
        create_nova_entry, nova_campaign_report, process_nova_candle_with_notifications,
    )
    from forex_signal_bot.paper import list_trades
    from forex_signal_bot.quality import Candle

    path = tmp_path / "nova-equal-tp.sqlite"
    assert create_nova_entry(path, sample(), D("3750"))
    candle = Candle(
        opened_at=datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3750"), high=D("3750.21"), low=D("3749.95"), close=D("3750.10"),
    )
    process_nova_candle_with_notifications(path, "GOLD_FUTURES", candle)
    trade = list_trades(path)[0]
    expected = D("0.20") / D("0.15")
    assert trade["status"] == "TP3_COMPLETE"
    assert abs(D(trade["realized_r"]) - expected) < D("1e-25")
    assert abs(nova_campaign_report(path)["net_r"] - expected) < D("1e-25")
