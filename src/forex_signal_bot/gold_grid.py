"""Sequential Gold Grid market-entry campaign simulator; paper-only, never places broker orders."""
from __future__ import annotations

import sqlite3
from decimal import Decimal
from pathlib import Path

D = Decimal
MAX_TRADES = 150
FIXED_LOT = D("0.01")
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
            (str(D("0.01")),),
        )


def _valid_positive(value: Decimal, label: str) -> None:
    if not value.is_finite() or value <= 0:
        raise ValueError(f"{label} must be finite and positive")


def _queue_notification(db, event_key: str, message: str) -> None:
    db.execute(
        "INSERT OR IGNORE INTO gold_grid_notifications(event_key,message) VALUES(?,?)",
        (event_key, message),
    )


def _open_market_entry(db, candle, point: Decimal, *, previous_direction: str | None = None) -> dict:
    """Open one paper market entry at candle close using its body direction."""
    state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
    number = int(state["entries"]) + 1
    if number > MAX_TRADES:
        return {}
    candle_open = D(str(candle.open))
    entry = D(str(candle.close))
    if entry > candle_open:
        direction = "BUY"
    elif entry < candle_open:
        direction = "SELL"
    else:
        # A doji has no directional body; retain the previous side, or default BUY.
        direction = previous_direction or "BUY"
    is_buy = direction == "BUY"
    sl = entry - SL_POINTS * point if is_buy else entry + SL_POINTS * point
    tp = entry + TP_POINTS * point if is_buy else entry - TP_POINTS * point
    stamp = candle.opened_at.isoformat()
    db.execute("""
        INSERT INTO gold_grid_trades
        (entry_number,direction,entry,stop_loss,take_profit,entry_time)
        VALUES(?,?,?,?,?,?)
    """, (number, direction, str(entry), str(sl), str(tp), stamp))
    db.execute("""
        UPDATE gold_grid_state SET mode='OPEN', entries=?, last_candle=?,
            buy_pending=NULL, sell_pending=NULL, active=1 WHERE id=1
    """, (number, stamp))
    state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
    _queue_notification(
        db, f"GRID:{number}:OPEN",
        f"GOLD GRID PAPER ENTRY {number}/{MAX_TRADES}\n"
        f"{direction} | Market entry {entry} | SL {sl} | TP {tp}\n"
        f"WIN {state['wins']} | LOSS {state['losses']} | "
        f"Net {D(state['net_points']):+} points. Paper only; no broker order."
    )
    return {
        "entry_number": number, "direction": direction, "entry": str(entry),
        "stop_loss": str(sl), "take_profit": str(tp),
    }


def start_campaign(path: str | Path, candle=None, *, point_size: Decimal = D("0.01")) -> dict:
    """Start/resume without resetting history; open a market entry when a candle is supplied."""
    _valid_positive(point_size, "point_size")
    initialize(path)
    with _connect(path) as db:
        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        if state["mode"] == "COMPLETE" or int(state["entries"]) >= MAX_TRADES:
            return {"started": False, "entries": int(state["entries"]), "complete": True}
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
            entry = _open_market_entry(db, candle, point_size)
            return {"started": True, "entries": int(entry["entry_number"]), "complete": False,
                    "entry": entry, "already_open": False}
        return {"started": True, "entries": int(state["entries"]), "complete": False}


def campaign_is_active(path: str | Path) -> bool:
    initialize(path)
    with _connect(path) as db:
        row = db.execute("SELECT active FROM gold_grid_state WHERE id=1").fetchone()
        return bool(row["active"])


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


def process_candle(path: str | Path, candle, *, point_size: Decimal = D("0.01")) -> dict:
    """Close the current trade and immediately open the next market entry at this candle close."""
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
        if not state["active"]:
            return {"opened": 0, "closed": 0, "ambiguous": 0, "duplicate": False, "inactive": True}
        if state["last_candle"] and stamp <= state["last_candle"]:
            return {"opened": 0, "closed": 0, "ambiguous": 0, "duplicate": True}

        state = db.execute("SELECT * FROM gold_grid_state WHERE id=1").fetchone()
        trade = db.execute(
            "SELECT * FROM gold_grid_trades WHERE result='OPEN' ORDER BY entry_number DESC LIMIT 1"
        ).fetchone()
        if trade:
            if stamp <= trade["entry_time"]:
                return {"opened": 0, "closed": 0, "ambiguous": 0, "duplicate": True}
            is_buy = trade["direction"] == "BUY"
            stop = D(trade["stop_loss"])
            target = D(trade["take_profit"])
            stop_hit = candle.low <= stop if is_buy else candle.high >= stop
            target_hit = candle.high >= target if is_buy else candle.low <= target
            if stop_hit and target_hit:
                # OHLC cannot reveal intrabar order; skip this bar without
                # inventing an SL-first or TP-first outcome.
                ambiguous = 1
                db.execute(
                    "UPDATE gold_grid_state SET ambiguous_bars=ambiguous_bars+1 WHERE id=1"
                )
            elif stop_hit or target_hit:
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
                    SET wins=wins+?, losses=losses+?, net_points=?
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
                    next_entry = _open_market_entry(
                        db, candle, point_size, previous_direction=trade["direction"],
                    )
                    opened = int(bool(next_entry))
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
        else:
            # Resume an older WAITING campaign by entering at the latest market close.
            if state["entries"] < MAX_TRADES:
                previous = db.execute(
                    "SELECT direction FROM gold_grid_trades ORDER BY entry_number DESC LIMIT 1"
                ).fetchone()
                next_entry = _open_market_entry(
                    db, candle, point_size,
                    previous_direction=previous["direction"] if previous else None,
                )
                opened = int(bool(next_entry))

        db.execute("UPDATE gold_grid_state SET last_candle=? WHERE id=1", (stamp,))
        if opened:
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
