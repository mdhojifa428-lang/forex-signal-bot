from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.practice_lab import (
    TRIAL_DAYS, _update_trade, ensure_practice_candidates,
    practice_report, process_practice_lab,
)
from forex_signal_bot.quality import Candle


def make_candles(now):
    rows = []
    price = D("1.1000")
    start = now - timedelta(minutes=5 * 74)
    for index in range(75):
        price += D("0.0001")
        rows.append(Candle(
            opened_at=start + timedelta(minutes=5 * index),
            open=price - D("0.00002"),
            high=price + D("0.00010"),
            low=price - D("0.00010"),
            close=price,
        ))
    last = rows[-1]
    rows[-1] = Candle(
        last.opened_at, last.open, last.close + D("0.002"),
        last.low, last.close + D("0.002"),
    )
    return rows


def test_ai02_creates_labeled_bounded_practice_candidates(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    candles = make_candles(now)
    created = ensure_practice_candidates(
        db, "EURUSD", "5m", candles, now=now
    )
    assert len(created) == 3
    assert {item["breakout_period"] for item in created} == {10, 20, 30}
    assert all(item["status"] == "PRACTICE" for item in created)
    assert all(item["label"].startswith("Practice Strategy") for item in created)
    for item in created:
        start = datetime.fromisoformat(item["created_at"])
        expiry = datetime.fromisoformat(item["expires_at"])
        assert expiry - start == timedelta(days=TRIAL_DAYS)


def test_ai02_does_not_duplicate_active_candidate_batch(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    candles = make_candles(now)
    first = ensure_practice_candidates(db, "EURUSD", "5m", candles, now=now)
    second = ensure_practice_candidates(db, "EURUSD", "5m", candles, now=now)
    assert len(first) == 3
    assert second == []


def test_14_day_expiry_completes_candidates_and_report_is_available(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    candles = make_candles(now)
    process_practice_lab(db, "EURUSD", "5m", candles, now=now)
    expired_at = now + timedelta(days=TRIAL_DAYS, seconds=1)
    reports = process_practice_lab(
        db, "EURUSD", "5m", candles, now=expired_at
    )
    assert len(reports) == 3
    assert all("14-DAY PRACTICE REPORT" in item for item in reports)
    assert all("insufficient sample" in item.lower() for item in reports)
    result = practice_report(db)
    assert len(result["candidates"]) == 3
    assert {item["status"] for item in result["candidates"]} == {"COMPLETED"}


def test_stop_wins_ambiguous_same_candle_practice_trade(tmp_path):
    import sqlite3
    from forex_signal_bot.practice_lab import initialize_lab

    db = tmp_path / "practice.sqlite"
    initialize_lab(db)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO practice_candidates "
            "(candidate_key,symbol,timeframe,breakout_period,label,rationale,"
            "market_regime,created_at,expires_at) VALUES "
            "('k','EURUSD','5m',20,'Practice Strategy','test','UPTREND',?,?)",
            (datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()),
        )
        connection.execute(
            "INSERT INTO practice_trades "
            "(signal_key,candidate_id,symbol,direction,entry,stop_loss,tp1,tp2,tp3,signal_time) "
            "VALUES ('trade',1,'EURUSD','BUY','1.100','1.090','1.110','1.120','1.130',?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
        trade = connection.execute("SELECT * FROM practice_trades").fetchone()
    from types import SimpleNamespace
    candle = SimpleNamespace(
        low=D("1.080"), high=D("1.140"),
        opened_at=datetime.now(timezone.utc),
    )
    with sqlite3.connect(db) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM practice_trades").fetchone()
        _update_trade(connection, row, candle)
        updated = connection.execute("SELECT * FROM practice_trades").fetchone()
    assert updated["status"] == "STOPPED"
    assert D(updated["realized_r"]) == D("-1")
