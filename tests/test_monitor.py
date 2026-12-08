from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot import monitor
from forex_signal_bot.paper import list_pending_notifications
from forex_signal_bot.quality import Candle
from forex_signal_bot.strategy import Signal


def make_signal(candle_time=None):
    stamp = candle_time or datetime(2025, 1, 1, tzinfo=timezone.utc)
    return Signal(
        symbol="EURUSD", direction="BUY", entry=D("1.1"),
        stop_loss=D("1.09"), take_profits=(D("1.11"), D("1.12"), D("1.13")),
        risk_distance=D("0.01"), score=70, reasons=("test",),
        generated_at=stamp, candle_time=stamp,
    )


def test_failed_telegram_alert_is_retried_on_next_scan(tmp_path, monkeypatch):
    db_path = tmp_path / "paper.sqlite"
    candle = Candle(
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        open=D("1.1"), high=D("1.12"), low=D("1.08"), close=D("1.1"),
    )
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol, **kwargs: [candle])
    monkeypatch.setattr(monitor, "generate_signal",
                        lambda *args, **kwargs: make_signal(candle.opened_at))
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)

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
        timeframe="15m",
    )
    assert len(list_pending_notifications(db_path, "EURUSD")) == 1

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",), telegram_token="token",
        telegram_chat_id="chat", paper_db_path=str(db_path), once=True,
        timeframe="15m",
    )

    assert len(attempts) == 2
    assert list_pending_notifications(db_path, "EURUSD") == []


def test_monitor_passes_selected_timeframe_to_provider_and_strategy(tmp_path, monkeypatch):
    candle = Candle(
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        open=D("1.1"), high=D("1.12"), low=D("1.08"), close=D("1.1"),
    )
    calls = {"providers": []}
    def fake_fetch(symbol, **kwargs):
        calls["providers"].append(kwargs)
        return [candle]
    monkeypatch.setattr(monitor, "fetch_candles", fake_fetch)
    monkeypatch.setattr(monitor, "generate_signal",
                        lambda *args, **kwargs: calls.update(strategy=kwargs) or None)
    monkeypatch.setattr(monitor, "process_candle_with_notifications", lambda *args, **kwargs: 0)
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",), paper_db_path=str(tmp_path / "paper.sqlite"),
        once=True, timeframe="15m",
    )

    assert calls["providers"][0]["interval"] == "15m"
    assert calls["providers"][1] == {"interval": "1d", "period": "2y"}
    assert calls["strategy"]["timeframe"] == "15m"


def test_monitor_rejects_unsupported_timeframe(tmp_path):
    import pytest
    with pytest.raises(ValueError, match="timeframe"):
        monitor.run_monitor(
            poll_seconds=60, symbols=("EURUSD",),
            paper_db_path=str(tmp_path / "paper.sqlite"), once=True, timeframe="1h",
        )


def test_monitor_replays_all_available_candles_for_paper_journal(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    candles = [
        Candle(
            opened_at=now - timedelta(minutes=3 - index),
            open=D("1.1"), high=D("1.11"), low=D("1.09"), close=D("1.1"),
        )
        for index in range(3)
    ]
    processed = []
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol, **kwargs: candles)
    monkeypatch.setattr(monitor, "generate_signal", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        monitor, "process_candle_with_notifications",
        lambda path, symbol, candle, **kwargs: processed.append(candle.opened_at),
    )

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",),
        paper_db_path=str(tmp_path / "paper.sqlite"), once=True,
    )

    assert processed == [candle.opened_at for candle in candles]

def test_stale_candles_do_not_update_paper_outcomes_or_generate_signals(tmp_path, monkeypatch):
    stale = Candle(
        opened_at=datetime.now(timezone.utc) - timedelta(hours=2),
        open=D("1.1"), high=D("1.12"), low=D("1.08"), close=D("1.1"),
    )
    processed = []
    generated = []
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol, **kwargs: [stale])
    monkeypatch.setattr(monitor, "process_candle_with_notifications",
                        lambda *args, **kwargs: processed.append(args[2]))
    monkeypatch.setattr(monitor, "generate_signal",
                        lambda *args, **kwargs: generated.append(True))
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)
    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",),
        paper_db_path=str(tmp_path / "paper.sqlite"), once=True,
    )
    assert processed == []
    assert generated == []


def test_invalid_candles_do_not_update_paper_journal_or_generate_signals(tmp_path, monkeypatch):
    bad = Candle(
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        open=D("1.1"), high=D("NaN"), low=D("1.0"), close=D("1.1"),
    )
    processed = []
    generated = []
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol, **kwargs: [bad])
    monkeypatch.setattr(monitor, "process_candle_with_notifications",
                        lambda *args, **kwargs: processed.append(args[2]))
    monkeypatch.setattr(monitor, "generate_signal",
                        lambda *args, **kwargs: generated.append(True))
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)
    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",),
        paper_db_path=str(tmp_path / "paper.sqlite"), once=True,
    )
    assert processed == []
    assert generated == []
