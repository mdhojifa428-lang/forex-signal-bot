"""SQLite paper-trade journal and durable notification outbox."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from pathlib import Path

from .quality import Candle
from .strategy import Signal

D = Decimal


def _connect(path: str | Path):
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    return connection


def initialize(path: str | Path) -> None:
    with _connect(path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS outcome_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                notification_text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING'
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS paper_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_key TEXT NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry TEXT NOT NULL,
                stop_loss TEXT NOT NULL,
                initial_risk TEXT NOT NULL DEFAULT '',
                tp1 TEXT NOT NULL,
                tp2 TEXT NOT NULL,
                tp3 TEXT NOT NULL,
                hit_level INTEGER NOT NULL DEFAULT 0,
                bars_held INTEGER NOT NULL DEFAULT 0,
                realized_r TEXT NOT NULL DEFAULT '0',
                status TEXT NOT NULL DEFAULT 'OPEN',
                last_candle TEXT,
                closed_at TEXT,
                created_at TEXT NOT NULL,
                notification_status TEXT NOT NULL DEFAULT 'PENDING',
                notification_text TEXT NOT NULL DEFAULT ''
            )
        """)
        # Migrate journals created by earlier releases. Existing historical
        # trades are marked SENT so upgrading never broadcasts old signals.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(paper_trades)")}
        if "initial_risk" not in columns:
            db.execute("ALTER TABLE paper_trades ADD COLUMN initial_risk TEXT NOT NULL DEFAULT ''")
            for row in db.execute("SELECT id,entry,stop_loss FROM paper_trades").fetchall():
                db.execute(
                    "UPDATE paper_trades SET initial_risk=? WHERE id=?",
                    (str(abs(D(row["entry"]) - D(row["stop_loss"]))), row["id"]),
                )
        if "bars_held" not in columns:
            db.execute("ALTER TABLE paper_trades ADD COLUMN bars_held INTEGER NOT NULL DEFAULT 0")
        if "closed_at" not in columns:
            db.execute("ALTER TABLE paper_trades ADD COLUMN closed_at TEXT")
        if "notification_status" not in columns:
            db.execute(
                "ALTER TABLE paper_trades ADD COLUMN notification_status "
                "TEXT NOT NULL DEFAULT 'SENT'"
            )
        if "notification_text" not in columns:
            db.execute(
                "ALTER TABLE paper_trades ADD COLUMN notification_text "
                "TEXT NOT NULL DEFAULT ''"
            )


def register_signal(
    path: str | Path, signal: Signal, *, notification_text: str = ""
) -> bool:
    """Register a new signal once and queue its notification for delivery."""
    initialize(path)
    key = f"{signal.symbol}:{signal.direction}:{signal.candle_time.isoformat()}"
    with _connect(path) as db:
        cursor = db.execute("""
            INSERT OR IGNORE INTO paper_trades
            (signal_key,symbol,direction,entry,stop_loss,initial_risk,tp1,tp2,tp3,created_at,
             notification_status,notification_text,last_candle)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (key, signal.symbol, signal.direction, str(signal.entry),
              str(signal.stop_loss), str(signal.risk_distance), *(str(x) for x in signal.take_profits),
              signal.generated_at.isoformat(),
              'PENDING' if notification_text else 'SENT', notification_text,
              signal.candle_time.isoformat()))
        return cursor.rowcount == 1


def list_pending_notifications(path: str | Path, symbol: str) -> list[dict]:
    """Return queued notifications in creation order for one market symbol."""
    initialize(path)
    with _connect(path) as db:
        rows = db.execute("""
            SELECT id, signal_key, notification_text
            FROM paper_trades
            WHERE symbol=? AND notification_status='PENDING'
            ORDER BY id ASC
        """, (symbol.upper(),)).fetchall()
        return [dict(row) for row in rows]


def mark_notification_sent(path: str | Path, trade_id: int) -> bool:
    """Mark an outbox item delivered only after its output succeeds."""
    initialize(path)
    with _connect(path) as db:
        cursor = db.execute("""
            UPDATE paper_trades SET notification_status='SENT'
            WHERE id=? AND notification_status='PENDING'
        """, (trade_id,))
        return cursor.rowcount == 1


def process_candle(
    path: str | Path, symbol: str, candle: Candle, *, max_holding_bars: int = 48
) -> int:
    """Update open trades with stop-first ambiguity and a bounded close-price time exit."""
    if max_holding_bars < 1:
        raise ValueError("max_holding_bars must be at least 1")
    initialize(path)
    updated = 0
    with _connect(path) as db:
        rows = db.execute(
            "SELECT * FROM paper_trades WHERE symbol=? AND status='OPEN'",
            (symbol.upper(),),
        ).fetchall()
        for row in rows:
            stamp = candle.opened_at.isoformat()
            if row["last_candle"] and stamp <= row["last_candle"]:
                continue
            buy = row["direction"] == "BUY"
            stop = D(row["stop_loss"])
            entry = D(row["entry"])
            targets = (D(row["tp1"]), D(row["tp2"]), D(row["tp3"]))
            stop_hit = candle.low <= stop if buy else candle.high >= stop
            target_hit = [
                candle.high >= target if buy else candle.low <= target
                for target in targets
            ]
            level = int(row["hit_level"])
            realized = D(row["realized_r"])
            bars_held = int(row["bars_held"]) + 1
            status = "OPEN"

            # If stop and a remaining target are touched in one bar, assume stop first.
            if stop_hit:
                # A gap through the stop is filled at the first available bar open.
                risk_distance = D(row["initial_risk"] or abs(entry - stop))
                direction_sign = D("1") if buy else D("-1")
                fill = min(stop, candle.open) if buy else max(stop, candle.open)
                remaining_fraction = D(3 - level) / D(3)
                realized += remaining_fraction * direction_sign * (fill - entry) / risk_distance
                status = "STOPPED"
            else:
                risk_distance = D(row["initial_risk"] or abs(entry - stop))
                direction_sign = D("1") if buy else D("-1")
                while level < 3 and target_hit[level]:
                    target = targets[level]
                    realized += direction_sign * (target - entry) / risk_distance / D(3)
                    level += 1
                if level == 3:
                    status = "TP3_COMPLETE"

            if status == "OPEN" and bars_held >= max_holding_bars:
                risk = D(row["initial_risk"] or abs(entry - stop))
                remaining = 3 - level
                if remaining:
                    close_r = (candle.close - entry) / risk if buy else (entry - candle.close) / risk
                    realized += close_r * D(remaining) / D(3)
                status = "TIME_EXIT"

            db.execute("""
                UPDATE paper_trades
                SET hit_level=?, bars_held=?, realized_r=?, status=?, last_candle=?,
                    closed_at=CASE WHEN ? != 'OPEN' THEN ? ELSE closed_at END
                WHERE id=?
            """, (level, bars_held, str(realized), status, stamp, status, stamp, row["id"]))
            updated += 1
    return updated


def list_trades(path: str | Path, *, status: str | None = None) -> list[dict]:
    initialize(path)
    with _connect(path) as db:
        if status:
            rows = db.execute(
                "SELECT * FROM paper_trades WHERE status=? ORDER BY id DESC", (status,)
            ).fetchall()
        else:
            rows = db.execute("SELECT * FROM paper_trades ORDER BY id DESC").fetchall()
        return [dict(row) for row in rows]


def daily_realized_result(
    path: str | Path, *, day: date | None = None, tz=ZoneInfo("Asia/Dhaka")
) -> Decimal:
    """Sum realized R for trades closed during one local calendar day."""
    initialize(path)
    report_day = day or datetime.now(tz).date()
    start_local = datetime.combine(report_day, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).isoformat()
    end_utc = end_local.astimezone(timezone.utc).isoformat()
    with _connect(path) as db:
        rows = db.execute(
            "SELECT realized_r FROM paper_trades WHERE closed_at >= ? AND closed_at < ?",
            (start_utc, end_utc),
        ).fetchall()
    return sum((D(row["realized_r"]) for row in rows), D("0"))


def daily_report(
    path: str | Path, *, day: date | None = None, tz=ZoneInfo("Asia/Dhaka")
) -> dict:
    """Summarize paper trades created within one calendar day in the supplied timezone."""
    initialize(path)
    report_day = day or datetime.now(tz).date()
    start_local = datetime.combine(report_day, time.min, tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    start_utc = start_local.astimezone(timezone.utc).isoformat()
    end_utc = end_local.astimezone(timezone.utc).isoformat()
    with _connect(path) as db:
        rows = db.execute(
            "SELECT status, hit_level, realized_r, notification_status FROM paper_trades "
            "WHERE created_at >= ? AND created_at < ?",
            (start_utc, end_utc),
        ).fetchall()
    statuses: dict[str, int] = {}
    realized_r = D("0")
    pending = 0
    tp1_reached = 0
    tp2_reached = 0
    for row in rows:
        statuses[row["status"]] = statuses.get(row["status"], 0) + 1
        realized_r += D(row["realized_r"])
        pending += row["notification_status"] == "PENDING"
        tp1_reached += int(row["hit_level"] >= 1)
        tp2_reached += int(row["hit_level"] >= 2)
    return {
        "day": report_day.isoformat(),
        "total": len(rows),
        "open": statuses.get("OPEN", 0),
        "tp3_complete": statuses.get("TP3_COMPLETE", 0),
        "stopped": statuses.get("STOPPED", 0),
        "time_exits": statuses.get("TIME_EXIT", 0),
        "tp1_reached": tp1_reached,
        "tp2_reached": tp2_reached,
        "pending_notifications": pending,
        "realized_r": realized_r,
    }


def process_candle_with_notifications(path: str | Path, symbol: str, candle: Candle, *, max_holding_bars: int = 48) -> int:
    """Process a candle and queue Telegram alerts for new TP/SL outcomes."""
    before = {trade["id"]: trade for trade in list_trades(path, status="OPEN")
              if trade["symbol"] == symbol.upper()}
    updated = process_candle(path, symbol, candle, max_holding_bars=max_holding_bars)
    after = {trade["id"]: trade for trade in list_trades(path)}
    with _connect(path) as db:
        for trade_id, previous in before.items():
            current = after.get(trade_id)
            if current is None:
                continue
            old_level, new_level = int(previous["hit_level"]), int(current["hit_level"])
            for level in range(old_level + 1, min(new_level, 2) + 1):
                prior_realized = D(previous["realized_r"])
                entry = D(current["entry"])
                risk_distance = D(current["initial_risk"] or abs(entry - D(current["stop_loss"])))
                direction_sign = D("1") if current["direction"] == "BUY" else D("-1")
                targets = (D(current["tp1"]), D(current["tp2"]), D(current["tp3"]))
                level_gain = sum(
                    (direction_sign * (targets[step - 1] - entry) / risk_distance / D(3)
                     for step in range(old_level + 1, level + 1)),
                    D("0"),
                )
                r_value = prior_realized + level_gain
                text = (
                    f"PROFIT UPDATE — {symbol.upper()} {current['direction']}\n"
                    f"TP{level} reached. Paper realized result: {r_value:+.3f} R\n"
                    "Paper-trading estimate only; not live account P/L."
                )
                key = f"{trade_id}:TP{level}"
                db.execute(
                    "INSERT OR IGNORE INTO outcome_notifications "
                    "(event_key,symbol,notification_text) VALUES (?,?,?)",
                    (key, symbol.upper(), text),
                )
            if previous["status"] == "OPEN" and current["status"] == "STOPPED":
                result = D(current["realized_r"])
                text = (
                    f"LOSS / STOP LOSS — {symbol.upper()} {current['direction']}\n"
                    f"Stop Loss reached. Paper realized result: {result:+.3f} R\n"
                    "Paper-trading estimate only; not live account P/L."
                )
                db.execute(
                    "INSERT OR IGNORE INTO outcome_notifications "
                    "(event_key,symbol,notification_text) VALUES (?,?,?)",
                    (f"{trade_id}:STOPPED", symbol.upper(), text),
                )
            elif previous["status"] == "OPEN" and current["status"] == "TIME_EXIT":
                result = D(current["realized_r"])
                text = (
                    f"TIME EXIT — {symbol.upper()} {current['direction']}\n"
                    f"Maximum holding period reached. Close-price paper result: {result:+.3f} R\n"
                    "Paper-trading estimate only; not live account P/L."
                )
                db.execute(
                    "INSERT OR IGNORE INTO outcome_notifications "
                    "(event_key,symbol,notification_text) VALUES (?,?,?)",
                    (f"{trade_id}:TIME_EXIT", symbol.upper(), text),
                )
            elif previous["status"] == "OPEN" and current["status"] == "TP3_COMPLETE":
                result = D(current["realized_r"])
                text = (
                    f"PROFIT — {symbol.upper()} {current['direction']}\n"
                    f"TP3 completed. Final paper result: {result:+.3f} R\n"
                    "Paper-trading estimate only; not live account P/L."
                )
                db.execute(
                    "INSERT OR IGNORE INTO outcome_notifications "
                    "(event_key,symbol,notification_text) VALUES (?,?,?)",
                    (f"{trade_id}:TP3_COMPLETE", symbol.upper(), text),
                )
    return updated


def list_pending_outcome_notifications(path: str | Path, symbol: str) -> list[dict]:
    initialize(path)
    with _connect(path) as db:
        rows = db.execute(
            "SELECT id, notification_text FROM outcome_notifications "
            "WHERE symbol=? AND status='PENDING' ORDER BY id",
            (symbol.upper(),),
        ).fetchall()
        return [dict(row) for row in rows]


def mark_outcome_notification_sent(path: str | Path, notification_id: int) -> bool:
    initialize(path)
    with _connect(path) as db:
        cursor = db.execute(
            "UPDATE outcome_notifications SET status='SENT' "
            "WHERE id=? AND status='PENDING'",
            (notification_id,),
        )
        return cursor.rowcount == 1


def performance_report(path: str | Path) -> dict:
    """Summarize completed paper trades overall and by symbol."""
    initialize(path)
    with _connect(path) as db:
        rows = db.execute(
            "SELECT symbol, realized_r, created_at, id FROM paper_trades "
            "WHERE status IN ('STOPPED', 'TP3_COMPLETE', 'TIME_EXIT') ORDER BY created_at, id"
        ).fetchall()

    def summarize(items: list[dict]) -> dict:
        values = [D(item["realized_r"]) for item in items]
        wins = [value for value in values if value > 0]
        losses = [value for value in values if value < 0]
        gross_profit = sum(wins, D("0"))
        gross_loss = -sum(losses, D("0"))
        cumulative = peak = max_drawdown = D("0")
        for value in values:
            cumulative += value
            peak = max(peak, cumulative)
            max_drawdown = max(max_drawdown, peak - cumulative)
        count = len(values)
        return {
            "closed": count, "wins": len(wins), "losses": len(losses),
            "breakeven": count - len(wins) - len(losses),
            "win_rate_pct": D(len(wins)) * D("100") / D(count) if count else None,
            "net_r": sum(values, D("0")),
            "average_r": sum(values, D("0")) / D(count) if count else None,
            "profit_factor": (
                gross_profit / gross_loss if gross_loss
                else (D("Infinity") if gross_profit else None)
            ),
            "max_drawdown_r": max_drawdown,
        }

    all_items = [dict(row) for row in rows]
    by_symbol: dict[str, list[dict]] = {}
    for item in all_items:
        by_symbol.setdefault(item["symbol"], []).append(item)
    return {
        "overall": summarize(all_items),
        "by_symbol": {symbol: summarize(items) for symbol, items in sorted(by_symbol.items())},
        "open": len(list_trades(path, status="OPEN")),
    }
