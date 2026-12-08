from datetime import date, datetime, timezone
import sqlite3

from forex_signal_bot.paper import daily_realized_result, daily_report, initialize
from decimal import Decimal as D

from forex_signal_bot import monitor


def test_daily_loss_guard_blocks_at_configured_limit(monkeypatch):
    monkeypatch.setattr(monitor, "daily_realized_result", lambda path, day=None: D("-3.0"))
    monkeypatch.setattr(monitor, "list_trades", lambda path, status=None: [])
    reason = monitor._risk_guard_reason(
        "unused.sqlite", max_daily_loss_r=D("3.0"), max_concurrent_signals=3,
    )
    assert "daily realized result" in reason


def test_concurrent_signal_guard_blocks_at_limit(monkeypatch):
    monkeypatch.setattr(monitor, "daily_realized_result", lambda path, day=None: D("0"))
    monkeypatch.setattr(monitor, "list_trades",
                        lambda path, status=None: [{"id": 1}, {"id": 2}, {"id": 3}])
    reason = monitor._risk_guard_reason(
        "unused.sqlite", max_daily_loss_r=D("3.0"), max_concurrent_signals=3,
    )
    assert "concurrent limit 3" in reason


def test_risk_guard_allows_signal_when_below_limits(monkeypatch):
    monkeypatch.setattr(monitor, "daily_realized_result", lambda path, day=None: D("-1.0"))
    monkeypatch.setattr(monitor, "list_trades", lambda path, status=None: [{"id": 1}])
    assert monitor._risk_guard_reason(
        "unused.sqlite", max_daily_loss_r=D("3.0"), max_concurrent_signals=3,
    ) is None


def test_daily_telegram_report_sends_once_after_bangladesh_cutoff(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(monitor, "daily_report", lambda path, day: {
        "day": day.isoformat(), "total": 2, "open": 1, "tp1_reached": 1,
        "tp2_reached": 0, "tp3_complete": 0, "stopped": 1, "time_exits": 0,
        "pending_notifications": 0, "realized_r": D("-0.333"),
    })
    monkeypatch.setattr(monitor, "send_message",
                        lambda token, chat, message: sent.append(message))
    fixed = datetime(2026, 12, 8, 15, 5, tzinfo=timezone.utc)  # 21:05 BDT

    first = monitor._maybe_send_daily_report(
        db_path=str(tmp_path / "paper.sqlite"), telegram_token="token",
        telegram_chat_id="chat", report_time="21:00", now=fixed,
    )
    second = monitor._maybe_send_daily_report(
        db_path=str(tmp_path / "paper.sqlite"), telegram_token="token",
        telegram_chat_id="chat", report_time="21:00", now=fixed,
    )

    assert first is True
    assert second is False
    assert len(sent) == 1
    assert "DAILY PAPER REPORT" in sent[0]
    assert "not live account profit or loss" in sent[0]


def test_daily_telegram_report_waits_until_cutoff(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "daily_report",
                        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("too early")))
    fixed = datetime(2026, 12, 8, 14, 59, tzinfo=timezone.utc)  # 20:59 BDT
    assert monitor._maybe_send_daily_report(
        db_path=str(tmp_path / "paper.sqlite"), telegram_token="",
        telegram_chat_id="", report_time="21:00", now=fixed,
    ) is False



def test_daily_report_uses_bangladesh_calendar_day_boundaries(tmp_path):
    db_path = tmp_path / "paper.sqlite"
    initialize(db_path)
    with sqlite3.connect(db_path) as db:
        rows = [
            ("before", "2026-12-07T17:59:59+00:00"),
            ("start", "2026-12-07T18:00:00+00:00"),
            ("inside", "2026-12-08T17:59:59+00:00"),
            ("after", "2026-12-08T18:00:00+00:00"),
        ]
        for key, stamp in rows:
            db.execute(
                """INSERT INTO paper_trades
                (signal_key,symbol,direction,entry,stop_loss,tp1,tp2,tp3,
                 created_at,notification_status,notification_text,last_candle)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (key, "EURUSD", "BUY", "1.1", "1.0", "1.2", "1.3", "1.4",
                 stamp, "SENT", "", stamp),
            )

    report = daily_report(db_path, day=date(2026, 12, 8))
    assert report["total"] == 2



def test_daily_realized_result_uses_bdt_close_time_boundaries(tmp_path):
    db_path = tmp_path / "paper.sqlite"
    initialize(db_path)
    with sqlite3.connect(db_path) as db:
        rows = [
            ("before", "2026-12-07T17:59:59+00:00", "-9.0"),
            ("start", "2026-12-07T18:00:00+00:00", "-1.25"),
            ("inside", "2026-12-08T17:59:59+00:00", "-0.75"),
            ("after", "2026-12-08T18:00:00+00:00", "-8.0"),
        ]
        for key, stamp, result in rows:
            db.execute(
                """INSERT INTO paper_trades
                (signal_key,symbol,direction,entry,stop_loss,tp1,tp2,tp3,
                 created_at,closed_at,realized_r,status,last_candle)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (key, "EURUSD", "BUY", "1.1", "1.0", "1.2", "1.3", "1.4",
                 stamp, stamp, result, "STOPPED", stamp),
            )

    assert daily_realized_result(db_path, day=date(2026, 12, 8)) == D("-2.0")
