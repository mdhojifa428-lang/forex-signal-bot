"""AI-02 bounded strategy research and AI-01 forward paper-practice lab.

Deterministic, auditable parameter research; no paid LLM/API and no broker orders.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Sequence

from .quality import Candle
from .research import analyze_market
from .historical_research import research_two_years, historical_research_summary
from .strategy import generate_signal

D = Decimal
TRIAL_DAYS = 14
MAX_HOLDING_BARS = 48


def _now(value: datetime | None = None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("timestamps must include a timezone")
    return current.astimezone(timezone.utc)


def _db(path: str | Path):
    connection = sqlite3.connect(str(path))
    connection.row_factory = sqlite3.Row
    return connection


def initialize_lab(path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with _db(path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS practice_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_key TEXT NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                breakout_period INTEGER NOT NULL,
                label TEXT NOT NULL,
                rationale TEXT NOT NULL,
                market_regime TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                completed_at TEXT,
                status TEXT NOT NULL DEFAULT 'PRACTICE'
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS practice_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id INTEGER NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                notification_text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                FOREIGN KEY(candidate_id) REFERENCES practice_candidates(id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS practice_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_id INTEGER NOT NULL UNIQUE,
                symbol TEXT NOT NULL,
                notification_text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'PENDING',
                FOREIGN KEY(candidate_id) REFERENCES practice_candidates(id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS practice_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                signal_key TEXT NOT NULL UNIQUE,
                candidate_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                direction TEXT NOT NULL,
                entry TEXT NOT NULL,
                stop_loss TEXT NOT NULL,
                tp1 TEXT NOT NULL,
                tp2 TEXT NOT NULL,
                tp3 TEXT NOT NULL,
                hit_level INTEGER NOT NULL DEFAULT 0,
                bars_held INTEGER NOT NULL DEFAULT 0,
                last_candle TEXT,
                realized_r TEXT NOT NULL DEFAULT '0',
                status TEXT NOT NULL DEFAULT 'OPEN',
                signal_time TEXT NOT NULL,
                closed_at TEXT,
                FOREIGN KEY(candidate_id) REFERENCES practice_candidates(id)
            )
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(practice_trades)")}
        if "bars_held" not in columns:
            db.execute("ALTER TABLE practice_trades ADD COLUMN bars_held INTEGER NOT NULL DEFAULT 0")
        if "last_candle" not in columns:
            db.execute("ALTER TABLE practice_trades ADD COLUMN last_candle TEXT")


def _proposals(regime: str, historical_results=None) -> list[tuple[int, str]]:
    """AI-02's transparent candidate generator; no opaque model or prediction."""
    if historical_results:
        summary = historical_research_summary(historical_results)
        return [(item.breakout_period, f"{summary} Candidate ranked by 2-year holdout net R.")
                for item in historical_results[:3]]
    if regime == "RANGE":
        return [(30, "Range regime: test slower breakout windows to reduce noise"),
                (40, "Range regime: test slower breakout windows to reduce noise"),
                (50, "Range regime: test slower breakout windows to reduce noise")]
    if regime in {"UPTREND", "DOWNTREND"}:
        return [(10, "Directional regime: compare faster, baseline, and slower breakouts"),
                (20, "Directional regime: compare faster, baseline, and slower breakouts"),
                (30, "Directional regime: compare faster, baseline, and slower breakouts")]
    return [(10, "Transition regime: compare bounded breakout windows"),
            (20, "Transition regime: compare bounded breakout windows"),
            (30, "Transition regime: compare bounded breakout windows")]


def ensure_practice_candidates(path: str | Path, symbol: str, timeframe: str,
                               candles: Sequence[Candle], *,
                               now: datetime | None = None,
                               historical_candles: Sequence[Candle] | None = None) -> list[dict]:
    """Create one frozen 14-day candidate batch when no earlier batch is active."""
    initialize_lab(path)
    current = _now(now)
    if len(candles) < 60 or historical_candles is None:
        return []
    try:
        historical_results = research_two_years(historical_candles)
    except ValueError:
        return []
    regime = analyze_market(candles).regime
    symbol = symbol.upper()
    with _db(path) as db:
        active = db.execute(
            "SELECT 1 FROM practice_candidates WHERE symbol=? AND timeframe=? "
            "AND status='PRACTICE' LIMIT 1", (symbol, timeframe)
        ).fetchone()
        if active:
            return []
        open_count = db.execute(
            "SELECT COUNT(*) FROM practice_trades t JOIN practice_candidates c "
            "ON c.id=t.candidate_id WHERE c.symbol=? AND c.timeframe=? AND t.status='OPEN'",
            (symbol, timeframe)
        ).fetchone()[0]
        if open_count:
            return []
        latest = db.execute(
            "SELECT MAX(created_at) FROM practice_candidates WHERE symbol=? AND timeframe=?",
            (symbol, timeframe)
        ).fetchone()[0]
        if latest:
            completed = db.execute(
                "SELECT COUNT(*) FROM practice_candidates WHERE symbol=? AND timeframe=? "
                "AND status='COMPLETED'", (symbol, timeframe)
            ).fetchone()[0]
            total = db.execute(
                "SELECT COUNT(*) FROM practice_candidates WHERE symbol=? AND timeframe=?",
                (symbol, timeframe)
            ).fetchone()[0]
            if completed < total:
                return []
        expiry = current + timedelta(days=TRIAL_DAYS)
        for period, rationale in _proposals(regime, historical_results):
            key = f"{symbol}:{timeframe}:{current.isoformat()}:{period}"
            label = f"Practice Strategy — {period}-bar breakout"
            db.execute(
                "INSERT OR IGNORE INTO practice_candidates "
                "(candidate_key,symbol,timeframe,breakout_period,label,rationale,"
                "market_regime,created_at,expires_at,status) VALUES (?,?,?,?,?,?,?,?,?,'PRACTICE')",
                (key, symbol, timeframe, period, label,
                 rationale, regime, current.isoformat(), expiry.isoformat())
            )
            candidate = db.execute(
                "SELECT id FROM practice_candidates WHERE candidate_key=?", (key,)
            ).fetchone()
            alert = (
                f"PRACTICE STRATEGY — {symbol} {timeframe}\n"
                f"Proposed by AI-02 research engine: {label}\n"
                f"Market regime: {regime}\n"
                f"Reason: {rationale}\n"
                f"Trial: {TRIAL_DAYS} calendar days\n"
                "AI-01 will paper-test this candidate only. No live order."
            )
            db.execute(
                "INSERT OR IGNORE INTO practice_alerts "
                "(candidate_id,symbol,notification_text,status) VALUES (?,?,?,'PENDING')",
                (candidate["id"], symbol, alert)
            )
        rows = db.execute(
            "SELECT * FROM practice_candidates WHERE symbol=? AND timeframe=? "
            "AND created_at=? ORDER BY breakout_period", (symbol, timeframe, current.isoformat())
        ).fetchall()
        return [dict(row) for row in rows]


def _update_trade(db, trade: sqlite3.Row, candle: Candle) -> None:
    if trade["status"] != "OPEN" or trade["last_candle"] == candle.opened_at.isoformat():
        return
    buy = trade["direction"] == "BUY"
    entry, stop = D(trade["entry"]), D(trade["stop_loss"])
    targets = (D(trade["tp1"]), D(trade["tp2"]), D(trade["tp3"]))
    hit = int(trade["hit_level"])
    realized = D(trade["realized_r"])
    risk = abs(entry - stop)
    if risk <= 0:
        return
    stop_hit = candle.low <= stop if buy else candle.high >= stop
    target_hits = [candle.high >= target if buy else candle.low <= target for target in targets]
    bars = int(trade["bars_held"]) + 1
    stamp = candle.opened_at.isoformat()
    if stop_hit:
        remaining = D(3 - hit) / D(3)
        # Model a gap through the stop at the first available bar open.
        fill = min(stop, candle.open) if buy else max(stop, candle.open)
        direction = D("1") if buy else D("-1")
        realized += remaining * direction * (fill - entry) / risk
        db.execute(
            "UPDATE practice_trades SET bars_held=?,last_candle=?,realized_r=?,"
            "status='STOPPED',closed_at=? WHERE id=?",
            (bars, stamp, str(realized), stamp, trade["id"])
        )
        return
    new_hit = hit
    for level in range(hit, 3):
        if target_hits[level]:
            new_hit = level + 1
        else:
            break
    if new_hit > hit:
        realized += sum((D(level) / D(3) for level in range(hit + 1, new_hit + 1)), D("0"))
    status = "TP3_COMPLETE" if new_hit == 3 else "OPEN"
    if status == "OPEN" and bars >= MAX_HOLDING_BARS:
        direction = D("1") if buy else D("-1")
        remaining = D(3 - new_hit) / D(3)
        realized += remaining * direction * (candle.close - entry) / risk
        status = "TIME_EXIT"
    db.execute(
        "UPDATE practice_trades SET hit_level=?,bars_held=?,last_candle=?,realized_r=?,"
        "status=?,closed_at=? WHERE id=?",
        (new_hit, bars, stamp, str(realized), status,
         stamp if status != "OPEN" else None, trade["id"])
    )


def process_practice_lab(path: str | Path, symbol: str, timeframe: str,
                         candles: Sequence[Candle], *,
                         now: datetime | None = None,
                         historical_candles: Sequence[Candle] | None = None) -> list[str]:
    """Update forward-only paper trials and return newly completed 14-day reports."""
    initialize_lab(path)
    current = _now(now)
    if not candles:
        return []
    symbol = symbol.upper()
    ensure_practice_candidates(path, symbol, timeframe, candles, now=current,
                               historical_candles=historical_candles)
    latest = candles[-1]
    reports: list[str] = []
    with _db(path) as db:
        candidates = db.execute(
            "SELECT * FROM practice_candidates WHERE symbol=? AND timeframe=? "
            "AND status='PRACTICE' ORDER BY id", (symbol, timeframe)
        ).fetchall()
        for candidate in candidates:
            open_trades = db.execute(
                "SELECT * FROM practice_trades WHERE candidate_id=? AND status='OPEN'",
                (candidate["id"],)
            ).fetchall()
            for trade in open_trades:
                _update_trade(db, trade, latest)

            exists = db.execute(
                "SELECT 1 FROM practice_trades WHERE candidate_id=? AND signal_time=?",
                (candidate["id"], latest.opened_at.isoformat())
            ).fetchone()
            has_open = db.execute(
                "SELECT 1 FROM practice_trades WHERE candidate_id=? AND status='OPEN' LIMIT 1",
                (candidate["id"],)
            ).fetchone()
            expiry = datetime.fromisoformat(candidate["expires_at"])
            if not exists and not has_open and current < expiry:
                signal = generate_signal(
                    symbol, candles, now=current, timeframe=timeframe,
                    breakout_period=int(candidate["breakout_period"]),
                    max_candle_age_seconds=1800 if timeframe == "15m" else 900,
                )
                if signal:
                    key = f"practice:{candidate['candidate_key']}:{signal.candle_time.isoformat()}"
                    db.execute(
                        "INSERT OR IGNORE INTO practice_trades "
                        "(signal_key,candidate_id,symbol,direction,entry,stop_loss,tp1,tp2,tp3,signal_time) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (key, candidate["id"], symbol, signal.direction, str(signal.entry),
                         str(signal.stop_loss), *(str(x) for x in signal.take_profits),
                         signal.candle_time.isoformat())
                    )

            open_left = db.execute(
                "SELECT COUNT(*) FROM practice_trades WHERE candidate_id=? AND status='OPEN'",
                (candidate["id"],)
            ).fetchone()[0]
            if current >= expiry and not open_left:
                db.execute(
                    "UPDATE practice_candidates SET status='COMPLETED',completed_at=? WHERE id=?",
                    (current.isoformat(), candidate["id"])
                )
                rows = db.execute(
                    "SELECT status,realized_r FROM practice_trades WHERE candidate_id=? ORDER BY id",
                    (candidate["id"],)
                ).fetchall()
                closed = [row for row in rows if row["status"] != "OPEN"]
                wins = sum(D(row["realized_r"]) > 0 for row in closed)
                losses = sum(D(row["realized_r"]) < 0 for row in closed)
                net = sum((D(row["realized_r"]) for row in closed), D("0"))
                count = len(closed)
                rate = D(wins) * D("100") / D(count) if count else None
                average_r = net / D(count) if count else None
                gains = sum((max(D(row["realized_r"]), D("0")) for row in closed), D("0"))
                losses_r = -sum((min(D(row["realized_r"]), D("0")) for row in closed), D("0"))
                profit_factor = gains / losses_r if losses_r else (D("Infinity") if gains else None)
                cumulative = peak = drawdown = D("0")
                for row in closed:
                    cumulative += D(row["realized_r"])
                    peak = max(peak, cumulative)
                    drawdown = max(drawdown, peak - cumulative)
                report = (
                    f"14-DAY PRACTICE REPORT — {candidate['symbol']} {candidate['timeframe']}\n"
                    f"Strategy: {candidate['label']}\n"
                    f"AI-02 market context: {candidate['market_regime']}\n"
                    f"Closed paper trades: {count} | Wins: {wins} | Losses: {losses}\n"
                    f"Win rate: {rate:.1f}%" if rate is not None else
                    f"14-DAY PRACTICE REPORT — {candidate['symbol']} {candidate['timeframe']}\n"
                    f"Strategy: {candidate['label']}\nAI-02 market context: {candidate['market_regime']}\n"
                    "Closed paper trades: 0 | Win rate: N/A"
                )
                report += f"\nNet result: {net:+.3f} R\n" if count else "\nNet result: N/A\n"
                if count:
                    factor_text = "infinite" if profit_factor is not None and profit_factor.is_infinite() else (
                        f"{profit_factor:.2f}" if profit_factor is not None else "N/A"
                    )
                    report += (
                        f"Average: {average_r:+.3f} R | Profit factor: {factor_text}\n"
                        f"Max closed-trade drawdown: {drawdown:.3f} R\n"
                    )
                if count < 30:
                    report += "AI-02 assessment: insufficient sample; do not promote."
                elif net > 0:
                    report += "AI-02 assessment: positive paper result; independent validation still required."
                else:
                    report += "AI-02 assessment: non-positive paper result; do not promote."
                report_text = report + "\nPaper-only result; not a profit forecast or live P/L."
                db.execute(
                    "INSERT OR IGNORE INTO practice_reports "
                    "(candidate_id,symbol,notification_text,status) VALUES (?,?,?,'PENDING')",
                    (candidate["id"], candidate["symbol"], report_text)
                )
                reports.append(report_text)
    return reports


def practice_report(path: str | Path) -> dict:
    initialize_lab(path)
    with _db(path) as db:
        candidates = db.execute(
            "SELECT * FROM practice_candidates ORDER BY created_at DESC,id DESC"
        ).fetchall()
        output = []
        for candidate in candidates:
            rows = db.execute(
                "SELECT status,realized_r FROM practice_trades WHERE candidate_id=? ORDER BY id",
                (candidate["id"],)
            ).fetchall()
            closed = [row for row in rows if row["status"] != "OPEN"]
            values = [D(row["realized_r"]) for row in closed]
            net = sum(values, D("0"))
            wins = sum(value > 0 for value in values)
            losses = sum(value < 0 for value in values)
            gross_profit = sum((max(value, D("0")) for value in values), D("0"))
            gross_loss = -sum((min(value, D("0")) for value in values), D("0"))
            output.append({
                "label": candidate["label"], "symbol": candidate["symbol"],
                "timeframe": candidate["timeframe"], "status": candidate["status"],
                "created_at": candidate["created_at"], "expires_at": candidate["expires_at"],
                "trades": len(rows), "open": sum(row["status"] == "OPEN" for row in rows),
                "closed": len(closed), "wins": wins, "losses": losses,
                "win_rate_pct": D(wins) * D("100") / D(len(closed)) if closed else None,
                "net_r": net,
                "average_r": net / D(len(closed)) if closed else None,
                "profit_factor": gross_profit / gross_loss if gross_loss else (
                    D("Infinity") if gross_profit else None
                ),
            })
        pending = db.execute(
            "SELECT COUNT(*) FROM practice_reports WHERE status='PENDING'"
        ).fetchone()[0]
        pending_alerts = db.execute(
            "SELECT COUNT(*) FROM practice_alerts WHERE status='PENDING'"
        ).fetchone()[0]
        return {
            "candidates": output, "pending_reports": pending,
            "pending_alerts": pending_alerts,
        }




def needs_historical_research(path: str | Path, symbol: str, timeframe: str) -> bool:
    """Avoid repeated two-year downloads while a frozen candidate batch is active."""
    initialize_lab(path)
    with _db(path) as db:
        active = db.execute(
            "SELECT 1 FROM practice_candidates WHERE symbol=? AND timeframe=? "
            "AND status='PRACTICE' LIMIT 1", (symbol.upper(), timeframe)
        ).fetchone()
        open_trade = db.execute(
            "SELECT 1 FROM practice_trades t JOIN practice_candidates c ON c.id=t.candidate_id "
            "WHERE c.symbol=? AND c.timeframe=? AND t.status='OPEN' LIMIT 1",
            (symbol.upper(), timeframe)
        ).fetchone()
        return not active and not open_trade


def list_pending_practice_reports(path: str | Path, symbol: str) -> list[dict]:
    initialize_lab(path)
    with _db(path) as db:
        rows = db.execute(
            "SELECT id,notification_text FROM practice_reports "
            "WHERE symbol=? AND status='PENDING' ORDER BY id",
            (symbol.upper(),)
        ).fetchall()
        return [dict(row) for row in rows]


def mark_practice_report_sent(path: str | Path, report_id: int) -> bool:
    initialize_lab(path)
    with _db(path) as db:
        cursor = db.execute(
            "UPDATE practice_reports SET status='SENT' WHERE id=? AND status='PENDING'",
            (report_id,)
        )
        return cursor.rowcount == 1



def list_pending_practice_alerts(path: str | Path, symbol: str) -> list[dict]:
    initialize_lab(path)
    with _db(path) as db:
        rows = db.execute(
            "SELECT id,notification_text FROM practice_alerts "
            "WHERE symbol=? AND status='PENDING' ORDER BY id",
            (symbol.upper(),)
        ).fetchall()
        return [dict(row) for row in rows]


def mark_practice_alert_sent(path: str | Path, alert_id: int) -> bool:
    initialize_lab(path)
    with _db(path) as db:
        cursor = db.execute(
            "UPDATE practice_alerts SET status='SENT' WHERE id=? AND status='PENDING'",
            (alert_id,)
        )
        return cursor.rowcount == 1
