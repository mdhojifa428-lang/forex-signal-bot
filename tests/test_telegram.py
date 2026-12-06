import pytest

from forex_signal_bot import telegram
from forex_signal_bot.telegram import TelegramError, send_message


def test_missing_credentials_rejected():
    with pytest.raises(ValueError):
        send_message("", "channel", "hello")


def test_oversized_message_rejected():
    with pytest.raises(ValueError):
        send_message("token", "channel", "x" * 4097)


def test_non_positive_timeout_rejected():
    with pytest.raises(ValueError, match="timeout"):
        send_message("token", "channel", "hello", timeout=0)


@pytest.mark.parametrize("body", [b"[]", b"null", b'{"ok": false}'])
def test_invalid_or_rejected_api_response_raises_telegram_error(monkeypatch, body):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return body

    monkeypatch.setattr(telegram, "urlopen", lambda *args, **kwargs: Response())

    with pytest.raises(TelegramError):
        send_message("token", "channel", "hello")


def test_successful_api_response_returns_normally(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"ok": true, "result": {"message_id": 1}}'

    monkeypatch.setattr(telegram, "urlopen", lambda *args, **kwargs: Response())

    assert send_message("token", "channel", "hello") is None
