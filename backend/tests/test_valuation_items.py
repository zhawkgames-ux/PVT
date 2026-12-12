"""The balance sheet items and share counts that only a valuation needs."""

from __future__ import annotations

import pytest

from app.financials.picks import Missing, Pick
from app.financials.valuation_items import (
    NoneReported,
    cash_total_with_investments,
    diluted_shares,
    investments,
    outside_owners,
    preferred_stock,
    trade_working_capital,
)
from tests.builders import facts

DILUTED = "WeightedAverageNumberOfDilutedSharesOutstanding"


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        ({"MarketableSecuritiesCurrent": 20, "MarketableSecuritiesNoncurrent": 80}, 100),
        ({"ShortTermInvestments": 5, "LongTermInvestments": 30, "EquityMethodInvestments": 10}, 35),
        ({"LongTermInvestments": 4, "EquityMethodInvestments": 10}, 10),
        (
            {
                "MarketableSecuritiesCurrent": 7,
                "EquityMethodInvestments": 3,
                "EquitySecuritiesWithoutReadilyDeterminableFairValueAmount": 2,
            },
            12,
        ),
    ],
)
def test_investments_count_every_kind_once(amounts: dict[str, float], expected: float) -> None:
    result = investments(facts(**amounts))
    assert isinstance(result, Pick)
    assert result.value == expected


def test_stakes_in_other_companies_come_with_a_warning_about_double_counting() -> None:
    stakes, securities = facts(EquityMethodInvestments=9), facts(MarketableSecuritiesCurrent=9)
    result = investments(stakes)
    assert isinstance(result, Pick) and "count twice" in result.notes[0].text
    result = investments(securities)
    assert isinstance(result, Pick) and result.notes == ()


def test_investments_found_only_in_a_total_with_cash() -> None:
    values = facts(
        CashCashEquivalentsAndShortTermInvestments=70, CashAndCashEquivalentsAtCarryingValue=50
    )
    pair = cash_total_with_investments(values)
    assert pair is not None and [fact.value for fact in pair] == [70, 50]
    assert cash_total_with_investments(values | facts(ShortTermInvestments=20)) is None


def test_claims_of_others() -> None:
    result = preferred_stock(
        facts(PreferredStockValue=8, TemporaryEquityCarryingAmountAttributableToParent=3)
    )
    assert isinstance(result, Pick) and result.value == 11
    result = outside_owners(
        facts(MinorityInterest=6, RedeemableNoncontrollingInterestEquityCarryingAmount=2)
    )
    assert isinstance(result, Pick) and result.value == 8


@pytest.mark.parametrize("rule", [investments, preferred_stock, outside_owners])
def test_an_absent_item_is_named_as_such(rule) -> None:
    assert isinstance(rule(facts(Assets=10)), NoneReported)


def test_diluted_shares() -> None:
    million = 1_000_000
    values = facts(**{DILUTED: 102 * million})
    result = diluted_shares(values, outstanding=100 * million)
    assert isinstance(result, Pick) and (result.value, result.notes) == (102 * million, ())
    # Several share classes, or a recent offering: usable, but with a caution.
    result = diluted_shares(values, outstanding=50 * million)
    assert isinstance(result, Pick) and result.notes[0].level == "caution"


@pytest.mark.parametrize(("filed", "outstanding"), [(713, 711_000_000), (713, None)])
def test_a_share_count_in_the_wrong_scale_is_refused(filed: int, outstanding: int | None) -> None:
    assert isinstance(diluted_shares(facts(**{DILUTED: filed}), outstanding), Missing)


def test_trade_working_capital() -> None:
    values = facts(AccountsReceivableNetCurrent=30, InventoryNet=20, AccountsPayableCurrent=15)
    assert trade_working_capital(values) == 35
    del values["InventoryNet"]
    assert trade_working_capital(values) == 15
    del values["AccountsPayableCurrent"]
    assert trade_working_capital(values) is None
