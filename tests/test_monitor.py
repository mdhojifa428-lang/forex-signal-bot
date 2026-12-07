from datetime import datetime, timezone
from decimal import Decimal as D

from forex_signal_bot import monitor
from forex_signal_bot.paper import list_pending_notifications
from forex_signal_bot.quality import Candle
from forex_signal_bot.strategy import Signal


def make_signal():
    return Signal(
        symbol="EURUSD", direction="BUY", entry=D("1.1"),
        stop_loss=D("1.09"), take_profits=(D("1.11"), D("1.12"), D("1.13")),
        risk_distance=D("0.01"), score=70, reasons=("test",),
        generated_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        candle_time=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )


def test_failed_telegram_alert_is_retried_on_next_scan(tmp_path, monkeypatch):
    db_path = tmp_path / "paper.sqlite"
    candle = Candle(
        opened_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        open=D("1.1"), high=D("1.12"), low=D("1.08"), close=D("1.1"),
    )
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol: [candle])
    monkeypatch.setattr(monitor, "generate_signal", lambda *args, **kwargs: make_signal())

    attempts = []

    def flaky_send(token, chat_id, message, **kwargs):
        assert kwargs.get("parse_mode") == "HTML"
        attempts.append(message)
        if len(attempts) == 1:
            raise RuntimeError("temporary Telegram failure")

    monkeypatch.setattr(monitor, "send_message", flaky_send)

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",), telegram_token="token",
        telegram_chat_id="chat", paper_db_path=str(db_path), once=True,
    )
    assert len(list_pending_notifications(db_path, "EURUSD")) == 1

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",), telegram_token="token",
        telegram_chat_id="chat", paper_db_path=str(db_path), once=True,
    )

    assert len(attempts) == 2
    assert list_pending_notifications(db_path, "EURUSD") == []


def test_monitor_replays_all_available_candles_for_paper_journal(tmp_path, monkeypatch):
    candles = [
        Candle(
            opened_at=datetime(2025, 1, 1, hour, tzinfo=timezone.utc),
            open=D("1.1"), high=D("1.11"), low=D("1.09"), close=D("1.1"),
        )
        for hour in (0, 1, 2)
    ]
    processed = []
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol: candles)
    monkeypatch.setattr(monitor, "generate_signal", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        monitor, "process_candle_with_notifications",
        lambda path, symbol, candle: processed.append(candle.opened_at),
    )

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",), paper_db_path=str(tmp_path / "paper.sqlite"),
        once=True,
    )

    assert processed == [candle.opened_at for candle in candles]
