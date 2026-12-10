"""Polling monitor. Periodic analysis, not tick-by-tick surveillance."""
from __future__ import annotations

import logging
import sqlite3
import time
from datetime import datetime, time as clock_time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .formatting import format_signal
from .market_hours import market_group, market_is_open
from .paper import (
    daily_realized_result, daily_report, list_pending_notifications, list_pending_outcome_notifications,
    list_trades, mark_notification_sent, mark_outcome_notification_sent,
    process_candle_with_notifications, register_signal,
)
from .providers.yahoo_chart import fetch_candles
from .quality import QualityConfig, check_candles
from .practice_lab import (
    list_pending_practice_alerts, list_pending_practice_reports,
    mark_practice_alert_sent, mark_practice_report_sent, process_practice_lab,
    needs_historical_research,
)
from .strategy import SUPPORTED_TIMEFRAMES, generate_signal, explain_no_signal
from .nova_scalping import create_nova_entry, process_nova_candle_with_notifications, update_nova_stops
from .nova_entry import generate_nova_signal, explain_nova_no_signal
from .gold_grid import (
    process_candle as process_gold_grid_candle,
    list_pending_notifications as list_pending_gold_grid_notifications,
    mark_notification_sent as mark_gold_grid_notification_sent,
    start_campaign as start_gold_grid_campaign,
    campaign_is_active as gold_grid_campaign_is_active,
)
from .symbols import DEFAULT_SYMBOLS
from .telegram import send_message, get_updates, answer_callback_query, TelegramError

log = logging.getLogger(__name__)
BDT = timezone(timedelta(hours=6), name="BDT")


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


def _deliver_gold_grid_notifications(*, db_path: str,
                                    telegram_token: str, telegram_chat_id: str) -> None:
    for item in list_pending_gold_grid_notifications(db_path):
        if telegram_token and telegram_chat_id:
            send_message(telegram_token, telegram_chat_id, item["message"])
        else:
            print(item["message"], flush=True)
        mark_gold_grid_notification_sent(db_path, item["id"])


def _poll_gold_grid_controls(*, token: str, allowed_chat_id: str,
                               db_path: str, offset: int | None,
                               timeframe: str = "15m",
                               point_size: Decimal = Decimal("0.01")) -> int | None:
    """Handle the owner's inline START button; resume the saved campaign, never reset it."""
    if not token or not allowed_chat_id:
        return offset
    # Polling is independent from START-button processing. A temporary
    # Telegram/network outage must not be reported as a failed campaign start,
    # and must never trigger a second request to the same unavailable API.
    try:
        updates = get_updates(token, offset=offset)
    except TelegramError as exc:
        log.warning(
            "Gold Grid Telegram polling temporarily unavailable (%s); "
            "campaign state is unchanged and polling will retry",
            type(exc).__name__,
        )
        return offset

    try:
        for update in updates:
            offset = max(offset or 0, int(update["update_id"]) + 1)
            callback = update.get("callback_query")
            if not callback:
                continue
            message = callback.get("message") or {}
            chat = message.get("chat") or {}
            if str(chat.get("id", "")) != str(allowed_chat_id):
                answer_callback_query(token, callback["id"], "Unauthorized chat")
                continue
            if callback.get("data") == "gold_grid_start":
                if not market_is_open("GOLD_FUTURES", datetime.now(timezone.utc)):
                    answer_callback_query(token, callback["id"], "Gold market is closed")
                    send_message(token, allowed_chat_id,
                                 "GOLD GRID NOT STARTED — Gold market session is closed. "
                                 "Try again when the market reopens. Existing results are preserved.")
                    continue
                candles = fetch_candles("GOLD_FUTURES", interval=timeframe)
                if not candles:
                    raise ValueError("Gold provider returned no candles")
                quality = check_candles(candles, config=QualityConfig(min_candles=1))
                if not quality.accepted:
                    raise ValueError("Gold market candle quality check failed")
                latest = candles[-1]
                max_age = 1800 if timeframe == "15m" else 900
                age = (datetime.now(timezone.utc) - latest.opened_at.astimezone(timezone.utc)).total_seconds()
                if age < 0 or age > max_age:
                    raise ValueError(f"Gold market data is stale ({int(age)} seconds)")
                result = start_gold_grid_campaign(db_path, latest, point_size=point_size)
                answer_callback_query(token, callback["id"],
                                      "Gold paper campaign started" if result["started"] else "Campaign complete")
                if result["complete"]:
                    reply = "GOLD GRID campaign is already complete (150/150). Start is disabled."
                elif result.get("entry"):
                    trade = result["entry"]
                    if result.get("already_open"):
                        reply = (f"GOLD GRID RESUMED — existing entry {trade['entry_number']}/150 remains open.\n"
                                 f"{trade['direction']} | Entry {trade['entry']} | SL {trade['stop_loss']} | TP {trade['take_profit']}\n"
                                 "Previous results preserved. Paper only; no broker orders.")
                    else:
                        reply = (f"GOLD GRID SCALPING STARTED — entry {trade['entry_number']}/150 opened.\n"
                                 f"{trade['direction']} | Market {trade['entry']} | SL {trade['stop_loss']} | TP {trade['take_profit']}\n"
                                 "One entry at a time; the next market entry opens as soon as this one closes. "
                                 "Paper only; no broker orders.")
                    _deliver_gold_grid_notifications(
                        db_path=db_path, telegram_token=token, telegram_chat_id=allowed_chat_id,
                    )
                else:
                    reply = (f"GOLD GRID SCALPING RESUMED — waiting for entry "
                             f"{result['entries'] + 1}/150. Existing results are preserved.\n"
                             "Paper only; no broker orders. The monitor must remain running.")
                send_message(token, allowed_chat_id, reply)
    except Exception as exc:
        # Keep the full exception and traceback in Termux logs so the real
        # provider/data/database failure can be diagnosed without guessing.
        log.exception("Gold Grid Telegram control/start failed: %s", exc)
        try:
            send_message(
                token, allowed_chat_id,
                "GOLD GRID NOT STARTED — diagnostic: "
                f"{type(exc).__name__}. Previous results are preserved. "
                "Check the Termux monitor output for the detailed cause."
            )
        except Exception:
            log.exception("Could not send Gold Grid start-failure notice to Telegram")
    return offset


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


def _risk_guard_reason(db_path: str, *, max_daily_loss_r: Decimal,
                       max_concurrent_signals: int) -> str | None:
    """Block new paper alerts after realized daily loss or open-signal cap."""
    realized = daily_realized_result(db_path, day=datetime.now(BDT).date())
    if realized <= -max_daily_loss_r:
        return f"daily realized result {realized:+.3f}R reached loss limit -{max_daily_loss_r}R"
    open_count = len(list_trades(db_path, status="OPEN"))
    if open_count >= max_concurrent_signals:
        return f"open paper signals {open_count} reached concurrent limit {max_concurrent_signals}"
    return None


def _maybe_send_daily_report(*, db_path: str, telegram_token: str,
                             telegram_chat_id: str, report_time: str = "21:00",
                             now: datetime | None = None) -> bool:
    """Send one durable daily paper summary at/after the configured Bangladesh time."""
    try:
        hour_text, minute_text = report_time.split(":", 1)
        cutoff = clock_time(int(hour_text), int(minute_text))
        if not (0 <= cutoff.hour <= 23 and 0 <= cutoff.minute <= 59):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("DAILY_REPORT_TIME must use HH:MM (24-hour) format")

    local_now = (now or datetime.now(timezone.utc)).astimezone(BDT)
    if local_now.time().replace(tzinfo=None) < cutoff:
        return False
    report_day = local_now.date().isoformat()

    with sqlite3.connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS daily_reports (
                report_day TEXT PRIMARY KEY,
                sent_at TEXT NOT NULL
            )
        """)
        if db.execute(
            "SELECT 1 FROM daily_reports WHERE report_day=?", (report_day,)
        ).fetchone():
            return False

    report = daily_report(db_path, day=local_now.date(), tz=BDT)
    message = (
        f"DAILY PAPER REPORT — {report['day']} (Bangladesh time)\n"
        f"Signals: {report['total']} | Open: {report['open']}\n"
        f"TP1: {report['tp1_reached']} | TP2: {report['tp2_reached']} | "
        f"TP3 complete: {report['tp3_complete']}\n"
        f"Stopped: {report['stopped']} | Time exits: {report['time_exits']}\n"
        f"Realized result: {Decimal(str(report['realized_r'])):+.3f} R\n"
        f"Pending alerts: {report['pending_notifications']}\n"
        "Paper/research estimate only; not live account profit or loss."
    )
    if telegram_token and telegram_chat_id:
        send_message(telegram_token, telegram_chat_id, message)
    else:
        print(message, flush=True)

    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT OR IGNORE INTO daily_reports(report_day,sent_at) VALUES(?,?)",
            (report_day, datetime.now(timezone.utc).isoformat()),
        )
    return True


def run_monitor(*, poll_seconds: int = 300, symbols=DEFAULT_SYMBOLS,
                telegram_token: str = "", telegram_chat_id: str = "",
                paper_db_path: str = "data/paper_trades.sqlite3",
                once: bool = False, timeframe: str = "5m",
                max_daily_loss_r: Decimal = Decimal("3.0"),
                max_concurrent_signals: int = 3,
                daily_report_time: str = "21:00",
                max_holding_bars: int = 48,
                nova_paper_db_path: str = "data/nova_150_campaign.sqlite3",
                gold_grid_db_path: str = "data/gold_grid_paper.sqlite3",
                gold_grid_point_size: Decimal = Decimal("0.01")) -> None:
    if poll_seconds < 60:
        raise ValueError("poll interval must be at least 60 seconds")
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise ValueError(f"timeframe must be one of: {', '.join(SUPPORTED_TIMEFRAMES)}")
    if max_daily_loss_r <= 0:
        raise ValueError("max_daily_loss_r must be positive")
    if max_concurrent_signals < 1:
        raise ValueError("max_concurrent_signals must be at least 1")
    if max_holding_bars < 1:
        raise ValueError("max_holding_bars must be at least 1")
    Path(paper_db_path).parent.mkdir(parents=True, exist_ok=True)
    Path(nova_paper_db_path).parent.mkdir(parents=True, exist_ok=True)
    Path(gold_grid_db_path).parent.mkdir(parents=True, exist_ok=True)
    if not gold_grid_point_size.is_finite() or gold_grid_point_size <= 0:
        raise ValueError("gold_grid_point_size must be finite and positive")
    update_offset = None
    if telegram_token and telegram_chat_id and not once:
        send_message(
            telegram_token, telegram_chat_id,
            "NAFI GOLD GRID CONTROL\nPress the button to start or resume the 150-entry paper campaign.",
            reply_markup={"inline_keyboard": [[{"text": "START GOLD SCALPING", "callback_data": "gold_grid_start"}]]},
        )
    while True:
        for symbol in symbols:
            # Gold Grid is the only enabled strategy in this operating mode.
            if symbol != "GOLD_FUTURES":
                log.info("%s: skipped; Gold Grid-only mode is enabled", symbol)
                continue
            try:
                group = market_group(symbol)
                is_open = market_is_open(symbol, datetime.now(timezone.utc))
                if not is_open:
                    changed = _status_changed(gold_grid_db_path, group, False)
                    if changed:
                        _send_session_status(
                            is_open=False, group=group, telegram_token=telegram_token,
                            telegram_chat_id=telegram_chat_id,
                        )
                    log.info("%s: market CLOSED; Gold Grid processing paused", symbol)
                    continue

                candles = fetch_candles(symbol, interval=timeframe)
                if not candles:
                    log.warning("%s: provider returned no candles", symbol)
                    continue

                quality = check_candles(candles, config=QualityConfig(min_candles=1))
                if not quality.accepted:
                    log.warning("%s: invalid market candles; Gold Grid processing suppressed (%s)",
                                symbol, "; ".join(quality.reasons))
                    continue

                max_age = 1800 if timeframe == "15m" else 900
                age = (datetime.now(timezone.utc) - candles[-1].opened_at.astimezone(timezone.utc)).total_seconds()
                if age < 0 or age > max_age:
                    log.warning("%s: stale market data (%d seconds old); Gold Grid processing suppressed",
                                symbol, int(age))
                    continue

                changed = _status_changed(gold_grid_db_path, group, True)
                if changed:
                    _send_session_status(
                        is_open=True, group=group, latest_candle=candles[-1],
                        telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                    )

                log.info("%s: Gold Grid market data OK (%d %s candles)", symbol, len(candles), timeframe)
                if gold_grid_campaign_is_active(gold_grid_db_path):
                    for candle in candles:
                        grid_result = process_gold_grid_candle(
                            gold_grid_db_path, candle, point_size=gold_grid_point_size
                        )
                        if grid_result["opened"] or grid_result["closed"] or grid_result["ambiguous"]:
                            log.info(
                                "GOLD GRID paper: opened=%d closed=%d ambiguous_bars=%d",
                                grid_result["opened"], grid_result["closed"], grid_result["ambiguous"],
                            )
                        _deliver_gold_grid_notifications(
                            db_path=gold_grid_db_path,
                            telegram_token=telegram_token, telegram_chat_id=telegram_chat_id,
                        )
                else:
                    log.info("GOLD GRID: waiting for Telegram START button; other strategies are disabled")
            except Exception as exc:
                log.warning("%s: Gold Grid scan/notification failed (%s)", symbol, type(exc).__name__)

        if once:
            return
        remaining = poll_seconds
        while remaining > 0:
            update_offset = _poll_gold_grid_controls(
                token=telegram_token, allowed_chat_id=telegram_chat_id,
                db_path=gold_grid_db_path, offset=update_offset,
                timeframe=timeframe, point_size=gold_grid_point_size,
            )
            delay = min(3, remaining)
            time.sleep(delay)
            remaining -= delay
