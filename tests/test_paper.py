import sqlite3
from datetime import datetime, timezone
from decimal import Decimal as D

from forex_signal_bot.paper import (
    initialize,
    list_pending_notifications,
    list_trades,
    mark_notification_sent,
    process_candle,
    register_signal,
)
from forex_signal_bot.quality import Candle
from forex_signal_bot.strategy import Signal


def signal():
    return Signal(
        symbol="EURUSD", direction="BUY", entry=D("1.1"),
        stop_loss=D("1.09"), take_profits=(D("1.11"), D("1.12"), D("1.13")),
        risk_distance=D("0.01"), score=70, reasons=("test",),
        generated_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        candle_time=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )


def bar(minute, low, high):
    return Candle(
        opened_at=datetime(2025, 1, 1, 0, minute, tzinfo=timezone.utc),
        open=D("1.1"), high=D(str(high)), low=D(str(low)),
        close=D("1.1"),
    )


def test_duplicate_signal_is_not_registered_twice(tmp_path):
    path = tmp_path / "paper.sqlite"
    assert register_signal(path, signal()) is True
    assert register_signal(path, signal()) is False
    assert len(list_trades(path)) == 1


def test_new_signal_notification_is_queued_until_marked_sent(tmp_path):
    path = tmp_path / "paper.sqlite"
    assert register_signal(path, signal(), notification_text="BUY EURUSD")
    pending = list_pending_notifications(path, "EURUSD")
    assert len(pending) == 1
    assert pending[0]["notification_text"] == "BUY EURUSD"

    assert mark_notification_sent(path, pending[0]["id"]) is True
    assert mark_notification_sent(path, pending[0]["id"]) is False
    assert list_pending_notifications(path, "EURUSD") == []


def test_legacy_database_migration_does_not_requeue_old_trades(tmp_path):
    path = tmp_path / "legacy.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE paper_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_key TEXT NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry TEXT NOT NULL,
                stop_loss TEXT NOT NULL,
                tp1 TEXT NOT NULL,
                tp2 TEXT NOT NULL,
                tp3 TEXT NOT NULL,
                hit_level INTEGER NOT NULL DEFAULT 0,
                realized_r TEXT NOT NULL DEFAULT '0',
                status TEXT NOT NULL DEFAULT 'OPEN',
                last_candle TEXT,
                created_at TEXT NOT NULL
            )
        """)
        db.execute("""
            INSERT INTO paper_trades
            (signal_key,symbol,direction,entry,stop_loss,tp1,tp2,tp3,created_at)
            VALUES ('old','EURUSD','BUY','1.1','1.0','1.2','1.3','1.4','2025-01-01')
        """)

    initialize(path)

    assert list_pending_notifications(path, "EURUSD") == []
    trade = list_trades(path)[0]
    assert trade["notification_status"] == "SENT"


def test_stop_loss_is_conservative_when_same_bar_hits_tp(tmp_path):
    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    process_candle(path, "EURUSD", bar(1, "1.08", "1.12"))
    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert D(trade["realized_r"]) == D("-1")


def test_partial_target_then_stop_records_partial_r(tmp_path):
    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    process_candle(path, "EURUSD", bar(1, "1.10", "1.115"))
    process_candle(path, "EURUSD", bar(2, "1.08", "1.105"))
    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert abs(D(trade["realized_r"]) - D("-0.3333333333333333333333333333")) < D("1e-25")


def test_all_targets_complete_trade(tmp_path):
    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    process_candle(path, "EURUSD", bar(1, "1.10", "1.14"))
    trade = list_trades(path)[0]
    assert trade["status"] == "TP3_COMPLETE"
    assert D(trade["realized_r"]) == D("2")


def test_daily_report_summarizes_only_selected_utc_entry_date(tmp_path):
    from datetime import date
    from forex_signal_bot.paper import daily_report

    path = tmp_path / "paper.sqlite"
    assert register_signal(path, signal(), notification_text="BUY EURUSD")
    report = daily_report(path, day=date(2025, 1, 1))
    assert report == {
        "day": "2025-01-01",
        "total": 1,
        "open": 1,
        "tp3_complete": 0,
        "stopped": 0,
        "tp1_reached": 0,
        "tp2_reached": 0,
        "pending_notifications": 1,
        "realized_r": D("0"),
    }
    assert daily_report(path, day=date(2025, 1, 2))["total"] == 0


def test_daily_report_includes_partial_realized_r(tmp_path):
    from datetime import date
    from forex_signal_bot.paper import daily_report

    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    process_candle(path, "EURUSD", bar(1, "1.10", "1.115"))
    process_candle(path, "EURUSD", bar(2, "1.08", "1.105"))
    report = daily_report(path, day=date(2025, 1, 1))
    assert report["stopped"] == 1
    assert report["tp1_reached"] == 1
    assert report["tp2_reached"] == 0
    assert report["realized_r"] < 0


def test_daily_report_counts_each_partial_target_once(tmp_path):
    from datetime import date
    from forex_signal_bot.paper import daily_report

    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    process_candle(path, "EURUSD", bar(1, "1.10", "1.125"))
    report = daily_report(path, day=date(2025, 1, 1))
    assert report["tp1_reached"] == 1
    assert report["tp2_reached"] == 1
    assert report["tp3_complete"] == 0


def test_signal_candle_is_not_replayed_into_new_paper_trade(tmp_path):
    path = tmp_path / "paper.sqlite"
    sig = signal()
    assert register_signal(path, sig)

    # The signal is generated at this candle's close. Its earlier high/low
    # must not be counted as movement after entry on the next polling cycle.
    same_candle = Candle(
        opened_at=sig.candle_time,
        open=D("1.1"), high=D("1.14"), low=D("1.08"), close=D("1.1"),
    )
    assert process_candle(path, "EURUSD", same_candle) == 0

    trade = list_trades(path)[0]
    assert trade["status"] == "OPEN"
    assert trade["hit_level"] == 0
    assert D(trade["realized_r"]) == D("0")
    assert trade["last_candle"] == sig.candle_time.isoformat()

    # A later candle is eligible to update the paper trade.
    later = bar(1, "1.10", "1.115")
    assert process_candle(path, "EURUSD", later) == 1
    trade = list_trades(path)[0]
    assert trade["hit_level"] == 1
