"""The rules that decide what the assistant may say, and which changes are notable."""

from __future__ import annotations

from datetime import date

import pytest

from app.financials.periods import Period
from app.financials.picks import Note
from app.financials.ratios import RatioCell
from app.financials.statements import Cell, Statements
from app.research.changes import find_changes
from app.research.check import CheckedClaim, DraftClaim, SourceTexts, check_claim
from app.research.facts import Fact, as_table, display, numbered
from app.research.questions import MOST_TEXT, PLANS, choose_sections

FACTS = {
    "F1": Fact("F1", "Revenue", "FY2024", 25.8e9, "currency", "financials"),
    "F2": Fact("F2", "Revenue", "FY2025", 24.9e9, "currency", "financials"),
    "F3": Fact("F3", "Revenue", "Q3 FY2026", 6e9, "currency", "financials"),
}
TEXTS = SourceTexts(
    {
        "mdna": [
            "Our results reflect goodwill impairment losses of $6.7 billion in 2025.",
            "Net sales | $24,942 | $25,846 | (3.5)%",
            "We\u2019re raising prices — carefully — in “most” markets.",
        ],
        "business": ["We launched the iPhone 17e, and sales doubled in Japan."],
    }
)
IMPAIRMENT = "goodwill impairment losses of $6.7 billion in 2025"


def check(text: str, *quotes: str) -> CheckedClaim | str:
    return check_claim(DraftClaim(text, quotes), FACTS, TEXTS)


def test_a_figure_is_replaced_by_the_stored_one() -> None:
    result = check("Revenue fell from {F1} in FY2024 to {F2} in fiscal 2025.")
    assert isinstance(result, CheckedClaim)
    assert result.parts == (
        "Revenue fell from ", FACTS["F1"], " in FY2024 to ", FACTS["F2"], " in fiscal 2025.",
    )  # fmt: skip
    assert isinstance(check("In Q3 FY2026 it was {F3}."), CheckedClaim)


def test_a_quote_is_found_with_its_section() -> None:
    result = check("The company wrote down $6.7 billion of goodwill.", IMPAIRMENT)
    assert isinstance(result, CheckedClaim)
    assert [quote.section for quote in result.quotes] == ["mdna"]


@pytest.mark.parametrize(
    "quote",
    [
        'We\'re raising prices - carefully - in "most" markets.',
        "WE\u2019RE RAISING  PRICES — carefully",
        "Net sales $24,942 $25,846 (3.5)%",
    ],
)
def test_typography_doesnt_matter_for_quotes(quote: str) -> None:
    assert isinstance(check("Something happened.", quote), CheckedClaim)


@pytest.mark.parametrize(
    ("text", "quotes", "reason"),
    [
        ("The company is doing well.", [], "no_source"),
        ("Revenue was {F99}.", [], "unknown_figure"),
        ("Revenue was {revenue}.", [], "unknown_figure"),
        ("Revenue was {revenue}, not {F1}.", [], "unknown_figure"),
        ("It wrote down goodwill.", ["impairment losses of $9.9 billion"], "quote_not_found"),
        ("It wrote down goodwill.", [IMPAIRMENT, "this was never written"], "quote_not_found"),
        ("It wrote down goodwill.", ["goodwill"], "quote_not_found"),  # too short to prove anything
        ("It lost $6.8 billion.", [IMPAIRMENT], "unsupported_number"),
        ("It lost 6.7% of goodwill.", [IMPAIRMENT], "unsupported_number"),
        ("It lost $6.7 million.", [IMPAIRMENT], "unsupported_number"),
        ("Revenue of {F2} was 4% lower.", [], "unsupported_number"),
        ("Revenue of {F2} in FY2023.", [], "unsupported_number"),
        ("Revenue doubled to {F2}.", [], "unsupported_number"),
        ("Revenue fell by five percent to {F2}.", [], "unsupported_number"),
    ],
)  # fmt: skip
def test_claims_without_support_are_refused(text: str, quotes: list[str], reason: str) -> None:
    assert check(text, *quotes) == reason


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("Sales fell 3.5%.", "$24,942 | $25,846 | (3.5)%"),
        ("Sales fell 3.50 percent.", "$24,942 | $25,846 | (3.5)%"),
        ("The iPhone 17e is new.", "We launched the iPhone 17e, and"),
        ("Sales doubled in Japan.", "and sales doubled in Japan"),
        ("The 10-K mentions goodwill in 2025.", IMPAIRMENT),
    ],
)
def test_numbers_from_the_quote_are_allowed(text: str, quote: str) -> None:
    assert isinstance(check(text, quote), CheckedClaim)


def test_the_table_for_the_model() -> None:
    doubtful = Fact("", "Net margin", "FY2025", -0.234, "percent", "financials", is_doubtful=True)
    facts = numbered([FACTS["F1"], FACTS["F1"], FACTS["F2"], doubtful])
    assert as_table(facts.values(), "USD") == (
        "Revenue: FY2024 {F1} = 25.8 billion USD; FY2025 {F2} = 24.9 billion USD\n"
        "Net margin: FY2025 {F3} = -23.4% (doubtful)"
    )
    assert display(Fact("", "", "", 1.5e6, "shares", "financials"), "USD") == "1.5 million shares"
    assert display(Fact("", "", "", 12.34, "per_share", "dcf"), "USD") == "12.34 USD"


def test_texts_that_are_too_long_are_left_out_whole() -> None:
    long = {"mdna": ["a" * 10], "business": ["b" * MOST_TEXT], "risk_factors": ["c"]}
    chosen, left_out = choose_sections(PLANS["question"], long)
    assert list(chosen) == ["mdna", "risk_factors"]
    assert left_out == ["Business"]


# ----------------------------------------------------------------------- notable changes


def year(number: int) -> Period:
    start = date(number, 1, 1)
    return Period(start, date(number, 12, 31), start, number)


def changes(
    metrics: dict[str, tuple[float | None, float | None]],
    ratios: dict[str, tuple[float | None, float | None]] | None = None,
    *,
    years: tuple[int, int] = (2024, 2025),
    notes: tuple[Note, ...] = (),
):
    periods = tuple(year(number) for number in years)
    rows = {
        name: tuple(Cell(p, v, notes=notes) for p, v in zip(periods, values, strict=True))
        for name, values in {"revenue": (1000.0, 1000.0), **metrics}.items()
    }
    more = {
        name: tuple(RatioCell(p, v) for p, v in zip(periods, values, strict=True))
        for name, values in (ratios or {}).items()
    }
    return find_changes(Statements(periods, rows), more)


def test_a_margin_counts_in_points() -> None:
    (change,) = changes({}, {"operating_margin": (0.20, 0.16)})
    assert (change.before, change.after, change.period) == (0.20, 0.16, "FY2025")
    assert change.difference == pytest.approx(-0.04)
    assert changes({}, {"operating_margin": (0.20, 0.161)}) == ()


def test_an_amount_has_to_matter_for_the_company() -> None:
    (change,) = changes({"debt": (200, 250)})  # 25% more, and 5% of revenue
    assert change.difference == pytest.approx(0.25)
    assert changes({"debt": (10, 30)}) == ()  # three times as much, but only 2% of revenue
    assert changes({"debt": (2000, 2200)}) == ()  # a lot of money, but only 10% more


def test_from_gain_to_loss_there_is_no_percentage() -> None:
    (change,) = changes({}, {"free_cash_flow": (50, -50)})
    assert change.difference is None


def test_missing_figures_and_years_are_no_change() -> None:
    assert changes({"debt": (None, 500)}) == ()
    assert changes({"debt": (100, 500)}, years=(2023, 2025)) == ()
    assert find_changes(Statements((), {}), {}) == ()


def test_doubtful_figures_are_marked() -> None:
    (change,) = changes({"debt": (100, 500)}, notes=(Note("caution", "Careful."),))
    assert change.is_doubtful
