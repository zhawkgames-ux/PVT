"""Standard statements: every metric for every period, with the evidence behind each number.

Which report a number comes from
* Each year's figures come from the report about that year. Later reports repeat them for
  comparison. If one of those shows a different amount for the same line, the company restated
  it: the newest version is used, and the original is kept alongside.
* A later report is also used when it's more complete: the original figure needs a caution and
  the later, larger one doesn't. Broadcom tagged its 2024 amortization only in the 2025 report.

Quarters
* Cash flow statements run from the start of the fiscal year, so a single quarter is the
  difference between two reports.
* Nobody files a report for the fourth quarter. It's the full year minus the first nine months.
  Both numbers must come from reports of the same fiscal year and use the same tags.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Literal

from app.financials.facts import Fact, Filing
from app.financials.periods import (
    SAME_START,
    History,
    Period,
    Report,
    has_balance_sheet,
    has_income_statement,
)
from app.financials.picks import Missing, Note, Pick, is_financial_firm
from app.financials.rules import METRICS, NET_CAPEX_TAGS, REVENUE_TAGS, Metric, revenue

FULL_YEAR_MINUS_NINE_MONTHS = "Full year minus first nine months"
_YEAR_TO_DATE = {1: "three months", 2: "six months", 3: "nine months"}


@dataclass(frozen=True, slots=True)
class Part:
    """One reported fact inside a value. The sign says whether it's added or subtracted."""

    fact: Fact
    sign: Literal[1, -1] = 1


@dataclass(frozen=True, slots=True)
class Restatement:
    """What the company reported first, when a later report changed it."""

    value: int | float
    filing: Filing


@dataclass(frozen=True, slots=True)
class Cell:
    """One number of the table. ``value`` is None when it's missing, and never a guess."""

    period: Period
    value: int | float | None
    parts: tuple[Part, ...] = ()
    formula: str | None = None  # None when the figure appears in the report as is
    notes: tuple[Note, ...] = ()
    others: tuple[Fact, ...] = ()
    restated_from: Restatement | None = None
    missing_reason: str | None = None


@dataclass(frozen=True, slots=True)
class Statements:
    periods: tuple[Period, ...]  # oldest first
    rows: Mapping[str, tuple[Cell, ...]]  # metric id -> one cell per period

    def latest(self, count: int) -> Statements:
        """Only the most recent periods."""
        rows = {metric_id: cells[-count:] for metric_id, cells in self.rows.items()}
        return Statements(self.periods[-count:], rows)


@dataclass(frozen=True, slots=True)
class _Outcome:
    """What one report says about one metric and period."""

    report: Report
    context: Mapping[str, Fact]  # the report's other figures for the same period
    result: Pick | Missing
    parts: tuple[Part, ...] = ()
    formula: str | None = None

    @property
    def value(self) -> int | float:
        return sum(part.sign * part.fact.value for part in self.parts)


def annual_statements(history: History) -> Statements:
    return _build(history.years, lambda metric, year: _annual_cell(history, metric, year))


def quarterly_statements(history: History) -> Statements:
    return _build(
        history.quarters, lambda metric, quarter: _quarterly_cell(history, metric, quarter)
    )


def _build(periods: tuple[Period, ...], cell: Callable[[Metric, Period], Cell]) -> Statements:
    rows = {metric.id: tuple(cell(metric, period) for period in periods) for metric in METRICS}
    return Statements(periods, rows)


# ------------------------------------------------------------------------------ annual


def _annual_cell(history: History, metric: Metric, year: Period) -> Cell:
    reports = history.annual_reports_for(year, _years_repeated(metric))
    covers = has_balance_sheet if metric.is_balance else has_income_statement
    contexts = [(report, _values(report, year)) for report in reports]
    complete = [(report, values) for report, values in contexts if covers(values)]
    outcomes = [_direct(report, values, metric) for report, values in complete or contexts]
    return _cell(year, outcomes, "No annual report in the SEC's data covers this year.")


def _years_repeated(metric: Metric) -> int:
    """How many later annual reports show the same year again."""
    if metric.statement == "shares":
        return 0  # counts stay as reported at the time, so a stock split shows in its own year
    return 1 if metric.is_balance else 2


def _direct(report: Report, values: Mapping[str, Fact], metric: Metric) -> _Outcome:
    """The metric read straight from one report."""
    result = metric.find(values)
    if isinstance(result, Missing):
        return _Outcome(report, values, result)
    return _Outcome(report, values, result, _added(result), result.formula)


# --------------------------------------------------------------------------- quarterly


def _quarterly_cell(history: History, metric: Metric, quarter: Period) -> Cell:
    year = history.year_of(quarter)
    if metric.is_balance:
        if quarter.quarter == 4 and year is not None:
            return replace(_annual_cell(history, metric, year), period=quarter)
        reports = history.quarterly_reports_for(quarter, years_later=0)
        outcomes = [_direct(report, _values(report, quarter), metric) for report in reports]
    elif quarter.quarter == 4 and year is not None:
        outcomes = list(_fourth_quarter(history, metric, quarter, year))
    else:
        reports = history.quarterly_reports_for(quarter, years_later=1)
        outcomes = [_reported_quarter(history, metric, quarter, report) for report in reports]
    return _cell(quarter, outcomes, "No quarterly report in the SEC's data covers this quarter.")


def _reported_quarter(
    history: History, metric: Metric, quarter: Period, report: Report
) -> _Outcome:
    """A first, second or third quarter, from its own report or next year's comparison."""
    context = _values(report, quarter)
    three_months = _direct(report, context, metric)
    previous = history.quarter_before(quarter)
    if quarter.quarter == 1 or previous is None:
        return three_months
    is_income = metric.statement == "income_statement"
    if is_income and isinstance(three_months.result, Pick):
        return three_months

    to_date = report.values(quarter.year_start, quarter.end)
    for earlier in _same_year(history.quarterly_reports_for(previous, 1), report):
        before = earlier.values(quarter.year_start, previous.end)
        formula = (
            f"First {_YEAR_TO_DATE[quarter.quarter or 0]} minus "
            f"first {_YEAR_TO_DATE[previous.quarter or 0]}"
        )
        outcome = _difference(report, context, metric, to_date, before, formula)
        if isinstance(outcome.result, Pick):
            return outcome
    return three_months


def _fourth_quarter(
    history: History, metric: Metric, quarter: Period, year: Period
) -> Iterable[_Outcome]:
    third = history.quarter_before(quarter)
    if third is None:
        return
    for annual in history.annual_reports_for(year, years_later=1):
        full_year = _values(annual, year)
        if not has_income_statement(full_year):
            continue
        for quarterly in _same_year(history.quarterly_reports_for(third, 1), annual):
            nine_months = quarterly.values(year.start, third.end)
            yield _difference(
                annual,
                full_year,
                metric,
                full_year,
                nine_months,
                FULL_YEAR_MINUS_NINE_MONTHS,
            )


def _same_year(reports: Iterable[Report], other: Report) -> list[Report]:
    """Reports from the same fiscal year as ``other``, so that both use the same basis."""
    start = other.period.year_start
    return [r for r in reports if abs(r.period.year_start - start) <= SAME_START]


def _difference(
    report: Report,
    context: Mapping[str, Fact],
    metric: Metric,
    longer: Mapping[str, Fact],
    shorter: Mapping[str, Fact],
    formula: str,
) -> _Outcome:
    """The metric over the longer period minus the same tags over the shorter one."""
    total = metric.find(longer)
    if isinstance(total, Missing):
        return _Outcome(report, context, total)
    earlier = total.repeated_in(shorter)
    if earlier is None:
        other = metric.find(shorter)
        if isinstance(other, Missing):
            return _Outcome(report, context, other)
        repeated = other.repeated_in(longer)
        if repeated is not None:
            total, earlier = repeated, other
        elif metric.id == "revenue" and _same_total(total, other):
            earlier = other
        else:
            reason = "The two reports this quarter is calculated from use different tags."
            return _Outcome(report, context, Missing(reason))
    parts = _added(total) + tuple(Part(fact, -1) for fact in earlier.facts)
    outcome = _Outcome(report, context, total, parts, formula)
    if outcome.value < 0 and not _can_be_negative(metric, total, context):
        # The same tag covered more in the earlier report, for example a division sold since
        # (DuPont). The difference would be nonsense.
        reason = (
            "The two reports this quarter is calculated from don't fit together: the result "
            "would be negative. They probably define this figure differently."
        )
        return _Outcome(report, context, Missing(reason))
    return outcome


def _same_total(year: Pick, nine_months: Pick) -> bool:
    """Whether a full year and its first nine months are the same revenue line, renamed.

    Microsoft, Alphabet and NVIDIA all changed their revenue tag between two reports of one
    year. If the rest of the year is in line with the first three quarters, the totals match.
    """
    facts = (*year.facts, *nine_months.facts)
    if len(facts) != 2 or not all(fact.tag in REVENUE_TAGS for fact in facts):
        return False
    quarter = nine_months.value / 3
    return 0.5 * quarter < year.value - nine_months.value < 2 * quarter


def _can_be_negative(metric: Metric, pick: Pick, context: Mapping[str, Fact]) -> bool:
    if metric.id == "revenue":
        return is_financial_firm(context)  # losses on investments count as negative revenue
    if metric.id == "capital_expenditures":
        return any(fact.tag in NET_CAPEX_TAGS for fact in pick.facts)
    return metric.id != "depreciation_and_amortization"


# ------------------------------------------------------------------------------ shared


def _cell(period: Period, outcomes: list[_Outcome], nothing: str) -> Cell:
    """Combine what the reports say, newest first, into one cell."""
    found = [outcome for outcome in outcomes if isinstance(outcome.result, Pick)]
    if not found:
        reasons = [o.result.reason for o in outcomes if isinstance(o.result, Missing)]
        return Cell(period, None, missing_reason=reasons[-1] if reasons else nothing)

    newest, original = found[0], found[-1]
    restated = newest is not original and _is_restated(original, newest)
    chosen = newest if restated else _most_complete(found)
    assert isinstance(chosen.result, Pick)
    notes = chosen.result.notes
    latest = outcomes[0]  # it may have no such figure, and then it can't confirm ours either
    if isinstance(latest.result, Missing) and _revenue_changed(chosen.context, latest.context):
        text = (
            "A later report restated this period but doesn't repeat this figure, so it may not "
            "match the other rows."
        )
        notes = (*notes, Note("caution", text))
    return Cell(
        period=period,
        value=chosen.value,
        parts=chosen.parts,
        formula=chosen.formula,
        notes=notes,
        others=chosen.result.others,
        restated_from=Restatement(original.value, original.report.filing) if restated else None,
    )


def _most_complete(found: list[_Outcome]) -> _Outcome:
    """The original report, unless its figure is doubtful and a later one fills the gap."""
    original = found[-1]
    if _needs_caution(original):
        for later in reversed(found[:-1]):
            if later.value > original.value and not _needs_caution(later):
                return later
    return original


def _needs_caution(outcome: _Outcome) -> bool:
    result = outcome.result
    return isinstance(result, Pick) and any(note.level == "caution" for note in result.notes)


def _is_restated(original: _Outcome, newest: _Outcome) -> bool:
    """Whether a later report changed the amounts behind a figure.

    A company can rename a line without changing it, so the comparison is about amounts: the
    figure is unchanged if every amount behind it is still there.
    """
    assert isinstance(newest.result, Pick)
    for part in original.parts:
        later = [other.fact.value for other in newest.parts if other.sign == part.sign]
        if part.sign == 1:
            later += [fact.value for fact in newest.result.others]
            if (same_tag := newest.context.get(part.fact.tag)) is not None:
                later.append(same_tag.value)
        if all(_differ(part.fact.value, value) for value in later):
            return True
    return _is_slightly_corrected(original, newest)


def _is_slightly_corrected(original: _Outcome, newest: _Outcome) -> bool:
    """The same lines with amounts that moved by less than 0.5%, but by more than rounding."""
    if len(original.parts) != len(newest.parts):
        return False
    pairs = [
        (before.fact.value, after.fact.value)
        for before, after in zip(_in_order(original), _in_order(newest), strict=True)
    ]
    return not any(_differ(*pair) for pair in pairs) and not all(
        _same_amount(*pair) for pair in pairs
    )


def _in_order(outcome: _Outcome) -> list[Part]:
    return sorted(outcome.parts, key=lambda part: (part.sign, part.fact.value))


def _same_amount(a: float, b: float) -> bool:
    """Equal, apart from rounding: a later report may only say "$391.0 billion" in its notes."""
    return abs(a - b) <= max(_rounded_to(a), _rounded_to(b))


def _rounded_to(value: float) -> int:
    """The unit of a number's last digit: 1,000,000 for 13,212,000,000."""
    unit = 1
    while value and value % (10 * unit) == 0:
        unit *= 10
    return unit


def _revenue_changed(a: Mapping[str, Fact], b: Mapping[str, Fact]) -> bool:
    first, second = revenue(a), revenue(b)
    if isinstance(first, Missing) or isinstance(second, Missing):
        return False
    return _differ(first.value, second.value)


def _differ(a: float, b: float) -> bool:
    return abs(a - b) > 0.005 * max(abs(a), abs(b))


def _added(pick: Pick) -> tuple[Part, ...]:
    return tuple(Part(fact) for fact in pick.facts)


def _values(report: Report, period: Period) -> Mapping[str, Fact]:
    return report.values(period.start, period.end)
