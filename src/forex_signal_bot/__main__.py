"""Run with: python -m forex_signal_bot"""
import logging
import os
import time

from .monitor import run_monitor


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


def main():
    _load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    poll_seconds = int(os.getenv("POLL_INTERVAL_SECONDS", "300"))
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")
    run_monitor(poll_seconds=poll_seconds, telegram_token=token, telegram_chat_id=chat_id)


if __name__ == "__main__":
    main()
