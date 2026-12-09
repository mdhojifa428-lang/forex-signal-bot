"""NOVA-style fixed-distance scalping levels and break-even stop logic.

This module changes exits only. Entry direction still comes from the existing,
independently tested signal engine. It is research/paper-only.
"""
from __future__ import annotations

from dataclasses import replace
import sqlite3
from decimal import Decimal

from .strategy import Signal

D = Decimal


def build_nova_signal(
    signal: Signal,
    *,
    stop_distance: Decimal = D("0.15"),
    target_distance: Decimal = D("0.15"),
) -> Signal:
    """Return a copy of a signal with symmetric fixed-price SL and one TP.

    The existing paper journal supports three partial targets. Setting all
    three to the same target makes the first touch close the whole paper trade.
    """
    if (
        not stop_distance.is_finite()
        or not target_distance.is_finite()
        or stop_distance <= 0
        or target_distance <= 0
    ):
        raise ValueError("NOVA stop and target distances must be finite and positive")

    entry = signal.entry
    if signal.direction == "BUY":
        stop = entry - stop_distance
        target = entry + target_distance
    elif signal.direction == "SELL":
        stop = entry + stop_distance
        target = entry - target_distance
    else:
        raise ValueError("signal direction must be BUY or SELL")

    return replace(
        signal,
        stop_loss=stop,
        take_profits=(target, target, target),
        risk_distance=stop_distance,
        reasons=signal.reasons + (
            "NOVA fixed-distance scalp exits",
            "single target represented as one full-position paper exit",
        ),
    )


def advance_nova_stop(
    *,
    direction: str,
    entry: Decimal,
    current_stop: Decimal,
    best_favorable_price: Decimal,
    breakeven_trigger: Decimal = D("0.10"),
    profit_lock: Decimal = D("0.02"),
) -> Decimal:
    """Tighten stop to entry +/- profit_lock after favorable trigger is reached.

    BUY callers pass the highest favorable price since entry; SELL callers pass
    the lowest favorable price since entry. This function never loosens a stop.
    """
    values = (entry, current_stop, best_favorable_price, breakeven_trigger, profit_lock)
    if any(not value.is_finite() for value in values):
        raise ValueError("NOVA prices and distances must be finite")
    if breakeven_trigger <= 0 or profit_lock < 0:
        raise ValueError("trigger must be positive and profit lock non-negative")

    if direction == "BUY":
        if best_favorable_price - entry < breakeven_trigger:
            return current_stop
        return max(current_stop, entry + profit_lock)
    if direction == "SELL":
        if entry - best_favorable_price < breakeven_trigger:
            return current_stop
        return min(current_stop, entry - profit_lock)
    raise ValueError("direction must be BUY or SELL")



def update_nova_stops(path, symbol: str, candle) -> int:
    """Persist favorable extremes and tighten open NOVA paper stops after each bar."""
    from .paper import initialize

    initialize(path)
    updated = 0
    with sqlite3.connect(str(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("""
            CREATE TABLE IF NOT EXISTS nova_trade_state (
                trade_id INTEGER PRIMARY KEY,
                best_favorable_price TEXT NOT NULL
            )
        """)
        rows = db.execute(
            "SELECT id,direction,entry,stop_loss FROM paper_trades "
            "WHERE symbol=? AND status='OPEN'",
            (symbol.upper(),),
        ).fetchall()
        for row in rows:
            entry = D(row["entry"])
            if row["direction"] == "BUY":
                best = max(entry, candle.high)
            else:
                best = min(entry, candle.low)
            state = db.execute(
                "SELECT best_favorable_price FROM nova_trade_state WHERE trade_id=?",
                (row["id"],),
            ).fetchone()
            if state:
                previous = D(state["best_favorable_price"])
                best = max(previous, best) if row["direction"] == "BUY" else min(previous, best)
            new_stop = advance_nova_stop(
                direction=row["direction"], entry=entry,
                current_stop=D(row["stop_loss"]), best_favorable_price=best,
            )
            db.execute(
                "INSERT INTO nova_trade_state(trade_id,best_favorable_price) VALUES(?,?) "
                "ON CONFLICT(trade_id) DO UPDATE SET best_favorable_price=excluded.best_favorable_price",
                (row["id"], str(best)),
            )
            if new_stop != D(row["stop_loss"]):
                db.execute(
                    "UPDATE paper_trades SET stop_loss=? WHERE id=? AND status='OPEN'",
                    (str(new_stop), row["id"]),
                )
                updated += 1
    return updated
