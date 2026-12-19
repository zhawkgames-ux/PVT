"""Endpoints for the research page."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Path, status

from app.api.deps import PrivateOnly, ResearchServiceDep
from app.api.routes.companies import SOURCE_PROBLEMS, Ticker, source_problem, unknown_ticker
from app.providers.base import ProviderError
from app.schemas.research import AnswerModel, ResearchRequest, ResearchResponse
from app.services.company_research import ResearchRefused

router = APIRouter(prefix="/api/companies", tags=["research"])


@router.get(
    "/{ticker}/research",
    summary="Notable changes, the annual report and earlier answers",
    responses=SOURCE_PROBLEMS,
)
def get_research(service: ResearchServiceDep, ticker: Ticker) -> ResearchResponse:
    try:
        research, report = service.get(ticker)
    except ProviderError as exc:
        raise source_problem(exc) from exc
    if research is None:
        raise unknown_ticker(ticker, report)
    return ResearchResponse.from_research(research)


@router.post(
    "/{ticker}/research",
    summary="Ask the assistant. Each question is billed to the owner of the API key",
    responses={**SOURCE_PROBLEMS, 409: {"description": "The question can't be asked now"}},
    dependencies=[PrivateOnly],
)
def ask(service: ResearchServiceDep, ticker: Ticker, request: ResearchRequest) -> AnswerModel:
    try:
        record, report = service.ask(ticker, request.topic, request.question)
    except ResearchRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ProviderError as exc:
        raise source_problem(exc) from exc
    if record is None:
        raise unknown_ticker(ticker, report)
    return AnswerModel.from_record(record)


@router.delete(
    "/{ticker}/research/{answer_id}",
    summary="Remove an answer from the page",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[PrivateOnly],
)
def delete_answer(service: ResearchServiceDep, ticker: Ticker, answer_id: int = Path(ge=1)) -> None:
    service.delete_answer(ticker, answer_id)
