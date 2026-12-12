"""The DCF model against figures worked out by hand, and properties that always have to hold."""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.finance.dcf import (
    Assumptions,
    Bridge,
    DcfInputError,
    review,
    sensitivity,
    value_company,
)

# Revenue 1,000; grows 10% twice. All other numbers are chosen so that they can be checked on paper.
BASE = Assumptions(
    base_revenue=1_000,
    revenue_growth=(0.10, 0.10),
    ebit_margin=(0.20, 0.20),
    tax_rate=0.25,
    depreciation_rate=0.05,
    capex_rate=0.06,
    working_capital_rate=0.10,
    wacc=0.10,
    terminal_growth=0.02,
    terminal_depreciation_share=5 / 6,  # so that D&A stays at 5% of revenue
    mid_year=False,
)
BRIDGE = Bridge(
    cash=100,
    investments=50,
    debt=400,
    preferred_stock=20,
    outside_owners=30,
    diluted_shares=100,
)


def test_worked_example() -> None:
    result = value_company(BASE, BRIDGE)

    first, second = (year.cash_flow for year in result.years)
    # 1,100 x 20% = 220 EBIT, 55 tax, +55 D&A, -66 capex, -10% of 100 more revenue
    assert (first.revenue, first.ebit, first.tax) == pytest.approx((1_100, 220, 55))
    assert first.free_cash_flow == pytest.approx(220 - 55 + 55 - 66 - 10)  # 144
    # 1,210 x 20% = 242, 60.5 tax, +60.5, -72.6, -11
    assert second.free_cash_flow == pytest.approx(158.4)
    # The year after: 1,234.2 x 20% = 246.84, 61.71 tax, +61.71, -74.052, -2.42
    assert result.terminal_year.free_cash_flow == pytest.approx(170.368)
    assert result.terminal_value == pytest.approx(2_129.6)  # 170.368 / (10% - 2%)

    # 144/1.1 + 158.4/1.21 + 2129.6/1.21 = 130.909 + 130.909 + 1760
    assert result.enterprise_value == pytest.approx(2_021.8182, abs=1e-4)
    assert result.equity_value == pytest.approx(2_021.8182 + 150 - 450, abs=1e-4)
    assert result.value_per_share == pytest.approx(17.2182, abs=1e-4)
    assert result.terminal_share == pytest.approx(1_760 / 2_021.8182, abs=1e-6)
    assert result.terminal_ebitda_multiple == pytest.approx(2_129.6 / 302.5)


def test_constant_growth_equals_the_gordon_formula_for_any_horizon() -> None:
    """If nothing changes after year one, the length of the projection can't matter."""
    for years in (1, 5, 10):
        steady = replace(
            BASE, revenue_growth=(0.02,) * years, ebit_margin=(0.20,) * years, wacc=0.09
        )
        cash_flow = 1_020 * (0.20 * 0.75 + 0.05 - 0.06) - 20 * 0.10
        assert value_company(steady, BRIDGE).enterprise_value == pytest.approx(cash_flow / 0.07)


def test_an_expansion_ends_with_the_projection() -> None:
    """Capex 12%, D&A 5%: afterwards capex falls to 5% / (5/6) = 6%, and profit stays the same."""
    expanding = value_company(replace(BASE, capex_rate=0.12), BRIDGE)
    assert expanding.years[-1].cash_flow.capex == pytest.approx(1_210 * 0.12)
    assert expanding.terminal_year.free_cash_flow == pytest.approx(170.368)


def test_amortization_of_acquisitions_runs_out_after_the_projection() -> None:
    """D&A 15%, capex 6%: afterwards D&A is 5%, so the margin rises from 20% to 30%."""
    terminal = value_company(replace(BASE, depreciation_rate=0.15), BRIDGE).terminal_year
    assert terminal.margin == pytest.approx(0.30)
    assert terminal.depreciation == pytest.approx(1_234.2 * 0.05)
    assert terminal.free_cash_flow == pytest.approx(1_234.2 * (0.30 * 0.75 - 0.01) - 2.42)


def test_mid_year_is_worth_half_a_year_of_return_more() -> None:
    end_of_year = value_company(BASE, BRIDGE).enterprise_value
    mid_year = value_company(replace(BASE, mid_year=True), BRIDGE).enterprise_value
    assert mid_year == pytest.approx(end_of_year * 1.1**0.5)


@pytest.mark.parametrize(
    ("change", "is_higher"),
    [
        ({"wacc": 0.11}, False),
        ({"terminal_growth": 0.03}, True),
        ({"tax_rate": 0.30}, False),
        ({"capex_rate": 0.08}, False),
        ({"working_capital_rate": 0.20}, False),
        ({"ebit_margin": (0.20, 0.22)}, True),
        ({"revenue_growth": (0.12, 0.10)}, True),
    ],
)
def test_value_moves_in_the_right_direction(change: dict, is_higher: bool) -> None:
    before = value_company(BASE, BRIDGE).enterprise_value
    after = value_company(replace(BASE, **change), BRIDGE).enterprise_value
    assert (after > before) is is_higher


def test_financing_changes_equity_value_but_not_enterprise_value() -> None:
    more_debt = value_company(BASE, replace(BRIDGE, debt=500))
    before = value_company(BASE, BRIDGE)
    assert more_debt.enterprise_value == before.enterprise_value
    assert before.equity_value is not None and more_debt.equity_value is not None
    assert more_debt.equity_value == pytest.approx(before.equity_value - 100)


def test_losses_bring_no_tax_refund() -> None:
    result = value_company(replace(BASE, ebit_margin=(-0.10, 0.20)), BRIDGE)
    assert (result.years[0].cash_flow.tax, result.years[0].cash_flow.ebit) == (0, -110)


@pytest.mark.parametrize(
    "item", ["cash", "investments", "debt", "preferred_stock", "outside_owners"]
)
def test_an_unknown_bridge_item_is_not_treated_as_zero(item: str) -> None:
    result = value_company(BASE, replace(BRIDGE, **{item: None}))
    assert result.enterprise_value > 0
    assert (result.equity_value, result.value_per_share) == (None, None)


def test_without_shares_there_is_equity_value_but_no_value_per_share() -> None:
    result = value_company(BASE, replace(BRIDGE, diluted_shares=None))
    assert result.equity_value is not None
    assert result.value_per_share is None


def test_sensitivity_matches_separate_valuations() -> None:
    table = sensitivity(BASE, BRIDGE)
    assert table.waccs == (0.08, 0.09, 0.10, 0.11, 0.12)
    assert table.terminal_growths == (0.01, 0.015, 0.02, 0.025, 0.03)
    assert table.values[2][2] == value_company(BASE, BRIDGE).value_per_share
    corner = value_company(replace(BASE, wacc=0.08, terminal_growth=0.03), BRIDGE)
    assert table.values[0][4] == corner.value_per_share
    for row in table.values:
        assert list(row) == sorted(row)  # more growth, more value
    for column in zip(*table.values, strict=True):
        assert list(column) == sorted(column, reverse=True)  # higher WACC, less value


def test_sensitivity_leaves_impossible_combinations_blank() -> None:
    table = sensitivity(replace(BASE, wacc=0.05, terminal_growth=0.03), BRIDGE)
    # 3% WACC: possible with 2% and 2.5% growth, but not with 3% or more.
    assert [value is not None for value in table.values[0]] == [True, True, False, False, False]


def test_sensitivity_shows_enterprise_value_while_the_bridge_is_incomplete() -> None:
    table = sensitivity(BASE, replace(BRIDGE, debt=None))
    assert not table.is_per_share
    assert table.values[2][2] == value_company(BASE, BRIDGE).enterprise_value


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"terminal_growth": 0.10}, "has to be lower than the discount rate"),
        ({"wacc": 0.0}, "between 1% and 50%"),
        ({"base_revenue": 0}, "needs revenue"),
        ({"revenue_growth": ()}, "1 to 10 years"),
        ({"ebit_margin": (0.2,)}, "one value for every projected year"),
        ({"tax_rate": 21}, "The tax rate has to be between 0% and 60%"),
        ({"capex_rate": float("nan")}, "has to be a number"),
        ({"capex_rate": -0.01}, "Capital expenditures"),
    ],
)
def test_impossible_assumptions_are_refused(change: dict, message: str) -> None:
    with pytest.raises(DcfInputError, match=message):
        value_company(replace(BASE, **change), BRIDGE)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"diluted_shares": 0}, "above zero"),
        ({"debt": -1}, "Debt can't be negative"),
        ({"cash": float("inf")}, "has to be a number"),
    ],
)
def test_impossible_bridge_items_are_refused(change: dict, message: str) -> None:
    with pytest.raises(DcfInputError, match=message):
        value_company(BASE, replace(BRIDGE, **change))


def _remarks(**changes: object) -> str:
    assumptions = replace(BASE, **changes)  # type: ignore[arg-type]
    return " ".join(note.text for note in review(assumptions, value_company(assumptions, BRIDGE)))


def test_review_questions_doubtful_assumptions() -> None:
    assert "outgrows the whole economy" in _remarks(terminal_growth=0.045)
    assert "close to terminal growth" in _remarks(wacc=0.045)
    assert "87% of the enterprise value" in _remarks()
    assert "fall from 12.0% to 6.0%" in _remarks(capex_rate=0.12)
    assert "rises from 20.0% to 30.0%" in _remarks(depreciation_rate=0.15)
    assert "above capital expenditures forever" in _remarks(terminal_depreciation_share=1.1)
    assert "debt is higher" in _remarks(ebit_margin=(0.03, 0.03))


def test_review_rejects_a_business_that_never_earns_cash() -> None:
    assumptions = replace(BASE, ebit_margin=(0.0, 0.0))
    (note,) = review(assumptions, value_company(assumptions, BRIDGE))
    assert note.level == "caution"
    assert "isn't meaningful" in note.text
