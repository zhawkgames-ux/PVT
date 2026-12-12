"""API models for standardized company financials.

Every figure carries its evidence: the facts it consists of, the filing each fact came from, how
they were combined, and anything a reader should know before relying on it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.financials.facts import Fact, Filing
from app.financials.periods import Period
from app.financials.picks import Note
from app.financials.ratios import RATIOS, Ratio, RatioCell
from app.financials.rules import METRICS, Metric, StatementName
from app.financials.statements import Cell, Part
from app.providers.sec_edgar import edgar_filing_url
from app.schemas.common import DataSource
from app.schemas.company import CompanyDetail
from app.services.company_financials import CompanyFinancials, FinancialsStatus, Frequency


class NoteModel(BaseModel):
    level: Literal["info", "caution"] = Field(
        description="'caution' means the figure may be incomplete or not comparable."
    )
    text: str

    @classmethod
    def from_note(cls, note: Note) -> NoteModel:
        return cls(level=note.level, text=note.text)


class PeriodModel(BaseModel):
    key: str = Field(
        examples=["FY-2025-09-27"],
        description="Unique id. Labels can repeat when a company changes its fiscal year.",
    )
    label: str = Field(examples=["FY2025", "Q3 FY2026"])
    start: date
    end: date
    fiscal_year: int
    quarter: int | None

    @classmethod
    def from_period(cls, period: Period) -> PeriodModel:
        return cls(
            key=period.key,
            label=period.label,
            start=period.start,
            end=period.end,
            fiscal_year=period.fiscal_year,
            quarter=period.quarter,
        )


class FilingModel(BaseModel):
    form: str = Field(examples=["10-K"])
    filed: date
    url: str | None = Field(description="The filing on SEC EDGAR. Null for mock data.")

    @classmethod
    def from_filing(cls, filing: Filing, *, is_mock: bool) -> FilingModel:
        url = None if is_mock else edgar_filing_url(filing.filer_id, filing.accession)
        return cls(form=filing.form, filed=filing.filed, url=url)


class FactModel(BaseModel):
    """One number exactly as filed."""

    tag: str = Field(examples=["RevenueFromContractWithCustomerExcludingAssessedTax"])
    value: int | float
    start: date | None = Field(description="Null for an amount at a point in time, such as cash.")
    end: date
    filing: str = Field(description="Accession number; a key of the response's 'filings'.")

    @classmethod
    def from_fact(cls, fact: Fact) -> FactModel:
        return cls(
            tag=fact.tag,
            value=fact.value,
            start=fact.start,
            end=fact.end,
            filing=fact.filing.accession,
        )


class PartModel(FactModel):
    sign: Literal[1, -1] = Field(description="Whether the fact is added or subtracted.")

    @classmethod
    def from_part(cls, part: Part) -> PartModel:
        return cls(**FactModel.from_fact(part.fact).model_dump(), sign=part.sign)


class RestatementModel(BaseModel):
    value: int | float = Field(description="What the company reported first.")
    filing: str


class FigureModel(BaseModel):
    value: int | float | None = Field(description="Null when missing. Never zero as a stand-in.")
    parts: list[PartModel] = Field(description="The filed facts that add up to the value.")
    formula: str | None = Field(description="How the parts combine. Null when reported as is.")
    notes: list[NoteModel]
    others: list[FactModel] = Field(description="Related facts that were left out.")
    restated_from: RestatementModel | None
    missing_reason: str | None

    @classmethod
    def from_cell(cls, cell: Cell) -> FigureModel:
        restated = cell.restated_from
        return cls(
            value=cell.value,
            parts=[PartModel.from_part(part) for part in cell.parts],
            formula=cell.formula,
            notes=[NoteModel.from_note(note) for note in cell.notes],
            others=[FactModel.from_fact(fact) for fact in cell.others],
            restated_from=(
                RestatementModel(value=restated.value, filing=restated.filing.accession)
                if restated
                else None
            ),
            missing_reason=cell.missing_reason,
        )


class MetricModel(BaseModel):
    id: str = Field(examples=["revenue"])
    label: str
    statement: StatementName
    unit: Literal["currency", "shares"]
    definition: str
    values: list[FigureModel] = Field(description="One per period, in the same order.")

    @classmethod
    def from_row(cls, metric: Metric, row: tuple[Cell, ...]) -> MetricModel:
        return cls(
            id=metric.id,
            label=metric.label,
            statement=metric.statement,
            unit="shares" if metric.statement == "shares" else "currency",
            definition=metric.definition,
            values=[FigureModel.from_cell(cell) for cell in row],
        )


class RatioInputModel(BaseModel):
    metric: str = Field(examples=["debt"], description="Id of the metric the amount comes from.")
    label: str = Field(
        examples=["Average total debt"],
        description="Says whether it's an average, a sum over four quarters or an earlier amount.",
    )
    value: float | None


class RatioValueModel(BaseModel):
    value: float | None
    inputs: list[RatioInputModel] = Field(description="The amounts that went into the formula.")
    notes: list[NoteModel]
    missing_reason: str | None


class RatioModel(BaseModel):
    id: str = Field(examples=["operating_margin"])
    label: str
    unit: Literal["currency", "percent", "multiple"] = Field(
        description="Percentages are fractions: 0.25 means 25%. A multiple of 2.5 means 2.5x."
    )
    meaning: str = Field(description="What the figure says, in one or two sentences.")
    formula: str
    values: list[RatioValueModel]

    @classmethod
    def from_row(cls, ratio: Ratio, row: tuple[RatioCell, ...]) -> RatioModel:
        return cls(
            id=ratio.id,
            label=ratio.label,
            unit=ratio.unit,
            meaning=ratio.meaning,
            formula=ratio.formula,
            values=[
                RatioValueModel(
                    value=cell.value,
                    inputs=[
                        RatioInputModel(metric=i.metric_id, label=i.label, value=i.value)
                        for i in cell.inputs
                    ],
                    notes=[NoteModel.from_note(note) for note in cell.notes],
                    missing_reason=cell.missing_reason,
                )
                for cell in row
            ],
        )


class FinancialsResponse(BaseModel):
    company: CompanyDetail
    frequency: Frequency
    status: FinancialsStatus = Field(
        description="'available' when there are figures. Otherwise 'message' says why not."
    )
    message: str | None
    currency: str | None = Field(
        examples=["USD"], description="The currency the company reports in. Nothing is converted."
    )
    periods: list[PeriodModel] = Field(description="Oldest first.")
    total_periods: int = Field(description="How many periods exist, including ones not returned.")
    metrics: list[MetricModel]
    ratios: list[RatioModel]
    filings: dict[str, FilingModel] = Field(description="Every filing cited, by accession number.")
    notes: list[NoteModel] = Field(description="Notes about the company's data as a whole.")
    source: DataSource

    @classmethod
    def from_financials(cls, financials: CompanyFinancials) -> FinancialsResponse:
        statements, ratios = financials.statements, financials.ratios or {}
        rows = statements.rows if statements else {}
        is_mock = financials.source.provider.is_mock
        return cls(
            company=CompanyDetail.from_record(financials.company),
            frequency=financials.frequency,
            status=financials.status,
            message=financials.message,
            currency=financials.currency,
            periods=[PeriodModel.from_period(p) for p in statements.periods] if statements else [],
            total_periods=financials.total_periods,
            metrics=[MetricModel.from_row(m, rows[m.id]) for m in METRICS if m.id in rows],
            ratios=[RatioModel.from_row(r, ratios[r.id]) for r in RATIOS if r.id in ratios],
            filings={
                filing.accession: FilingModel.from_filing(filing, is_mock=is_mock)
                for filing in _cited_filings(rows.values())
            },
            notes=[NoteModel.from_note(note) for note in financials.notes],
            source=DataSource.from_report(financials.source),
        )


def _cited_filings(rows: Iterable[tuple[Cell, ...]]) -> list[Filing]:
    """Every filing behind a figure, newest first."""
    cited: dict[str, Filing] = {}
    for row in rows:
        for cell in row:
            filings = [part.fact.filing for part in cell.parts]
            filings += [fact.filing for fact in cell.others]
            if cell.restated_from:
                filings.append(cell.restated_from.filing)
            cited.update({filing.accession: filing for filing in filings})
    return sorted(cited.values(), key=lambda filing: filing.filed, reverse=True)
