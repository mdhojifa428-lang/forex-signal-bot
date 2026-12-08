"""Polling monitor. Periodic analysis, not tick-by-tick surveillance."""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .formatting import format_signal
from .market_hours import market_group, market_is_open
from .paper import (
    list_pending_notifications,
    mark_notification_sent,
    process_candle_with_notifications,
    list_pending_outcome_notifications,
    mark_outcome_notification_sent,
    register_signal,
)
from .providers.yahoo_chart import fetch_candles
from .strategy import SUPPORTED_TIMEFRAMES, generate_signal
from .symbols import DEFAULT_SYMBOLS
from .telegram import send_message

log = logging.getLogger(__name__)


def _deliver_pending(*, db_path: str, symbol: str,
                     telegram_token: str, telegram_chat_id: str) -> None:
    for item in list_pending_notifications(db_path, symbol):
        if telegram_token and telegram_chat_id:
            send_message(telegram_token, telegram_chat_id, item["notification_text"], parse_mode="HTML")
        else:
            print(item["notification_text"], flush=True)
        mark_notification_sent(db_path, item["id"])


def _deliver_outcomes(*, db_path: str, symbol: str,
                      telegram_token: str, telegram_chat_id: str) -> None:
    for item in list_pending_outcome_notifications(db_path, symbol):
        if telegram_token and telegram_chat_id:
            send_message(telegram_token, telegram_chat_id, item["notification_text"])
        else:
            print(item["notification_text"], flush=True)
        mark_outcome_notification_sent(db_path, item["id"])


def _status_changed(db_path: str, group: str, is_open: bool) -> bool:
    """Persist session state and return True only for a first observation/change."""
    with sqlite3.connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS market_sessions (
                market TEXT PRIMARY KEY,
                is_open INTEGER NOT NULL,
                checked_at TEXT NOT NULL
            )
        """)
        row = db.execute(
            "SELECT is_open FROM market_sessions WHERE market=?", (group,)
        ).fetchone()
        changed = row is None or bool(row[0]) != is_open
        db.execute("""
            INSERT INTO market_sessions(market,is_open,checked_at) VALUES(?,?,?)
            ON CONFLICT(market) DO UPDATE SET
                is_open=excluded.is_open, checked_at=excluded.checked_at
        """, (group, int(is_open), datetime.now(timezone.utc).isoformat()))
        return changed


def _send_session_status(*, is_open: bool, group: str, latest_candle=None,
                         telegram_token: str, telegram_chat_id: str) -> None:
    state = "OPEN" if is_open else "CLOSED"
    message = f"MARKET {state} — {group}"
    if is_open:
        if latest_candle is None:
            message += "\nLatest completed candle: unavailable; no signal will be generated."
        else:
            stamp = latest_candle.opened_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            message += f"\nLatest completed candle: {stamp}"
    message += (
        "\nSchedule is a regular weekly-session estimate in New York time; "
        "exchange/broker holidays and exceptional closures may differ."
    )
    if telegram_token and telegram_chat_id:
        send_message(telegram_token, telegram_chat_id, message)
    else:
        print(message, flush=True)


def run_monitor(*, poll_seconds: int = 300, symbols=DEFAULT_SYMBOLS,
                telegram_token: str = "", telegram_chat_id: str = "",
                paper_db_path: str = "data/paper_trades.sqlite3",
                once: bool = False, timeframe: str = "5m") -> None:
    if poll_seconds < 60:
        raise ValueError("poll interval must be at least 60 seconds")
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise ValueError(f"timeframe must be one of: {', '.join(SUPPORTED_TIMEFRAMES)}")
    Path(paper_db_path).parent.mkdir(parents=True, exist_ok=True)
    while True:
        for symbol in symbols:
            try:
                now = datetime.now(timezone.utc)
                group = market_group(symbol)
                is_open = market_is_open(symbol, now)
                changed = _status_changed(paper_db_path, group, is_open)
                if not is_open:
                    if changed:
                        _send_session_status(
                            is_open=False, group=group, telegram_token=telegram_token,
                            telegram_chat_id=telegram_chat_id,
                        )
                    log.info("%s: market CLOSED; new signals suppressed", symbol)
                    continue

                _deliver_pending(
                    db_path=paper_db_path, symbol=symbol,
                    telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                )
                candles = fetch_candles(symbol, interval=timeframe)
                if not candles:
                    log.warning("%s: provider returned no candles", symbol)
                    if changed:
                        _send_session_status(
                            is_open=True, group=group, latest_candle=None,
                            telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                        )
                    continue
                if changed:
                    _send_session_status(
                        is_open=True, group=group, latest_candle=candles[-1],
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )

                log.info("%s: market data OK (%d %s candles)", symbol, len(candles), timeframe)
                for candle in candles:
                    process_candle_with_notifications(paper_db_path, symbol, candle)
                    _deliver_outcomes(
                        db_path=paper_db_path, symbol=symbol,
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )

                max_age = 1800 if timeframe == "15m" else 900
                age = (datetime.now(timezone.utc) - candles[-1].opened_at.astimezone(timezone.utc)).total_seconds()
                if age < 0 or age > max_age:
                    log.warning("%s: stale market data (%d seconds old); signal suppressed",
                                symbol, int(age))
                    continue

                signal = generate_signal(
                    symbol, candles, now=datetime.now(timezone.utc), timeframe=timeframe,
                    max_candle_age_seconds=max_age,
                )
                if signal is not None:
                    message = format_signal(signal)
                    if register_signal(paper_db_path, signal, notification_text=message):
                        log.info("New paper signal: %s %s %s", signal.symbol, signal.direction, timeframe)
                    else:
                        log.info("%s: duplicate signal already journaled", symbol)
                    _deliver_pending(
                        db_path=paper_db_path, symbol=symbol,
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )
                else:
                    log.info("%s: no signal (strategy conditions not met)", symbol)
            except Exception as exc:
                log.warning("%s: scan/notification failed (%s)", symbol, type(exc).__name__)
        if once:
            return
        time.sleep(poll_seconds)
