"""NOVA-style sequential 150-trade scalping campaign (paper only)."""
from __future__ import annotations

from dataclasses import replace
import sqlite3
from decimal import Decimal
from pathlib import Path

from .strategy import Signal

D = Decimal
NOVA_MAX_TRADES = 150
NOVA_STOP_DISTANCE = D("0.15")
NOVA_TARGET_DISTANCE = D("0.20")
NOVA_BREAKEVEN_TRIGGER = D("0.10")
NOVA_PROFIT_LOCK = D("0.20")


def build_nova_signal(
    signal: Signal,
    *,
    stop_distance: Decimal = NOVA_STOP_DISTANCE,
    target_distance: Decimal = NOVA_TARGET_DISTANCE,
) -> Signal:
    """Apply fixed NOVA SL/TP distances to a confirmed BUY/SELL direction."""
    if (
        not stop_distance.is_finite()
        or not target_distance.is_finite()
        or stop_distance <= 0
        or target_distance <= 0
    ):
        raise ValueError("NOVA stop and target distances must be finite and positive")
    entry = signal.entry
    if signal.direction == "BUY":
        stop, target = entry - stop_distance, entry + target_distance
    elif signal.direction == "SELL":
        stop, target = entry + stop_distance, entry - target_distance
    else:
        raise ValueError("signal direction must be BUY or SELL")
    return replace(
        signal, stop_loss=stop, take_profits=(target, target, target),
        risk_distance=stop_distance,
        reasons=signal.reasons + (
            "NOVA fixed-distance scalp exits",
            "single 0.20 target represented as one full-position paper exit",
        ),
    )


def advance_nova_stop(
    *,
    direction: str,
    entry: Decimal,
    current_stop: Decimal,
    best_favorable_price: Decimal,
    breakeven_trigger: Decimal = NOVA_BREAKEVEN_TRIGGER,
    profit_lock: Decimal = NOVA_PROFIT_LOCK,
) -> Decimal:
    """At +0.10 move stop to BE; at +0.20 favorable movement lock +0.20.

    The stop is never placed beyond the best favorable price observed.
    """
    values = (entry, current_stop, best_favorable_price, breakeven_trigger, profit_lock)
    if any(not value.is_finite() for value in values):
        raise ValueError("NOVA prices and distances must be finite")
    if breakeven_trigger <= 0 or profit_lock < breakeven_trigger:
        raise ValueError("profit lock must be at least the positive BE trigger")
    if direction == "BUY":
        favorable = best_favorable_price - entry
        if favorable < breakeven_trigger:
            return current_stop
        candidate = entry
        if favorable >= profit_lock:
            candidate = entry + profit_lock
        return max(current_stop, min(candidate, best_favorable_price))
    if direction == "SELL":
        favorable = entry - best_favorable_price
        if favorable < breakeven_trigger:
            return current_stop
        candidate = entry
        if favorable >= profit_lock:
            candidate = entry - profit_lock
        return min(current_stop, max(candidate, best_favorable_price))
    raise ValueError("direction must be BUY or SELL")


def create_nova_entry(path: str | Path, signal: Signal, current_price: Decimal) -> bool:
    """Open one sequential NOVA paper entry at the latest completed candle close."""
    from .paper import initialize, list_trades, register_signal

    if not current_price.is_finite() or current_price <= 0:
        raise ValueError("NOVA current price must be finite and positive")
    initialize(path)
    trades = list_trades(path)
    if len(trades) >= NOVA_MAX_TRADES or any(t["status"] == "OPEN" for t in trades):
        return False
    nova_signal = build_nova_signal(replace(signal, entry=current_price))
    number = len(trades) + 1
    message = (
        f"NOVA SCALPING — PAPER ENTRY {number}/{NOVA_MAX_TRADES}\\n"
        f"{nova_signal.symbol} | {nova_signal.direction}\\n"
        f"Entry: {nova_signal.entry}\\n"
        f"Stop Loss: {nova_signal.stop_loss} (0.15)\\n"
        f"Take Profit: {nova_signal.take_profits[0]} (0.20)\\n"
        "BE trigger: 0.10 | Profit lock: 0.20\\n"
        "Sequential mode: next entry only after this trade closes.\\n"
        "Paper only; Yahoo GC=F Gold Futures proxy, not broker XAUUSD."
    )
    return register_signal(path, nova_signal, notification_text=message)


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
            "SELECT id,direction,entry,stop_loss,last_candle FROM paper_trades "
            "WHERE symbol=? AND status='OPEN'",
            (symbol.upper(),),
        ).fetchall()
        for row in rows:
            # Ignore candles at or before the entry candle when managing the stop.
            candle_stamp = candle.opened_at.isoformat()
            if row["last_candle"] and candle_stamp <= row["last_candle"]:
                continue
            entry = D(row["entry"])
            best = max(entry, candle.high) if row["direction"] == "BUY" else min(entry, candle.low)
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


def process_nova_candle_with_notifications(
    path: str | Path, symbol: str, candle, *, max_holding_bars: int = 48
) -> int:
    """Close NOVA paper trades, queue per-trade result and final 150-trade report."""
    from .paper import _connect, initialize, list_trades, process_candle

    initialize(path)
    before = {t["id"]: t for t in list_trades(path, status="OPEN") if t["symbol"] == symbol.upper()}
    updated = process_candle(path, symbol, candle, max_holding_bars=max_holding_bars)
    after = {t["id"]: t for t in list_trades(path)}
    with _connect(path) as db:
        for trade_id, previous in before.items():
            current = after.get(trade_id)
            if not current or current["status"] == "OPEN" or previous["status"] != "OPEN":
                continue
            result = D(current["realized_r"])
            outcome = "PROFIT" if result > 0 else "LOSS" if result < 0 else "BREAKEVEN"
            counts = db.execute(
                "SELECT realized_r FROM paper_trades WHERE status IN "
                "('STOPPED','TP3_COMPLETE','TIME_EXIT')"
            ).fetchall()
            values = [D(row["realized_r"]) for row in counts]
            wins = sum(value > 0 for value in values)
            losses = sum(value < 0 for value in values)
            breakeven = len(values) - wins - losses
            total = db.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0]
            text = (
                f"NOVA {outcome} — Trade {trade_id}\\n"
                f"{symbol.upper()} {current['direction']} | Entry: {current['entry']}\\n"
                f"Exit result: {result:+.3f}R\\n"
                f"Campaign closed: {len(values)}/{NOVA_MAX_TRADES}\\n"
                f"Win: {wins} | Loss: {losses} | Breakeven: {breakeven}\\n"
                "Paper result only; not live account P/L."
            )
            db.execute(
                "INSERT OR IGNORE INTO outcome_notifications(event_key,symbol,notification_text) "
                "VALUES(?,?,?)",
                (f"NOVA:{trade_id}:CLOSED", symbol.upper(), text),
            )

        total = db.execute("SELECT COUNT(*) FROM paper_trades").fetchone()[0]
        open_count = db.execute("SELECT COUNT(*) FROM paper_trades WHERE status='OPEN'").fetchone()[0]
        closed = db.execute(
            "SELECT realized_r FROM paper_trades WHERE status IN "
            "('STOPPED','TP3_COMPLETE','TIME_EXIT')"
        ).fetchall()
        if total >= NOVA_MAX_TRADES and open_count == 0:
            values = [D(row["realized_r"]) for row in closed]
            wins = sum(value > 0 for value in values)
            losses = sum(value < 0 for value in values)
            breakeven = len(values) - wins - losses
            db.execute("""
                CREATE TABLE IF NOT EXISTS nova_campaign_state (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    final_report_queued INTEGER NOT NULL DEFAULT 0
                )
            """)
            db.execute("INSERT OR IGNORE INTO nova_campaign_state(id,final_report_queued) VALUES(1,0)")
            queued = db.execute(
                "SELECT final_report_queued FROM nova_campaign_state WHERE id=1"
            ).fetchone()[0]
            if not queued:
                net = sum(values, D("0"))
                report = (
                    "NOVA 150-TRADE CAMPAIGN COMPLETE\\n"
                    f"Total trades: {len(values)}\\n"
                    f"WIN: {wins} | LOSS: {losses} | BREAKEVEN: {breakeven}\\n"
                    f"Net result: {net:+.3f}R\\n"
                    "Paper research only; no broker orders were placed."
                )
                db.execute(
                    "INSERT OR IGNORE INTO outcome_notifications(event_key,symbol,notification_text) "
                    "VALUES(?,?,?)",
                    ("NOVA:150:FINAL", symbol.upper(), report),
                )
                db.execute("UPDATE nova_campaign_state SET final_report_queued=1 WHERE id=1")
    return updated


def nova_campaign_report(path: str | Path) -> dict:
    from .paper import initialize, list_trades

    initialize(path)
    trades = list_trades(path)
    closed = [t for t in trades if t["status"] in ("STOPPED", "TP3_COMPLETE", "TIME_EXIT")]
    values = [D(t["realized_r"]) for t in closed]
    return {
        "total": len(trades), "closed": len(closed),
        "open": sum(t["status"] == "OPEN" for t in trades),
        "wins": sum(v > 0 for v in values),
        "losses": sum(v < 0 for v in values),
        "breakeven": sum(v == 0 for v in values),
        "net_r": sum(values, D("0")),
        "complete": len(trades) >= NOVA_MAX_TRADES and len(closed) == NOVA_MAX_TRADES,
    }
