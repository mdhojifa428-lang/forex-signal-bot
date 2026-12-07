"""Readable Telegram HTML cards for paper/research signals."""
from datetime import timedelta, timezone
from html import escape

from .strategy import Signal

BDT = timezone(timedelta(hours=6), name="BDT")


def _stamp(value, zone) -> str:
    return value.astimezone(zone).strftime("%d %b %Y, %I:%M %p")


def format_signal(signal: Signal) -> str:
    """Format a compact, scan-friendly Telegram signal card."""
    tp1, tp2, tp3 = signal.take_profits
    symbol = escape(signal.symbol, quote=False)
    direction = escape(signal.direction, quote=False)
    timeframe = escape(signal.timeframe.upper(), quote=False)
    reasons = "\n".join(f"• {escape(reason, quote=False)}" for reason in signal.reasons)
    candle_utc = _stamp(signal.candle_time, timezone.utc)
    generated_bdt = _stamp(signal.generated_at, BDT)
    rsi = f"{signal.rsi:.1f}" if signal.rsi is not None else "N/A"
    trend = f"{signal.trend_strength_atr:.2f}" if signal.trend_strength_atr is not None else "N/A"
    cadence = f"{signal.median_candle_interval_seconds}s" if signal.median_candle_interval_seconds is not None else "N/A"

    return (
        f"📊 <b>FOREX SIGNAL  |  {symbol}</b>\n"
        f"<b>TIMEFRAME</b>  <code>{timeframe}</code>\n"
        "🆕 <b>STATUS: NEW SIGNAL</b> — entry reference pending review\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"<b>🟢 {direction} SETUP</b>\n"
        f"<b>ENTRY</b>      <code>{signal.entry}</code>\n"
        f"<b>STOP LOSS</b>  <code>{signal.stop_loss}</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "<b>TAKE PROFIT TARGETS</b>\n"
        f"TP1  <code>{tp1}</code>  <i>(1R)</i>\n"
        f"TP2  <code>{tp2}</code>  <i>(2R)</i>\n"
        f"TP3  <code>{tp3}</code>  <i>(3R)</i>\n"
        f"Risk distance: <code>{signal.risk_distance}</code>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"Setup alignment: <b>{signal.score}/95</b> "
        "<i>(not win probability)</i>\\n"
        "<b>MARKET CONTEXT</b>\\n"
        f"Regime: <code>{escape(signal.market_regime, quote=False)}</code> | "
        f"Momentum: <code>{escape(signal.momentum_context, quote=False)}</code>\\n"
        f"RSI(14): <code>{rsi}</code> | "
        f"Trend: <code>{trend} ATR</code>\\n"
        "<b>DATA CHECK</b>\\n"
        f"Median candle gap: <code>{cadence}</code> | "
        f"Irregular: <code>{signal.irregular_intervals}</code> | "
        f"Flat bars: <code>{signal.zero_range_candles}</code>\\n"
        f"<b>Why this signal?</b>\n{reasons}\n"
        f"\nCandle time: <code>{candle_utc} UTC</code>\n"
        f"Alert time: <code>{generated_bdt} BDT</code>\n"
        "\n<b>HOW TO USE</b>\n"
        "1. Check the live price and spread at your broker.\n"
        "2. Compare the live price with the reference entry.\n"
        "3. If price has moved far from entry, do not chase it.\n"
        "4. Review the stop and targets before any decision.\n"
        "\n<i>Paper/research signal only — no live order is placed. "
        "TP/SL outcome alerts follow the paper journal. "
        "The score is not a win rate or guarantee.</i>"
    )
