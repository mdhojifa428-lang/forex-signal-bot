from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.nova_entry import generate_nova_signal
from forex_signal_bot.quality import Candle


def make_candles(direction="up", count=80):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = []
    price = D("4000")
    for index in range(count):
        phase = index % 14
        if direction == "up":
            move = D("0.02") if phase < 10 else D("-0.03")
        else:
            move = D("-0.02") if phase < 10 else D("0.03")
        open_price = price
        price += move
        candles.append(Candle(
            opened_at=start + timedelta(minutes=5 * index),
            open=open_price,
            high=max(open_price, price) + D("0.01"),
            low=min(open_price, price) - D("0.01"),
            close=price,
        ))
    return candles


def test_nova_independent_engine_generates_buy_without_primary_breakout():
    candles = make_candles("up")
    # Keep a prior wick above the latest close: NOVA must not need a breakout.
    prior = candles[-2]
    candles[-2] = Candle(prior.opened_at, prior.open, prior.high + D("1"), prior.low, prior.close)
    signal = generate_nova_signal(
        "GOLD_FUTURES", candles,
        now=candles[-1].opened_at + timedelta(seconds=1),
    )
    assert signal is not None
    assert signal.direction == "BUY"
    assert signal.rsi is not None and D("54") <= signal.rsi <= D("70")
    assert "no 20-candle breakout requirement" in signal.reasons
    prior_high = max(bar.high for bar in candles[-21:-1])
    assert candles[-1].close < prior_high


def test_nova_independent_engine_generates_sell_without_primary_breakout():
    candles = make_candles("down")
    # Give the synthetic downtrend realistic intrabar range so the final
    # close is within the engine's 1.25 ATR anti-chasing limit.
    for index in range(len(candles) - 14, len(candles)):
        bar = candles[index]
        candles[index] = Candle(
            bar.opened_at, bar.open,
            max(bar.open, bar.close) + D("0.04"),
            min(bar.open, bar.close) - D("0.04"),
            bar.close,
        )
    signal = generate_nova_signal(
        "GOLD_FUTURES", candles,
        now=candles[-1].opened_at + timedelta(seconds=1),
    )
    assert signal is not None
    assert signal.direction == "SELL"
    assert signal.rsi is not None and D("30") <= signal.rsi <= D("46")
    prior_low = min(bar.low for bar in candles[-21:-1])
    assert candles[-1].close > prior_low


def test_nova_engine_rejects_insufficient_or_stale_history():
    candles = make_candles()
    assert generate_nova_signal(
        "GOLD_FUTURES", candles[:40],
        now=candles[-1].opened_at + timedelta(seconds=1),
    ) is None
    assert generate_nova_signal(
        "GOLD_FUTURES", candles,
        now=candles[-1].opened_at + timedelta(hours=1),
    ) is None


def test_nova_engine_does_not_emit_in_flat_market():
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles = [
        Candle(
            opened_at=start + timedelta(minutes=5 * index),
            open=D("4000"), high=D("4000.02"),
            low=D("3999.98"), close=D("4000"),
        )
        for index in range(80)
    ]
    assert generate_nova_signal(
        "GOLD_FUTURES", candles,
        now=candles[-1].opened_at + timedelta(seconds=1),
    ) is None


def test_nova_engine_rejects_naive_now_and_invalid_timeframe():
    candles = make_candles()
    assert generate_nova_signal(
        "GOLD_FUTURES", candles, now=datetime(2026, 1, 1),
    ) is None
    try:
        generate_nova_signal(
            "GOLD_FUTURES", candles,
            now=candles[-1].opened_at + timedelta(seconds=1),
            timeframe="1m",
        )
    except ValueError as exc:
        assert "timeframe" in str(exc)
    else:
        raise AssertionError("invalid timeframe should be rejected")
