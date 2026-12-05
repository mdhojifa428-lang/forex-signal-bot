import pytest
from forex_signal_bot.providers.yahoo_chart import fetch_candles


def test_unknown_symbol_rejected_before_network():
    with pytest.raises(ValueError):
        fetch_candles("BTCUSD")


def test_unsupported_interval_rejected_before_network():
    with pytest.raises(ValueError):
        fetch_candles("EURUSD", interval="10m")


def test_gold_futures_symbol_is_supported():
    from forex_signal_bot.providers.yahoo_chart import YAHOO_SYMBOLS
    assert YAHOO_SYMBOLS["GOLD_FUTURES"] == "GC=F"
