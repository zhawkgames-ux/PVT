"""The HTTP contract of GET /api/companies/{ticker}/financials."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.providers.base import CompanyRecord, ProviderDataError, ProviderUnavailableError
from tests.builders import annual, document
from tests.fakes import FakeDirectoryProvider, FakeFundamentalsProvider

COKE = "0000021344"
CAPEX = "PaymentsToAcquirePropertyPlantAndEquipment"
MakeApi = Callable[..., TestClient]


@pytest.fixture
def api(make_client: Callable[..., TestClient], sample_records: list[CompanyRecord]) -> MakeApi:
    """An API whose directory holds the sample companies."""

    def _make(
        documents: dict[str, Any] | None = None, error: Exception | None = None, **options: Any
    ) -> TestClient:
        return make_client(
            provider=FakeDirectoryProvider(sample_records),
            fundamentals=FakeFundamentalsProvider(documents, error),  # type: ignore[arg-type]
            **options,
        )

    return _make


def coke() -> dict[str, Any]:
    """Two years. The second report restates the revenue of the first."""
    first = annual(
        "2024-12-31", start="2024-01-01", filed="2025-02-20", accession="0000021344-25-000011"
    )
    first.flows(Revenues=47, NetIncomeLoss=10, OperatingIncomeLoss=13)
    second = annual(
        "2025-12-31", start="2025-01-01", filed="2026-01-10", accession="0000021344-26-000012"
    )
    second.flows(Revenues=50, NetIncomeLoss=12, OperatingIncomeLoss=14)
    second.flows(
        start="2024-01-01",
        end="2024-12-31",
        Revenues=46,
        NetIncomeLoss=10,
        OperatingIncomeLoss=13,
    )
    second.balances(Assets=90, ShortTermBorrowings=4, LongTermDebtCurrent=1)
    second.balances(LongTermDebtNoncurrent=35)
    return document(first, second, cik=21344, name="COCA COLA CO")


def test_a_figure_comes_with_its_evidence(api: MakeApi) -> None:
    body = api({COKE: coke()}).get("/api/companies/ko/financials").json()

    assert (body["company"]["ticker"], body["status"], body["message"]) == ("KO", "available", None)
    assert (body["frequency"], body["currency"], body["total_periods"]) == ("annual", "USD", 2)
    assert [period["label"] for period in body["periods"]] == ["FY2024", "FY2025"]
    assert body["periods"][1] == {
        "key": "FY-2025-12-31",
        "label": "FY2025",
        "start": "2025-01-01",
        "end": "2025-12-31",
        "fiscal_year": 2025,
        "quarter": None,
    }

    metrics = {metric["id"]: metric for metric in body["metrics"]}
    assert metrics["revenue"]["values"][1] == {
        "value": 50,
        "parts": [
            {
                "tag": "Revenues",
                "value": 50,
                "start": "2025-01-01",
                "end": "2025-12-31",
                "filing": "0000021344-26-000012",
                "sign": 1,
            }
        ],
        "formula": None,
        "notes": [],
        "others": [],
        "restated_from": None,
        "missing_reason": None,
    }
    debt = metrics["debt"]["values"][1]
    assert debt["value"] == 40
    assert debt["formula"].count("+") == 2
    assert [part["tag"] for part in debt["parts"]] == [
        "ShortTermBorrowings",
        "LongTermDebtCurrent",
        "LongTermDebtNoncurrent",
    ]


def test_every_cited_filing_is_described_and_linked(api: MakeApi) -> None:
    body = api({COKE: coke()}).get("/api/companies/KO/financials").json()
    cited = {
        part["filing"]
        for metric in body["metrics"]
        for figure in metric["values"]
        for part in figure["parts"]
    }
    assert cited <= body["filings"].keys()
    assert body["filings"]["0000021344-26-000012"] == {
        "form": "10-K",
        "filed": "2026-01-10",
        "url": "https://www.sec.gov/Archives/edgar/data/21344/000002134426000012/"
        "0000021344-26-000012-index.htm",
    }


def test_a_restated_figure_shows_what_was_reported_first(api: MakeApi) -> None:
    body = api({COKE: coke()}).get("/api/companies/KO/financials").json()
    revenue = next(metric for metric in body["metrics"] if metric["id"] == "revenue")
    figure = revenue["values"][0]
    assert figure["value"] == 46
    assert figure["restated_from"] == {"value": 47, "filing": "0000021344-25-000011"}
    assert "0000021344-25-000011" in body["filings"]


def test_missing_figures_are_null_with_a_reason(api: MakeApi) -> None:
    body = api({COKE: coke()}).get("/api/companies/KO/financials").json()
    capex = next(m for m in body["metrics"] if m["id"] == "capital_expenditures")["values"][1]
    cash_flow = next(r for r in body["ratios"] if r["id"] == "free_cash_flow")["values"][1]
    assert capex["value"] is None
    assert capex["missing_reason"]
    assert cash_flow["value"] is None
    assert "capital expenditures" in cash_flow["missing_reason"]


def test_ratios_have_a_formula_and_a_unit(api: MakeApi) -> None:
    body = api({COKE: coke()}).get("/api/companies/KO/financials").json()
    margin = next(ratio for ratio in body["ratios"] if ratio["id"] == "operating_margin")
    assert (margin["unit"], margin["formula"]) == ("percent", "Operating income ÷ revenue")
    assert margin["meaning"]
    assert margin["values"][1]["value"] == pytest.approx(0.28)
    assert margin["values"][1]["inputs"] == [
        {"metric": "operating_income", "label": "Operating income", "value": 14},
        {"metric": "revenue", "label": "Revenue", "value": 50},
    ]


def test_number_of_periods(api: MakeApi) -> None:
    client = api({COKE: coke()})
    body = client.get("/api/companies/KO/financials", params={"periods": 1}).json()
    assert [period["label"] for period in body["periods"]] == ["FY2025"]
    assert all(len(metric["values"]) == 1 for metric in body["metrics"])
    assert body["total_periods"] == 2


@pytest.mark.parametrize(
    "params", [{"frequency": "monthly"}, {"periods": 0}, {"periods": 81}, {"periods": "all"}]
)
def test_invalid_requests(api: MakeApi, params: dict[str, Any]) -> None:
    assert api().get("/api/companies/KO/financials", params=params).status_code == 422


def test_unknown_ticker(api: MakeApi) -> None:
    response = api().get("/api/companies/nope/financials")
    assert response.status_code == 404
    assert response.json()["detail"] == (
        "No company with ticker 'NOPE' in the SEC EDGAR company directory."
    )


def test_company_without_data_is_not_an_error(api: MakeApi) -> None:
    response = api().get("/api/companies/KO/financials")
    body = response.json()
    assert response.status_code == 200
    assert (body["status"], body["metrics"], body["periods"]) == ("no_data", [], [])
    assert "no financial data" in body["message"]


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(ProviderUnavailableError("Could not reach the SEC."), 503), (ProviderDataError("Odd."), 502)],
)
def test_source_problems(api: MakeApi, error: Exception, status_code: int) -> None:
    response = api(error=error).get("/api/companies/KO/financials")
    assert response.status_code == status_code
    assert response.json()["detail"] == str(error)


def test_mock_figures_are_labelled_and_have_no_filing_links(
    make_client: Callable[..., TestClient],
) -> None:
    body = make_client(mode="mock").get("/api/companies/DEMO2/financials").json()
    assert body["source"]["is_mock"] is True
    assert "fictional" in body["source"]["notice"]
    assert body["filings"]
    assert all(filing["url"] is None for filing in body["filings"].values())
