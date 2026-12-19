"""FastAPI dependencies: how routes get the objects they need.

The objects are created once in ``app.main.create_app`` and stored on ``app.state``. Tests can
build an app with fakes instead, so routes never construct their own dependencies.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.config import Settings
from app.services.company_comps import CompsService
from app.services.company_dcf import CompanyDcfService
from app.services.company_directory import CompanyDirectoryService
from app.services.company_financials import CompanyFinancialsService
from app.services.company_profile import CompanyProfileService
from app.services.company_research import CompanyResearchService
from app.services.company_valuation import CompanyValuationService
from app.services.market_data import MarketDataService
from app.services.saved_models import SavedModelsService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_directory_service(request: Request) -> CompanyDirectoryService:
    return request.app.state.directory_service


def get_financials_service(request: Request) -> CompanyFinancialsService:
    return request.app.state.financials_service


def get_dcf_service(request: Request) -> CompanyDcfService:
    return request.app.state.dcf_service


def get_profile_service(request: Request) -> CompanyProfileService:
    return request.app.state.profile_service


def get_market_service(request: Request) -> MarketDataService:
    return request.app.state.market_service


def get_comps_service(request: Request) -> CompsService:
    return request.app.state.comps_service


def get_saved_models_service(request: Request) -> SavedModelsService:
    return request.app.state.saved_models_service


def get_valuation_service(request: Request) -> CompanyValuationService:
    return request.app.state.valuation_service


def get_research_service(request: Request) -> CompanyResearchService:
    return request.app.state.research_service


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DirectoryServiceDep = Annotated[CompanyDirectoryService, Depends(get_directory_service)]
FinancialsServiceDep = Annotated[CompanyFinancialsService, Depends(get_financials_service)]
DcfServiceDep = Annotated[CompanyDcfService, Depends(get_dcf_service)]
ProfileServiceDep = Annotated[CompanyProfileService, Depends(get_profile_service)]
MarketServiceDep = Annotated[MarketDataService, Depends(get_market_service)]
CompsServiceDep = Annotated[CompsService, Depends(get_comps_service)]
SavedModelsServiceDep = Annotated[SavedModelsService, Depends(get_saved_models_service)]
ValuationServiceDep = Annotated[CompanyValuationService, Depends(get_valuation_service)]
ResearchServiceDep = Annotated[CompanyResearchService, Depends(get_research_service)]


def require_private(settings: SettingsDep) -> None:
    """For endpoints that change stored data or cost money. Refused when anyone can open the app."""
    if settings.public_mode:
        raise HTTPException(
            status_code=403, detail="This is switched off in the public version of the app."
        )


PrivateOnly = Depends(require_private)
