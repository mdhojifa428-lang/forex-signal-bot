from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from forex_signal_bot import monitor
from forex_signal_bot.quality import Candle


def make_candles():
    now = datetime.now(timezone.utc)
    return [
        Candle(
            opened_at=now - timedelta(minutes=2 - index),
            open=D("3000.00"), high=D("3000.05"),
            low=D("2999.95"), close=D("3000.01"),
        )
        for index in range(2)
    ]


def prepare_monitor(monkeypatch, candles):
    monkeypatch.setattr(monitor, "market_group", lambda symbol: "GOLD")
    monkeypatch.setattr(monitor, "market_is_open", lambda *args: True)
    monkeypatch.setattr(monitor, "_status_changed", lambda *args: False)
    monkeypatch.setattr(monitor, "_send_session_status", lambda **kwargs: None)
    monkeypatch.setattr(monitor, "fetch_candles", lambda symbol, **kwargs: candles)
    monkeypatch.setattr(monitor, "_deliver_gold_grid_notifications", lambda **kwargs: None)

    # These engines must never execute in Gold Grid-only mode.
    monkeypatch.setattr(monitor, "process_candle_with_notifications",
                        lambda *args, **kwargs: pytest.fail("Primary strategy executed"))
    monkeypatch.setattr(monitor, "generate_signal",
                        lambda *args, **kwargs: pytest.fail("Primary strategy generated a signal"))
    monkeypatch.setattr(monitor, "generate_nova_signal",
                        lambda *args, **kwargs: pytest.fail("NOVA strategy executed"))
    monkeypatch.setattr(monitor, "process_nova_candle_with_notifications",
                        lambda *args, **kwargs: pytest.fail("NOVA journal was updated"))
    monkeypatch.setattr(monitor, "process_practice_lab",
                        lambda *args, **kwargs: pytest.fail("AI Practice Lab executed"))


def test_gold_grid_only_mode_scans_gold_and_processes_only_grid(tmp_path, monkeypatch):
    candles = make_candles()
    prepare_monitor(monkeypatch, candles)
    fetched = []
    processed = []
    monkeypatch.setattr(monitor, "fetch_candles",
                        lambda symbol, **kwargs: fetched.append(symbol) or candles)
    monkeypatch.setattr(monitor, "gold_grid_campaign_is_active", lambda path: True)
    monkeypatch.setattr(
        monitor, "process_gold_grid_candle",
        lambda path, candle, **kwargs: processed.append(candle) or {
            "opened": 0, "closed": 0, "ambiguous": 0,
        },
    )

    monitor.run_monitor(
        poll_seconds=60,
        symbols=("EURUSD", "GBPUSD", "GOLD_FUTURES"),
        paper_db_path=str(tmp_path / "primary.sqlite"),
        nova_paper_db_path=str(tmp_path / "nova.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
        timeframe="15m",
    )

    assert fetched == ["GOLD_FUTURES"]
    assert processed == candles


def test_inactive_gold_grid_waits_without_running_any_other_strategy(tmp_path, monkeypatch):
    candles = make_candles()
    prepare_monitor(monkeypatch, candles)
    processed = []
    monkeypatch.setattr(monitor, "gold_grid_campaign_is_active", lambda path: False)
    monkeypatch.setattr(monitor, "process_gold_grid_candle",
                        lambda *args, **kwargs: processed.append(True))

    monitor.run_monitor(
        poll_seconds=60,
        symbols=("GOLD_FUTURES",),
        paper_db_path=str(tmp_path / "primary.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
        timeframe="15m",
    )

    assert processed == []


def test_non_gold_symbols_are_skipped_before_market_data_request(tmp_path, monkeypatch):
    requested = []
    monkeypatch.setattr(monitor, "fetch_candles",
                        lambda symbol, **kwargs: requested.append(symbol) or make_candles())

    monitor.run_monitor(
        poll_seconds=60,
        symbols=("EURUSD", "GBPUSD", "USDJPY"),
        paper_db_path=str(tmp_path / "primary.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
        timeframe="15m",
    )

    assert requested == []


def test_stale_gold_data_does_not_process_grid(tmp_path, monkeypatch):
    stale = [
        Candle(
            opened_at=datetime.now(timezone.utc) - timedelta(hours=2),
            open=D("3000.00"), high=D("3000.05"),
            low=D("2999.95"), close=D("3000.01"),
        )
    ]
    prepare_monitor(monkeypatch, stale)
    monkeypatch.setattr(monitor, "gold_grid_campaign_is_active", lambda path: True)
    processed = []
    monkeypatch.setattr(monitor, "process_gold_grid_candle",
                        lambda *args, **kwargs: processed.append(True))

    monitor.run_monitor(
        poll_seconds=60,
        symbols=("GOLD_FUTURES",),
        paper_db_path=str(tmp_path / "primary.sqlite"),
        gold_grid_db_path=str(tmp_path / "grid.sqlite"),
        once=True,
        timeframe="15m",
    )

    assert processed == []
