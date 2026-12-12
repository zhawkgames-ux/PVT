"""Scenarios, value ranges, and the user's own assumptions on top of the derived ones."""

from __future__ import annotations

import pytest

from app.finance.dcf import Assumptions, Bridge, sensitivity, value_company
from app.finance.scenarios import (
    Shifts,
    ValueRange,
    general_shifts,
    scenario_range,
    sensitivity_range,
    shifted,
)

BASE = Assumptions(  # the example worked out in test_dcf.py: 17.2182 per share
    base_revenue=1_000,
    revenue_growth=(0.1, 0.1),
    ebit_margin=(0.2, 0.2),
    tax_rate=0.25,
    depreciation_rate=0.05,
    capex_rate=0.06,
    working_capital_rate=0.1,
    wacc=0.1,
    terminal_growth=0.02,
    terminal_depreciation_share=5 / 6,
    mid_year=False,
)
BRIDGE = Bridge(
    cash=100, investments=50, debt=400, preferred_stock=20, outside_owners=30, diluted_shares=100
)


def test_shifts_move_every_year_by_points() -> None:
    changed = shifted(BASE, Shifts(growth=0.02, margin=-0.03, wacc=0.01, terminal_growth=-0.005))
    assert changed.revenue_growth == (0.12, 0.12)
    assert changed.ebit_margin == (0.17, 0.17)
    assert (changed.wacc, changed.terminal_growth) == (0.11, 0.015)
    assert (changed.tax_rate, changed.base_revenue) == (BASE.tax_rate, BASE.base_revenue)
    assert shifted(BASE, Shifts()) == BASE


def test_a_shifted_first_year_by_hand() -> None:
    """Revenue 1,120, EBIT 17% = 190.4, tax 47.6, D&A 56, capex 67.2, working capital 12."""
    changed = shifted(BASE, Shifts(growth=0.02, margin=-0.03))
    first = value_company(changed, BRIDGE).years[0].cash_flow
    assert first.free_cash_flow == pytest.approx(190.4 - 47.6 + 56 - 67.2 - 12)


def test_general_scenarios_lie_on_both_sides_of_the_base() -> None:
    bear, bull = general_shifts(BASE)
    assert (bear, bull) == (Shifts(-0.02, -0.02, 0.01), Shifts(0.02, 0.02, -0.01))
    values = [
        value_company(shifted(BASE, shifts), BRIDGE).value_per_share
        for shifts in (bear, Shifts(), bull)
    ]
    assert values[1] == pytest.approx(17.2182, abs=1e-4)
    assert values == sorted(values)


@pytest.mark.parametrize(("margin", "shift"), [(0.04, 0.005), (0.45, 0.045), (-0.3, 0.03)])
def test_the_margin_moves_in_proportion_and_bear_is_always_worse(
    margin: float, shift: float
) -> None:
    bear, bull = general_shifts(shifted(BASE, Shifts(margin=margin - 0.2)))
    assert (bear.margin, bull.margin) == (pytest.approx(-shift), pytest.approx(shift))


def test_the_sensitivity_range_is_one_step_around_the_result() -> None:
    values = sensitivity_range(sensitivity(BASE, BRIDGE))
    assert values is not None
    assert values.middle == pytest.approx(17.2182, abs=1e-4)
    corners = [
        value_company(shifted(BASE, Shifts(wacc=w, terminal_growth=g)), BRIDGE).value_per_share
        for w, g in ((0.01, -0.005), (-0.01, 0.005))
    ]
    assert [values.low, values.high] == pytest.approx(corners)


def test_no_range_where_the_model_has_no_answer() -> None:
    close = shifted(BASE, Shifts(wacc=-0.07))  # 3% against a terminal growth of 2%
    assert sensitivity_range(sensitivity(close, BRIDGE)) is None
    assert scenario_range(None, 10, 12) is None


def test_a_range_is_in_order_even_if_the_scenarios_are_not() -> None:
    assert scenario_range(12, 10, 11) == ValueRange(10, 10, 12)


def test_position_of_the_price() -> None:
    values = ValueRange(10, 12, 15)
    positions = [values.position_of(price) for price in (9.99, 10, 15, 15.01)]
    assert positions == ["below", "within", "within", "above"]
