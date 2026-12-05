"""Polling monitor. Periodic analysis, not tick-by-tick surveillance."""
from __future__ import annotations

import logging
import time
from pathlib import Path
from datetime import datetime, timezone

from .formatting import format_signal
from .paper import process_candle, register_signal
from .providers.yahoo_chart import fetch_candles
from .strategy import generate_signal
from .symbols import DEFAULT_SYMBOLS
from .telegram import send_message

log = logging.getLogger(__name__)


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
                candles = fetch_candles(symbol)
                log.info("%s: market data OK (%d candles)", symbol, len(candles))
                # Update older paper positions before registering a signal from this candle.
                process_candle(paper_db_path, symbol, candles[-1])
                signal = generate_signal(symbol, candles, now=datetime.now(timezone.utc))
                if signal is None:
                    log.info("%s: no signal (strategy conditions not met)", symbol)
                    continue
                if not register_signal(paper_db_path, signal):
                    log.info("%s: duplicate signal skipped", symbol)
                    continue
                message = format_signal(signal)
                log.info("New paper signal: %s %s", signal.symbol, signal.direction)
                if telegram_token and telegram_chat_id:
                    send_message(telegram_token, telegram_chat_id, message)
                else:
                    print(message, flush=True)
            except Exception as exc:  # one provider failure must not stop the watchlist
                log.warning("%s: data/analysis failed (%s)", symbol, type(exc).__name__)
        if once:
            return
        time.sleep(poll_seconds)
