"""Trading multiples, checked against an example worked out by hand.

100 shares at $20 are worth 2,000. Adding debt 400, preferred stock 20 and outside owners 30, and
taking off cash 100 and investments 50, gives an enterprise value of 2,300.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from app.finance.comps import (
    MULTIPLE_IDS,
    Figures,
    Multiple,
    implied_value,
    market_value,
    review_peers,
    summarize,
)
from app.finance.dcf import Bridge

BRIDGE = Bridge(
    cash=100, investments=50, debt=400, preferred_stock=20, outside_owners=30, diluted_shares=100
)
COMPANY = Figures(
    revenue=1_000, ebitda=230, ebit=184, net_income=125, book_equity=800, bridge=BRIDGE
)


def ok(*values: float) -> list[Multiple]:
    return [Multiple(value, "ok") for value in values]


def test_worked_example() -> None:
    market = market_value(20, COMPANY)
    assert (market.equity, market.enterprise) == (2_000, 2_300)
    assert {name: multiple.value for name, multiple in market.multiples.items()} == {
        "ev_revenue": pytest.approx(2.3),
        "ev_ebitda": pytest.approx(10),
        "ev_ebit": pytest.approx(12.5),
        "price_earnings": pytest.approx(16),
        "price_book": pytest.approx(2.5),
    }


@pytest.mark.parametrize("multiple_id", MULTIPLE_IDS)
def test_a_companys_own_multiple_leads_back_to_its_price(multiple_id: str) -> None:
    own = summarize([market_value(20, COMPANY).multiples[multiple_id]])
    implied = implied_value(multiple_id, own, COMPANY)
    assert (implied.low, implied.median, implied.high) == (pytest.approx(20),) * 3


def test_implied_value_goes_from_the_business_to_the_share() -> None:
    implied = implied_value("ev_ebitda", summarize(ok(8)), COMPANY)
    assert implied.median == pytest.approx((8 * 230 - 300) / 100)  # 15.40


def test_statistics() -> None:
    statistics = summarize([*ok(12, 8, 20, 10), Multiple(None, "not_meaningful", "A loss.")])
    assert statistics is not None
    assert statistics.count == 4
    assert (statistics.low, statistics.median) == (pytest.approx(9.5), pytest.approx(11))
    assert (statistics.mean, statistics.high) == (pytest.approx(12.5), pytest.approx(14))
    assert summarize([Multiple(None, "missing")]) is None


@pytest.mark.parametrize(
    ("change", "multiple_id", "status"),
    [
        ({"net_income": -5}, "price_earnings", "not_meaningful"),
        ({"net_income": 0}, "price_earnings", "not_meaningful"),
        ({"net_income": 1}, "price_earnings", "not_meaningful"),  # 2,000x
        ({"net_income": None}, "price_earnings", "missing"),
        ({"ebitda": None}, "ev_ebitda", "missing"),
        ({"book_equity": -800}, "price_book", "not_meaningful"),
        ({"bridge": replace(BRIDGE, debt=None)}, "ev_revenue", "missing"),
        ({"bridge": replace(BRIDGE, cash=5_000)}, "ev_revenue", "not_meaningful"),
        ({"is_financial": True}, "ev_ebitda", "not_meaningful"),
    ],
)
def test_no_number_where_a_multiple_says_nothing(
    change: dict, multiple_id: str, status: str
) -> None:
    multiple = market_value(20, replace(COMPANY, **change)).multiples[multiple_id]
    assert (multiple.value, multiple.status) == (None, status)
    assert multiple.reason


def test_an_unknown_debt_leaves_the_equity_multiples() -> None:
    market = market_value(20, replace(COMPANY, bridge=replace(BRIDGE, debt=None)))
    assert (market.equity, market.enterprise) == (2_000, None)
    assert market.multiples["price_earnings"].value == pytest.approx(16)


@pytest.mark.parametrize(
    ("price", "figures"),
    [
        (None, COMPANY),
        (20, replace(COMPANY, bridge=replace(BRIDGE, diluted_shares=None))),
        (0.1, COMPANY),  # 10 against a book equity of 800
    ],
)
def test_without_a_usable_price_and_share_count_there_is_no_market_value(
    price: float | None, figures: Figures
) -> None:
    market = market_value(price, figures)
    assert (market.equity, market.enterprise) == (None, None)
    assert market.problem
    assert all(multiple.value is None for multiple in market.multiples.values())


@pytest.mark.parametrize(
    ("change", "multiple_id"),
    [
        ({"ebit": -1}, "ev_ebit"),
        ({"ebit": None}, "ev_ebit"),
        ({"is_financial": True}, "ev_revenue"),
        ({"bridge": replace(BRIDGE, debt=None)}, "ev_revenue"),
        ({"bridge": replace(BRIDGE, diluted_shares=None)}, "price_book"),
    ],
)
def test_no_implied_value_without_the_companys_own_figure(change: dict, multiple_id: str) -> None:
    implied = implied_value(multiple_id, summarize(ok(10)), replace(COMPANY, **change))
    assert (implied.low, implied.median, implied.high) == (None, None, None)
    assert implied.reason


def test_remarks_about_the_group() -> None:
    bank = replace(COMPANY, is_financial=True)
    assert review_peers(COMPANY, [COMPANY] * 4, 4) == []
    assert "Only 1 peer has" in review_peers(COMPANY, [COMPANY], 1)[0].text
    assert "banks" in review_peers(COMPANY, [COMPANY] * 4 + [bank], 5)[0].text
    assert review_peers(COMPANY, [], 0) == []
