from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

from forex_signal_bot.quality import Candle, QualityConfig
from forex_signal_bot.strategy import generate_signal


def make_candles(direction="up"):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    candles = []
    price = D("100")
    for i in range(75):
        if direction == "up":
            price += D("0.05")
        else:
            price -= D("0.05")
        candles.append(Candle(
            opened_at=start + timedelta(minutes=5*i),
            open=price - D("0.02"), high=price + D("0.10"),
            low=price - D("0.10"), close=price,
        ))
    last = candles[-1]
    if direction == "up":
        candles[-1] = Candle(last.opened_at, last.open, last.close + D("2"),
                             last.low, last.close + D("2"))
    else:
        candles[-1] = Candle(last.opened_at, last.open, last.high,
                             last.close - D("2"), last.close - D("2"))
    return candles


def test_insufficient_history_returns_no_signal():
    candles = make_candles()[:30]
    assert generate_signal("EURUSD", candles, now=datetime.now(timezone.utc)) is None


def test_signal_levels_are_ordered_for_buy():
    candles = make_candles("up")
    signal = generate_signal(
        "EURUSD", candles, now=candles[-1].opened_at + timedelta(seconds=1),
        quality_config=QualityConfig(min_candles=60),
    )
    assert signal is not None
    assert signal.direction == "BUY"
    assert signal.stop_loss < signal.entry
    assert signal.entry < signal.take_profits[0] < signal.take_profits[1] < signal.take_profits[2]
    assert 60 <= signal.score <= 95
    assert signal.market_regime in {"UPTREND", "DOWNTREND", "RANGE", "TRANSITION"}
    assert signal.momentum_context in {"OVERBOUGHT", "OVERSOLD", "BULLISH", "BEARISH", "NEUTRAL"}
    assert signal.rsi is not None and D("0") <= signal.rsi <= D("100")
    assert signal.trend_strength_atr is not None and signal.trend_strength_atr >= 0
    assert signal.median_candle_interval_seconds == 300
    assert signal.irregular_intervals == 0
    assert signal.zero_range_candles == 0


def test_signal_levels_are_ordered_for_sell():
    candles = make_candles("down")
    signal = generate_signal(
        "EURUSD", candles, now=candles[-1].opened_at + timedelta(seconds=1),
        quality_config=QualityConfig(min_candles=60),
    )
    assert signal is not None
    assert signal.direction == "SELL"
    assert signal.take_profits[2] < signal.take_profits[1] < signal.take_profits[0] < signal.entry
    assert signal.entry < signal.stop_loss


def test_score_is_not_encoded_as_probability():
    assert "probability" not in generate_signal.__doc__.lower()


def test_stale_candles_are_rejected():
    candles = make_candles("up")
    now = candles[-1].opened_at + timedelta(hours=2)
    assert generate_signal("EURUSD", candles, now=now) is None


def test_no_signal_explanation_identifies_unmet_breakout_and_ema_gates():
    from forex_signal_bot.strategy import explain_no_signal

    candles = make_candles("up")
    # Replace the breakout candle with an ordinary trend candle.
    last = candles[-1]
    candles[-1] = Candle(
        last.opened_at, last.open, last.high, last.low, last.close - D("2")
    )
    explanation = explain_no_signal(candles)
    assert "BUY breakout not confirmed" in explanation
    assert "SELL EMA20 is not below EMA50" in explanation
    assert "BUY gates:" in explanation
    assert "SELL gates:" in explanation


def test_no_signal_explanation_handles_insufficient_history():
    from forex_signal_bot.strategy import explain_no_signal

    assert "insufficient candles" in explain_no_signal(make_candles()[:30])
