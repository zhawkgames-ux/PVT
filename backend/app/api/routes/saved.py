"""Endpoints for what the user saves per company, and for the valuation made from it."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path
from pydantic import BaseModel

from app.api.deps import PrivateOnly, SavedModelsServiceDep, ValuationServiceDep
from app.api.routes.companies import (
    SOURCE_PROBLEMS,
    Ticker,
    source_problem,
    unknown_ticker,
)
from app.providers.base import ProviderError
from app.schemas.company_valuation import SavedResponse, ValuationRequest, ValuationResponse
from app.services.saved_models import Kind, SavedComps, SavedDcf, SavedModelsService, SavedScenarios

router = APIRouter(prefix="/api/companies", tags=["valuation"])


# A POST because it can carry scenarios to try out. It stores nothing.
@router.post(
    "/{ticker}/valuation",
    summary="DCF, scenarios and peer multiples as ranges of value per share",
    responses=SOURCE_PROBLEMS,
)
def get_valuation(
    service: ValuationServiceDep, ticker: Ticker, request: ValuationRequest
) -> ValuationResponse:
    try:
        result, report = service.get(ticker, request.scenarios)
    except ProviderError as exc:
        raise source_problem(exc) from exc
    if result is None:
        raise unknown_ticker(ticker, report)
    return ValuationResponse.from_valuation(result)


@router.get("/{ticker}/saved", summary="Everything the user saved for a company")
def get_saved(service: SavedModelsServiceDep, ticker: Ticker) -> SavedResponse:
    saved, report = service.get(ticker)
    if saved is None:
        raise unknown_ticker(ticker, report)
    return SavedResponse.from_saved(saved)


@router.put("/{ticker}/saved/dcf", summary="Save DCF assumptions", dependencies=[PrivateOnly])
def save_dcf(service: SavedModelsServiceDep, ticker: Ticker, model: SavedDcf) -> SavedResponse:
    return _save(service, ticker, "dcf", model)


@router.put(
    "/{ticker}/saved/comps", summary="Save peers, prices and debts", dependencies=[PrivateOnly]
)
def save_comps(service: SavedModelsServiceDep, ticker: Ticker, model: SavedComps) -> SavedResponse:
    return _save(service, ticker, "comps", model)


@router.put(
    "/{ticker}/saved/scenarios",
    summary="Save the bear and bull scenarios",
    dependencies=[PrivateOnly],
)
def save_scenarios(
    service: SavedModelsServiceDep, ticker: Ticker, model: SavedScenarios
) -> SavedResponse:
    return _save(service, ticker, "scenarios", model)


@router.delete(
    "/{ticker}/saved/{kind}", summary="Go back to the derived values", dependencies=[PrivateOnly]
)
def delete_saved(
    service: SavedModelsServiceDep, ticker: Ticker, kind: Annotated[Kind, Path()]
) -> SavedResponse:
    is_known, report = service.delete(ticker, kind)
    if not is_known:
        raise unknown_ticker(ticker, report)
    return get_saved(service, ticker)


def _save(service: SavedModelsService, ticker: str, kind: Kind, model: BaseModel) -> SavedResponse:
    is_known, report = service.save(ticker, kind, model)
    if not is_known:
        raise unknown_ticker(ticker, report)
    return get_saved(service, ticker)
