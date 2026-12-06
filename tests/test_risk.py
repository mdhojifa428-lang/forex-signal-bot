from decimal import Decimal as D

import pytest

from forex_signal_bot.risk import calculate_position_size


def test_position_size_respects_risk_budget_and_step():
    result = calculate_position_size(
        account_equity=D("10000"),
        risk_percent=D("1"),
        entry=D("1.1050"),
        stop_loss=D("1.1000"),
        value_per_price_unit_per_unit=D("1"),
        unit_step=D("1000"),
    )

    assert result.risk_budget == D("100")
    assert result.stop_distance == D("0.0050")
    assert result.units == D("20000")
    assert result.estimated_risk == D("100")
    assert result.unused_risk_budget == 0


def test_position_size_rounds_down_and_obeys_maximum():
    result = calculate_position_size(
        account_equity=D("10000"),
        risk_percent=D("1"),
        entry=D("2000"),
        stop_loss=D("1990"),
        value_per_price_unit_per_unit=D("0.01"),
        unit_step=D("1"),
        max_units=D("75"),
    )

    assert result.units == D("75")
    assert result.estimated_risk == D("7.50")
    assert result.unused_risk_budget == D("92.50")


def test_position_size_can_be_zero_when_minimum_step_exceeds_budget():
    result = calculate_position_size(
        account_equity=D("100"),
        risk_percent=D("0.1"),
        entry=D("1.1"),
        stop_loss=D("1.0"),
        value_per_price_unit_per_unit=D("1"),
        unit_step=D("1000"),
    )

    assert result.units == 0
    assert result.estimated_risk == 0
    assert result.unused_risk_budget == result.risk_budget


@pytest.mark.parametrize(
    "overrides",
    [
        {"account_equity": D("0")},
        {"risk_percent": D("0")},
        {"risk_percent": D("100.1")},
        {"entry": D("0")},
        {"stop_loss": D("1.1")},
        {"value_per_price_unit_per_unit": D("0")},
        {"unit_step": D("0")},
        {"max_units": D("-1")},
        {"risk_percent": D("NaN")},
    ],
)
def test_invalid_position_sizing_inputs_are_rejected(overrides):
    values = {
        "account_equity": D("1000"),
        "risk_percent": D("1"),
        "entry": D("1.1"),
        "stop_loss": D("1.0"),
        "value_per_price_unit_per_unit": D("1"),
        "unit_step": D("1"),
    }
    values.update(overrides)
    with pytest.raises(ValueError):
        calculate_position_size(**values)
