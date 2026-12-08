"""Weekly session guard for FX pairs and Yahoo Gold Futures (GC=F).

This models regular weekly sessions in America/New_York. It is not an
exchange-holiday calendar and must not be treated as a broker availability feed.
"""
from datetime import datetime, time
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
FX_SYMBOLS = {
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF",
    "USDCAD", "AUDUSD", "NZDUSD",
}


def market_is_open(symbol: str, now: datetime) -> bool:
    """Return whether the symbol is inside its regular weekly session."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(NEW_YORK)
    weekday = local.weekday()  # Monday=0, Sunday=6
    clock = local.time().replace(tzinfo=None)
    key = symbol.upper()

    if key in FX_SYMBOLS:
        if weekday == 5:
            return False
        if weekday == 6:
            return clock >= time(17, 0)
        if weekday == 4:
            return clock < time(17, 0)
        return True

    if key == "GOLD_FUTURES":
        if weekday == 5:
            return False
        if weekday == 6:
            return clock >= time(18, 0)
        if weekday == 4:
            return clock < time(17, 0)
        return not (time(17, 0) <= clock < time(18, 0))

    raise ValueError(f"unsupported market symbol: {key}")


def market_group(symbol: str) -> str:
    key = symbol.upper()
    if key in FX_SYMBOLS:
        return "FOREX"
    if key == "GOLD_FUTURES":
        return "GOLD_FUTURES"
    raise ValueError(f"unsupported market symbol: {key}")
