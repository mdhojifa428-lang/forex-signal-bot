#!/usr/bin/env bash
# One-command launcher for the Forex Signal Bot on Termux.
set -Eeuo pipefail

cd "$(dirname "$0")"

if ! command -v python >/dev/null 2>&1; then
  echo "ERROR: Python is not installed. In Termux run: pkg install python"
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example."
  echo "Add TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID, then run this command again."
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  echo "Creating the project virtual environment..."
  python -m venv .venv
fi

echo "Checking/installing the bot..."
.venv/bin/python -m pip install --disable-pip-version-check -e .

echo "Checking Telegram configuration..."
.venv/bin/python - <<'PY'
import os
from forex_signal_bot.__main__ import _load_dotenv

_load_dotenv()
missing = [
    name for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")
    if not os.environ.get(name, "").strip()
]
if missing:
    print("ERROR: Telegram settings are missing from .env: " + ", ".join(missing))
    raise SystemExit(2)
print("Telegram settings: configured (credentials hidden)")
PY

echo "Starting Forex Signal Bot. Press Ctrl+C to stop."
exec .venv/bin/python -m forex_signal_bot "$@"
