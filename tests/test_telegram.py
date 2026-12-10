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


def test_html_parse_mode_is_included_only_when_requested(monkeypatch):
    from urllib.parse import parse_qs

    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"ok": true}'

    def fake_urlopen(request, timeout):
        captured["fields"] = parse_qs(request.data.decode())
        return Response()

    monkeypatch.setattr(telegram, "urlopen", fake_urlopen)
    send_message("token", "channel", "<b>BUY</b>", parse_mode="HTML")

    assert captured["fields"]["parse_mode"] == ["HTML"]
    assert captured["fields"]["text"] == ["<b>BUY</b>"]


def test_unsupported_parse_mode_is_rejected():
    with pytest.raises(ValueError, match="parse_mode"):
        send_message("token", "channel", "hello", parse_mode="Markdown")



def test_http_error_includes_safe_telegram_description_without_token(monkeypatch):
    from io import BytesIO
    from urllib.error import HTTPError

    def fail(*args, **kwargs):
        raise HTTPError(
            "https://api.telegram.org/botSECRET_TOKEN/getUpdates",
            409, "Conflict", {}, BytesIO(b'{"ok":false,"description":"Conflict: another getUpdates request is active"}'),
        )

    monkeypatch.setattr(telegram, "urlopen", fail)
    with pytest.raises(TelegramError, match="HTTP 409.*another getUpdates") as error:
        telegram.get_updates("SECRET_TOKEN")

    assert "SECRET_TOKEN" not in str(error.value)


def test_network_error_reports_reason_type_without_secret(monkeypatch):
    from urllib.error import URLError

    def fail(*args, **kwargs):
        raise URLError(TimeoutError())

    monkeypatch.setattr(telegram, "urlopen", fail)
    with pytest.raises(TelegramError, match="network error.*TimeoutError") as error:
        telegram.get_updates("SECRET_TOKEN")

    assert "SECRET_TOKEN" not in str(error.value)
