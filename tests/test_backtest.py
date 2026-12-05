from forex_signal_bot.backtest import run_backtest


def test_empty_backtest_returns_zero_metrics():
    report = run_backtest("EURUSD", [])
    assert report.total_trades == 0
    assert report.win_rate_percent == 0
    assert report.expectancy_r == 0
    assert report.max_drawdown_r == 0
