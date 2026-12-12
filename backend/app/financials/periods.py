"""Fiscal years and quarters, worked out from the dates in the filings.

The SEC labels every fact with a fiscal year and quarter, but those labels describe the filing,
not the number: last year's revenue inside this year's report carries this year's label. Dates
don't have that problem, so periods come from dates, and the labels are used only to learn how a
company names its years. (Walmart calls the year ending January 2026 "fiscal 2026"; Target calls
the same year "fiscal 2025".)

Years of 52 or 53 weeks, quarters of 12 to 17 weeks (Costco, Kroger, PepsiCo) and changes of
fiscal year-end all occur in practice and are handled here.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta

from app.financials.facts import CompanyFacts, Fact, Filing

YEAR_DAYS = range(350, 381)
QUARTER_DAYS = range(70, 126)
# Days from the start of the fiscal year to the end of each quarter that gets its own report.
_ELAPSED_DAYS = {1: range(70, 126), 2: range(150, 216), 3: range(235, 301)}

SAME_DATE = timedelta(days=4)  # reports of one company can differ by a few days
SAME_START = timedelta(days=10)
_ONE_DAY = timedelta(days=1)

# Present in practically every report, so they show which periods a report covers.
_INCOME_TAGS = (
    "NetIncomeLoss",
    "ProfitLoss",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
)
_ACTIVITY_TAGS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    "OperatingIncomeLoss",
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "SalesRevenueNet",
)
_BALANCE_TAGS = ("Assets", "LiabilitiesAndStockholdersEquity")
_COVER_PAGE_SHARES = "EntityCommonStockSharesOutstanding"
PERIOD_TAGS = frozenset((*_INCOME_TAGS, *_ACTIVITY_TAGS, *_BALANCE_TAGS, _COVER_PAGE_SHARES))

Values = Mapping[str, Fact]


@dataclass(frozen=True, slots=True)
class Period:
    """A fiscal year, or one quarter of it."""

    start: date
    end: date
    year_start: date  # first day of the fiscal year it belongs to
    fiscal_year: int
    quarter: int | None = None

    @property
    def key(self) -> str:
        """Unique even if a change of year-end gives two periods the same label."""
        return f"{'Q' if self.quarter else 'FY'}-{self.end.isoformat()}"

    @property
    def label(self) -> str:
        return f"Q{self.quarter} FY{self.fiscal_year}" if self.quarter else f"FY{self.fiscal_year}"


@dataclass(frozen=True, slots=True)
class Report:
    """One annual or quarterly report."""

    filing: Filing
    period: Period  # the period the report is about; it also repeats earlier ones
    facts: Mapping[str, tuple[Fact, ...]]

    def values(self, start: date, end: date) -> dict[str, Fact]:
        """Every tag's value for one period: amounts over start-end, and balances at the end."""
        result: dict[str, Fact] = {}
        for tag, facts in self.facts.items():
            matches = [fact for fact in facts if _matches(fact, start, end)]
            if matches:
                result[tag] = min(matches, key=lambda fact: _distance(fact, start, end))
        if abs(end - self.period.end) <= SAME_DATE:
            # The cover page states the share count on a date shortly before filing.
            cover = self.facts.get(_COVER_PAGE_SHARES)
            if cover:
                result[_COVER_PAGE_SHARES] = max(cover, key=lambda fact: fact.end)
        return result


@dataclass(frozen=True, slots=True)
class History:
    """A company's fiscal calendar and the reports behind it, oldest first."""

    years: tuple[Period, ...]
    quarters: tuple[Period, ...]
    annual_reports: tuple[Report, ...]
    quarterly_reports: tuple[Report, ...]

    def annual_reports_for(self, year: Period, years_later: int) -> list[Report]:
        """Annual reports that show this year, newest first: its own report, then those up to
        ``years_later`` years later, which repeat it for comparison."""
        return _reports_about(self.annual_reports, year.end, years_later)

    def quarterly_reports_for(self, quarter: Period, years_later: int) -> list[Report]:
        """The same for a quarter, which next year's report for that quarter repeats."""
        return [
            report
            for report in _reports_about(self.quarterly_reports, quarter.end, years_later)
            if report.period.quarter == quarter.quarter
        ]

    def year_of(self, quarter: Period) -> Period | None:
        """The fiscal year a quarter belongs to, or None while that year has no annual report."""
        return next((y for y in self.years if y.start == quarter.year_start), None)

    def quarter_before(self, quarter: Period) -> Period | None:
        """The previous quarter of the same fiscal year."""
        return next(
            (
                q
                for q in self.quarters
                if q.year_start == quarter.year_start and q.quarter == (quarter.quarter or 0) - 1
            ),
            None,
        )


def has_income_statement(values: Values) -> bool:
    return any(t in values for t in _INCOME_TAGS) and any(t in values for t in _ACTIVITY_TAGS)


def has_balance_sheet(values: Values) -> bool:
    return any(tag in values for tag in _BALANCE_TAGS)


def build_history(company: CompanyFacts) -> History:
    by_filing: dict[Filing, dict[str, list[Fact]]] = defaultdict(lambda: defaultdict(list))
    for fact in company.facts:
        by_filing[fact.filing][fact.tag].append(fact)

    annual: list[Report] = []
    quarterly: list[Report] = []
    for filing, tags in by_filing.items():
        facts = {tag: tuple(entries) for tag, entries in tags.items()}
        report = _annual_report(filing, facts) if filing.is_annual else _quarterly(filing, facts)
        if report is not None:
            (annual if filing.is_annual else quarterly).append(report)
    annual.sort(key=_report_order)
    quarterly.sort(key=_report_order)

    offset = _label_offset(annual or quarterly)
    annual = [_labelled(report, offset) for report in annual]
    years = _fiscal_years(annual, offset)
    quarterly = [_labelled(report, offset) for report in quarterly]
    return History(years, _quarters(quarterly, years), tuple(annual), tuple(quarterly))


# --------------------------------------------------------------- one report's own period


def _spans(facts: Mapping[str, tuple[Fact, ...]], longest: int) -> list[tuple[date, date]]:
    return [
        (fact.start, fact.end)
        for tag in (*_INCOME_TAGS, *_ACTIVITY_TAGS)
        for fact in facts.get(tag, ())
        if fact.start is not None and QUARTER_DAYS.start <= (fact.days or 0) <= longest
    ]


def _annual_report(filing: Filing, facts: Mapping[str, tuple[Fact, ...]]) -> Report | None:
    spans = [span for span in _spans(facts, YEAR_DAYS[-1]) if _length(*span) in YEAR_DAYS]
    if not spans:
        return None
    latest = max(end for _, end in spans)
    (start, end), _ = Counter(s for s in spans if s[1] == latest).most_common(1)[0]
    return Report(filing, Period(start, end, start, end.year), facts)


def _quarterly(filing: Filing, facts: Mapping[str, tuple[Fact, ...]]) -> Report | None:
    spans = _spans(facts, _ELAPSED_DAYS[3][-1])  # some utilities add a 12-month column: ignored
    if not spans:
        return None
    end = max(end for _, end in spans)
    starts = [start for start, span_end in spans if end - span_end <= SAME_DATE]
    year_start = min(starts)  # the year-to-date column
    elapsed = _length(year_start, end)
    quarter = next((n for n, days in _ELAPSED_DAYS.items() if elapsed in days), None)
    if quarter is None:
        return None
    start = max(starts)  # the three-month column, when there is one
    return Report(filing, Period(start, end, year_start, end.year, quarter), facts)


# ------------------------------------------------------------------- fiscal calendar


def _label_offset(reports: Iterable[Report]) -> int:
    """How this company's year names differ from the calendar year the fiscal year ends in.

    Single filings are sometimes mislabelled, so the most common difference wins.
    """
    offsets = Counter(
        report.filing.fiscal_year - _year_end(report).year
        for report in reports
        if report.filing.fiscal_year is not None
    )
    offset = offsets.most_common(1)[0][0] if offsets else 0
    return offset if abs(offset) <= 1 else 0


def _year_end(report: Report) -> date:
    """Last day of the report's fiscal year, moved back two weeks.

    A 52-week year can end a few days into January and still belong to the old year.
    """
    if report.period.quarter is None:
        end = report.period.end
    else:
        end = report.period.year_start + timedelta(days=364)
    return end - timedelta(days=15)


def _labelled(report: Report, offset: int) -> Report:
    year = _year_end(report).year + offset
    return replace(report, period=replace(report.period, fiscal_year=year))


def _fiscal_years(reports: list[Report], offset: int) -> tuple[Period, ...]:
    """Every fiscal year with an annual report, plus earlier ones those reports repeat."""
    years: list[Period] = []
    for report in sorted(reports, key=lambda r: r.filing.filed, reverse=True):
        if all(abs(report.period.end - year.end) > SAME_START for year in years):
            years.append(report.period)

    spans = Counter(
        span
        for report in reports
        for span in _spans(report.facts, YEAR_DAYS[-1])
        if _length(*span) in YEAR_DAYS
    )
    for (start, end), _ in spans.most_common():
        if all(end - year.start <= SAME_START or year.end - start <= SAME_START for year in years):
            label = (end - timedelta(days=15)).year + offset
            years.append(Period(start, end, start, label))
    return tuple(sorted(years, key=lambda year: year.end))


def _quarters(reports: list[Report], years: tuple[Period, ...]) -> tuple[Period, ...]:
    """The three reported quarters of each year, plus a fourth to complete finished years."""
    found: dict[tuple[date, int], Period] = {}
    for report in reports:  # oldest first, so an amended report replaces the original
        period = report.period
        starts = [year.start for year in years] + [start for start, _ in found]
        start = next((s for s in starts if abs(s - period.year_start) <= SAME_START), None)
        if start is not None:
            period = replace(period, year_start=start)  # the same date for the whole year
        found[(period.year_start, period.quarter or 0)] = period

    quarters: list[Period] = []
    for (year_start, number), period in found.items():
        year = next((y for y in years if y.start == year_start), None)
        previous = found.get((year_start, number - 1))
        if number == 1:
            period = replace(period, start=year_start)
        elif previous is not None:
            period = replace(period, start=previous.end + _ONE_DAY)
        elif _length(period.start, period.end) not in QUARTER_DAYS:
            # Only year-to-date columns, and no earlier report to count from: assume 13 weeks.
            period = replace(period, start=period.end - timedelta(days=90))
        if year is not None:
            period = replace(period, fiscal_year=year.fiscal_year)
        quarters.append(period)
        if number == 3 and year is not None:
            start = period.end + _ONE_DAY
            if _length(start, year.end) in QUARTER_DAYS:
                quarters.append(Period(start, year.end, year_start, year.fiscal_year, 4))
    return tuple(sorted(quarters, key=lambda quarter: quarter.end))


# --------------------------------------------------------------------------- helpers


def _length(start: date, end: date) -> int:
    return (end - start).days + 1


def _report_order(report: Report) -> tuple[date, date, str]:
    return report.period.end, report.filing.filed, report.filing.accession


def _reports_about(reports: Iterable[Report], end: date, years_later: int) -> list[Report]:
    latest = end + timedelta(days=366 * years_later) + SAME_START
    found = [r for r in reports if end - SAME_START <= r.period.end <= latest]
    return sorted(found, key=_report_order, reverse=True)


def _matches(fact: Fact, start: date, end: date) -> bool:
    if abs(fact.end - end) > SAME_DATE:
        return False
    return fact.start is None or abs(fact.start - start) <= SAME_START


def _distance(fact: Fact, start: date, end: date) -> timedelta:
    return abs(fact.end - end) + (abs(fact.start - start) if fact.start else timedelta())
