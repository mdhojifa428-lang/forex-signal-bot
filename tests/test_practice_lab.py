from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.practice_lab import (
    TRIAL_DAYS, _update_trade, ensure_practice_candidates,
    list_pending_practice_alerts, list_pending_practice_reports,
    mark_practice_alert_sent, mark_practice_report_sent,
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
    return rows


def make_daily_history(now):
    rows = []
    price = D("1.0800")
    start = now - timedelta(days=740)
    for index in range(740):
        # Deterministic, valid daily OHLC series with changing volatility.
        step = D("0.00025") if (index // 45) % 2 == 0 else D("-0.00012")
        previous = price
        price += step
        rows.append(Candle(
            opened_at=start + timedelta(days=index),
            open=previous, high=max(previous, price) + D("0.0010"),
            low=min(previous, price) - D("0.0010"), close=price,
        ))
    return rows


def test_ai02_creates_labeled_bounded_practice_candidates(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    created = ensure_practice_candidates(db, "EURUSD", "5m", make_candles(now), now=now, historical_candles=make_daily_history(now))
    assert len(created) == 3
    assert len({item["breakout_period"] for item in created}) == 3
    assert {item["breakout_period"] for item in created} <= {10, 20, 30, 40, 50}
    assert all(item["status"] == "PRACTICE" for item in created)
    assert all(item["label"].startswith("Practice Strategy") for item in created)
    alerts = list_pending_practice_alerts(db, "EURUSD")
    assert len(alerts) == 3
    assert all("PRACTICE STRATEGY" in item["notification_text"] for item in alerts)
    assert mark_practice_alert_sent(db, alerts[0]["id"])
    assert len(list_pending_practice_alerts(db, "EURUSD")) == 2
    for item in created:
        assert datetime.fromisoformat(item["expires_at"]) - datetime.fromisoformat(item["created_at"]) == timedelta(days=TRIAL_DAYS)


def test_ai02_does_not_duplicate_active_candidate_batch(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    candles = make_candles(now)
    assert len(ensure_practice_candidates(db, "EURUSD", "5m", candles, now=now, historical_candles=make_daily_history(now))) == 3
    assert ensure_practice_candidates(db, "EURUSD", "5m", candles, now=now) == []


def test_14_day_expiry_completes_candidates_and_report_is_available(tmp_path):
    db = tmp_path / "practice.sqlite"
    now = datetime.now(timezone.utc)
    candles = make_candles(now)
    process_practice_lab(db, "EURUSD", "5m", candles, now=now,
                         historical_candles=make_daily_history(now))
    reports = process_practice_lab(
        db, "EURUSD", "5m", candles, now=now + timedelta(days=TRIAL_DAYS, seconds=1),
        historical_candles=make_daily_history(now)
    )
    assert len(reports) == 3
    assert all("14-DAY PRACTICE REPORT" in item for item in reports)
    assert all("insufficient sample" in item.lower() for item in reports)
    result = practice_report(db)
    assert len(result["candidates"]) == 3
    assert {item["status"] for item in result["candidates"]} == {"COMPLETED"}
    pending = list_pending_practice_reports(db, "EURUSD")
    assert len(pending) == 3
    assert mark_practice_report_sent(db, pending[0]["id"])
    assert not mark_practice_report_sent(db, pending[0]["id"])
    assert len(list_pending_practice_reports(db, "EURUSD")) == 2


def test_stop_wins_ambiguous_same_candle_practice_trade(tmp_path):
    import sqlite3
    from types import SimpleNamespace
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
    candle = SimpleNamespace(
        open=D("1.080"), low=D("1.070"), high=D("1.140"), close=D("1.100"),
        opened_at=datetime.now(timezone.utc),
    )
    with sqlite3.connect(db) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM practice_trades").fetchone()
        _update_trade(connection, row, candle)
        updated = connection.execute("SELECT * FROM practice_trades").fetchone()
    assert updated["status"] == "STOPPED"
    assert D(updated["realized_r"]) == D("-2")

def test_practice_report_calculates_win_rate_net_average_and_profit_factor(tmp_path):
    import sqlite3
    from forex_signal_bot.practice_lab import initialize_lab

    db = tmp_path / "practice.sqlite"
    initialize_lab(db)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO practice_candidates "
            "(candidate_key,symbol,timeframe,breakout_period,label,rationale,"
            "market_regime,created_at,expires_at,status) VALUES "
            "('metrics','EURUSD','5m',20,'Practice Strategy','test','UPTREND',?,?, 'COMPLETED')",
            (datetime.now(timezone.utc).isoformat(),
             (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()),
        )
        for index, result in enumerate(("1.0", "-0.5")):
            connection.execute(
                "INSERT INTO practice_trades "
                "(signal_key,candidate_id,symbol,direction,entry,stop_loss,tp1,tp2,tp3,"
                "realized_r,status,signal_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (f"metric-{index}", 1, "EURUSD", "BUY", "1.1", "1.0",
                 "1.2", "1.3", "1.4", result, "STOPPED",
                 datetime.now(timezone.utc).isoformat()),
            )
    item = practice_report(db)["candidates"][0]
    assert item["wins"] == 1
    assert item["losses"] == 1
    assert item["win_rate_pct"] == D("50")
    assert item["net_r"] == D("0.5")
    assert item["average_r"] == D("0.25")
    assert item["profit_factor"] == D("2")
