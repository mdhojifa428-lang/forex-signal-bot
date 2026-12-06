"""Run with: python -m forex_signal_bot"""
import argparse
import logging
import os
from pathlib import Path

from .monitor import run_monitor
from .paper import list_trades


def _load_dotenv(path=".env"):
    try:
        with open(path, encoding="utf-8") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass


def _print_status(paper_db: str, telegram_configured: bool) -> None:
    Path(paper_db).parent.mkdir(parents=True, exist_ok=True)
    trades = list_trades(paper_db)
    statuses = {}
    for trade in trades:
        statuses[trade["status"]] = statuses.get(trade["status"], 0) + 1
    pending = sum(trade["notification_status"] == "PENDING" for trade in trades)

    print("Forex Signal Bot — local status")
    print(f"Telegram: {'configured' if telegram_configured else 'not configured'}")
    print(f"Total paper signals: {len(trades)}")
    print(f"Open paper trades: {statuses.get('OPEN', 0)}")
    print(f"TP3 completed: {statuses.get('TP3_COMPLETE', 0)}")
    print(f"Stopped: {statuses.get('STOPPED', 0)}")
    print(f"Pending notifications: {pending}")
    print("Trading mode: signal-only / paper journal; no broker orders")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Forex and Gold Futures signal monitor"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--once",
        action="store_true",
        help="scan the watchlist once and exit",
    )
    mode.add_argument(
        "--status",
        action="store_true",
        help="show local paper-trading and notification status without market requests",
    )
    args = parser.parse_args(argv)

    _load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    poll_seconds = int(os.getenv("POLL_INTERVAL_SECONDS", "300"))
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    paper_db = os.getenv("PAPER_DB_PATH", "data/paper_trades.sqlite3")

    if args.status:
        _print_status(paper_db, bool(token and chat_id))
        return

    run_monitor(
        poll_seconds=poll_seconds,
        telegram_token=token,
        telegram_chat_id=chat_id,
        paper_db_path=paper_db,
        once=args.once,
    )


if __name__ == "__main__":
    main()
