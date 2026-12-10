import pytest

from forex_signal_bot import monitor


def test_monitor_rejects_poll_interval_below_provider_limit(tmp_path):
    with pytest.raises(ValueError, match="poll interval"):
        monitor.run_monitor(
            poll_seconds=30,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
        )


def test_monitor_rejects_unsupported_timeframe(tmp_path):
    with pytest.raises(ValueError, match="timeframe"):
        monitor.run_monitor(
            poll_seconds=60,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
            timeframe="1h",
        )


def test_monitor_rejects_invalid_gold_grid_point_size(tmp_path):
    from decimal import Decimal

    with pytest.raises(ValueError, match="gold_grid_point_size"):
        monitor.run_monitor(
            poll_seconds=60,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
            gold_grid_point_size=Decimal("0"),
        )


def test_gold_grid_start_failure_logs_cause_and_preserves_results(tmp_path, monkeypatch, caplog):
    from datetime import datetime, timezone
    from decimal import Decimal

    messages = []
    monkeypatch.setattr(
        monitor, "get_updates",
        lambda token, offset=None: [{
            "update_id": 7,
            "callback_query": {
                "id": "callback-1",
                "data": "gold_grid_start",
                "message": {"chat": {"id": "123"}},
            },
        }],
    )
    monkeypatch.setattr(monitor, "market_is_open", lambda symbol, now: True)

    def fail_fetch(*args, **kwargs):
        raise ValueError("test provider diagnostic")

    monkeypatch.setattr(monitor, "fetch_candles", fail_fetch)
    monkeypatch.setattr(
        monitor, "send_message",
        lambda token, chat_id, message, **kwargs: messages.append(message),
    )

    next_offset = monitor._poll_gold_grid_controls(
        token="token",
        allowed_chat_id="123",
        db_path=str(tmp_path / "grid.sqlite"),
        offset=None,
        timeframe="15m",
        point_size=Decimal("0.01"),
    )

    assert next_offset == 8
    assert "test provider diagnostic" in caplog.text
    assert "ValueError" in messages[0]
    assert "Previous results are preserved" in messages[0]


def test_gold_grid_poll_network_failure_keeps_offset_and_does_not_send_false_start_notice(
    tmp_path, monkeypatch, caplog
):
    from decimal import Decimal

    messages = []

    def fail_poll(*args, **kwargs):
        raise monitor.TelegramError("temporary network failure")

    monkeypatch.setattr(monitor, "get_updates", fail_poll)
    monkeypatch.setattr(
        monitor, "send_message",
        lambda token, chat_id, message, **kwargs: messages.append(message),
    )

    next_offset = monitor._poll_gold_grid_controls(
        token="token",
        allowed_chat_id="123",
        db_path=str(tmp_path / "grid.sqlite"),
        offset=42,
        timeframe="15m",
        point_size=Decimal("0.01"),
    )

    assert next_offset == 42
    assert messages == []
    assert "polling temporarily unavailable" in caplog.text
    assert "campaign state is unchanged" in caplog.text
