"""API models for the DCF: the model's inputs, its result, and a company's starting assumptions."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.finance.dcf import (
    MAX_YEARS,
    Assumptions,
    Bridge,
    CashFlow,
    DcfInputError,
    Sensitivity,
    Valuation,
    review,
    sensitivity,
    value_company,
)
from app.finance.starting_point import DEFAULT_HORIZON, PastYear, StartingPoint, StartingValue
from app.financials.picks import Note
from app.schemas.common import DataSource
from app.schemas.company import CompanyDetail
from app.schemas.financials import FilingModel, NoteModel
from app.services.company_dcf import CompanyDcf, DcfStatus

Number = Annotated[float, Field(allow_inf_nan=False)]
Yearly = Annotated[list[Number], Field(min_length=1, max_length=MAX_YEARS)]


class DcfInputs(BaseModel):
    """Everything the model needs. Rates are fractions (0.09 means 9%), amounts are full units."""

    model_config = ConfigDict(extra="forbid")

    base_revenue: Number = Field(description="Revenue of the twelve months before the projection.")
    revenue_growth: Yearly = Field(description="One rate per projected year.")
    ebit_margin: Yearly = Field(description="One rate per projected year.")
    tax_rate: Number
    depreciation_rate: Number = Field(description="D&A as a share of revenue.")
    capex_rate: Number = Field(description="Capital expenditures as a share of revenue.")
    working_capital_rate: Number = Field(
        description="Extra working capital per extra unit of revenue."
    )
    wacc: Number
    terminal_growth: Number
    terminal_depreciation_share: Number = Field(
        description="D&A as a share of capital expenditures after the projection."
    )
    mid_year: bool = True
    # Without defaults, so that a forgotten item is an error. Null says that it isn't known.
    cash: Number | None
    investments: Number | None
    debt: Number | None
    preferred_stock: Number | None
    outside_owners: Number | None
    diluted_shares: Number | None

    def assumptions(self) -> Assumptions:
        return Assumptions(
            base_revenue=self.base_revenue,
            revenue_growth=tuple(self.revenue_growth),
            ebit_margin=tuple(self.ebit_margin),
            tax_rate=self.tax_rate,
            depreciation_rate=self.depreciation_rate,
            capex_rate=self.capex_rate,
            working_capital_rate=self.working_capital_rate,
            wacc=self.wacc,
            terminal_growth=self.terminal_growth,
            terminal_depreciation_share=self.terminal_depreciation_share,
            mid_year=self.mid_year,
        )

    def bridge(self) -> Bridge:
        return Bridge(
            cash=self.cash,
            investments=self.investments,
            debt=self.debt,
            preferred_stock=self.preferred_stock,
            outside_owners=self.outside_owners,
            diluted_shares=self.diluted_shares,
        )


# ------------------------------------------------------------------------------ result


class CashFlowModel(BaseModel):
    growth: float
    margin: float
    revenue: float
    ebit: float
    tax: float
    depreciation: float
    capex: float
    working_capital_increase: float
    free_cash_flow: float = Field(
        description="Unlevered: EBIT - tax + D&A - capital expenditures - working capital increase."
    )

    @classmethod
    def from_cash_flow(cls, flow: CashFlow) -> CashFlowModel:
        return cls(
            growth=flow.growth,
            margin=flow.margin,
            revenue=flow.revenue,
            ebit=flow.ebit,
            tax=flow.tax,
            depreciation=flow.depreciation,
            capex=flow.capex,
            working_capital_increase=flow.working_capital_increase,
            free_cash_flow=flow.free_cash_flow,
        )


class ProjectedYearModel(CashFlowModel):
    discount_factor: float
    present_value: float


class SensitivityModel(BaseModel):
    waccs: list[float]
    terminal_growths: list[float]
    values: list[list[float | None]] = Field(
        description="values[w][g] belongs to waccs[w] and terminal_growths[g]. Null where growth "
        "isn't below the WACC."
    )
    measure: Literal["value_per_share", "enterprise_value"]

    @classmethod
    def from_table(cls, table: Sensitivity) -> SensitivityModel:
        return cls(
            waccs=list(table.waccs),
            terminal_growths=list(table.terminal_growths),
            values=[list(row) for row in table.values],
            measure="value_per_share" if table.is_per_share else "enterprise_value",
        )


class DcfResult(BaseModel):
    years: list[ProjectedYearModel]
    terminal_year: CashFlowModel = Field(description="The first year after the projection.")
    terminal_value: float = Field(description="Value of all later years, at the projection's end.")
    terminal_discount_factor: float
    present_value_of_years: float
    present_value_of_terminal: float
    terminal_share: float | None = Field(description="Part of the enterprise value.")
    terminal_ebitda_multiple: float | None
    enterprise_value: float = Field(description="Value of the business to everyone who funded it.")
    equity_value: float | None = Field(
        description="What belongs to the shareholders. Null while an item of the bridge is unknown."
    )
    value_per_share: float | None
    sensitivity: SensitivityModel
    notes: list[NoteModel]

    @classmethod
    def calculate(cls, assumptions: Assumptions, bridge: Bridge) -> DcfResult:
        """Run the model. Raises DcfInputError for assumptions it can't work with."""
        valuation: Valuation = value_company(assumptions, bridge)
        remarks = review(assumptions, valuation)
        return cls(
            years=[
                ProjectedYearModel(
                    **CashFlowModel.from_cash_flow(year.cash_flow).model_dump(),
                    discount_factor=year.discount_factor,
                    present_value=year.present_value,
                )
                for year in valuation.years
            ],
            terminal_year=CashFlowModel.from_cash_flow(valuation.terminal_year),
            terminal_value=valuation.terminal_value,
            terminal_discount_factor=valuation.terminal_discount_factor,
            present_value_of_years=sum(year.present_value for year in valuation.years),
            present_value_of_terminal=valuation.present_value_of_terminal,
            terminal_share=valuation.terminal_share,
            terminal_ebitda_multiple=valuation.terminal_ebitda_multiple,
            enterprise_value=valuation.enterprise_value,
            equity_value=valuation.equity_value,
            value_per_share=valuation.value_per_share,
            sensitivity=SensitivityModel.from_table(sensitivity(assumptions, bridge)),
            notes=[NoteModel(level=remark.level, text=remark.text) for remark in remarks],
        )


# ---------------------------------------------------------------------- starting point


class StartingValueModel(BaseModel):
    value: float | None = Field(description="Null when the user has to enter it.")
    kind: Literal["reported", "history", "general", "missing"] = Field(
        description="'general' is a typical value that isn't specific to this company."
    )
    explanation: str
    notes: list[NoteModel]
    filings: list[str] = Field(description="Accession numbers; keys of the response's 'filings'.")

    @classmethod
    def from_value(cls, start: StartingValue) -> StartingValueModel:
        return cls(
            value=start.value,
            kind=start.kind,
            explanation=start.explanation,
            notes=[NoteModel.from_note(note) for note in start.notes],
            filings=list(dict.fromkeys(fact.filing.accession for fact in start.facts)),
        )


class PastYearModel(BaseModel):
    """Twelve reported months."""

    label: str
    end: date
    revenue: float | None
    growth: float | None
    ebit: float | None
    margin: float | None
    depreciation: float | None
    capex: float | None

    @classmethod
    def from_year(cls, year: PastYear) -> PastYearModel:
        return cls(
            label=year.label,
            end=year.end.end,
            revenue=year.revenue,
            growth=year.growth,
            ebit=year.operating_income,
            margin=year.margin,
            depreciation=year.depreciation,
            capex=year.capex,
        )


class StartingPointModel(BaseModel):
    valuation_date: date = Field(
        description="End of the latest reported period. The projection starts the day after."
    )
    history: list[PastYearModel]
    default_horizon: int
    revenue_growth: dict[int, list[float]] = Field(description="By number of projected years.")
    values: dict[str, StartingValueModel] = Field(
        description="Where each starting value comes from, by its name in the model's inputs."
    )

    @classmethod
    def from_start(cls, start: StartingPoint) -> StartingPointModel:
        values = {
            "base_revenue": start.base_revenue,
            "revenue_growth": start.growth_explanation,
            "ebit_margin": start.ebit_margin,
            "tax_rate": start.tax_rate,
            "depreciation_rate": start.depreciation_rate,
            "capex_rate": start.capex_rate,
            "working_capital_rate": start.working_capital_rate,
            "wacc": start.wacc,
            "terminal_growth": start.terminal_growth,
            "terminal_depreciation_share": start.terminal_depreciation_share,
            "cash": start.cash,
            "investments": start.investments,
            "debt": start.debt,
            "preferred_stock": start.preferred_stock,
            "outside_owners": start.outside_owners,
            "diluted_shares": start.diluted_shares,
        }
        return cls(
            valuation_date=start.basis.end,
            history=[PastYearModel.from_year(year) for year in start.history],
            default_horizon=DEFAULT_HORIZON,
            revenue_growth={years: list(path) for years, path in start.revenue_growth.items()},
            values={name: StartingValueModel.from_value(value) for name, value in values.items()},
        )


class CompanyDcfResponse(BaseModel):
    company: CompanyDetail
    status: DcfStatus = Field(
        description="'available' when the model can start. Otherwise 'message' says why not."
    )
    message: str | None
    currency: str | None
    start: StartingPointModel | None
    result: DcfResult | None = Field(
        description="The valuation with the starting assumptions. Null while one is missing."
    )
    filings: dict[str, FilingModel]
    notes: list[NoteModel]
    source: DataSource

    @classmethod
    def from_dcf(cls, dcf: CompanyDcf) -> CompanyDcfResponse:
        is_mock = dcf.source.provider.is_mock
        notes = list(dcf.notes)
        result = None
        assumptions = dcf.start.assumptions() if dcf.start else None
        if dcf.start is not None and assumptions is not None:
            try:
                result = DcfResult.calculate(assumptions, dcf.start.bridge())
            except DcfInputError as exc:
                text = f"The company's history gives no usable assumptions: {exc}"
                notes.append(Note("caution", text))
        return cls(
            company=CompanyDetail.from_record(dcf.company),
            status=dcf.status,
            message=dcf.message,
            currency=dcf.currency,
            start=StartingPointModel.from_start(dcf.start) if dcf.start else None,
            result=result,
            filings={
                accession: FilingModel.from_filing(filing, is_mock=is_mock)
                for accession, filing in dcf.filings.items()
            },
            notes=[NoteModel.from_note(note) for note in notes],
            source=DataSource.from_report(dcf.source),
        )
