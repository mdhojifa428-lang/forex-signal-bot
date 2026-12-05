"""Telegram-friendly plain-text formatting."""
from decimal import Decimal
from .strategy import Signal


def format_signal(signal: Signal) -> str:
    tp1, tp2, tp3 = signal.take_profits
    return (
        f"FOREX RESEARCH SIGNAL — {signal.symbol}\n"
        f"Direction: {signal.direction}\n"
        f"Entry (reference): {signal.entry}\n"
        f"Stop Loss: {signal.stop_loss}\n"
        f"TP1 (1R): {tp1}\nTP2 (2R): {tp2}\nTP3 (3R): {tp3}\n"
        f"Rule-alignment score: {signal.score}/95 (not a win probability)\n"
        f"Reasons: {', '.join(signal.reasons)}\n"
        "Paper/research only. Verify broker price, spread and execution before any decision."
    )
