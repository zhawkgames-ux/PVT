"""Plausibility checks: find figures that look wrong and say so next to them.

The SEC publishes what companies file, mistakes included. These checks never change or remove a
number. They attach a note to it, so that a reader knows what to verify in the report itself.

Each check earned its place by finding real problems among 350 companies. Checks that fired
mostly on correct figures were left out (docs/DATA_MAPPING.md).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from itertools import chain, pairwise

from app.financials.facts import CompanyFacts
from app.financials.periods import History, Period
from app.financials.picks import Note, Pick
from app.financials.rules import METRICS, debt_repaid, interest_expense
from app.financials.statements import FULL_YEAR_MINUS_NINE_MONTHS, Cell, Statements

Finding = tuple[str, int, Note]  # metric id, position of the period, what to say about it

_FIND = {metric.id: metric.find for metric in METRICS}
_FULL_YEAR = range(350, 381)

# How far a figure may stand out from both neighbours before the scale looks wrong. Amounts that
# can really swing that much, such as cash or profit, aren't checked.
_SPIKE_LIMITS = {
    "revenue": 100,
    "depreciation_and_amortization": 100,
    "capital_expenditures": 100,
    "debt": 100,
    "shares_outstanding": 30,
}
# Debt is left out: its lines come and go as loans are taken out and repaid.
_ONE_LINE_METRICS = (
    "revenue",
    "net_income",
    "depreciation_and_amortization",
    "operating_cash_flow",
    "capital_expenditures",
    "cash",
)
_NEVER_NEGATIVE = {
    "revenue": "Negative. Investment losses can do that at a bank or insurer. Otherwise it's "
    "probably a mistake in the filed data.",
    "depreciation_and_amortization": "Negative, which is probably a sign error in the filed data.",
    "capital_expenditures": "Negative. Either sales of equipment brought in more than the company "
    "spent, or the filed data has a sign error.",
    "cash": "Negative, which is probably a sign error in the filed data.",
    "debt": "Negative, which is probably a sign error in the filed data.",
}


def check_statements(statements: Statements, history: History) -> Statements:
    """The same statements, with a note on every figure that a check finds suspicious."""
    findings: tuple[Iterator[Finding], ...] = (
        _negative_amounts(statements),
        _operating_income_above_revenue(statements),
        _wrong_scale(statements),
        _switched_lines(statements, history),
        _share_count_jumps(statements),
        _debt_against_interest(statements, history),
        _debt_disappeared(statements, history),
        _equity_above_assets(statements, history),
        _quarters_against_year(statements),
    )
    notes: dict[tuple[str, int], list[Note]] = defaultdict(list)
    for metric_id, position, note in chain(*findings):
        notes[metric_id, position].append(note)
    rows = {
        metric_id: tuple(
            replace(cell, notes=(*cell.notes, *notes[metric_id, position]))
            if (metric_id, position) in notes
            else cell
            for position, cell in enumerate(row)
        )
        for metric_id, row in statements.rows.items()
    }
    return Statements(statements.periods, rows)


def _negative_amounts(statements: Statements) -> Iterator[Finding]:
    for metric_id, text in _NEVER_NEGATIVE.items():
        for position, cell in enumerate(statements.rows[metric_id]):
            if cell.value is not None and cell.value < 0:
                yield metric_id, position, Note("caution", text)


def _operating_income_above_revenue(statements: Statements) -> Iterator[Finding]:
    for position, cell in enumerate(statements.rows["operating_income"]):
        revenue = statements.rows["revenue"][position].value
        if cell.value is not None and revenue is not None and 0 < revenue < cell.value:
            text = "Higher than revenue, which is rare. One of the two may be incomplete."
            yield "operating_income", position, Note("caution", text)


def _wrong_scale(statements: Statements) -> Iterator[Finding]:
    """Insperity's 2012 report gives 25.7 billion shares instead of 25.7 million."""
    for metric_id, limit in _SPIKE_LIMITS.items():
        row = statements.rows[metric_id]
        for position in range(1, len(row) - 1):
            before, value, after = (row[position + step].value for step in (-1, 0, 1))
            if not before or not value or not after:
                continue
            low, high = sorted((abs(before), abs(after)))
            if abs(value) > limit * high or abs(value) < low / limit:
                text = (
                    f"More than {limit} times {'above' if abs(value) > high else 'below'} the "
                    "periods before and after. The report may have used the wrong scale."
                )
                yield metric_id, position, Note("caution", text)


def _switched_lines(statements: Statements, history: History) -> Iterator[Finding]:
    """A figure moved a lot in the same year in which the company changed the tag behind it.

    A new name alone is harmless. The newer report usually repeats the year before, so if it
    shows the amount we have for that year, both tags mean the same thing.
    """
    for metric_id in _ONE_LINE_METRICS:
        for position, earlier, later in _neighbours(statements, metric_id):
            if later.period.quarter is not None:
                return  # one quarter often differs a lot from the previous one anyway
            if _tags(earlier) == _tags(later) or _ratio(earlier, later) <= 1.5:
                continue
            if not _repeated_unchanged(history, metric_id, earlier, later):
                text = (
                    "Comes from a different line of the report than the year before, and the "
                    "amount changed a lot. Part of the change may be due to the switch."
                )
                yield metric_id, position, Note("caution", text)


def _repeated_unchanged(history: History, metric_id: str, earlier: Cell, later: Cell) -> bool:
    """Whether the report behind ``later`` shows ``earlier`` with the same amount."""
    filings = {part.fact.filing for part in later.parts}
    for report in history.annual_reports:
        if report.filing in filings:
            result = _FIND[metric_id](report.values(earlier.period.start, earlier.period.end))
            if isinstance(result, Pick) and abs(result.value - (earlier.value or 0)) <= (
                0.01 * abs(earlier.value or 0)
            ):
                return True
    return False


def _share_count_jumps(statements: Statements) -> Iterator[Finding]:
    for position, earlier, later in _neighbours(statements, "shares_outstanding"):
        if 1.5 < _ratio(earlier, later) < _SPIKE_LIMITS["shares_outstanding"]:
            text = (
                "Very different from the period before. The usual causes are a stock split, a "
                "merger or a large share sale. Earlier counts aren't adjusted."
            )
            yield "shares_outstanding", position, Note("info", text)


def _debt_against_interest(statements: Statements, history: History) -> Iterator[Finding]:
    """No one pays 50% interest, so a higher rate means that borrowings are missing.

    Ford's 2019 report tags only $0.6B of debt for the whole company, next to $5.4B of interest.
    Interest below 0.2% of revenue is ignored: the debt behind it is too small to matter.
    """
    row = statements.rows["debt"]
    for position, cell in enumerate(row):
        is_year_end = cell.period.quarter in (None, 4)
        year = history.year_of(cell.period) if is_year_end else None
        reports = history.annual_reports_for(year, 0) if year is not None else []
        if cell.value is None or year is None or not reports:
            continue
        values = reports[-1].values(year.start, year.end)
        interest, revenue = interest_expense(values), _FIND["revenue"](values)
        if interest is None or (
            isinstance(revenue, Pick) and interest.value < 0.002 * revenue.value
        ):
            continue
        before = [
            earlier.value or 0
            for earlier in row[:position]
            if (cell.period.end - earlier.period.end).days in _FULL_YEAR
        ]
        if interest.value > 0.5 * max(cell.value, *before, 0):
            text = (
                "Interest expense is more than half of this amount. Part of the debt is probably "
                "missing here, or the company pays interest on something else, such as leases."
            )
            yield "debt", position, Note("caution", text)


def _debt_disappeared(statements: Statements, history: History) -> Iterator[Finding]:
    """Debt fell by more than 95% within a year, without a repayment that explains it.

    In 2018 Ford began to tag $0.6B instead of $154B, and PG&E's debt was moved to another line
    during its bankruptcy in 2019. Meta really repaid its $1.5B in 2013, which its cash flow
    statement shows.
    """
    row, revenue = statements.rows["debt"], statements.rows["revenue"]
    for position, cell in enumerate(row):
        is_year_end = cell.period.quarter in (None, 4)
        year = history.year_of(cell.period) if is_year_end else None
        before = next(
            (
                earlier.value or 0
                for earlier in row[:position]
                if (cell.period.end - earlier.period.end).days in _FULL_YEAR
            ),
            0,
        )
        sales = revenue[position].value or 0
        if year is None or cell.value is None or before < 0.1 * sales:
            continue
        repaid = max(
            (
                debt_repaid(report.values(year.start, year.end))
                for report in history.annual_reports_for(year, 0)
            ),
            default=0,
        )
        if cell.value < 0.05 * before and repaid < 0.5 * before:
            text = (
                "Far below the year before, and the cash flow statement shows no repayment of that "
                "size. Part of the debt is probably missing here."
            )
            yield "debt", position, Note("caution", text)


def _equity_above_assets(statements: Statements, history: History) -> Iterator[Finding]:
    """Assets are paid for with debts and equity, so equity can't be the larger of the two.

    After a merger in which the smaller company is the legal buyer, reports sometimes mix the two
    companies' balance sheets (SBC Medical, 2023).
    """
    reports = {r.filing: r for r in (*history.annual_reports, *history.quarterly_reports)}
    for metric_id in ("shareholders_equity", "total_equity"):
        for position, cell in enumerate(statements.rows[metric_id]):
            report = reports.get(cell.parts[0].fact.filing) if cell.parts else None
            if report is None or cell.value is None:
                continue
            assets = report.values(cell.period.start, cell.period.end).get("Assets")
            if assets is not None and cell.value > 1.001 * assets.value:
                text = "Higher than the company's total assets, so one of the two must be wrong."
                yield metric_id, position, Note("caution", text)


def _quarters_against_year(statements: Statements) -> Iterator[Finding]:
    """The four quarters of income must add up to the year they were calculated from."""
    by_year: dict[date, list[int]] = defaultdict(list)
    for position, period in enumerate(statements.periods):
        if period.quarter is not None:
            by_year[period.year_start].append(position)
    for positions in by_year.values():
        if len(positions) != 4:
            continue
        for metric_id in ("revenue", "operating_income", "net_income"):
            cells = [statements.rows[metric_id][position] for position in positions]
            values = [cell.value for cell in cells if cell.value is not None]
            if len(values) < 4 or cells[-1].formula != FULL_YEAR_MINUS_NINE_MONTHS:
                continue
            year = sum(part.fact.value for part in cells[-1].parts if part.sign == 1)
            if abs(sum(values) - year) <= 0.01 * abs(year):
                continue
            corrections = [
                abs(cell.value - cell.restated_from.value)
                for cell in cells
                if cell.value is not None and cell.restated_from is not None
            ]
            if sum(corrections) >= 0.5 * abs(sum(values) - year):
                text = (
                    "Later reports corrected parts of this year, so its four quarters don't add "
                    "up exactly to the full year."
                )
                yield metric_id, positions[-1], Note("info", text)
            else:
                text = (
                    "The four quarters don't add up to the full year in the annual report. One "
                    "of the quarterly reports may define this figure differently."
                )
                yield metric_id, positions[-1], Note("caution", text)


def _neighbours(statements: Statements, metric_id: str) -> Iterator[tuple[int, Cell, Cell]]:
    """Pairs of consecutive cells that both have a positive value, with the later position."""
    row = statements.rows[metric_id]
    for position in range(1, len(row)):
        earlier, later = row[position - 1], row[position]
        gap = later.period.start - earlier.period.end
        if (earlier.value or 0) > 0 and (later.value or 0) > 0 and gap < timedelta(days=15):
            yield position, earlier, later


def _ratio(a: Cell, b: Cell) -> float:
    low, high = sorted((a.value or 0, b.value or 0))
    return high / low


def _tags(cell: Cell) -> set[str]:
    return {part.fact.tag for part in cell.parts}


# ---------------------------------------------------------------- the record as a whole


def describe_record(
    company: CompanyFacts, history: History, *, since: date, today: date
) -> tuple[Note, ...]:
    """Notes that concern the company's data as a whole instead of a single figure.

    ``since`` is the start of the first period shown: older gaps would only confuse.
    """
    return tuple(
        note
        for note in (
            _out_of_date(company, history, today),
            _earlier_filer(company, history),
            *_gaps([year for year in history.years if year.end >= since]),
            _unusable_entries(company),
        )
        if note is not None
    )


def _out_of_date(company: CompanyFacts, history: History, today: date) -> Note | None:
    latest = max(
        (report.period.end for report in (*history.annual_reports, *history.quarterly_reports)),
        default=None,
    )
    if latest is None:
        return None
    if company.latest_ifrs_date is not None and company.latest_ifrs_date > latest:
        text = (
            f"Figures end on {_long(latest)}. Since then the company has reported under "
            "international accounting rules (IFRS), which this app can't read yet."
        )
        return Note("caution", text)
    if today - latest > timedelta(days=550):
        text = (
            f"The latest report covers the period to {_long(latest)}. The company may have "
            "stopped filing, or may now file under a different SEC number."
        )
        return Note("caution", text)
    return None


def _earlier_filer(company: CompanyFacts, history: History) -> Note | None:
    reports = sorted(history.annual_reports, key=lambda report: report.filing.filed)
    filers = {report.filing.filer_id for report in (*reports, *history.quarterly_reports)}
    if len(filers) < 2:
        return None
    text = (
        "The company reorganized under a new holding company with a new SEC number. Its earlier "
        "reports were filed under the old number and are included here."
    )
    return Note("info", text)


def _gaps(years: list[Period]) -> Iterator[Note]:
    for earlier, later in pairwise(years):
        days = (later.start - earlier.end).days - 1
        if days <= 14:
            continue
        span = f"between {_long(earlier.end)} and {_long(later.start)}"
        if days < _FULL_YEAR.start:
            text = f"The fiscal year-end changed. The months {span} aren't part of any full year."
            yield Note("info", text)
        else:
            text = f"The SEC's data has no annual report for the time {span}."
            yield Note("caution", text)


def _unusable_entries(company: CompanyFacts) -> Note | None:
    if not company.skipped:
        return None
    entries = "entry was" if company.skipped == 1 else "entries were"
    text = f"{company.skipped} {entries} left out because of an impossible date or value."
    return Note("info", text)


def _long(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"
