import pytest

from forex_signal_bot import monitor


def test_monitor_rejects_poll_interval_below_provider_limit(tmp_path):
    with pytest.raises(ValueError, match="poll interval"):
        monitor.run_monitor(
            poll_seconds=30,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
        )


def test_monitor_rejects_unsupported_timeframe(tmp_path):
    with pytest.raises(ValueError, match="timeframe"):
        monitor.run_monitor(
            poll_seconds=60,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
            timeframe="1h",
        )


def test_monitor_rejects_invalid_gold_grid_point_size(tmp_path):
    from decimal import Decimal

    with pytest.raises(ValueError, match="gold_grid_point_size"):
        monitor.run_monitor(
            poll_seconds=60,
            symbols=("GOLD_FUTURES",),
            paper_db_path=str(tmp_path / "primary.sqlite"),
            gold_grid_db_path=str(tmp_path / "grid.sqlite"),
            once=True,
            gold_grid_point_size=Decimal("0"),
        )
