from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.gold_grid import campaign_report, list_pending_notifications, process_candle, start_campaign
from forex_signal_bot.quality import Candle


def bar(minute, *, open="3000", high="3000", low="3000", close="3000"):
    return Candle(
        opened_at=datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=minute),
        open=D(open), high=D(high), low=D(low), close=D(close),
    )


def test_grid_places_two_sides_then_buy_oco_and_tp(tmp_path):
    db = tmp_path / "grid.sqlite"
    assert process_candle(db, bar(0))["opened"] == 0  # arm first grid at close
    assert process_candle(db, bar(1, high="3000.11", low="3000.02"))["opened"] == 1
    # 10 points * 0.01 = 0.10; BUY entry 3000.10, TP 3000.20, SL 3000.05.
    assert process_candle(db, bar(2, high="3000.21", low="3000.08"))["closed"] == 1
    report = campaign_report(db)
    assert report["entries"] == 1
    assert report["wins"] == 1
    assert report["losses"] == 0
    assert report["net_points"] == D("10")
    assert report["open"] == 0


def test_grid_sell_stop_loss_is_counted(tmp_path):
    db = tmp_path / "grid.sqlite"
    process_candle(db, bar(0))
    assert process_candle(db, bar(1, low="2999.89", high="2999.98"))["opened"] == 1
    assert process_candle(db, bar(2, high="2999.96", low="2999.80"))["closed"] == 1
    report = campaign_report(db)
    assert report["losses"] == 1
    assert report["net_points"] == D("-5")


def test_both_pending_sides_in_one_ohlc_bar_are_skipped(tmp_path):
    db = tmp_path / "grid.sqlite"
    process_candle(db, bar(0))
    result = process_candle(db, bar(1, high="3000.11", low="2999.89"))
    assert result["ambiguous"] == 1
    report = campaign_report(db)
    assert report["entries"] == 0
    assert report["ambiguous_bars"] == 1


def test_close_bar_does_not_reenter_until_next_candle(tmp_path):
    db = tmp_path / "grid.sqlite"
    process_candle(db, bar(0))
    process_candle(db, bar(1, high="3000.11", low="3000.02"))
    result = process_candle(db, bar(2, high="3000.21", low="3000.08"))
    assert result["closed"] == 1
    assert result["opened"] == 0


def test_duplicate_candle_is_idempotent(tmp_path):
    db = tmp_path / "grid.sqlite"
    candle = bar(0)
    process_candle(db, candle)
    result = process_candle(db, candle)
    assert result["duplicate"] is True
    assert campaign_report(db)["entries"] == 0


def test_point_size_cannot_change_mid_campaign(tmp_path):
    db = tmp_path / "grid.sqlite"
    process_candle(db, bar(0), point_size=D("0.01"))
    try:
        process_candle(db, bar(1), point_size=D("0.001"))
    except ValueError as exc:
        assert "point_size differs" in str(exc)
    else:
        raise AssertionError("point-size change should require a fresh campaign DB")


def test_entry_and_close_notifications_are_queued(tmp_path):
    db = tmp_path / "grid-alerts.sqlite"
    process_candle(db, bar(0))
    process_candle(db, bar(1, high="3000.11", low="3000.02"))
    process_candle(db, bar(2, high="3000.21", low="3000.08"))
    messages = [item["message"] for item in list_pending_notifications(db)]
    assert any("GOLD GRID PAPER ENTRY 1/150" in message for message in messages)
    assert any("GOLD GRID PAPER — WIN" in message for message in messages)
    assert all("\\n" not in message for message in messages)
    assert all("\n" in message for message in messages)


def test_campaign_stops_after_150_filled_entries(tmp_path):
    db = tmp_path / "grid-150.sqlite"
    process_candle(db, bar(0))
    minute = 1
    for _ in range(150):
        process_candle(db, bar(minute, high="3000.11", low="3000.02"))
        minute += 1
        process_candle(db, bar(minute, high="3000.21", low="3000.08"))
        minute += 1
    report = campaign_report(db)
    assert report["entries"] == 150
    assert report["closed"] == 150
    assert report["wins"] == 150
    assert report["complete"] is True
    assert report["net_points"] == D("1500")
    process_candle(db, bar(minute, high="3000.11", low="3000.02"))
    assert campaign_report(db)["entries"] == 150
    messages = [item["message"] for item in list_pending_notifications(db)]
    assert any("150-ENTRY CAMPAIGN COMPLETE" in message for message in messages)



def test_start_button_resumes_existing_campaign_without_resetting_results(tmp_path):
    from forex_signal_bot.gold_grid import campaign_is_active, start_campaign

    db = tmp_path / "grid-resume.sqlite"
    process_candle(db, bar(0))
    process_candle(db, bar(1, high="3000.11", low="3000.02"))
    process_candle(db, bar(2, high="3000.21", low="3000.08"))
    before = campaign_report(db)
    assert before["entries"] == 1
    assert before["active"] is False

    result = start_campaign(db)
    after = campaign_report(db)
    assert result == {"started": True, "entries": 1, "complete": False}
    assert campaign_is_active(db) is True
    assert after["entries"] == 1
    assert after["wins"] == before["wins"]
    assert after["net_points"] == before["net_points"]
    assert after["active"] is True


def test_start_button_refuses_completed_campaign(tmp_path):
    from forex_signal_bot.gold_grid import start_campaign

    db = tmp_path / "grid-complete.sqlite"
    process_candle(db, bar(0))
    minute = 1
    for _ in range(150):
        process_candle(db, bar(minute, high="3000.11", low="3000.02"))
        minute += 1
        process_candle(db, bar(minute, high="3000.21", low="3000.08"))
        minute += 1
    assert start_campaign(db) == {"started": False, "entries": 150, "complete": True}


def test_start_campaign_opens_immediate_market_entry_and_preserves_previous_results(tmp_path):
    db = tmp_path / "grid-immediate.sqlite"
    process_candle(db, bar(0))
    process_candle(db, bar(1, high="3000.11", low="3000.02"))
    process_candle(db, bar(2, high="3000.21", low="3000.08"))
    before = campaign_report(db)
    assert before["entries"] == 1
    assert before["wins"] == 1

    result = start_campaign(db, bar(3, open="3000.00", close="3000.05"))
    after = campaign_report(db)
    assert result["entries"] == 2
    assert result["entry"]["entry_number"] == 2
    assert result["entry"]["direction"] == "BUY"
    assert result["entry"]["entry"] == "3000.05"
    assert after["entries"] == 2
    assert after["wins"] == 1
    assert after["open"] == 1
    assert after["active"] is True
    assert after["net_points"] == before["net_points"]
    assert after["trades"][-1]["result"] == "OPEN"


def test_start_campaign_uses_latest_candle_direction_for_sell(tmp_path):
    db = tmp_path / "grid-sell-start.sqlite"
    result = start_campaign(db, bar(10, open="3000.10", close="3000.00"))
    assert result["entry"]["direction"] == "SELL"
    assert result["entry"]["stop_loss"] == "3000.05"
    assert result["entry"]["take_profit"] == "2999.90"


def test_start_campaign_does_not_create_second_entry_when_one_is_open(tmp_path):
    db = tmp_path / "grid-already-open.sqlite"
    first = start_campaign(db, bar(1, open="3000.00", close="3000.05"))
    second = start_campaign(db, bar(2, open="3000.00", close="3000.10"))
    report = campaign_report(db)
    assert first["entries"] == 1
    assert second["already_open"] is True
    assert second["entry"]["entry_number"] == 1
    assert report["entries"] == 1
    assert report["open"] == 1
