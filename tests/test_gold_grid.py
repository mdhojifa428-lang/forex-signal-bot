from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.gold_grid import (
    campaign_is_active, campaign_report, list_pending_notifications,
    process_candle, start_campaign,
)
from forex_signal_bot.quality import Candle


def bar(minute, *, open="3000", high="3000", low="3000", close="3000"):
    return Candle(
        opened_at=datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc) + timedelta(minutes=minute),
        open=D(open), high=D(high), low=D(low), close=D(close),
    )


def test_start_opens_first_market_entry_in_latest_candle_direction(tmp_path):
    db = tmp_path / "grid.sqlite"
    result = start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    report = campaign_report(db)
    assert result["entry"]["direction"] == "BUY"
    assert result["entry"]["entry"] == "3000.05"
    assert result["entry"]["stop_loss"] == "3000.00"
    assert result["entry"]["take_profit"] == "3000.15"
    assert report["entries"] == 1
    assert report["open"] == 1
    assert report["active"] is True


def test_start_uses_sell_direction_for_bearish_candle(tmp_path):
    result = start_campaign(
        tmp_path / "grid-sell.sqlite",
        bar(0, open="3000.10", close="3000.00"),
    )
    assert result["entry"]["direction"] == "SELL"
    assert result["entry"]["stop_loss"] == "3000.05"
    assert result["entry"]["take_profit"] == "2999.90"


def test_closed_trade_immediately_opens_next_market_entry(tmp_path):
    db = tmp_path / "grid-reentry.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    result = process_candle(
        db, bar(1, open="3000.05", high="3000.16", low="3000.04", close="3000.10"),
    )
    report = campaign_report(db)
    assert result == {"opened": 1, "closed": 1, "ambiguous": 0, "duplicate": False}
    assert report["entries"] == 2
    assert report["closed"] == 1
    assert report["open"] == 1
    assert report["trades"][1]["direction"] == "BUY"
    assert report["trades"][1]["entry"] == "3000.10"
    assert report["trades"][1]["entry_time"] == bar(1).opened_at.isoformat()


def test_next_entry_follows_latest_bearish_candle(tmp_path):
    db = tmp_path / "grid-next-sell.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    process_candle(
        db, bar(1, open="3000.05", high="3000.16", low="3000.04", close="3000.00"),
    )
    report = campaign_report(db)
    assert report["entries"] == 2
    assert report["trades"][1]["direction"] == "SELL"
    assert report["trades"][1]["entry"] == "3000.00"
    assert report["trades"][1]["stop_loss"] == "3000.05"
    assert report["trades"][1]["take_profit"] == "2999.90"


def test_ambiguous_bar_is_skipped_without_closing_or_scoring_trade(tmp_path):
    db = tmp_path / "grid-ambiguous.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    result = process_candle(
        db, bar(1, open="3000.05", high="3000.16", low="2999.99", close="3000.10"),
    )
    report = campaign_report(db)
    assert result["ambiguous"] == 1
    assert result["closed"] == 0
    assert report["ambiguous_bars"] == 1
    assert report["losses"] == 0
    assert report["wins"] == 0
    assert report["net_points"] == D("0")
    assert report["entries"] == 1
    assert report["open"] == 1

    # A later unambiguous candle may close the still-open trade normally.
    next_result = process_candle(
        db, bar(2, open="3000.05", high="3000.16", low="3000.04", close="3000.10"),
    )
    report = campaign_report(db)
    assert next_result["closed"] == 1
    assert report["wins"] == 1
    assert report["entries"] == 2


def test_duplicate_candle_is_idempotent(tmp_path):
    db = tmp_path / "grid-duplicate.sqlite"
    candle = bar(0, open="3000.00", close="3000.05")
    start_campaign(db, candle)
    result = process_candle(db, candle)
    assert result["duplicate"] is True
    assert campaign_report(db)["entries"] == 1


def test_point_size_cannot_change_mid_campaign(tmp_path):
    db = tmp_path / "grid-point.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    try:
        process_candle(db, bar(1), point_size=D("0.001"))
    except ValueError as exc:
        assert "point_size differs" in str(exc)
    else:
        raise AssertionError("point-size change should require a fresh campaign DB")


def test_entry_and_close_notifications_are_queued(tmp_path):
    db = tmp_path / "grid-alerts.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    process_candle(
        db, bar(1, open="3000.05", high="3000.16", low="3000.04", close="3000.10"),
    )
    messages = [item["message"] for item in list_pending_notifications(db)]
    assert any("GOLD GRID PAPER ENTRY 1/150" in message for message in messages)
    assert any("GOLD GRID PAPER — WIN" in message for message in messages)
    assert any("GOLD GRID PAPER ENTRY 2/150" in message for message in messages)


def test_campaign_finishes_after_150_entries_and_closes(tmp_path):
    db = tmp_path / "grid-150.sqlite"
    start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    price = D("3000.05")
    for minute in range(1, 150):
        next_price = price + D("0.10")
        process_candle(
            db, bar(minute, open=str(price), high=str(next_price + D("0.01")),
                    low=str(price + D("0.01")), close=str(next_price)),
        )
        price = next_price
    # Entry 150 is now open; the following candle closes it and completes the campaign.
    next_price = price + D("0.10")
    result = process_candle(
        db, bar(150, open=str(price), high=str(next_price + D("0.01")),
                low=str(price + D("0.01")), close=str(next_price)),
    )
    report = campaign_report(db)
    assert result["closed"] == 1
    assert result["opened"] == 0
    assert report["entries"] == 150
    assert report["closed"] == 150
    assert report["wins"] == 150
    assert report["complete"] is True
    assert report["active"] is False
    assert report["net_points"] == D("1500")
    assert start_campaign(db, bar(151)) == {
        "started": False, "entries": 150, "complete": True,
    }


def test_start_resumes_existing_open_entry_without_resetting_results(tmp_path):
    db = tmp_path / "grid-resume.sqlite"
    first = start_campaign(db, bar(0, open="3000.00", close="3000.05"))
    second = start_campaign(db, bar(1, open="3000.00", close="3000.10"))
    report = campaign_report(db)
    assert first["entries"] == 1
    assert second["already_open"] is True
    assert second["entry"]["entry_number"] == 1
    assert report["entries"] == 1
    assert report["open"] == 1
    assert campaign_is_active(db) is True


def test_start_resumes_waiting_campaign_with_immediate_market_entry(tmp_path):
    db = tmp_path / "grid-waiting.sqlite"
    start_campaign(db)
    result = start_campaign(db, bar(3, open="3000.00", close="3000.05"))
    assert result["entries"] == 1
    assert result["entry"]["direction"] == "BUY"
    assert campaign_report(db)["open"] == 1
