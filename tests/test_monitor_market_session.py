from datetime import datetime, timedelta, timezone

import pytest

from forex_signal_bot import monitor
from forex_signal_bot.quality import Candle


def test_closed_market_suppresses_fetch_and_notifies_only_on_transition(tmp_path, monkeypatch):
    messages = []
    monkeypatch.setattr(monitor, "market_is_open", lambda symbol, now: False)
    monkeypatch.setattr(
        monitor, "fetch_candles",
        lambda *args, **kwargs: pytest.fail("closed market must not fetch candles"),
    )
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: messages.append(kwargs))

    kwargs = dict(
        poll_seconds=60, symbols=("EURUSD",), paper_db_path=str(tmp_path / "paper.sqlite"),
        once=True,
    )
    monitor.run_monitor(**kwargs)
    monitor.run_monitor(**kwargs)

    assert len(messages) == 1
    assert messages[0]["is_open"] is False
    assert messages[0]["group"] == "FOREX"


def test_stale_data_suppresses_signal_generation(tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    old = now - timedelta(hours=2)
    candle = Candle(
        opened_at=old, open=1.1, high=1.2, low=1.0, close=1.1,
    )
    calls = []
    monkeypatch.setattr(monitor, "market_is_open", lambda symbol, current: True)
    monkeypatch.setattr(monitor, "fetch_candles", lambda *args, **kwargs: [candle])
    monkeypatch.setattr(monitor, "process_candle_with_notifications", lambda *args: 0)
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)
    monkeypatch.setattr(
        monitor, "generate_signal",
        lambda *args, **kwargs: calls.append("generated") or None,
    )

    monitor.run_monitor(
        poll_seconds=60, symbols=("EURUSD",),
        paper_db_path=str(tmp_path / "paper.sqlite"), once=True,
    )

    assert calls == []
