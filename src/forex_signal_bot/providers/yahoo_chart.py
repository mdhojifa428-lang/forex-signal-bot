"""Experimental public Yahoo chart adapter; unofficial and not guaranteed stable."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from ..quality import Candle

YAHOO_SYMBOLS = {
    "EURUSD": "EURUSD=X", "GBPUSD": "GBPUSD=X", "USDJPY": "USDJPY=X",
    "USDCHF": "USDCHF=X", "USDCAD": "USDCAD=X", "AUDUSD": "AUDUSD=X",
    "NZDUSD": "NZDUSD=X", "GOLD_FUTURES": "GC=F",
}


class MarketDataError(RuntimeError):
    pass


def fetch_candles(symbol: str, *, interval: str = "5m", period: str = "5d",
                  timeout: int = 15) -> list[Candle]:
    """Fetch indicative OHLC bars, quarantining the two newest intraday bars.

    Yahoo may revise an intraday bar after its nominal close. Keeping a full
    extra interval behind the newest returned bar reduces the chance that a
    forming or just-closed bar drives a paper entry. Daily history retains the
    prior one-bar discard behavior.
    """
    key = symbol.upper()
    ticker = YAHOO_SYMBOLS.get(key)
    if ticker is None:
        raise ValueError(f"unsupported symbol: {key}")
    if interval not in {"1m", "2m", "5m", "15m", "30m", "60m", "1d"}:
        raise ValueError("unsupported interval")
    if period not in {"1d", "5d", "1mo", "3mo", "1y", "2y"}:
        raise ValueError("unsupported period")
    if period in {"1y", "2y"} and interval != "1d":
        raise ValueError("1y/2y history is supported only for daily candles")
    if timeout <= 0:
        raise ValueError("timeout must be positive")

    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='')}"
           f"?range={period}&interval={interval}")
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 forex-signal-bot/0.1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise MarketDataError("market data request failed or provider rate-limited it") from exc

    try:
        chart = payload["chart"]
        if chart.get("error"):
            raise MarketDataError("Yahoo returned a chart error")
        result = chart["result"][0]
        timestamps = result["timestamp"]
        quote_data = result["indicators"]["quote"][0]
        rows = []
        for index, timestamp in enumerate(timestamps):
            values = [quote_data[field][index] for field in ("open", "high", "low", "close")]
            if any(value is None for value in values):
                continue
            volume_values = quote_data.get("volume")
            volume = volume_values[index] if volume_values is not None else None
            rows.append(Candle(
                opened_at=datetime.fromtimestamp(timestamp, tz=timezone.utc),
                open=Decimal(str(values[0])), high=Decimal(str(values[1])),
                low=Decimal(str(values[2])), close=Decimal(str(values[3])),
                volume=Decimal(str(volume)) if volume is not None else None,
            ))
    except MarketDataError:
        raise
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError) as exc:
        raise MarketDataError("provider returned an unexpected chart response") from exc

    # Yahoo can revise the newest intraday OHLC bar even after its nominal
    # close. Quarantine both the newest (possibly forming) bar and the prior
    # bar; the last candle exposed to strategies is therefore at least one
    # full interval older than the newest provider bar. Daily bars retain the
    # original one-bar discard. This is a conservative delay, not a guarantee
    # against later historical provider corrections.
    discard = 1 if interval == "1d" else 2
    if rows:
        rows = rows[:-discard] if len(rows) > discard else []
    if not rows:
        raise MarketDataError(f"provider returned no completed usable candles for {key}")
    return rows
