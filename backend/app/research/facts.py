"""The figures an answer may contain, each with an id.

The language model never writes a figure itself. It writes ``{F12}``, and the app puts the stored
value there. So a number in an answer can be traced to a filing or to the DCF, and can't be
made up.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from app.finance.dcf import Assumptions, Valuation
from app.financials.ratios import RATIOS, RatioCell
from app.financials.rules import METRICS
from app.financials.statements import Cell, Statements
from app.providers.sec_edgar import edgar_filing_url

Unit = Literal["currency", "per_share", "shares", "percent", "multiple"]


@dataclass(frozen=True, slots=True)
class Fact:
    id: str  # "F12"
    label: str  # "Revenue"
    period: str  # "FY2025", or "Assumption"
    value: float
    unit: Unit
    page: Literal["financials", "dcf"]  # where the app shows it
    url: str | None = None  # the filing, for a figure taken from one
    is_doubtful: bool = False


def reported_facts(
    statements: Statements, ratios: Mapping[str, Sequence[RatioCell]], *, is_mock: bool
) -> list[Fact]:
    """Every figure of the Financials page that has a value. The ids come later."""
    facts = []
    for metric in METRICS:
        for cell in statements.rows.get(metric.id, ()):
            if cell.value is not None:
                unit: Unit = "shares" if metric.statement == "shares" else "currency"
                facts.append(
                    Fact(
                        id="",
                        label=metric.label,
                        period=cell.period.label,
                        value=cell.value,
                        unit=unit,
                        page="financials",
                        url=None if is_mock else _filing_url(cell),
                        is_doubtful=_is_doubtful(cell),
                    )
                )
    for ratio in RATIOS:
        for value in ratios.get(ratio.id, ()):
            if value.value is not None:
                facts.append(
                    Fact(
                        id="",
                        label=ratio.label,
                        period=value.period.label,
                        value=value.value,
                        unit=ratio.unit,
                        page="financials",
                        is_doubtful=_is_doubtful(value),
                    )
                )
    return facts


def dcf_facts(assumptions: Assumptions, valuation: Valuation) -> list[Fact]:
    """The DCF as the user last saved it, or as it starts out."""
    a = assumptions
    rates: list[tuple[str, str, float]] = []
    for label, path in (
        ("Projected revenue growth", a.revenue_growth),
        ("Projected operating margin", a.ebit_margin),
    ):
        rates += [(label, f"Year {year}", rate) for year, rate in enumerate(path, start=1)]
    rates += [
        ("Assumed tax rate", "DCF", a.tax_rate),
        ("Assumed depreciation, share of revenue", "DCF", a.depreciation_rate),
        ("Assumed capital expenditures, share of revenue", "DCF", a.capex_rate),
        ("Assumed working capital, share of added revenue", "DCF", a.working_capital_rate),
        ("Discount rate (WACC)", "DCF", a.wacc),
        ("Terminal growth", "DCF", a.terminal_growth),
    ]
    facts = [Fact("", label, period, value, "percent", "dcf") for label, period, value in rates]
    facts.append(Fact("", "Enterprise value", "DCF", valuation.enterprise_value, "currency", "dcf"))
    if valuation.value_per_share is not None:
        per_share = valuation.value_per_share
        facts.append(Fact("", "Value per share", "DCF", per_share, "per_share", "dcf"))
    return facts


def numbered(facts: Iterable[Fact]) -> dict[str, Fact]:
    """The facts by id, each one once. Annual and quarterly balance sheets can overlap."""
    unique = dict.fromkeys(facts)
    return {f"F{n}": replace(fact, id=f"F{n}") for n, fact in enumerate(unique, start=1)}


def as_table(facts: Iterable[Fact], currency: str | None) -> str:
    """The facts as the language model reads them, one line per label."""
    lines: dict[str, list[str]] = {}
    for fact in facts:
        doubt = " (doubtful)" if fact.is_doubtful else ""
        text = f"{fact.period} {{{fact.id}}} = {display(fact, currency)}{doubt}"
        lines.setdefault(fact.label, []).append(text)
    return "\n".join(f"{label}: {'; '.join(values)}" for label, values in lines.items())


def display(fact: Fact, currency: str | None) -> str:
    value = fact.value
    if fact.unit == "percent":
        return f"{value * 100:.1f}%"
    if fact.unit == "multiple":
        return f"{value:.1f}x"
    unit = "shares" if fact.unit == "shares" else currency or ""
    if fact.unit == "per_share":
        return f"{value:.2f} {unit}".strip()
    for size, name in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if abs(value) >= size:
            return f"{value / size:.1f} {name} {unit}".strip()
    return f"{value:,.0f} {unit}".strip()


def _filing_url(cell: Cell) -> str | None:
    if not cell.parts:
        return None
    filing = cell.parts[0].fact.filing
    return edgar_filing_url(filing.filer_id, filing.accession)


def _is_doubtful(cell: Cell | RatioCell) -> bool:
    return any(note.level == "caution" for note in cell.notes)
