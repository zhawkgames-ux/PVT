"""Reading the SEC's Company Facts documents into clean, typed facts.

A fact is one number a company reported: a tag, a value, the dates it covers, and the filing it
came from. This module decides which facts can be trusted at all:

* Only annual and quarterly reports count. Company Facts also holds numbers from merger documents,
  which can describe a different company, and from proxy statements, whose amounts are often in
  the wrong scale. We met both in real data (docs/DATA_MAPPING.md).
* Only one currency is kept: the one the company reports in. Some foreign companies add US dollar
  translations for convenience, and mixing the two would be wrong.
* Entries with a missing or impossible date or value are skipped and counted, never repaired.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

ANNUAL_FORMS = frozenset(
    {"10-K", "10-K/A", "10-K405", "10-KT", "10-KT/A", "20-F", "20-F/A", "40-F", "40-F/A"}
)
QUARTERLY_FORMS = frozenset({"10-Q", "10-Q/A", "10-QT", "10-QT/A"})

_TAXONOMIES = ("us-gaap", "dei")  # US accounting tags, and cover-page tags
_SHARES = "shares"


class FactsFormatError(ValueError):
    """The document isn't in the Company Facts layout."""


@dataclass(frozen=True, slots=True)
class Filing:
    accession: str  # the SEC's id for one filing, "0000320193-25-000079"
    form: str  # "10-K", "10-Q", ...
    filed: date
    filer_id: str  # CIK of the company that filed it
    fiscal_year: int | None  # the filing's own fiscal year, as labelled by the company

    @property
    def is_annual(self) -> bool:
        return self.form in ANNUAL_FORMS


@dataclass(frozen=True, slots=True)
class Fact:
    tag: str
    value: int | float
    start: date | None  # None for amounts at a point in time, such as cash
    end: date
    filing: Filing

    @property
    def days(self) -> int | None:
        """Length of the period in days, counting both ends. None for a point in time."""
        return None if self.start is None else (self.end - self.start).days + 1


@dataclass(frozen=True, slots=True)
class CompanyFacts:
    entity_name: str | None
    currency: str | None  # "USD"; None when there are no monetary facts
    facts: tuple[Fact, ...]
    skipped: int  # unusable entries that were left out
    latest_ifrs_date: date | None  # set when the company also, or only, reports under IFRS

    @property
    def latest_date(self) -> date | None:
        return max((fact.end for fact in self.facts), default=None)


def read_company_facts(
    documents: Iterable[tuple[str, Mapping[str, Any]]], tags: Collection[str]
) -> CompanyFacts:
    """Read one or more ``(filer_id, document)`` pairs, current filer first.

    ``tags`` limits the result to the tags we map; a large company reports several hundred more.
    """
    entity_name: str | None = None
    by_unit: dict[str, list[Fact]] = defaultdict(list)
    filings: dict[str, Filing] = {}
    skipped = 0
    latest_ifrs: date | None = None

    for filer_id, document in documents:
        taxonomies = document.get("facts")
        if not isinstance(taxonomies, Mapping):
            raise FactsFormatError("The document has no 'facts' section.")
        entity_name = entity_name or document.get("entityName") or None
        for taxonomy in _TAXONOMIES:
            for tag, unit, entry in _entries(taxonomies.get(taxonomy), tags):
                if entry.get("form") not in ANNUAL_FORMS | QUARTERLY_FORMS:
                    continue
                fact = _read_fact(tag, entry, filer_id, filings)
                if fact is None:
                    skipped += 1
                else:
                    by_unit[unit].append(fact)
        latest_ifrs = max(
            filter(None, (latest_ifrs, _latest_date(taxonomies.get("ifrs-full")))), default=None
        )

    currency = _reporting_currency(by_unit)
    kept = by_unit.get(_SHARES, []) + (by_unit[currency] if currency else [])
    return CompanyFacts(entity_name, currency, tuple(kept), skipped, latest_ifrs)


# ------------------------------------------------------------------------ helpers


def _entries(
    tags_section: Any, wanted: Collection[str]
) -> Iterable[tuple[str, str, Mapping[str, Any]]]:
    """Yield (tag, unit, entry) for amounts of money and numbers of shares."""
    if not isinstance(tags_section, Mapping):
        return
    for tag in wanted:
        units = (tags_section.get(tag) or {}).get("units") or {}
        for unit, entries in units.items():
            if unit == _SHARES or _is_currency(unit):
                for entry in entries:
                    yield tag, unit, entry


def _is_currency(unit: str) -> bool:
    return len(unit) == 3 and unit.isalpha() and unit.isupper()


def _read_fact(
    tag: str, entry: Mapping[str, Any], filer_id: str, filings: dict[str, Filing]
) -> Fact | None:
    """Turn one entry into a Fact, or None when it's incomplete or impossible."""
    value = entry.get("val")
    if not isinstance(value, int | float) or isinstance(value, bool) or value != value:
        return None
    try:
        start = date.fromisoformat(entry["start"]) if entry.get("start") else None
        end = date.fromisoformat(entry["end"])
        filed = date.fromisoformat(entry["filed"])
        accession = str(entry["accn"])
    except (KeyError, TypeError, ValueError):
        return None
    if end > filed or (start is not None and start > end):
        return None  # a report can't cover days that haven't happened yet
    filing = filings.get(accession)
    if filing is None:
        year = entry.get("fy")
        filing = filings[accession] = Filing(
            accession=accession,
            form=entry["form"],
            filed=filed,
            filer_id=filer_id,
            fiscal_year=year if isinstance(year, int) and year > 1900 else None,
        )
    return Fact(tag, value, start, end, filing)


def _reporting_currency(by_unit: Mapping[str, list[Fact]]) -> str | None:
    """The currency used most in the latest annual report (or latest report of any kind)."""
    counts: dict[tuple[bool, date, str], Counter[str]] = defaultdict(Counter)
    for unit, facts in by_unit.items():
        if unit != _SHARES:
            for fact in facts:
                filing = fact.filing
                counts[(filing.is_annual, filing.filed, filing.accession)][unit] += 1
    if not counts:
        return None
    return counts[max(counts)].most_common(1)[0][0]


def _latest_date(tags_section: Any) -> date | None:
    if not isinstance(tags_section, Mapping):
        return None
    ends = [
        entry.get("end")
        for tag in ("Assets", "Equity", "ProfitLoss", "Revenue")
        for entries in ((tags_section.get(tag) or {}).get("units") or {}).values()
        for entry in entries
    ]
    return max((date.fromisoformat(end) for end in ends if end), default=None)
