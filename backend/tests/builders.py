"""Builders for made-up financial reports, in the layout the SEC's Company Facts API uses.

Amounts are small round numbers, so that a test can be checked by reading it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from app.financials.facts import Fact, Filing

_FILING = Filing("0000000001-26-000001", "10-K", date(2026, 2, 1), "0000000001", 2025)
YEAR_2025 = (date(2025, 1, 1), date(2025, 12, 31))


def facts(**amounts: float) -> dict[str, Fact]:
    """The figures of one report for one period, which is what a mapping rule looks at."""
    start, end = YEAR_2025
    return {tag: Fact(tag, value, start, end, _FILING) for tag, value in amounts.items()}


class ReportBuilder:
    """One annual or quarterly report."""

    def __init__(
        self,
        form: str,
        end: str,
        *,
        start: str | None = None,
        filed: str | None = None,
        fiscal_year: int | None = None,
        accession: str | None = None,
        currency: str = "USD",
    ) -> None:
        self.end = date.fromisoformat(end)
        self.start = date.fromisoformat(start) if start else self.end - timedelta(days=364)
        self.filed = date.fromisoformat(filed) if filed else self.end + timedelta(days=45)
        self.currency = currency
        self.entries: list[tuple[str, str, dict[str, Any]]] = []
        self._filing = {
            "accn": accession or f"{form}-{self.end}-{self.filed}",
            "fy": fiscal_year if fiscal_year is not None else self.end.year,
            "fp": "FY",  # the app doesn't use this one, because it describes the filing
            "form": form,
            "filed": self.filed.isoformat(),
        }

    def flows(
        self, start: str | None = None, end: str | None = None, **amounts: float
    ) -> ReportBuilder:
        """Amounts over a period. Default: the report's own period."""
        for tag, value in amounts.items():
            entry = {"start": start or str(self.start), "end": end or str(self.end), "val": value}
            self.entries.append((tag, self.currency, {**self._filing, **entry}))
        return self

    def balances(self, end: str | None = None, **amounts: float) -> ReportBuilder:
        """Amounts of money at a point in time. Default: the end of the report's period."""
        for tag, value in amounts.items():
            entry = {"end": end or str(self.end), "val": value}
            self.entries.append((tag, self.currency, {**self._filing, **entry}))
        return self

    def shares(self, end: str | None = None, **counts: float) -> ReportBuilder:
        for tag, value in counts.items():
            entry = {"end": end or str(self.end), "val": value}
            self.entries.append((tag, "shares", {**self._filing, **entry}))
        return self


def annual(end: str, **options: Any) -> ReportBuilder:
    return ReportBuilder(options.pop("form", "10-K"), end, **options)


def quarterly(end: str, start: str, **options: Any) -> ReportBuilder:
    """``start`` is the first day of the three months the report is about."""
    return ReportBuilder(options.pop("form", "10-Q"), end, start=start, **options)


def document(*reports: ReportBuilder, cik: int = 1, name: str = "Test Corp") -> dict[str, Any]:
    """A Company Facts document with all the reports' entries."""
    taxonomies: dict[str, dict[str, Any]] = {"us-gaap": {}, "dei": {}}
    for tag, unit, entry in _all_entries(reports):
        taxonomy = "dei" if tag.startswith("Entity") else "us-gaap"
        units = taxonomies[taxonomy].setdefault(tag, {"units": {}})["units"]
        units.setdefault(unit, []).append(entry)
    return {"cik": cik, "entityName": name, "facts": taxonomies}


def _all_entries(reports: Iterable[ReportBuilder]) -> Iterable[tuple[str, str, dict[str, Any]]]:
    for report in reports:
        yield from report.entries
