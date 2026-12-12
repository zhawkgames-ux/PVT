"""What the user saves for a company: DCF assumptions, peers with prices, and scenarios.

Only the user's own entries are stored. Everything else is derived from the latest reports again
each time, so a saved model keeps up with new figures.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import SavedModel
from app.finance.scenarios import Shifts
from app.finance.starting_point import Overrides
from app.providers.base import CompanyRecord
from app.services.company_comps import MOST_PEERS, Entries
from app.services.company_directory import CompanyDirectoryService
from app.services.provenance import SourceReport

logger = logging.getLogger(__name__)

Kind = Literal["dcf", "comps", "scenarios"]
Number = Annotated[float, Field(allow_inf_nan=False)]
Shift = Annotated[float, Field(ge=-1, le=1)]
TickerText = Annotated[str, Field(min_length=1, max_length=20)]
PriceValue = Annotated[float, Field(gt=0, allow_inf_nan=False)]
DebtValue = Annotated[float, Field(ge=0, allow_inf_nan=False)]
DcfValue = Literal[
    "tax_rate",
    "depreciation_rate",
    "capex_rate",
    "working_capital_rate",
    "wacc",
    "terminal_growth",
    "terminal_depreciation_share",
    "cash",
    "investments",
    "debt",
    "preferred_stock",
    "outside_owners",
    "diluted_shares",
]


class SavedDcf(BaseModel):
    """The DCF assumptions that differ from the starting ones."""

    model_config = ConfigDict(extra="forbid")

    valuation_date: date = Field(description="Of the report the user worked with.")
    horizon: Literal[5, 10] = 5
    mid_year: bool = True
    values: dict[DcfValue, Number] = Field(default_factory=dict)
    revenue_growth: list[Number] | None = Field(None, description="One rate per projected year.")
    ebit_margin: list[Number] | None = Field(None, description="One rate per projected year.")

    @model_validator(mode="after")
    def _one_rate_per_year(self) -> Self:
        for rates in (self.revenue_growth, self.ebit_margin):
            if rates is not None and len(rates) != self.horizon:
                raise ValueError("There has to be one rate per projected year.")
        return self

    def overrides(self) -> Overrides:
        return Overrides(
            horizon=self.horizon,
            mid_year=self.mid_year,
            values=dict(self.values),
            revenue_growth=tuple(self.revenue_growth) if self.revenue_growth else None,
            ebit_margin=tuple(self.ebit_margin) if self.ebit_margin else None,
        )


class SavedComps(BaseModel):
    """The chosen peers, and prices and debts entered by hand, by ticker."""

    model_config = ConfigDict(extra="forbid")

    peers: list[TickerText] = Field(max_length=MOST_PEERS)
    prices: dict[TickerText, PriceValue] = Field(default_factory=dict, max_length=MOST_PEERS + 1)
    debts: dict[TickerText, DebtValue] = Field(default_factory=dict, max_length=MOST_PEERS + 1)

    def entries(self) -> Entries:
        return Entries.of(self.prices, self.debts)


class ScenarioShifts(BaseModel):
    """Changes to the DCF in fractions: 0.02 means two percentage points more."""

    model_config = ConfigDict(extra="forbid")

    growth: Shift = 0
    margin: Shift = 0
    wacc: Shift = 0
    terminal_growth: Shift = 0

    def shifts(self) -> Shifts:
        return Shifts(self.growth, self.margin, self.wacc, self.terminal_growth)

    @classmethod
    def from_shifts(cls, shifts: Shifts) -> ScenarioShifts:
        return cls(
            growth=shifts.growth,
            margin=shifts.margin,
            wacc=shifts.wacc,
            terminal_growth=shifts.terminal_growth,
        )


class SavedScenarios(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bear: ScenarioShifts
    bull: ScenarioShifts


_FORMATS: dict[str, type[BaseModel]] = {
    "dcf": SavedDcf,
    "comps": SavedComps,
    "scenarios": SavedScenarios,
}


@dataclass(frozen=True, slots=True)
class SavedModels:
    dcf: SavedDcf | None = None
    comps: SavedComps | None = None
    scenarios: SavedScenarios | None = None
    saved_at: dict[str, datetime] | None = None  # by kind


class SavedModelsService:
    def __init__(
        self,
        directory: CompanyDirectoryService,
        session_factory: sessionmaker[Session],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._directory = directory
        self._session_factory = session_factory
        self._clock = clock

    def get(self, ticker: str) -> tuple[SavedModels | None, SourceReport]:
        """Everything saved for a ticker, or None when the directory doesn't know it."""
        company, report = self._directory.get_company(ticker)
        if company is None:
            return None, report
        with self._session_factory() as session:
            rows = session.scalars(
                select(SavedModel).where(SavedModel.company_key == _key(company, report))
            ).all()
        found: dict[str, BaseModel] = {}
        saved_at: dict[str, datetime] = {}
        for row in rows:
            try:
                found[row.kind] = _FORMATS[row.kind].model_validate_json(row.content)
            except (KeyError, ValidationError):
                # From another version of the app. The row stays, but it can't be used.
                logger.exception("Can't read the saved %s of %s", row.kind, row.company_key)
                continue
            saved_at[row.kind] = row.saved_at.replace(tzinfo=UTC)
        return SavedModels(**found, saved_at=saved_at), report  # type: ignore[arg-type]

    def save(self, ticker: str, kind: Kind, model: BaseModel) -> tuple[bool, SourceReport]:
        """Store a model in place of the earlier one. False when the ticker isn't known."""
        company, report = self._directory.get_company(ticker)
        if company is None:
            return False, report
        with self._session_factory.begin() as session:
            session.merge(
                SavedModel(
                    company_key=_key(company, report),
                    kind=kind,
                    content=model.model_dump_json(),
                    saved_at=self._clock().astimezone(UTC),
                )
            )
        return True, report

    def delete(self, ticker: str, kind: Kind) -> tuple[bool, SourceReport]:
        company, report = self._directory.get_company(ticker)
        if company is None:
            return False, report
        with self._session_factory.begin() as session:
            session.execute(
                delete(SavedModel).where(
                    SavedModel.company_key == _key(company, report), SavedModel.kind == kind
                )
            )
        return True, report


def _key(company: CompanyRecord, report: SourceReport) -> str:
    """Entries for a mock company can never end up with a real one of the same ticker."""
    return f"mock:{company.ticker}" if report.provider.is_mock else company.ticker
