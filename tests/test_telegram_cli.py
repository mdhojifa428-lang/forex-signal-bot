import pytest

from forex_signal_bot import __main__ as cli
from forex_signal_bot.telegram import TelegramError


def prepare_cli(monkeypatch):
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "test-chat")


def test_telegram_test_sends_one_message_without_starting_monitor(monkeypatch, capsys):
    prepare_cli(monkeypatch)
    sent = []

    def fake_send(token, chat_id, message):
        sent.append((token, chat_id, message))

    monkeypatch.setattr(cli, "send_message", fake_send)
    monkeypatch.setattr(
        cli, "run_monitor",
        lambda **kwargs: pytest.fail("Telegram test must not start market monitor"),
    )

    cli.main(["--telegram-test"])

    assert len(sent) == 1
    assert sent[0][0:2] == ("test-token", "test-chat")
    assert "connection test successful" in sent[0][2]
    assert "no market scan or broker order" in sent[0][2]
    assert "sent successfully" in capsys.readouterr().out


def test_telegram_test_rejects_missing_credentials_without_monitor(monkeypatch):
    monkeypatch.setattr(cli, "_load_dotenv", lambda: None)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setattr(cli, "run_monitor",
                        lambda **kwargs: pytest.fail("Market monitor must not start"))

    with pytest.raises(SystemExit, match="TELEGRAM_BOT_TOKEN"):
        cli.main(["--telegram-test"])


def test_telegram_test_reports_delivery_failure_without_starting_monitor(monkeypatch):
    prepare_cli(monkeypatch)

    def fail_send(*args, **kwargs):
        raise TelegramError("Telegram rejected the message")

    monkeypatch.setattr(cli, "send_message", fail_send)
    monkeypatch.setattr(cli, "run_monitor",
                        lambda **kwargs: pytest.fail("Market monitor must not start"))

    with pytest.raises(SystemExit, match="Telegram test failed"):
        cli.main(["--telegram-test"])
