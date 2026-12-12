"""Valuation endpoints. They calculate from the request alone and store nothing."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.finance.dcf import DcfInputError
from app.schemas.valuation import DcfInputs, DcfResult

router = APIRouter(prefix="/api/valuation", tags=["valuation"])


@router.post(
    "/dcf",
    summary="Value a company with a discounted cash flow model",
    responses={422: {"description": "The assumptions can't be calculated with"}},
)
def calculate_dcf(inputs: DcfInputs) -> DcfResult:
    try:
        return DcfResult.calculate(inputs.assumptions(), inputs.bridge())
    except DcfInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
