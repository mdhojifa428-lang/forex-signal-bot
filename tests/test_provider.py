import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from forex_signal_bot.providers import yahoo_chart
from forex_signal_bot.providers.yahoo_chart import MarketDataError, fetch_candles


def test_unknown_symbol_rejected_before_network():
    with pytest.raises(ValueError):
        fetch_candles("BTCUSD")


def test_unsupported_interval_rejected_before_network():
    with pytest.raises(ValueError):
        fetch_candles("EURUSD", interval="10m")


def test_non_positive_timeout_rejected_before_network():
    with pytest.raises(ValueError):
        fetch_candles("EURUSD", timeout=0)


def test_gold_futures_symbol_is_supported():
    assert yahoo_chart.YAHOO_SYMBOLS["GOLD_FUTURES"] == "GC=F"


def test_fetch_quarantines_two_newest_intraday_candles(monkeypatch):
    timestamps = [1_700_000_000, 1_700_000_300, 1_700_000_600]
    payload = {
        "chart": {
            "result": [{
                "timestamp": timestamps,
                "indicators": {
                    "quote": [{
                        "open": [1.1, 1.2, 1.3],
                        "high": [1.3, 1.4, 1.5],
                        "low": [1.0, 1.1, 1.2],
                        "close": [1.2, 1.3, 1.4],
                        "volume": [10, 20, 30],
                    }]
                },
            }],
            "error": None,
        }
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(yahoo_chart, "urlopen", lambda *args, **kwargs: FakeResponse())

    candles = fetch_candles("EURUSD")

    assert len(candles) == 1
    assert candles[0].opened_at == datetime.fromtimestamp(timestamps[0], tz=timezone.utc)
    assert candles[0].close == Decimal("1.2")


def test_chart_error_is_reported(monkeypatch):
    payload = {"chart": {"result": None, "error": {"code": "Not Found"}}}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(yahoo_chart, "urlopen", lambda *args, **kwargs: FakeResponse())

    with pytest.raises(MarketDataError):
        fetch_candles("EURUSD")


def test_malformed_chart_payload_is_reported(monkeypatch):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({}).encode("utf-8")

    monkeypatch.setattr(yahoo_chart, "urlopen", lambda *args, **kwargs: FakeResponse())

    with pytest.raises(MarketDataError):
        fetch_candles("EURUSD")


def test_fetch_rejects_single_bar_because_it_cannot_be_confirmed_complete(monkeypatch):
    payload = {
        "chart": {
            "result": [{
                "timestamp": [1_700_000_000],
                "indicators": {"quote": [{
                    "open": [1.1], "high": [1.2], "low": [1.0],
                    "close": [1.15], "volume": [10],
                }]},
            }],
            "error": None,
        }
    }

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(yahoo_chart, "urlopen", lambda *args, **kwargs: FakeResponse())

    with pytest.raises(MarketDataError, match="no completed usable candles"):
        fetch_candles("EURUSD")
