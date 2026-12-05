"""Polling monitor. It is periodic analysis, not tick-by-tick surveillance."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from .formatting import format_signal
from .providers.yahoo_chart import fetch_candles
from .strategy import generate_signal
from .symbols import DEFAULT_SYMBOLS
from .telegram import send_message

log = logging.getLogger(__name__)


def run_monitor(*, poll_seconds: int = 300, symbols=DEFAULT_SYMBOLS,
                telegram_token: str = "", telegram_chat_id: str = "") -> None:
    if poll_seconds < 60:
        raise ValueError("poll interval must be at least 60 seconds")
    sent: set[tuple[str, str, str]] = set()
    while True:
        for symbol in symbols:
            try:
                candles = fetch_candles(symbol)
                signal = generate_signal(symbol, candles, now=datetime.now(timezone.utc))
                if signal is None:
                    continue
                key = (signal.symbol, signal.direction, signal.generated_at.isoformat())
                if key in sent:
                    continue
                message = format_signal(signal)
                log.info("New research signal: %s %s", signal.symbol, signal.direction)
                if telegram_token and telegram_chat_id:
                    send_message(telegram_token, telegram_chat_id, message)
                else:
                    print(message, flush=True)
                sent.add(key)
            except Exception as exc:  # one provider failure must not stop the watchlist
                log.warning("%s: %s", symbol, type(exc).__name__)
        time.sleep(poll_seconds)
