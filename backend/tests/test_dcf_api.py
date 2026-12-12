"""The HTTP contract of the two DCF endpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.providers.base import CompanyRecord, ProviderUnavailableError
from tests.fakes import FakeDirectoryProvider, FakeFundamentalsProvider

INPUTS: dict[str, Any] = {  # the example worked out in test_dcf.py
    "base_revenue": 1_000,
    "revenue_growth": [0.1, 0.1],
    "ebit_margin": [0.2, 0.2],
    "tax_rate": 0.25,
    "depreciation_rate": 0.05,
    "capex_rate": 0.06,
    "working_capital_rate": 0.1,
    "wacc": 0.1,
    "terminal_growth": 0.02,
    "terminal_depreciation_share": 5 / 6,
    "mid_year": False,
    "cash": 100,
    "investments": 50,
    "debt": 400,
    "preferred_stock": 20,
    "outside_owners": 30,
    "diluted_shares": 100,
}
MakeClient = Callable[..., TestClient]


@pytest.fixture
def client(make_client: MakeClient) -> TestClient:
    return make_client(mode="mock")


def test_calculates_the_worked_example(client: TestClient) -> None:
    body = client.post("/api/valuation/dcf", json=INPUTS).json()
    assert body["enterprise_value"] == pytest.approx(2_021.8182, abs=1e-4)
    assert body["value_per_share"] == pytest.approx(17.2182, abs=1e-4)
    assert body["years"][0]["free_cash_flow"] == pytest.approx(144)
    total = body["present_value_of_years"] + body["present_value_of_terminal"]
    assert total == pytest.approx(body["enterprise_value"])
    assert body["sensitivity"]["measure"] == "value_per_share"
    assert len(body["sensitivity"]["values"]) == 5


def test_an_unknown_debt_gives_enterprise_value_only(client: TestClient) -> None:
    body = client.post("/api/valuation/dcf", json=INPUTS | {"debt": None}).json()
    assert body["enterprise_value"] > 0
    assert (body["equity_value"], body["value_per_share"]) == (None, None)
    assert body["sensitivity"]["measure"] == "enterprise_value"


def test_impossible_assumptions_get_a_readable_answer(client: TestClient) -> None:
    response = client.post("/api/valuation/dcf", json=INPUTS | {"terminal_growth": 0.1})
    assert response.status_code == 422
    assert "lower than the discount rate" in response.json()["detail"]


@pytest.mark.parametrize("change", [{"debt": "a lot"}, {"typo": 1}])
def test_malformed_requests_are_refused(client: TestClient, change: dict[str, Any]) -> None:
    assert client.post("/api/valuation/dcf", json=INPUTS | change).status_code == 422


def test_a_forgotten_bridge_item_is_an_error_and_not_zero(client: TestClient) -> None:
    incomplete = {name: value for name, value in INPUTS.items() if name != "debt"}
    assert client.post("/api/valuation/dcf", json=incomplete).status_code == 422


def test_the_starting_point_gives_the_same_result_when_posted_back(client: TestClient) -> None:
    body = client.get("/api/companies/DEMO2/dcf").json()
    assert (body["status"], body["source"]["is_mock"]) == ("available", True)
    start = body["start"]
    values = {name: entry["value"] for name, entry in start["values"].items()}
    growth = start["revenue_growth"][str(start["default_horizon"])]
    values |= {"revenue_growth": growth, "ebit_margin": [values["ebit_margin"]] * len(growth)}

    assert client.post("/api/valuation/dcf", json=values).json() == body["result"]
    assert set(start["values"]) == {*INPUTS} - {"mid_year"}
    for entry in start["values"].values():
        assert entry["explanation"]
        assert all(filing in body["filings"] for filing in entry["filings"])


@pytest.mark.parametrize(
    ("ticker", "text"), [("DEMO4", "doesn't suit banks"), ("DEMO6", "no revenue yet")]
)
def test_companies_without_a_model_get_a_reason(client: TestClient, ticker: str, text: str) -> None:
    body = client.get(f"/api/companies/{ticker}/dcf").json()
    assert body["status"] == "not_suitable"
    assert text in body["message"]
    assert (body["start"], body["result"]) == (None, None)


def test_unknown_ticker(client: TestClient) -> None:
    assert client.get("/api/companies/NOPE/dcf").status_code == 404


def test_mock_figures_never_stand_in_for_a_real_company(
    make_client: MakeClient, sample_records: list[CompanyRecord]
) -> None:
    api = make_client(
        provider=FakeDirectoryProvider(sample_records),
        fundamentals=FakeFundamentalsProvider(None, ProviderUnavailableError("SEC is down")),
    )
    response = api.get("/api/companies/KO/dcf")
    assert response.status_code == 503
    assert "SEC is down" in response.json()["detail"]
