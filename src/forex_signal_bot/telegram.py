"""Optional Telegram Bot API client. Never log or print the bot token."""
from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError


class TelegramError(RuntimeError):
    pass


def _call(token: str, method: str, fields: dict, *, timeout: int = 15) -> dict:
    if not token:
        raise ValueError("Telegram bot token is required")
    url = f"https://api.telegram.org/bot{token}/{method}"
    body = urlencode({
        key: json.dumps(value, separators=(",", ":")) if isinstance(value, (dict, list)) else value
        for key, value in fields.items()
    }).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        # Include Telegram's safe API description and HTTP status, never the URL
        # (which contains the secret bot token).
        try:
            error_payload = json.loads(exc.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            error_payload = {}
        description = error_payload.get("description") if isinstance(error_payload, dict) else None
        detail = f": {description}" if isinstance(description, str) else ""
        raise TelegramError(f"Telegram HTTP {exc.code} during {method}{detail}") from None
    except URLError as exc:
        reason = exc.reason
        reason_name = type(reason).__name__
        raise TelegramError(f"Telegram network error during {method} ({reason_name})") from None
    except (TimeoutError, ValueError) as exc:
        raise TelegramError(f"Telegram {type(exc).__name__} during {method}") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        description = payload.get("description") if isinstance(payload, dict) else None
        detail = f": {description}" if isinstance(description, str) else ""
        raise TelegramError(f"Telegram rejected the {method} request{detail}")
    return payload


def send_message(
    token: str, chat_id: str, text: str, *, timeout: int = 15,
    parse_mode: str | None = None, reply_markup: dict | None = None,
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
    if reply_markup is not None:
        fields["reply_markup"] = reply_markup
    _call(token, "sendMessage", fields, timeout=timeout)


def get_updates(token: str, *, offset: int | None = None) -> list[dict]:
    fields = {"timeout": 0, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        fields["offset"] = offset
    return _call(token, "getUpdates", fields, timeout=10).get("result", [])


def answer_callback_query(token: str, callback_query_id: str, text: str = "") -> None:
    fields = {"callback_query_id": callback_query_id}
    if text:
        fields["text"] = text[:200]
    _call(token, "answerCallbackQuery", fields, timeout=10)
