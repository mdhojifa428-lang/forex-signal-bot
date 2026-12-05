from datetime import datetime, timezone
from decimal import Decimal as D

from forex_signal_bot.paper import initialize, list_trades, process_candle, register_signal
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
