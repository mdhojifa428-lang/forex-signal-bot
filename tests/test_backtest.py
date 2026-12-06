from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from forex_signal_bot.backtest import run_backtest
from forex_signal_bot.quality import Candle
from forex_signal_bot.strategy import generate_signal


def _candles_with_buy_signal(next_bar_factory):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    candles = []
    price = D("100")
    for i in range(61):
        price += D("0.05")
        candles.append(Candle(
            opened_at=start + timedelta(minutes=5 * i),
            open=price - D("0.02"),
            high=price + D("0.10"),
            low=price - D("0.10"),
            close=price,
        ))

    previous_ceiling = max(c.high for c in candles[-21:-1])
    last = candles[-1]
    breakout_close = previous_ceiling + D("0.20")
    candles[-1] = Candle(
        last.opened_at, last.open, breakout_close + D("0.05"),
        last.low, breakout_close,
    )
    signal = generate_signal("EURUSD", candles, now=last.opened_at)
    assert signal is not None
    entry = breakout_close
    next_bar = next_bar_factory(
        start + timedelta(minutes=5 * 61), entry, signal.risk_distance
    )
    return candles + [next_bar]


def _tp3_bar(stamp, entry, risk):
    return Candle(
        stamp, entry, entry + risk * 4, entry + risk / 4,
        entry + risk * 3,
    )


def test_empty_backtest_returns_zero_metrics():
    report = run_backtest("EURUSD", [])
    assert report.total_trades == 0
    assert report.win_rate_percent == 0
    assert report.expectancy_r == 0
    assert report.max_drawdown_r == 0


def test_backtest_scales_out_at_all_three_targets():
    candles = _candles_with_buy_signal(_tp3_bar)
    report = run_backtest("EURUSD", candles)

    assert report.total_trades == 1
    assert report.trades[0].outcome == "TP3"
    assert abs(report.trades[0].r_multiple - D("2")) < D("1e-20")
    assert report.wins == 1
    assert abs(report.expectancy_r - D("2")) < D("1e-20")


def test_stop_wins_when_stop_and_target_are_touched_in_same_bar():
    def ambiguous_bar(stamp, entry, risk):
        return Candle(
            stamp, entry, entry + risk * 2, entry - risk * 2,
            entry,
        )

    report = run_backtest("EURUSD", _candles_with_buy_signal(ambiguous_bar))

    assert report.total_trades == 1
    assert report.trades[0].outcome == "SL"
    assert abs(report.trades[0].r_multiple - D("-1")) < D("1e-20")


def test_spread_and_slippage_reduce_backtest_returns():
    candles = _candles_with_buy_signal(_tp3_bar)
    free = run_backtest("EURUSD", candles)
    costs = run_backtest(
        "EURUSD", candles, spread=D("0.02"), slippage=D("0.01")
    )

    assert costs.total_trades == 1
    assert D("0") < costs.expectancy_r < free.expectancy_r


@pytest.mark.parametrize(
    "kwargs",
    [
        {"spread": D("-0.01")},
        {"slippage": D("-0.01")},
        {"max_holding_bars": 0},
        {"warmup": 0},
    ],
)
def test_invalid_backtest_configuration_is_rejected(kwargs):
    with pytest.raises(ValueError):
        run_backtest("EURUSD", [], **kwargs)

@pytest.mark.parametrize(
    "kwargs",
    [
        {"spread": D("NaN")},
        {"spread": D("Infinity")},
        {"slippage": D("NaN")},
        {"slippage": D("Infinity")},
    ],
)
def test_non_finite_backtest_costs_are_rejected(kwargs):
    with pytest.raises(ValueError, match="finite"):
        run_backtest("EURUSD", [], **kwargs)



def _safe_entry_bar(stamp, entry, risk):
    return Candle(stamp, entry, entry + risk / 4, entry - risk / 4, entry)


def _gap_through_buy_stop(stamp, entry, risk):
    open_price = entry - risk * 2
    return Candle(
        stamp, open_price, open_price + risk / 4,
        open_price - risk / 4, open_price - risk / 8,
    )


def test_backtest_fills_buy_stop_gap_at_bar_open():
    candles = _candles_with_buy_signal(_safe_entry_bar)
    signal = generate_signal("EURUSD", candles[:-1], now=candles[-2].opened_at)
    assert signal is not None
    gap_stamp = candles[-1].opened_at + timedelta(minutes=5)
    candles.append(_gap_through_buy_stop(gap_stamp, candles[-1].open, signal.risk_distance))

    report = run_backtest("EURUSD", candles)

    assert report.total_trades == 1
    assert report.trades[0].outcome == "SL"
    assert abs(report.trades[0].r_multiple - D("-2")) < D("1e-20")


def test_backtest_fills_sell_stop_gap_at_bar_open():
    buy_candles = _candles_with_buy_signal(_safe_entry_bar)
    signal = generate_signal("EURUSD", buy_candles[:-1], now=buy_candles[-2].opened_at)
    assert signal is not None
    gap_stamp = buy_candles[-1].opened_at + timedelta(minutes=5)
    buy_candles.append(
        _gap_through_buy_stop(gap_stamp, buy_candles[-1].open, signal.risk_distance)
    )
    # Reflect all OHLC prices to turn the BUY setup and downward gap into
    # a SELL setup and upward gap while preserving candle geometry.
    candles = [
        Candle(
            candle.opened_at,
            D("200") - candle.open,
            D("200") - candle.low,
            D("200") - candle.high,
            D("200") - candle.close,
        )
        for candle in buy_candles
    ]

    report = run_backtest("EURUSD", candles)

    assert report.total_trades == 1
    assert report.trades[0].direction == "SELL"
    assert report.trades[0].outcome == "SL"
    assert abs(report.trades[0].r_multiple - D("-2")) < D("1e-20")
