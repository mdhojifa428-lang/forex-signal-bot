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
        "time_exits": 0,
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



def test_performance_report_uses_only_closed_trades_and_groups_by_symbol(tmp_path):
    from dataclasses import replace
    from datetime import timedelta
    from forex_signal_bot.paper import performance_report

    path = tmp_path / "paper.sqlite"
    first = signal()
    second_time = first.candle_time + timedelta(days=1)
    second = replace(first, symbol="GBPUSD", generated_at=second_time, candle_time=second_time)
    assert register_signal(path, first)
    assert register_signal(path, second)

    # EURUSD reaches all three targets for +2R.
    process_candle(path, "EURUSD", Candle(
        opened_at=first.candle_time + timedelta(minutes=5),
        open=D("1.1"), high=D("1.14"), low=D("1.10"), close=D("1.13"),
    ))
    # GBPUSD hits its stop for -1R.
    process_candle(path, "GBPUSD", Candle(
        opened_at=second.candle_time + timedelta(minutes=5),
        open=D("1.1"), high=D("1.11"), low=D("1.08"), close=D("1.09"),
    ))

    report = performance_report(path)
    overall = report["overall"]
    assert overall["closed"] == 2
    assert overall["wins"] == 1
    assert overall["losses"] == 1
    assert overall["win_rate_pct"] == D("50")
    assert overall["net_r"] == D("1")
    assert overall["profit_factor"] == D("2")
    assert overall["max_drawdown_r"] == D("1")
    assert report["by_symbol"]["EURUSD"]["net_r"] == D("2")
    assert report["by_symbol"]["GBPUSD"]["net_r"] == D("-1")
    assert report["open"] == 0


def test_performance_report_returns_empty_metrics_without_completed_trades(tmp_path):
    from forex_signal_bot.paper import performance_report

    report = performance_report(tmp_path / "empty.sqlite")
    assert report["overall"]["closed"] == 0
    assert report["overall"]["win_rate_pct"] is None
    assert report["overall"]["profit_factor"] is None
    assert report["by_symbol"] == {}



def test_paper_trade_exits_at_close_after_max_holding_bars(tmp_path):
    from forex_signal_bot.paper import performance_report

    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    first = Candle(
        opened_at=datetime(2025, 1, 1, 0, 1, tzinfo=timezone.utc),
        open=D("1.1"), high=D("1.105"), low=D("1.095"), close=D("1.105"),
    )
    second = Candle(
        opened_at=datetime(2025, 1, 1, 0, 2, tzinfo=timezone.utc),
        open=D("1.105"), high=D("1.106"), low=D("1.104"), close=D("1.105"),
    )
    assert process_candle(path, "EURUSD", first, max_holding_bars=2) == 1
    assert list_trades(path)[0]["status"] == "OPEN"
    assert process_candle(path, "EURUSD", second, max_holding_bars=2) == 1

    trade = list_trades(path)[0]
    assert trade["status"] == "TIME_EXIT"
    assert trade["bars_held"] == 2
    assert D(trade["realized_r"]) == D("0.5")
    report = performance_report(path)
    assert report["overall"]["closed"] == 1
    assert report["overall"]["net_r"] == D("0.5")
    assert report["open"] == 0


def test_paper_time_exit_rejects_non_positive_holding_limit(tmp_path):
    import pytest

    with pytest.raises(ValueError, match="max_holding_bars"):
        process_candle(tmp_path / "paper.sqlite", "EURUSD", bar(1, "1.10", "1.105"),
                       max_holding_bars=0)


def test_legacy_paper_database_migrates_bars_held_column(tmp_path):
    path = tmp_path / "legacy-bars.sqlite"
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
    initialize(path)
    columns = {row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(paper_trades)")}
    assert "bars_held" in columns



def test_time_exit_queues_outcome_notification(tmp_path):
    from forex_signal_bot.paper import (
        list_pending_outcome_notifications,
        process_candle_with_notifications,
    )

    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    candle = Candle(
        opened_at=datetime(2025, 1, 1, 0, 1, tzinfo=timezone.utc),
        open=D("1.1"), high=D("1.105"), low=D("1.095"), close=D("1.105"),
    )
    process_candle_with_notifications(path, "EURUSD", candle, max_holding_bars=1)
    pending = list_pending_outcome_notifications(path, "EURUSD")
    assert len(pending) == 1
    assert "TIME EXIT" in pending[0]["notification_text"]
    assert "+0.500 R" in pending[0]["notification_text"]

def test_buy_stop_gap_fills_at_bar_open(tmp_path):
    path = tmp_path / "paper.sqlite"
    register_signal(path, signal())
    gap = Candle(
        opened_at=datetime(2025, 1, 1, 0, 1, tzinfo=timezone.utc),
        open=D("1.08"), high=D("1.09"), low=D("1.07"), close=D("1.075"),
    )
    process_candle(path, "EURUSD", gap)
    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert D(trade["realized_r"]) == D("-2")


def test_sell_stop_gap_fills_at_bar_open(tmp_path):
    from dataclasses import replace

    path = tmp_path / "paper.sqlite"
    sell = replace(
        signal(), direction="SELL", stop_loss=D("1.11"),
        take_profits=(D("1.09"), D("1.08"), D("1.07")),
    )
    register_signal(path, sell)
    gap = Candle(
        opened_at=datetime(2025, 1, 1, 0, 1, tzinfo=timezone.utc),
        open=D("1.13"), high=D("1.14"), low=D("1.12"), close=D("1.135"),
    )
    process_candle(path, "EURUSD", gap)
    trade = list_trades(path)[0]
    assert trade["status"] == "STOPPED"
    assert D(trade["realized_r"]) == D("-3")



def test_equal_price_targets_realize_actual_price_r_for_buy_and_sell(tmp_path):
    from dataclasses import replace

    for direction in ("BUY", "SELL"):
        path = tmp_path / f"equal-target-{direction}.sqlite"
        base = signal()
        entry = D("3750")
        risk = D("0.15")
        target = D("3750.20") if direction == "BUY" else D("3749.80")
        stop = D("3749.85") if direction == "BUY" else D("3750.15")
        trade_signal = replace(
            base, symbol="GOLD_FUTURES", direction=direction,
            entry=entry, stop_loss=stop, risk_distance=risk,
            take_profits=(target, target, target),
        )
        assert register_signal(path, trade_signal)
        candle = Candle(
            opened_at=datetime(2025, 1, 1, 0, 5, tzinfo=timezone.utc),
            open=entry,
            high=D("3750.21") if direction == "BUY" else D("3750.05"),
            low=D("3749.95") if direction == "BUY" else D("3749.79"),
            close=entry,
        )
        process_candle(path, "GOLD_FUTURES", candle)
        trade = list_trades(path)[0]
        expected = D("0.20") / D("0.15")
        assert trade["status"] == "TP3_COMPLETE"
        assert abs(D(trade["realized_r"]) - expected) < D("1e-25")


def test_equal_target_progress_notification_uses_actual_target_r(tmp_path):
    from dataclasses import replace
    from forex_signal_bot.paper import (
        list_pending_outcome_notifications, process_candle_with_notifications,
    )

    base = signal()
    trade_signal = replace(
        base, symbol="GOLD_FUTURES", entry=D("3750"),
        stop_loss=D("3749.85"), risk_distance=D("0.15"),
        take_profits=(D("3750.20"),) * 3,
    )
    path = tmp_path / "equal-target-notifications.sqlite"
    assert register_signal(path, trade_signal)
    candle = Candle(
        opened_at=datetime(2025, 1, 1, 0, 5, tzinfo=timezone.utc),
        open=D("3750"), high=D("3750.21"), low=D("3749.95"), close=D("3750.10"),
    )
    process_candle_with_notifications(path, "GOLD_FUTURES", candle)
    notices = list_pending_outcome_notifications(path, "GOLD_FUTURES")
    tp2 = next(item for item in notices if "TP2 reached" in item["notification_text"])
    assert "+0.889 R" in tp2["notification_text"]
