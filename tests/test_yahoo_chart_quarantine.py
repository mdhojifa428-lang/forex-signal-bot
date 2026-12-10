from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pytest

from forex_signal_bot.providers import yahoo_chart


def _payload(count: int, *, start: int = 1_800_000_000) -> dict:
    timestamps = [start + index * 900 for index in range(count)]
    values = [float(index + 1) for index in range(count)]
    return {
        "chart": {
            "error": None,
            "result": [{
                "timestamp": timestamps,
                "indicators": {
                    "quote": [{
                        "open": values,
                        "high": [value + 1 for value in values],
                        "low": [value - 1 for value in values],
                        "close": [value + 0.5 for value in values],
                        "volume": [100] * count,
                    }]
                },
            }],
        }
    }


def _mock_yahoo(monkeypatch, payload: dict) -> None:
    body = json.dumps(payload).encode("utf-8")
    monkeypatch.setattr(yahoo_chart, "urlopen", lambda *args, **kwargs: io.BytesIO(body))


def test_intraday_fetch_quarantines_two_newest_bars(monkeypatch):
    _mock_yahoo(monkeypatch, _payload(5))

    candles = yahoo_chart.fetch_candles("GOLD_FUTURES", interval="15m")

    assert len(candles) == 3
    assert candles[-1].opened_at == datetime.fromtimestamp(
        1_800_000_000 + 2 * 900, tz=timezone.utc
    )


def test_daily_fetch_keeps_original_single_bar_discard(monkeypatch):
    _mock_yahoo(monkeypatch, _payload(4))

    candles = yahoo_chart.fetch_candles("GOLD_FUTURES", interval="1d")

    assert len(candles) == 3


def test_intraday_fetch_rejects_payload_with_only_quarantined_bars(monkeypatch):
    _mock_yahoo(monkeypatch, _payload(2))

    with pytest.raises(yahoo_chart.MarketDataError, match="no completed usable candles"):
        yahoo_chart.fetch_candles("GOLD_FUTURES", interval="15m")
