"""Optional Telegram Bot API publisher. Never log or print the bot token."""
from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


class TelegramError(RuntimeError):
    pass


def send_message(
    token: str, chat_id: str, text: str, *, timeout: int = 15,
    parse_mode: str | None = None,
) -> None:
    if not token or not chat_id:
        raise ValueError("Telegram token and chat ID are required")
    if len(text) > 4096:
        raise ValueError("Telegram message exceeds 4096 characters")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    if parse_mode not in (None, "HTML"):
        raise ValueError("parse_mode must be None or HTML")
    fields = {"chat_id": chat_id, "text": text}
    if parse_mode:
        fields["parse_mode"] = parse_mode
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = urlencode(fields).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError):
        # Avoid including request URLs in exceptions because they contain the token.
        raise TelegramError("Telegram request failed; check network and bot configuration") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise TelegramError("Telegram rejected the message; check chat ID and bot permissions")
