from datetime import datetime, timezone
from decimal import Decimal as D

from forex_signal_bot.formatting import format_signal
from forex_signal_bot.strategy import Signal


def make_signal(timeframe="5m"):
    now = datetime(2026, 12, 7, 7, 30, tzinfo=timezone.utc)
    return Signal(
        symbol="EURUSD",
        direction="BUY",
        entry=D("1.17000"),
        stop_loss=D("1.16850"),
        take_profits=(D("1.17150"), D("1.17300"), D("1.17450")),
        risk_distance=D("0.00150"),
        score=78,
        reasons=("20/50 EMA trend alignment", "20-candle close breakout"),
        generated_at=now,
        candle_time=now,
        timeframe=timeframe,
    )


def test_signal_card_has_clear_order_timeframe_status_and_usage_instructions():
    message = format_signal(make_signal("15m"))
    assert "<b>FOREX SIGNAL  |  EURUSD</b>" in message
    assert "<b>TIMEFRAME</b>  <code>15M</code>" in message
    assert "STATUS: NEW SIGNAL" in message
    assert "<b>ENTRY</b>" in message
    assert "<b>STOP LOSS</b>" in message
    assert "TP1" in message and "TP2" in message and "TP3" in message
    assert "do not chase it" in message
    assert "TP/SL outcome alerts" in message
    assert "not a win rate" in message
    assert "<b>MARKET CONTEXT</b>" in message
    assert "<b>DATA CHECK</b>" in message


def test_signal_card_escapes_dynamic_html():
    signal = make_signal()
    signal = Signal(**{
        **signal.__dict__,
        "symbol": "EUR&<USD",
        "reasons": ("A&B < C",),
    })
    message = format_signal(signal)
    assert "EUR&amp;&lt;USD" in message
    assert "A&amp;B &lt; C" in message
