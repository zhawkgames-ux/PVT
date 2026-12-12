"""Valuation service: the DCF, its scenarios and the peers' multiples next to each other.

It uses what the user saved on the DCF and Comps pages. Without it, the DCF starts from the
company's reports and the peers are the market data source's suggestions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from app.finance.comps import MULTIPLE_IDS
from app.finance.dcf import (
    Assumptions,
    Bridge,
    DcfInputError,
    Remark,
    Valuation,
    review,
    sensitivity,
    value_company,
)
from app.finance.scenarios import (
    Shifts,
    ValueRange,
    general_shifts,
    scenario_range,
    sensitivity_range,
    shifted,
)
from app.finance.starting_point import Overrides, StartingPoint, with_overrides
from app.financials.picks import Note
from app.providers.base import ProviderError
from app.services.company_comps import Comps, CompsRow, CompsService, Entries
from app.services.company_dcf import CompanyDcf, CompanyDcfService
from app.services.market_data import MarketDataService
from app.services.provenance import SourceReport
from app.services.saved_models import SavedDcf, SavedModels, SavedModelsService, SavedScenarios

ScenarioName = Literal["bear", "base", "bull"]
PeersOrigin = Literal["saved", "suggested", "none"]

MISSING_INPUTS = (
    "The DCF needs an assumption that the reports don't show. Enter it on the DCF page."
)
UNKNOWN_BRIDGE = (
    "The DCF has no value per share, because {items} isn't known. Enter it on the DCF page."
)
NO_PEERS = "No peers are chosen yet. Add them on the Comps page."


@dataclass(frozen=True, slots=True)
class Scenario:
    shifts: Shifts
    assumptions: Assumptions | None = None
    valuation: Valuation | None = None
    problem: str | None = None


@dataclass(frozen=True, slots=True)
class Method:
    """One way to value the company. Without a range, ``reason`` says why."""

    id: str  # "dcf", "scenarios", or the id of a multiple
    range: ValueRange | None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CompanyValuation:
    dcf: CompanyDcf
    overrides: Overrides | None  # None when nothing is saved
    scenarios: Mapping[ScenarioName, Scenario]  # empty when there is no DCF
    scenarios_are_general: bool
    methods: tuple[Method, ...]
    target: CompsRow
    peers: tuple[str, ...]  # those that could be used
    peers_origin: PeersOrigin
    saved_at: Mapping[str, datetime]
    notes: tuple[Note | Remark, ...]


class CompanyValuationService:
    def __init__(
        self,
        dcf: CompanyDcfService,
        comps: CompsService,
        market: MarketDataService,
        saved_models: SavedModelsService,
    ) -> None:
        self._dcf = dcf
        self._comps = comps
        self._market = market
        self._saved = saved_models

    def get(
        self, ticker: str, scenarios: SavedScenarios | None = None
    ) -> tuple[CompanyValuation | None, SourceReport]:
        """All methods for a ticker, or None when the directory doesn't know it.

        ``scenarios`` are tried out instead of the saved ones. Raises a ProviderError when the
        company's data can't be obtained.
        """
        dcf, report = self._dcf.get(ticker)
        saved, _ = self._saved.get(ticker)
        if dcf is None or saved is None:
            return None, report
        ticker = dcf.company.ticker
        saved_debt = saved.dcf.values.get("debt") if saved.dcf else None
        comps, origin = self._compare(ticker, saved, saved_debt)

        overrides = saved.dcf.overrides() if saved.dcf else None
        chosen = scenarios or saved.scenarios
        results: dict[ScenarioName, Scenario] = {}
        methods: list[Method] = []
        notes: list[Note | Remark] = []
        if dcf.start is None:
            reason = dcf.message or "There is no DCF for this company."
            methods += [Method("dcf", None, reason), Method("scenarios", None, reason)]
        else:
            debt = comps.target.figures.bridge.debt if comps.target.figures else None
            applied = _with_debt(overrides or Overrides(), dcf.start, debt)
            assumptions, bridge = with_overrides(dcf.start, applied)
            if assumptions is None:
                methods += [Method(name, None, MISSING_INPUTS) for name in ("dcf", "scenarios")]
            else:
                results = _scenarios(assumptions, bridge, chosen)
                methods += _dcf_methods(results, assumptions, bridge)
                base = results["base"].valuation
                notes += review(assumptions, base) if base else ()
            notes += _outdated(saved.dcf, dcf.start)
            notes += _doubts(dcf.start, applied)

        for multiple_id in MULTIPLE_IDS:
            implied = comps.implied.get(multiple_id)
            if not comps.peers:
                methods.append(Method(multiple_id, None, NO_PEERS))
            elif implied is None:
                methods.append(Method(multiple_id, None, comps.target.reading.problem))
            elif implied.low is None or implied.median is None or implied.high is None:
                methods.append(Method(multiple_id, None, implied.reason))
            else:
                values = ValueRange(implied.low, implied.median, implied.high)
                methods.append(Method(multiple_id, values))
        notes += comps.remarks
        notes += comps.target.price.notes
        result = CompanyValuation(
            dcf=dcf,
            overrides=overrides,
            scenarios=results,
            scenarios_are_general=chosen is None,
            methods=tuple(methods),
            target=comps.target,
            peers=tuple(
                row.company.ticker
                for row in comps.peers
                if row.company and row.market and row.market.equity is not None
            ),
            peers_origin=origin,
            saved_at=saved.saved_at or {},
            notes=tuple(notes),
        )
        return result, report

    # ------------------------------------------------------------------- internals

    def _compare(
        self, ticker: str, saved: SavedModels, saved_debt: float | None
    ) -> tuple[Comps, PeersOrigin]:
        entries = saved.comps.entries() if saved.comps else Entries({}, {})
        if saved_debt is not None and ticker not in entries.debts:
            entries = replace(entries, debts={**entries.debts, ticker: saved_debt})
        origin: PeersOrigin = "saved"
        peers = saved.comps.peers if saved.comps else []
        if saved.comps is None:
            try:
                suggested, _ = self._market.similar_companies(ticker)
            except ProviderError:
                suggested = None  # suggestions are a convenience
            peers = [peer.ticker for peer in suggested or []]
            origin = "suggested"
        comps, _ = self._comps.compare(ticker, peers, entries)
        assert comps is not None  # the DCF service has just found the company
        return comps, origin if peers else "none"


def _with_debt(overrides: Overrides, start: StartingPoint, debt: float | None) -> Overrides:
    """Use a debt entered on the Comps page where neither the report nor the DCF has one."""
    if debt is None or start.debt.value is not None or "debt" in overrides.values:
        return overrides
    return replace(overrides, values={**overrides.values, "debt": debt})


def _scenarios(
    assumptions: Assumptions, bridge: Bridge, chosen: SavedScenarios | None
) -> dict[ScenarioName, Scenario]:
    bear, bull = general_shifts(assumptions)
    if chosen is not None:
        bear, bull = chosen.bear.shifts(), chosen.bull.shifts()

    def run(shifts: Shifts) -> Scenario:
        changed = shifted(assumptions, shifts)
        try:
            return Scenario(shifts, changed, value_company(changed, bridge))
        except DcfInputError as exc:
            return Scenario(shifts, changed, problem=str(exc))

    return {"bear": run(bear), "base": run(Shifts()), "bull": run(bull)}


def _dcf_methods(
    scenarios: Mapping[ScenarioName, Scenario], assumptions: Assumptions, bridge: Bridge
) -> list[Method]:
    base = scenarios["base"]
    if base.valuation is None:
        return [Method("dcf", None, base.problem), Method("scenarios", None, base.problem)]
    if base.valuation.value_per_share is None:
        reason = UNKNOWN_BRIDGE.format(items=_unknown_items(bridge))
        return [Method("dcf", None, reason), Method("scenarios", None, reason)]

    near = sensitivity_range(sensitivity(assumptions, bridge))
    dcf = Method(
        "dcf", near, None if near else "The discount rate is too close to terminal growth."
    )
    values = {
        name: scenario.valuation.value_per_share if scenario.valuation else None
        for name, scenario in scenarios.items()
    }
    spread = scenario_range(values["bear"], values["base"], values["bull"])
    problem = scenarios["bear"].problem or scenarios["bull"].problem
    return [dcf, Method("scenarios", spread, None if spread else problem)]


def _unknown_items(bridge: Bridge) -> str:
    names = {"cash": bridge.cash, "debt": bridge.debt, "the share count": bridge.diluted_shares}
    return " or ".join(name for name, value in names.items() if value is None) or "an amount"


def _doubts(start: StartingPoint, overrides: Overrides) -> list[Note]:
    """Warnings of the DCF page about starting values that the user hasn't replaced."""
    inputs = {
        "Operating margin": (start.ebit_margin, overrides.ebit_margin is not None),
        "Revenue growth": (start.growth_explanation, overrides.revenue_growth is not None),
        "Tax rate": (start.tax_rate, "tax_rate" in overrides.values),
        "Depreciation": (start.depreciation_rate, "depreciation_rate" in overrides.values),
        "Capital expenditures": (start.capex_rate, "capex_rate" in overrides.values),
        "Working capital": (start.working_capital_rate, "working_capital_rate" in overrides.values),
        "Debt": (start.debt, "debt" in overrides.values),
    }
    return [
        Note("caution", f"{label}: {note.text}")
        for label, (value, is_replaced) in inputs.items()
        if not is_replaced
        for note in value.notes
        if note.level == "caution"
    ]


def _outdated(saved: SavedDcf | None, start: StartingPoint) -> list[Note]:
    if saved is None or saved.valuation_date >= start.basis.end:
        return []
    text = (
        "You saved the DCF before the latest report. Your assumptions are used with the new "
        "figures, so check on the DCF page whether they still fit."
    )
    return [Note("caution", text)]
