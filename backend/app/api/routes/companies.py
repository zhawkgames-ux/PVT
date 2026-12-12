"""Company endpoints: search, lookup, profile, financials, starting point for a DCF, and comps."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query

from app.api.deps import (
    CompsServiceDep,
    DcfServiceDep,
    DirectoryServiceDep,
    FinancialsServiceDep,
    MarketServiceDep,
    ProfileServiceDep,
)
from app.providers.base import ProviderDataError, ProviderError
from app.schemas.common import DataSource
from app.schemas.company import (
    CompanyDetail,
    CompanyResponse,
    CompanySearchResponse,
    CompanySearchResult,
    ProfileResponse,
)
from app.schemas.comps import CompsRequest, CompsResponse, PeersResponse
from app.schemas.financials import FinancialsResponse
from app.schemas.valuation import CompanyDcfResponse
from app.services.company_financials import Frequency
from app.services.provenance import SourceReport

Ticker = Annotated[str, Path(min_length=1, max_length=20, examples=["AAPL", "BRK.B"])]
DEFAULT_PERIODS: dict[Frequency, int] = {"annual": 10, "quarterly": 12}

SOURCE_PROBLEMS: dict[int | str, dict[str, str]] = {
    404: {"description": "No company with this ticker in the active directory"},
    502: {"description": "The data source answered with something unreadable"},
    503: {"description": "The data source can't be reached and no copy is stored"},
}

router = APIRouter(prefix="/api/companies", tags=["companies"])


# Declared before "/{ticker}" so that "search" is never mistaken for a ticker.
@router.get("/search", summary="Search companies by ticker or name")
def search_companies(
    directory: DirectoryServiceDep,
    q: Annotated[
        str,
        Query(min_length=1, max_length=64, description="A ticker or company name, or part of one."),
    ],
    limit: Annotated[int, Query(ge=1, le=25, description="Maximum number of results.")] = 10,
) -> CompanySearchResponse:
    matches, report = directory.search(q, limit)
    return CompanySearchResponse(
        query=q,
        results=[CompanySearchResult.from_match(match) for match in matches],
        source=DataSource.from_report(report),
    )


@router.get(
    "/{ticker}",
    summary="Look up one company by ticker",
    responses={404: {"description": "No company with this ticker in the active directory"}},
)
def get_company(directory: DirectoryServiceDep, ticker: Ticker) -> CompanyResponse:
    record, report = directory.get_company(ticker)
    if record is None:
        raise _unknown_ticker(ticker, report)
    return CompanyResponse(
        company=CompanyDetail.from_record(record), source=DataSource.from_report(report)
    )


@router.get(
    "/{ticker}/profile", summary="A company's sector and industry", responses=SOURCE_PROBLEMS
)
def get_profile(service: ProfileServiceDep, ticker: Ticker) -> ProfileResponse:
    try:
        result, directory_report = service.get(ticker)
    except ProviderError as exc:
        raise _source_problem(exc) from exc
    if result is None:
        raise _unknown_ticker(ticker, directory_report)
    return ProfileResponse.from_result(result)


@router.get(
    "/{ticker}/financials",
    summary="Historical financials, standardized, with the source of every figure",
    responses=SOURCE_PROBLEMS,
)
def get_financials(
    service: FinancialsServiceDep,
    ticker: Ticker,
    frequency: Annotated[Frequency, Query(description="Fiscal years or quarters.")] = "annual",
    periods: Annotated[
        int | None,
        Query(ge=1, le=80, description="How many recent periods. Default: 10 years, 12 quarters."),
    ] = None,
) -> FinancialsResponse:
    limit = periods or DEFAULT_PERIODS[frequency]
    try:
        financials, directory_report = service.get(ticker, frequency, limit)
    except ProviderError as exc:
        raise _source_problem(exc) from exc
    if financials is None:
        raise _unknown_ticker(ticker, directory_report)
    return FinancialsResponse.from_financials(financials)


@router.get(
    "/{ticker}/dcf",
    summary="Starting assumptions for a DCF, derived from the company's reports",
    responses=SOURCE_PROBLEMS,
)
def get_dcf(service: DcfServiceDep, ticker: Ticker) -> CompanyDcfResponse:
    try:
        result, directory_report = service.get(ticker)
    except ProviderError as exc:
        raise _source_problem(exc) from exc
    if result is None:
        raise _unknown_ticker(ticker, directory_report)
    return CompanyDcfResponse.from_dcf(result)


@router.get(
    "/{ticker}/peers",
    summary="Companies that the market data source considers similar",
)
def get_peers(service: MarketServiceDep, ticker: Ticker) -> PeersResponse:
    """Suggestions are optional, so a source that can't help gives an empty list and the reason."""
    try:
        peers, directory_report = service.similar_companies(ticker)
    except ProviderError as exc:
        return PeersResponse(peers=[], message=str(exc))
    if peers is None:
        raise _unknown_ticker(ticker, directory_report)
    message = None if peers else f"{service.provider_name} suggests no similar companies."
    return PeersResponse(peers=[CompanyDetail.from_record(p) for p in peers], message=message)


# A POST because of its long input. It calculates and stores nothing.
@router.post(
    "/{ticker}/comps",
    summary="Compare a company with its peers by trading multiples",
    responses=SOURCE_PROBLEMS,
)
def compare(service: CompsServiceDep, ticker: Ticker, request: CompsRequest) -> CompsResponse:
    try:
        comps, directory_report = service.compare(ticker, request.peers, request.entries())
    except ProviderError as exc:
        raise _source_problem(exc) from exc
    if comps is None:
        raise _unknown_ticker(ticker, directory_report)
    return CompsResponse.from_comps(comps)


def _source_problem(error: ProviderError) -> HTTPException:
    status_code = 502 if isinstance(error, ProviderDataError) else 503
    return HTTPException(status_code=status_code, detail=str(error))


def _unknown_ticker(ticker: str, report: SourceReport) -> HTTPException:
    where = (
        "the mock (fictional) company list"
        if report.provider.is_mock
        else f"the {report.provider.name} company directory"
    )
    return HTTPException(
        status_code=404, detail=f"No company with ticker '{ticker.upper()}' in {where}."
    )
