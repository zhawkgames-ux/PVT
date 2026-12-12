"""The HTTP contract of the API, exercised through FastAPI's TestClient."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.base import CompanyRecord
from tests.fakes import FakeDirectoryProvider

MakeClient = Callable[..., TestClient]
MakeProvider = Callable[..., FakeDirectoryProvider]


def test_health(make_client: MakeClient) -> None:
    assert make_client().get("/api/health").json() == {"status": "ok"}


def test_search_returns_ranked_results_with_provenance(
    make_client: MakeClient, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    client = make_client(provider=make_provider(sample_records))
    body = client.get("/api/companies/search", params={"q": "coca cola", "limit": 2}).json()

    assert body["query"] == "coca cola"
    assert body["results"][0] == {
        "ticker": "KO",
        "name": "COCA COLA CO",
        "cik": "0000021344",
        "exchange": "NYSE",
        "match_type": "name_prefix",
    }
    assert [r["ticker"] for r in body["results"]] == ["KO", "COKE"]
    source = body["source"]
    assert (source["provider_id"], source["is_mock"], source["is_stale"]) == (
        "sec_edgar",
        False,
        False,
    )
    assert source["retrieved_at"] is not None
    assert source["dataset_url"].endswith("company_tickers_exchange.json")


@pytest.mark.parametrize(
    "params",
    [{}, {"q": ""}, {"q": "x" * 65}, {"q": "a", "limit": 0}, {"q": "a", "limit": 26}],
)
def test_search_validates_input(make_client: MakeClient, params: dict[str, Any]) -> None:
    assert make_client().get("/api/companies/search", params=params).status_code == 422


def test_company_lookup(
    make_client: MakeClient, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    body = make_client(provider=make_provider(sample_records)).get("/api/companies/brk.b").json()
    assert body["company"]["ticker"] == "BRK-B"
    assert body["company"]["edgar_url"] == "https://www.sec.gov/edgar/browse/?CIK=1067983"
    assert body["source"]["is_mock"] is False


def test_unknown_ticker_is_404(
    make_client: MakeClient, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    response = make_client(provider=make_provider(sample_records)).get("/api/companies/ZZZZ")
    assert response.status_code == 404
    assert "ZZZZ" in response.json()["detail"]


def test_mock_fallback_is_labelled_everywhere(make_client: MakeClient) -> None:
    client = make_client(provider=None, disabled_reason="SEC_USER_AGENT is not set.")

    search = client.get("/api/companies/search", params={"q": "demo"}).json()
    assert search["source"]["is_mock"] is True
    assert "SEC_USER_AGENT" in search["source"]["notice"]

    company = client.get("/api/companies/DEMO1").json()
    assert company["source"]["is_mock"] is True
    assert (company["company"]["cik"], company["company"]["edgar_url"]) == (None, None)


def test_status_reports_the_active_source(
    make_client: MakeClient, make_provider: MakeProvider, sample_records: list[CompanyRecord]
) -> None:
    client = make_client(provider=make_provider(sample_records))
    client.get("/api/companies/search", params={"q": "a"})  # triggers the first download
    body = client.get("/api/status").json()
    directory = body["company_directory"]
    assert body["data_provider"] == "sec"
    assert directory["source"]["provider_id"] == "sec_edgar"
    assert directory["ticker_count"] == len(sample_records)
    assert directory["auto_refresh_enabled"] is True
    assert directory["max_age_hours"] == 24


def test_unexpected_errors_return_json_without_internals(
    make_client: MakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = make_client(raise_server_exceptions=False)

    def explode(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(client.app.state.directory_service, "search", explode)  # type: ignore[attr-defined]
    response = client.get("/api/companies/search", params={"q": "a"})
    assert response.status_code == 500
    assert "secret" not in response.text
    assert response.json()["detail"].startswith("Internal server error")


def test_root_redirects_to_interactive_docs(make_client: MakeClient) -> None:
    response = make_client().get("/", follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (307, "/api/docs")


def test_app_starts_on_mock_data_when_the_user_agent_is_unusable() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        sec_user_agent="Jos\u00e9 D\u00edaz jose.diaz@example.com",
        database_url="sqlite://",
    )
    with TestClient(create_app(settings, refresh_on_startup=False)) as client:
        source = client.get("/api/status").json()["company_directory"]["source"]
    assert source["is_mock"] is True
    assert "SEC_USER_AGENT contains" in source["notice"]
