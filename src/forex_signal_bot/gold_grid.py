"""Two-sided Gold Grid campaign simulator; OHLC paper-only, never places broker orders."""
from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path

D = Decimal
MAX_TRADES = 150
FIXED_LOT = D("0.01")
GRID_POINTS = D("10")
TP_POINTS = D("10")
SL_POINTS = D("5")


def _connect(path: str | Path):
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    return db


def initialize(path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with _connect(path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS gold_grid_state (
                id INTEGER PRIMARY KEY CHECK(id=1),
                point_size TEXT NOT NULL,
                last_candle TEXT,
                mode TEXT NOT NULL DEFAULT 'WAITING',
                buy_pending TEXT,
                sell_pending TEXT,
                entries INTEGER NOT NULL DEFAULT 0,
                wins INTEGER NOT NULL DEFAULT 0,
                losses INTEGER NOT NULL DEFAULT 0,
                breakeven INTEGER NOT NULL DEFAULT 0,
                ambiguous_bars INTEGER NOT NULL DEFAULT 0,
                net_points TEXT NOT NULL DEFAULT '0',
                active INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS gold_grid_trades (
                entry_number INTEGER PRIMARY KEY,
                direction TEXT NOT NULL,
                entry TEXT NOT NULL,
                stop_loss TEXT NOT NULL,
                take_profit TEXT NOT NULL,
                entry_time TEXT NOT NULL,
                exit_time TEXT,
                exit_price TEXT,
                result TEXT NOT NULL DEFAULT 'OPEN',
                result_points TEXT NOT NULL DEFAULT '0'
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS gold_grid_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_key TEXT NOT NULL UNIQUE,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING'
            )
        """)
        columns = {row[1] for row in db.execute("PRAGMA table_info(gold_grid_state)")}
        if "active" not in columns:
            db.execute("ALTER TABLE gold_grid_state ADD COLUMN active INTEGER NOT NULL DEFAULT 0")
        db.execute(
            "INSERT OR IGNORE INTO gold_grid_state(id,point_size) VALUES(1,?)",
            (str(D(str("0.01"))),),
        )


def start_campaign(path: str | Path, candle=None, *, point_size: Decimal = D("0.01")) -> dict:
    """Resume without resetting history; create the first resumed entry at the latest market close."""
    _valid_positive(point_size, "point_size")
    initialize(path)
    with _connect(path) as db:
        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        if state["mode"] == "COMPLETE" or int(state["entries"]) >= MAX_TRADES:
            return {"started": False, "entries": int(state["entries"]), "complete": True, "entry": None}
        if state["entries"] and state["point_size"] != str(point_size):
            raise ValueError("point_size differs from the existing campaign; preserve the original setting")
        db.execute("UPDATE gold_grid_state SET active=1, point_size=? WHERE id=1", (str(point_size),))
        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        existing = db.execute(
            "SELECT entry_number,direction,entry,stop_loss,take_profit FROM gold_grid_trades "
            "WHERE result='OPEN' ORDER BY entry_number DESC LIMIT 1"
        ).fetchone()
        if existing:
            return {"started": True, "entries": int(state["entries"]), "complete": False,
                    "entry": dict(existing), "already_open": True}
        if candle is not None:
            entry = D(str(candle.close))
            buy = D(str(candle.close)) >= D(str(candle.open))
            direction = "BUY" if buy else "SELL"
            sl = entry - SL_POINTS * point_size if buy else entry + SL_POINTS * point_size
            tp = entry + TP_POINTS * point_size if buy else entry - TP_POINTS * point_size
            number = int(state["entries"]) + 1
            stamp = candle.opened_at.isoformat()
            db.execute("""
                INSERT INTO gold_grid_trades
                (entry_number,direction,entry,stop_loss,take_profit,entry_time)
                VALUES(?,?,?,?,?,?)
            """, (number, direction, str(entry), str(sl), str(tp), stamp))
            db.execute("""
                UPDATE gold_grid_state SET mode='OPEN', entries=?, last_candle=?,
                    buy_pending=NULL, sell_pending=NULL WHERE id=1
            """, (number, stamp))
            _queue_notification(
                db, f"GRID:{number}:OPEN",
                f"GOLD GRID PAPER ENTRY {number}/{MAX_TRADES}\n"
                f"{direction} | Market entry {entry} | SL {sl} | TP {tp}\n"
                f"WIN {state['wins']} | LOSS {state['losses']} | "
                f"Net {D(state['net_points']):+} points. "
                "Paper only; no broker order."
            )
            return {"started": True, "entries": number, "complete": False,
                    "entry": {"entry_number": number, "direction": direction,
                              "entry": str(entry), "stop_loss": str(sl), "take_profit": str(tp)},
                    "already_open": False}
        return {"started": True, "entries": int(state["entries"]), "complete": False,
                "entry": None, "already_open": False}


def campaign_is_active(path: str | Path) -> bool:
    initialize(path)
    with _connect(path) as db:
        row = db.execute("SELECT active FROM gold_grid_state WHERE id=1").fetchone()
        return bool(row["active"])


def _queue_notification(db, event_key: str, message: str) -> None:
    db.execute(
        "INSERT OR IGNORE INTO gold_grid_notifications(event_key,message) VALUES(?,?)",
        (event_key, message),
    )


def list_pending_notifications(path: str | Path) -> list[dict]:
    initialize(path)
    with _connect(path) as db:
        return [dict(row) for row in db.execute(
            "SELECT id,event_key,message FROM gold_grid_notifications "
            "WHERE status='PENDING' ORDER BY id"
        ).fetchall()]


def mark_notification_sent(path: str | Path, notification_id: int) -> bool:
    initialize(path)
    with _connect(path) as db:
        cursor = db.execute(
            "UPDATE gold_grid_notifications SET status='SENT' WHERE id=? AND status='PENDING'",
            (notification_id,),
        )
        return cursor.rowcount == 1


def _valid_positive(value: Decimal, label: str) -> None:
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{label} must be finite and positive")


def _set_next_grid(db, close: Decimal, point: Decimal) -> None:
    step = GRID_POINTS * point
    db.execute("""
        UPDATE gold_grid_state SET mode='WAITING', buy_pending=?, sell_pending=?
        WHERE id=1
    """, (str(close + step), str(close - step)))


def process_candle(path: str | Path, candle, *, point_size: Decimal = D("0.01")) -> dict:
    """Process one completed OHLC bar. Ambiguous dual fills are skipped conservatively."""
    _valid_positive(point_size, "point_size")
    initialize(path)
    stamp = candle.opened_at.isoformat()
    opened = closed = ambiguous = 0
    with _connect(path) as db:
        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        if state["point_size"] != str(point_size):
            if state["entries"] or state["last_candle"]:
                raise ValueError("point_size differs from the existing campaign; use a new DB for a new specification")
            db.execute("UPDATE gold_grid_state SET point_size=? WHERE id=1", (str(point_size),))
        if state["last_candle"] and stamp <= state["last_candle"]:
            return {"opened": 0, "closed": 0, "ambiguous": 0, "duplicate": True}

        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        point = point_size
        mode = state["mode"]
        if mode == "OPEN":
            trade = db.execute(
                "SELECT * FROM gold_grid_trades WHERE result='OPEN' ORDER BY entry_number DESC LIMIT 1"
            ).fetchone()
            if trade and stamp > trade["entry_time"]:
                buy = trade["direction"] == "BUY"
                stop = D(trade["stop_loss"])
                target = D(trade["take_profit"])
                stop_hit = candle.low <= stop if buy else candle.high >= stop
                target_hit = candle.high >= target if buy else candle.low <= target
                if stop_hit or target_hit:
                    # If both barriers are touched in one OHLC bar, assume SL first.
                    result = "LOSS" if stop_hit else "WIN"
                    exit_price = stop if stop_hit else target
                    points = -SL_POINTS if stop_hit else TP_POINTS
                    db.execute("""
                        UPDATE gold_grid_trades
                        SET result=?, exit_time=?, exit_price=?, result_points=?
                        WHERE entry_number=?
                    """, (result, stamp, str(exit_price), str(points), trade["entry_number"]))
                    current_net = D(state["net_points"]) + points
                    db.execute("""
                        UPDATE gold_grid_state
                        SET mode='WAITING', wins=wins+?, losses=losses+?, net_points=?
                        WHERE id=1
                    """, (int(result == "WIN"), int(result == "LOSS"), str(current_net)))
                    closed = 1
                    state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
                    _queue_notification(
                        db, f"GRID:{trade['entry_number']}:CLOSED",
                        f"GOLD GRID PAPER — {result} | Trade {trade['entry_number']}/{MAX_TRADES}\n"
                        f"{trade['direction']} | Entry {trade['entry']} | Exit {exit_price}\n"
                        f"Result: {points:+} points | WIN {state['wins']} / LOSS {state['losses']}\n"
                        f"Net campaign: {D(state['net_points']):+} points. Paper only; no broker order."
                    )
                    if state["entries"] < MAX_TRADES:
                        _set_next_grid(db, candle.close, point)
                    else:
                        db.execute("UPDATE gold_grid_state SET mode='COMPLETE', active=0 WHERE id=1")
                        _queue_notification(
                            db, "GRID:150:FINAL",
                            f"GOLD GRID 150-ENTRY CAMPAIGN COMPLETE\n"
                            f"WIN {state['wins']} | LOSS {state['losses']} | "
                            f"BREAKEVEN {state['breakeven']}\n"
                            f"Net result: {D(state['net_points']):+} broker points. "
                            "Paper only; not account-currency P/L."
                        )
                    mode = "WAITING"

        if mode == "WAITING" and not closed:
            state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
            if state["entries"] < MAX_TRADES:
                if state["buy_pending"] is None or state["sell_pending"] is None:
                    _set_next_grid(db, candle.close, point)
                else:
                    buy_level = D(state["buy_pending"])
                    sell_level = D(state["sell_pending"])
                    buy_hit = candle.high >= buy_level
                    sell_hit = candle.low <= sell_level
                    if buy_hit and sell_hit:
                        db.execute(
                            "UPDATE gold_grid_state SET ambiguous_bars=ambiguous_bars+1 WHERE id=1"
                        )
                        _set_next_grid(db, candle.close, point)
                        ambiguous = 1
                    elif buy_hit or sell_hit:
                        direction = "BUY" if buy_hit else "SELL"
                        entry = buy_level if buy_hit else sell_level
                        sl = entry - SL_POINTS * point if buy_hit else entry + SL_POINTS * point
                        tp = entry + TP_POINTS * point if buy_hit else entry - TP_POINTS * point
                        number = int(state["entries"]) + 1
                        db.execute("""
                            INSERT INTO gold_grid_trades
                            (entry_number,direction,entry,stop_loss,take_profit,entry_time)
                            VALUES(?,?,?,?,?,?)
                        """, (number, direction, str(entry), str(sl), str(tp), stamp))
                        db.execute("""
                            UPDATE gold_grid_state SET mode='OPEN', entries=?, buy_pending=NULL,
                                sell_pending=NULL WHERE id=1
                        """, (number,))
                        _queue_notification(
                            db, f"GRID:{number}:OPEN",
                            f"GOLD GRID PAPER ENTRY {number}/{MAX_TRADES}\n"
                            f"{direction} | Entry {entry} | SL {sl} | TP {tp}\n"
                            f"WIN {state['wins']} | LOSS {state['losses']} | "
                            f"Net {D(state['net_points']):+} points. "
                            "Paper only; no broker order."
                        )
                        opened = 1

        db.execute("UPDATE gold_grid_state SET last_candle=? WHERE id=1", (stamp,))
    return {"opened": opened, "closed": closed, "ambiguous": ambiguous, "duplicate": False}


def campaign_report(path: str | Path) -> dict:
    initialize(path)
    with _connect(path) as db:
        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        rows = db.execute("SELECT * FROM gold_grid_trades ORDER BY entry_number").fetchall()
    wins = sum(row["result"] == "WIN" for row in rows)
    losses = sum(row["result"] == "LOSS" for row in rows)
    breakeven = sum(row["result"] == "BREAKEVEN" for row in rows)
    closed = wins + losses + breakeven
    net = sum((D(row["result_points"]) for row in rows), D("0"))
    return {
        "entries": int(state["entries"]), "closed": closed,
        "open": sum(row["result"] == "OPEN" for row in rows),
        "wins": wins, "losses": losses, "breakeven": breakeven,
        "net_points": net, "ambiguous_bars": int(state["ambiguous_bars"]),
        "complete": state["mode"] == "COMPLETE",
        "active": bool(state["active"]),
        "point_size": D(state["point_size"]), "fixed_lot": FIXED_LOT,
        "trades": [dict(row) for row in rows],
    }
