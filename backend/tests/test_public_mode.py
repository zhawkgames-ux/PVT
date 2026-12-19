"""A version anyone can open must not let visitors change stored data or spend money."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import build_services

Make = Callable[..., TestClient]
SAVED = "/api/companies/DEMO2/saved"


def test_nothing_can_be_saved_or_asked(make_client: Make) -> None:
    client = make_client(mode="mock", public=True)
    refused = [
        client.put(f"{SAVED}/dcf", json={"valuation_date": "2025-12-31", "values": {}}),
        client.put(f"{SAVED}/comps", json={"peers": []}),
        client.put(f"{SAVED}/scenarios", json={}),
        client.delete(f"{SAVED}/dcf"),
        client.post("/api/companies/DEMO2/research", json={"topic": "assumptions"}),
        client.delete("/api/companies/DEMO2/research/1"),
    ]
    assert [response.status_code for response in refused] == [403] * 6
    assert "public version" in refused[0].json()["detail"]
    # Reading still works.
    assert client.get(SAVED).status_code == 200
    assert client.get("/api/companies/DEMO2/research").status_code == 200
    assert client.get("/api/status").json()["public_mode"] is True


def test_the_private_version_is_unchanged(make_client: Make) -> None:
    client = make_client(mode="mock")
    assert client.put(f"{SAVED}/comps", json={"peers": []}).status_code == 200
    assert client.get("/api/status").json()["public_mode"] is False


def test_keys_are_ignored_in_public_mode() -> None:
    settings = Settings(
        _env_file=None,
        data_provider="mock",
        database_url="sqlite://",
        public_mode=True,
        finnhub_api_key="a-finnhub-key",
        anthropic_api_key="an-anthropic-key",
    )
    services = build_services(settings)
    assert not services.market.is_configured
    assert not services.research.status().is_configured
