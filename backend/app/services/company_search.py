"""Company search ranking. Pure functions with no I/O, so they're easy to test.

Ranking, best first:
    1. TICKER_EXACT      the query is the ticker               "ms"    -> MS
    2. TICKER_PREFIX     the ticker starts with the query      "goo"   -> GOOGL, GOOG
       NAME_PREFIX       the name starts with the query        "micro" -> Microsoft Corp
    3. NAME_WORD_PREFIX  a later word starts with the query    "cola"  -> Coca-Cola Co
    4. NAME_CONTAINS     the query appears inside the name,    "soft"  -> Microsoft Corp
                         ignoring spaces                       "jp morgan" -> JPMorgan Chase

Ties are broken by the source's own row order (``source_rank``). The SEC lists companies
roughly from largest to smallest, then their extra listings (other share classes, preferred
shares), so larger companies and main listings come first.

Matching ignores case and punctuation, so "brk.b", "BRK-B" and "brkb" all find BRK-B, and
"coca cola" finds "Coca-Cola". Apostrophes and the words "and" and "the" are ignored too,
because the SEC writes "MCDONALDS CORP", "JOHNSON & JOHNSON" and "HOME DEPOT, INC.".

The database stores names and tickers in this normalized form. After changing
``normalize_ticker`` or ``normalize_name``, run ``make refresh-directory``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from app.providers.base import CompanyRecord


class MatchType(StrEnum):
    TICKER_EXACT = "ticker_exact"
    TICKER_PREFIX = "ticker_prefix"
    NAME_PREFIX = "name_prefix"
    NAME_WORD_PREFIX = "name_word_prefix"
    NAME_CONTAINS = "name_contains"


_PRIORITY = {
    MatchType.TICKER_EXACT: 0,
    MatchType.TICKER_PREFIX: 1,
    MatchType.NAME_PREFIX: 1,  # tied with TICKER_PREFIX, so "app" offers Apple before APPN
    MatchType.NAME_WORD_PREFIX: 2,
    MatchType.NAME_CONTAINS: 3,
}
_NON_WORD = re.compile(r"[\W_]+")  # anything except letters and digits (Unicode-aware)
_APOSTROPHE = re.compile("['\u2018\u2019]")  # straight and curly
_IGNORED_WORDS = frozenset({"and", "the"})


@dataclass(frozen=True, slots=True)
class RankedMatch:
    record: CompanyRecord
    match_type: MatchType


def normalize_ticker(value: str) -> str:
    """'brk.b' -> 'BRKB'. Only letters and digits survive."""
    return _NON_WORD.sub("", value).upper()


def normalize_name(value: str) -> str:
    """'Coca-Cola Co.' -> 'coca cola co'. Lowercase words separated by single spaces.

    Apostrophes are removed ("Macy's" -> "macys"), and so are "and" and "the", unless nothing
    else is left ("Procter and Gamble" -> "procter gamble").
    """
    words = _NON_WORD.sub(" ", _APOSTROPHE.sub("", value.casefold())).split()
    return " ".join([word for word in words if word not in _IGNORED_WORDS] or words)


def rank_companies(records: Iterable[CompanyRecord], query: str, limit: int) -> list[RankedMatch]:
    """Return at most ``limit`` matching records, best match first."""
    ticker_query = normalize_ticker(query)
    name_query = normalize_name(query)
    if not ticker_query and not name_query:
        return []

    matches = [
        RankedMatch(record, match_type)
        for record in records
        if (match_type := _classify(record, ticker_query, name_query)) is not None
    ]
    matches.sort(
        key=lambda m: (
            _PRIORITY[m.match_type],
            m.record.source_rank,
            len(m.record.ticker),
            m.record.ticker,
        )
    )
    return matches[: max(limit, 0)]


def _classify(record: CompanyRecord, ticker_query: str, name_query: str) -> MatchType | None:
    if ticker_query:
        ticker = normalize_ticker(record.ticker)
        if ticker == ticker_query:
            return MatchType.TICKER_EXACT
        if ticker.startswith(ticker_query):
            return MatchType.TICKER_PREFIX
    if name_query:
        name = normalize_name(record.name)
        if name.startswith(name_query):
            return MatchType.NAME_PREFIX
        if f" {name_query}" in name:
            return MatchType.NAME_WORD_PREFIX
        if name_query.replace(" ", "") in name.replace(" ", ""):
            return MatchType.NAME_CONTAINS
    return None
