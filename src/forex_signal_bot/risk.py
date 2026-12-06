"""Broker-agnostic position sizing helpers for research and education.

The caller must supply the correct contract-specific value per price unit.
This module does not infer lot sizes, pip values, leverage, or broker rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN

D = Decimal


@dataclass(frozen=True)
class PositionSize:
    risk_budget: Decimal
    stop_distance: Decimal
    units: Decimal
    estimated_risk: Decimal
    unused_risk_budget: Decimal


def calculate_position_size(
    *,
    account_equity: Decimal,
    risk_percent: Decimal,
    entry: Decimal,
    stop_loss: Decimal,
    value_per_price_unit_per_unit: Decimal,
    unit_step: Decimal = D("1"),
    max_units: Decimal | None = None,
) -> PositionSize:
    """Calculate units so a stop-out's modeled loss stays within risk budget.

    value_per_price_unit_per_unit expresses account-currency loss for a
    one-unit position when price moves by one full quoted price unit.
    Supply broker/instrument-specific conversion and contract data yourself.
    Fees, spread, slippage, gaps, leverage and margin are not included.
    """
    values = {
        "account_equity": account_equity,
        "risk_percent": risk_percent,
        "entry": entry,
        "stop_loss": stop_loss,
        "value_per_price_unit_per_unit": value_per_price_unit_per_unit,
        "unit_step": unit_step,
    }
    if max_units is not None:
        values["max_units"] = max_units
    for name, value in values.items():
        if not value.is_finite():
            raise ValueError(f"{name} must be finite")

    if account_equity <= 0:
        raise ValueError("account_equity must be positive")
    if risk_percent <= 0 or risk_percent > 100:
        raise ValueError("risk_percent must be greater than 0 and at most 100")
    if entry <= 0 or stop_loss <= 0 or entry == stop_loss:
        raise ValueError("entry and stop_loss must be positive and different")
    if value_per_price_unit_per_unit <= 0:
        raise ValueError("value_per_price_unit_per_unit must be positive")
    if unit_step <= 0:
        raise ValueError("unit_step must be positive")
    if max_units is not None and max_units <= 0:
        raise ValueError("max_units must be positive when supplied")

    budget = account_equity * risk_percent / D("100")
    distance = abs(entry - stop_loss)
    raw_units = budget / (distance * value_per_price_unit_per_unit)
    stepped_units = (raw_units / unit_step).to_integral_value(
        rounding=ROUND_DOWN
    ) * unit_step
    if max_units is not None:
        capped_units = (max_units / unit_step).to_integral_value(
            rounding=ROUND_DOWN
        ) * unit_step
        stepped_units = min(stepped_units, capped_units)

    estimated_risk = stepped_units * distance * value_per_price_unit_per_unit
    return PositionSize(
        risk_budget=budget,
        stop_distance=distance,
        units=stepped_units,
        estimated_risk=estimated_risk,
        unused_risk_budget=budget - estimated_risk,
    )
