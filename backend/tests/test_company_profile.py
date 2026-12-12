"""Sector and industry: reading the SEC's profile, caching it, and the HTTP contract."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.providers.base import (
    CompanyProfile,
    CompanyRecord,
    ProviderDataError,
    ProviderNotConfiguredError,
    ProviderUnavailableError,
)
from app.providers.sec_edgar import SecEdgarClient, SecProfileProvider, parse_company_profile
from tests.fakes import FakeClock, FakeDirectoryProvider, FakeProfileProvider

COKE = CompanyRecord("KO", "COCA COLA CO", "0000021344", "NYSE", 0)


def submissions(**changes: Any) -> dict[str, Any]:
    """The start of a real SEC profile, as published for Coca-Cola's CIK."""
    return {
        "cik": "0000021344",
        "name": "COCA COLA CO",
        "sic": "2080",
        "sicDescription": "Beverages",
        "ownerOrg": "04 Manufacturing",
        "filings": {"recent": {"accessionNumber": ["0000021344-26-000012"]}},
        **changes,
    }


def sec_provider(status: int = 200, **response: Any) -> SecProfileProvider:
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status, **response))
    return SecProfileProvider(
        SecEdgarClient(
            "Test Suite test@example.com",
            transport=transport,
            sleep=lambda seconds: None,
            clock=lambda: 0.0,
        )
    )


# ------------------------------------------------------------------------ reading


def test_sector_and_industry_are_the_secs_own() -> None:
    assert parse_company_profile(submissions()) == CompanyProfile(
        sector="Manufacturing", industry="Beverages", sic_code="2080"
    )


@pytest.mark.parametrize("group", ["International Corp Fin", "", None, 4])
def test_a_review_office_that_is_not_an_industry_group_is_no_sector(group: Any) -> None:
    profile = parse_company_profile(submissions(ownerOrg=group))
    assert (profile.sector, profile.industry) == (None, "Beverages")


def test_missing_values_stay_missing() -> None:
    profile = parse_company_profile(submissions(sic="", sicDescription="", ownerOrg=""))
    assert profile == CompanyProfile(sector=None, industry=None, sic_code=None)


def test_stray_spaces_are_removed() -> None:
    profile = parse_company_profile(
        submissions(sicDescription="Deep Sea Foreign Transportation of  Freight ")
    )
    assert profile.industry == "Deep Sea Foreign Transportation of Freight"


def test_the_download_is_kept_without_the_long_list_of_filings() -> None:
    content = sec_provider(json=submissions()).fetch_profile(COKE)
    expected = submissions()
    del expected["filings"]
    assert json.loads(content) == expected


@pytest.mark.parametrize(
    "response",
    [
        {"text": "<html>maintenance</html>"},
        {"json": []},
        {"json": {"cik": "0000021344"}},
        {"json": submissions(cik="0000000999")},  # someone else's profile
    ],
)
def test_unusable_profiles_are_rejected(response: dict[str, Any]) -> None:
    with pytest.raises(ProviderDataError):
        sec_provider(**response).fetch_profile(COKE)


def test_without_sec_access_only_downloading_fails() -> None:
    provider = SecProfileProvider(None, disabled_reason="SEC_USER_AGENT is not set.")
    assert provider.profile_url(COKE) == "https://data.sec.gov/submissions/CIK0000021344.json"
    with pytest.raises(ProviderNotConfiguredError, match="SEC_USER_AGENT"):
        provider.fetch_profile(COKE)


# ---------------------------------------------------------------------- the endpoint


@pytest.fixture
def api(
    make_client: Callable[..., TestClient], sample_records: list[CompanyRecord]
) -> Callable[[FakeProfileProvider], TestClient]:
    return lambda profiles: make_client(
        provider=FakeDirectoryProvider(sample_records), profiles=profiles
    )


def test_profile_with_its_source(api) -> None:
    body = api(FakeProfileProvider({"0000021344": submissions()})).get("/api/companies/ko/profile")
    assert body.json()["ticker"] == "KO"
    assert body.json()["profile"] == {
        "sector": "Manufacturing",
        "industry": "Beverages",
        "sic_code": "2080",
    }
    source = body.json()["source"]
    assert (source["provider_id"], source["is_stale"]) == ("sec_edgar", False)
    assert source["dataset_url"].endswith("CIK0000021344.json")


def test_a_company_the_sec_has_no_profile_of(api) -> None:
    response = api(FakeProfileProvider()).get("/api/companies/KO/profile")
    assert response.status_code == 200
    assert response.json()["profile"] == {"sector": None, "industry": None, "sic_code": None}


def test_the_copy_is_reused_and_survives_an_outage(api, clock: FakeClock) -> None:
    profiles = FakeProfileProvider({"0000021344": submissions()})
    client = api(profiles)
    for _ in range(2):
        client.get("/api/companies/KO/profile")
    assert profiles.calls == ["KO"]

    clock.advance(days=8)
    profiles.error = ProviderUnavailableError("Could not reach the SEC.")
    body = client.get("/api/companies/KO/profile").json()
    assert body["profile"]["industry"] == "Beverages"
    assert body["source"]["is_stale"] is True
    assert "Could not reach the SEC." in body["source"]["notice"]


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(ProviderUnavailableError("Could not reach the SEC."), 503), (ProviderDataError("Odd."), 502)],
)
def test_source_problems(api, error: Exception, status_code: int) -> None:
    response = api(FakeProfileProvider(error=error)).get("/api/companies/KO/profile")
    assert (response.status_code, response.json()["detail"]) == (status_code, str(error))


def test_unknown_ticker(api) -> None:
    assert api(FakeProfileProvider()).get("/api/companies/nope/profile").status_code == 404


def test_mock_companies_have_labelled_mock_profiles(make_client: Callable[..., TestClient]) -> None:
    client = make_client(mode="mock")
    for number in range(1, 7):
        body = client.get(f"/api/companies/DEMO{number}/profile").json()
        assert body["source"]["is_mock"] is True
        assert body["profile"]["sector"] and body["profile"]["industry"]
        assert body["profile"]["sic_code"] is None
