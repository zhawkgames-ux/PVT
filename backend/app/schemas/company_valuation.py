"""API models for the valuation page: all methods next to each other."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.finance.scenarios import Position
from app.schemas.common import DataSource
from app.schemas.company import CompanyDetail
from app.schemas.comps import PriceModel
from app.schemas.financials import NoteModel
from app.services.company_valuation import CompanyValuation, Method, PeersOrigin, Scenario
from app.services.saved_models import (
    SavedComps,
    SavedDcf,
    SavedModels,
    SavedScenarios,
    ScenarioShifts,
)


class SavedResponse(BaseModel):
    dcf: SavedDcf | None
    comps: SavedComps | None
    scenarios: SavedScenarios | None
    saved_at: dict[str, datetime] = Field(description="By the name of the model.")

    @classmethod
    def from_saved(cls, saved: SavedModels) -> SavedResponse:
        return cls(
            dcf=saved.dcf,
            comps=saved.comps,
            scenarios=saved.scenarios,
            saved_at=saved.saved_at or {},
        )


class ValuationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenarios: SavedScenarios | None = Field(
        None, description="Scenarios to try out. Null uses the saved ones, or general values."
    )


class ScenarioModel(BaseModel):
    shifts: ScenarioShifts
    revenue_growth: list[float]
    ebit_margin: list[float]
    wacc: float
    terminal_growth: float
    enterprise_value: float | None
    value_per_share: float | None
    to_price: float | None = Field(description="0.1: 10% above the share price.")
    problem: str | None

    @classmethod
    def from_scenario(cls, scenario: Scenario, price: float | None) -> ScenarioModel:
        a, valuation = scenario.assumptions, scenario.valuation
        assert a is not None
        per_share = valuation.value_per_share if valuation else None
        return cls(
            shifts=ScenarioShifts.from_shifts(scenario.shifts),
            revenue_growth=list(a.revenue_growth),
            ebit_margin=list(a.ebit_margin),
            wacc=a.wacc,
            terminal_growth=a.terminal_growth,
            enterprise_value=valuation.enterprise_value if valuation else None,
            value_per_share=per_share,
            to_price=per_share / price - 1 if per_share is not None and price else None,
            problem=scenario.problem,
        )


class MethodModel(BaseModel):
    """Values per share. 'middle' is the DCF's result, or the value at the peers' median."""

    id: str = Field(examples=["dcf", "scenarios", "ev_ebitda"])
    low: float | None
    middle: float | None
    high: float | None
    price_position: Position | None = Field(description="Where the share price is.")
    reason: str | None = Field(description="Why there is no range.")

    @classmethod
    def from_method(cls, method: Method, price: float | None) -> MethodModel:
        values = method.range
        return cls(
            id=method.id,
            low=values.low if values else None,
            middle=values.middle if values else None,
            high=values.high if values else None,
            price_position=values.position_of(price) if values and price is not None else None,
            reason=method.reason,
        )


class KeyAssumption(BaseModel):
    value: float | None
    origin: Literal["yours", "reported", "history", "general", "missing"]


class ValuationResponse(BaseModel):
    company: CompanyDetail
    currency: str | None
    valuation_date: str | None = Field(description="Of the DCF: the latest reported balance sheet.")
    price: PriceModel
    methods: list[MethodModel]
    scenarios: dict[Literal["bear", "base", "bull"], ScenarioModel] = Field(
        description="Empty when there is no DCF."
    )
    scenarios_are_general: bool = Field(description="True until the user saves or changes them.")
    assumptions: dict[str, KeyAssumption] = Field(description="Of the base scenario.")
    peers: list[str]
    peers_origin: PeersOrigin
    saved_at: dict[str, datetime]
    notes: list[NoteModel]
    source: DataSource

    @classmethod
    def from_valuation(cls, v: CompanyValuation) -> ValuationResponse:
        price = v.target.price
        start = v.dcf.start
        return cls(
            company=CompanyDetail.from_record(v.dcf.company),
            currency=v.dcf.currency or v.target.reading.currency,
            valuation_date=start.basis.end.isoformat() if start else None,
            price=PriceModel(
                value=price.value, origin=price.origin, as_of=price.as_of, problem=price.problem
            ),
            methods=[MethodModel.from_method(method, price.value) for method in v.methods],
            scenarios={
                name: ScenarioModel.from_scenario(scenario, price.value)
                for name, scenario in v.scenarios.items()
            },
            scenarios_are_general=v.scenarios_are_general,
            assumptions=_key_assumptions(v),
            peers=list(v.peers),
            peers_origin=v.peers_origin,
            saved_at=dict(v.saved_at),
            notes=[NoteModel(level=note.level, text=note.text) for note in v.notes],
            source=DataSource.from_report(v.dcf.source),
        )


_SHOWN = (
    "wacc",
    "terminal_growth",
    "tax_rate",
    "depreciation_rate",
    "capex_rate",
    "working_capital_rate",
)


def _key_assumptions(v: CompanyValuation) -> dict[str, KeyAssumption]:
    """Single values and their origin. Growth and margin per year are in the base scenario."""
    start, overrides = v.dcf.start, v.overrides
    if start is None:
        return {}
    result = {}
    for name in _SHOWN:
        starting = getattr(start, name)
        own = overrides.values.get(name) if overrides else None
        result[name] = KeyAssumption(
            value=starting.value if own is None else own,
            origin=starting.kind if own is None else "yours",
        )
    for name, starting in (
        ("revenue_growth", start.growth_explanation),
        ("ebit_margin", start.ebit_margin),
    ):
        is_own = overrides is not None and getattr(overrides, name) is not None
        result[name] = KeyAssumption(value=None, origin="yours" if is_own else starting.kind)
    return result
