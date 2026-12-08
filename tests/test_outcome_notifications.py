from datetime import datetime, timezone
from decimal import Decimal as D

from forex_signal_bot.paper import (
    list_pending_outcome_notifications,
    mark_outcome_notification_sent,
    process_candle_with_notifications,
    register_signal,
)
from forex_signal_bot.quality import Candle
from forex_signal_bot.strategy import Signal


def make_signal():
    return Signal(
        symbol="EURUSD", direction="BUY", entry=D("1.1"),
        stop_loss=D("1.09"),
        take_profits=(D("1.11"), D("1.12"), D("1.13")),
        risk_distance=D("0.01"), score=70, reasons=("test",),
        generated_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        candle_time=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )


def candle(minute, low, high):
    return Candle(
        opened_at=datetime(2025, 1, 1, 0, minute, tzinfo=timezone.utc),
        open=D("1.1"), high=D(str(high)), low=D(str(low)), close=D("1.1"),
    )


def test_tp1_and_stop_loss_queue_profit_then_loss_alerts(tmp_path):
    db = tmp_path / "paper.sqlite"
    register_signal(db, make_signal())

    process_candle_with_notifications(db, "EURUSD", candle(1, "1.10", "1.115"))
    first = list_pending_outcome_notifications(db, "EURUSD")
    assert len(first) == 1
    assert "PROFIT UPDATE" in first[0]["notification_text"]
    assert "TP1 reached" in first[0]["notification_text"]

    process_candle_with_notifications(db, "EURUSD", candle(2, "1.08", "1.105"))
    pending = list_pending_outcome_notifications(db, "EURUSD")
    assert len(pending) == 2
    assert "LOSS / STOP LOSS" in pending[1]["notification_text"]
    assert "result: -0.333 R" in pending[1]["notification_text"]


def test_tp3_completion_queues_one_final_profit_alert(tmp_path):
    db = tmp_path / "paper.sqlite"
    register_signal(db, make_signal())

    process_candle_with_notifications(db, "EURUSD", candle(1, "1.10", "1.14"))
    pending = list_pending_outcome_notifications(db, "EURUSD")
    assert len(pending) == 3
    assert "TP1 reached" in pending[0]["notification_text"]
    assert "TP2 reached" in pending[1]["notification_text"]
    assert "TP3 completed" in pending[2]["notification_text"]
    assert "result: +2.000 R" in pending[2]["notification_text"]


def test_outcome_alert_is_marked_sent_once(tmp_path):
    db = tmp_path / "paper.sqlite"
    register_signal(db, make_signal())
    process_candle_with_notifications(db, "EURUSD", candle(1, "1.10", "1.115"))
    pending = list_pending_outcome_notifications(db, "EURUSD")
    assert mark_outcome_notification_sent(db, pending[0]["id"])
    assert not mark_outcome_notification_sent(db, pending[0]["id"])
    assert list_pending_outcome_notifications(db, "EURUSD") == []

def test_partial_target_notifications_report_each_cumulative_level_result(tmp_path):
    from forex_signal_bot.paper import (
        list_pending_outcome_notifications, process_candle_with_notifications,
    )

    path = tmp_path / "paper.sqlite"
    register_signal(path, make_signal())
    candle = Candle(
        opened_at=datetime(2025, 1, 1, 0, 1, tzinfo=timezone.utc),
        open=D("1.1"), high=D("1.14"), low=D("1.10"), close=D("1.13"),
    )
    process_candle_with_notifications(path, "EURUSD", candle)
    pending = list_pending_outcome_notifications(path, "EURUSD")
    assert len(pending) == 3
    assert "TP1 reached" in pending[0]["notification_text"]
    assert "result: +0.333 R" in pending[0]["notification_text"]
    assert "TP2 reached" in pending[1]["notification_text"]
    assert "result: +1.000 R" in pending[1]["notification_text"]
    assert "TP3 completed" in pending[2]["notification_text"]
    assert "result: +2.000 R" in pending[2]["notification_text"]
