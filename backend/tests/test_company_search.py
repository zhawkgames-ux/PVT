"""Ranking rules for company search (app/services/company_search.py)."""

from __future__ import annotations

import pytest

from app.providers.base import CompanyRecord
from app.services.company_search import (
    MatchType,
    RankedMatch,
    normalize_name,
    normalize_ticker,
    rank_companies,
)


def tickers(matches: list[RankedMatch]) -> list[str]:
    return [match.record.ticker for match in matches]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("brk.b", "BRKB"), (" BRK-B ", "BRKB"), ("aapl", "AAPL"), ("--", "")],
)
def test_normalize_ticker(raw: str, expected: str) -> None:
    assert normalize_ticker(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Coca-Cola Co.", "coca cola co"),
        ("  MORGAN   STANLEY ", "morgan stanley"),
        ("Nestlé S.A.", "nestlé s a"),
        ("AT&T Inc.", "at t inc"),
        ("Macy's, Inc.", "macys inc"),
        ("Macy\u2019s", "macys"),  # the curly apostrophe phones type
        ("Johnson and Johnson", "johnson johnson"),  # the SEC writes "JOHNSON & JOHNSON"
        ("The Ross Stores", "ross stores"),
        ("and", "and"),  # the start of a name such as Andersons
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


def test_exact_ticker_ranks_first(sample_records: list[CompanyRecord]) -> None:
    matches = rank_companies(sample_records, "ms", limit=5)
    assert (matches[0].record.ticker, matches[0].match_type) == ("MS", MatchType.TICKER_EXACT)
    # MSFT and MSCI are ticker-prefix matches, in the order they appear in the SEC file.
    assert tickers(matches)[1:3] == ["MSFT", "MSCI"]


def test_ticker_prefix_keeps_source_order(sample_records: list[CompanyRecord]) -> None:
    assert tickers(rank_companies(sample_records, "goo", limit=5)) == ["GOOGL", "GOOG"]


@pytest.mark.parametrize("query", ["brk.b", "BRK-B", "brkb", "BRK B"])
def test_ticker_matching_ignores_punctuation(
    sample_records: list[CompanyRecord], query: str
) -> None:
    best = rank_companies(sample_records, query, limit=1)[0]
    assert (best.record.ticker, best.match_type) == ("BRK-B", MatchType.TICKER_EXACT)


def test_name_prefix(sample_records: list[CompanyRecord]) -> None:
    best = rank_companies(sample_records, "micro", limit=1)[0]
    assert (best.record.ticker, best.match_type) == ("MSFT", MatchType.NAME_PREFIX)


def test_word_prefix_matches_hyphenated_names(sample_records: list[CompanyRecord]) -> None:
    matches = rank_companies(sample_records, "cola", limit=5)
    assert tickers(matches) == ["KO", "COKE"]
    assert {match.match_type for match in matches} == {MatchType.NAME_WORD_PREFIX}


def test_contains_match(sample_records: list[CompanyRecord]) -> None:
    best = rank_companies(sample_records, "soft", limit=1)[0]
    assert (best.record.ticker, best.match_type) == ("MSFT", MatchType.NAME_CONTAINS)


def test_multi_word_query_ignores_punctuation(sample_records: list[CompanyRecord]) -> None:
    assert tickers(rank_companies(sample_records, "coca cola", limit=2)) == ["KO", "COKE"]


def test_name_query_prefers_earlier_source_rank(sample_records: list[CompanyRecord]) -> None:
    assert tickers(rank_companies(sample_records, "apple", limit=5)) == ["AAPL", "APLE"]


def test_exact_ticker_beats_name_prefix(sample_records: list[CompanyRecord]) -> None:
    # Documented trade-off (docs/DECISIONS.md, D12): typing a ticker lands on that ticker.
    # ROSS is BPGC Acquisition Corp.; Ross Stores trades as ROST.
    assert tickers(rank_companies(sample_records, "ross", limit=2)) == ["ROSS", "ROST"]


def test_larger_company_first_whether_ticker_or_name_matches(
    sample_records: list[CompanyRecord],
) -> None:
    # "ama" starts Amazon's name and Applied Materials' ticker. Amazon is larger.
    assert tickers(rank_companies(sample_records, "ama", limit=2)) == ["AMZN", "AMAT"]


@pytest.mark.parametrize(
    ("typed", "ticker"),
    [
        ("mcdonald's", "MCD"),  # SEC name: MCDONALDS CORP
        ("macys", "M"),  # Macy's, Inc.
        ("o'reilly", "ORLY"),  # O REILLY AUTOMOTIVE INC
        ("oreilly", "ORLY"),
        ("jp morgan", "JPM"),  # JPMORGAN CHASE & CO
        ("johnson and johnson", "JNJ"),  # JOHNSON & JOHNSON
        ("at&t", "T"),  # AT&T INC., not ATTO
        ("cocacola", "KO"),  # COCA COLA CO
        ("the coca-cola co", "KO"),
    ],
)
def test_names_are_found_the_way_people_type_them(
    sample_records: list[CompanyRecord], typed: str, ticker: str
) -> None:
    assert tickers(rank_companies(sample_records, typed, limit=1)) == [ticker]


@pytest.mark.parametrize("query", ["", "   ", "--", "%_"])
def test_blank_or_punctuation_query_returns_nothing(
    sample_records: list[CompanyRecord], query: str
) -> None:
    assert rank_companies(sample_records, query, limit=5) == []


def test_limit_is_respected(sample_records: list[CompanyRecord]) -> None:
    assert len(rank_companies(sample_records, "a", limit=3)) == 3


def test_ties_break_on_source_rank() -> None:
    records = [
        CompanyRecord(ticker="ZZB", name="Zeta B", cik=None, exchange=None, source_rank=1),
        CompanyRecord(ticker="ZZA", name="Zeta A", cik=None, exchange=None, source_rank=0),
    ]
    assert tickers(rank_companies(records, "zz", limit=5)) == ["ZZA", "ZZB"]
