"""API models for the comparison with peers."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.finance.comps import ImpliedValue, Multiple, MultipleId, Statistics
from app.schemas.common import DataSource
from app.schemas.company import CompanyDetail
from app.schemas.financials import NoteModel
from app.services.company_comps import MOST_PEERS, Comps, CompsRow, Entries

TickerText = Annotated[str, Field(min_length=1, max_length=20)]
PriceValue = Annotated[float, Field(gt=0, allow_inf_nan=False)]
DebtValue = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class CompsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    peers: list[TickerText] = Field(max_length=MOST_PEERS, examples=[["MSFT", "GOOGL"]])
    prices: dict[TickerText, PriceValue] = Field(
        default_factory=dict,
        max_length=MOST_PEERS + 1,
        description="The user's own prices by ticker, per ordinary share and in the currency of "
        "the company's reports. They replace market prices.",
    )
    debts: dict[TickerText, DebtValue] = Field(
        default_factory=dict,
        max_length=MOST_PEERS + 1,
        description="Total debt by ticker, for companies whose latest report shows none.",
    )

    def entries(self) -> Entries:
        return Entries.of(self.prices, self.debts)


class PeersResponse(BaseModel):
    peers: list[CompanyDetail]
    message: str | None = Field(description="Why there are no suggestions.")


class PriceModel(BaseModel):
    value: float | None
    origin: Literal["market", "user", "none"]
    as_of: datetime | None = Field(description="Time of the last trade, for market prices.")
    problem: str | None = Field(description="Why there is no market price.")


class MultipleModel(BaseModel):
    value: float | None
    status: Literal["ok", "not_meaningful", "missing"]
    reason: str | None

    @classmethod
    def from_multiple(cls, multiple: Multiple) -> MultipleModel:
        return cls(value=multiple.value, status=multiple.status, reason=multiple.reason)


class CompsRowModel(BaseModel):
    ticker: str
    company: CompanyDetail | None = Field(description="Null when the ticker isn't known.")
    problem: str | None = Field(description="Why there are no figures or no market value.")
    is_financial: bool = Field(description="Banks and insurers have no enterprise value.")
    currency: str | None
    period: str | None = Field(examples=["last four quarters, to Q3 2026"])
    period_end: date | None
    price: PriceModel
    market_cap: float | None
    enterprise_value: float | None
    debt: float | None
    debt_origin: Literal["reported", "user", "none"]
    revenue: float | None
    revenue_growth: float | None
    ebitda: float | None
    ebitda_margin: float | None
    net_income: float | None
    multiples: dict[MultipleId, MultipleModel] = Field(description="Empty without figures.")
    notes: list[NoteModel]
    source: DataSource | None

    @classmethod
    def from_row(cls, row: CompsRow) -> CompsRowModel:
        latest, figures, market = row.reading.latest, row.figures, row.market
        ebitda = figures.ebitda if figures else None
        revenue = figures.revenue if figures else None
        debt = figures.bridge.debt if figures else None
        is_reported = latest is not None and latest.debt.value is not None
        has_margin = ebitda is not None and revenue is not None and revenue > 0
        return cls(
            ticker=row.company.ticker if row.company else row.ticker.upper(),
            company=CompanyDetail.from_record(row.company) if row.company else None,
            problem=row.reading.problem or (market.problem if market else None),
            is_financial=latest is not None and latest.is_financial,
            currency=row.reading.currency,
            period=latest.year.label if latest else None,
            period_end=latest.year.end.end if latest else None,
            price=PriceModel(
                value=row.price.value,
                origin=row.price.origin,
                as_of=row.price.as_of,
                problem=row.price.problem,
            ),
            market_cap=market.equity if market else None,
            enterprise_value=market.enterprise if market else None,
            debt=debt,
            debt_origin="reported" if is_reported else "none" if debt is None else "user",
            revenue=revenue,
            revenue_growth=latest.year.growth if latest else None,
            ebitda=ebitda,
            ebitda_margin=ebitda / revenue if has_margin else None,
            net_income=figures.net_income if figures else None,
            multiples={
                multiple_id: MultipleModel.from_multiple(multiple)
                for multiple_id, multiple in (market.multiples.items() if market else ())
            },
            notes=[NoteModel.from_note(n) for n in (*row.price.notes, *row.reading.notes)],
            source=DataSource.from_report(row.source) if row.source else None,
        )


class StatisticsModel(BaseModel):
    count: int = Field(description="Peers with a meaningful multiple.")
    low: float = Field(description="25th percentile.")
    median: float
    mean: float
    high: float = Field(description="75th percentile.")

    @classmethod
    def from_statistics(cls, statistics: Statistics) -> StatisticsModel:
        return cls(
            count=statistics.count,
            low=statistics.low,
            median=statistics.median,
            mean=statistics.mean,
            high=statistics.high,
        )


class ImpliedValueModel(BaseModel):
    """Value per share at the peers' 25th percentile, median and 75th percentile."""

    low: float | None
    median: float | None
    high: float | None
    median_to_price: float | None = Field(description="0.1: 10% above the company's price.")
    reason: str | None

    @classmethod
    def from_implied(cls, implied: ImpliedValue, price: float | None) -> ImpliedValueModel:
        has_both = implied.median is not None and price is not None
        return cls(
            low=implied.low,
            median=implied.median,
            high=implied.high,
            median_to_price=implied.median / price - 1 if has_both else None,
            reason=implied.reason,
        )


class CompsResponse(BaseModel):
    target: CompsRowModel
    peers: list[CompsRowModel]
    statistics: dict[MultipleId, StatisticsModel | None]
    implied: dict[MultipleId, ImpliedValueModel] = Field(
        description="Empty when the company itself has no figures."
    )
    notes: list[NoteModel]

    @classmethod
    def from_comps(cls, comps: Comps) -> CompsResponse:
        return cls(
            target=CompsRowModel.from_row(comps.target),
            peers=[CompsRowModel.from_row(row) for row in comps.peers],
            statistics={
                multiple_id: StatisticsModel.from_statistics(statistics) if statistics else None
                for multiple_id, statistics in comps.statistics.items()
            },
            implied={
                multiple_id: ImpliedValueModel.from_implied(value, comps.target.price.value)
                for multiple_id, value in comps.implied.items()
            },
            notes=[NoteModel(level=r.level, text=r.text) for r in comps.remarks],
        )
