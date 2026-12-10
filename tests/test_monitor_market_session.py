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
        poll_seconds=60,
        symbols=("GOLD_FUTURES",),
        paper_db_path=str(tmp_path / "paper.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
    )
    monitor.run_monitor(**kwargs)
    monitor.run_monitor(**kwargs)

    assert len(messages) == 1
    assert messages[0]["is_open"] is False
    assert messages[0]["group"] == "GOLD_FUTURES"


def test_stale_data_suppresses_gold_grid_processing(tmp_path, monkeypatch):
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    candle = Candle(
        opened_at=old, open=1.1, high=1.2, low=1.0, close=1.1,
    )
    calls = []
    monkeypatch.setattr(monitor, "market_is_open", lambda symbol, current: True)
    monkeypatch.setattr(monitor, "fetch_candles", lambda *args, **kwargs: [candle])
    monkeypatch.setattr(monitor, "_status_changed", lambda *args: False)
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)
    monkeypatch.setattr(monitor, "gold_grid_campaign_is_active", lambda path: True)
    monkeypatch.setattr(
        monitor, "process_gold_grid_candle",
        lambda *args, **kwargs: calls.append("processed"),
    )

    monitor.run_monitor(
        poll_seconds=60,
        symbols=("GOLD_FUTURES",),
        paper_db_path=str(tmp_path / "paper.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
    )

    assert calls == []
