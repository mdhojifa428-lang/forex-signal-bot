import pytest
from forex_signal_bot.telegram import send_message


def test_missing_credentials_rejected():
    with pytest.raises(ValueError):
        send_message("", "channel", "hello")


def test_oversized_message_rejected():
    with pytest.raises(ValueError):
        send_message("token", "channel", "x" * 4097)
