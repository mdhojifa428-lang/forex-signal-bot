"""Polling monitor. Periodic analysis, not tick-by-tick surveillance."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from datetime import datetime, timezone

from .formatting import format_signal
from .paper import (
    list_pending_notifications,
    mark_notification_sent,
    process_candle,
    process_candle_with_notifications,
    list_pending_outcome_notifications,
    mark_outcome_notification_sent,
    register_signal,
)
from .providers.yahoo_chart import fetch_candles
from .strategy import generate_signal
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


def run_monitor(*, poll_seconds: int = 300, symbols=DEFAULT_SYMBOLS,
                telegram_token: str = "", telegram_chat_id: str = "",
                paper_db_path: str = "data/paper_trades.sqlite3",
                once: bool = False) -> None:
    if poll_seconds < 60:
        raise ValueError("poll interval must be at least 60 seconds")
    Path(paper_db_path).parent.mkdir(parents=True, exist_ok=True)
    while True:
        for symbol in symbols:
            try:
                # Retry older queued alerts even when the market-data provider is down.
                _deliver_pending(
                    db_path=paper_db_path, symbol=symbol,
                    telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                )
                candles = fetch_candles(symbol)
                if not candles:
                    log.warning("%s: provider returned no candles", symbol)
                    continue
                log.info("%s: market data OK (%d candles)", symbol, len(candles))
                # Replay every available closed candle in chronological order.
                # The journal skips candles already processed for each open trade.
                # Processing only candles[-1] could miss a TP/SL touch between polls.
                for candle in candles:
                    process_candle_with_notifications(paper_db_path, symbol, candle)
                    _deliver_outcomes(
                        db_path=paper_db_path, symbol=symbol,
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )

                signal = generate_signal(symbol, candles, now=datetime.now(timezone.utc))
                if signal is not None:
                    message = format_signal(signal)
                    if register_signal(
                        paper_db_path, signal, notification_text=message
                    ):
                        log.info("New paper signal: %s %s", signal.symbol, signal.direction)
                    else:
                        log.info("%s: duplicate signal already journaled", symbol)
                    # Deliver a newly registered alert immediately. If delivery fails,
                    # it remains pending for the next polling cycle.
                    _deliver_pending(
                        db_path=paper_db_path, symbol=symbol,
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )
                else:
                    log.info("%s: no signal (strategy conditions not met)", symbol)
            except Exception as exc:  # one provider/notification failure must not stop the watchlist
                log.warning("%s: scan/notification failed (%s)", symbol, type(exc).__name__)
        if once:
            return
        time.sleep(poll_seconds)
