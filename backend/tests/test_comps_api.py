"""The HTTP contract of the comparison, with real reports and invented prices."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.providers.base import CompanyRecord, ProviderUnavailableError
from tests.fakes import (
    FakeClock,
    FakeDirectoryProvider,
    FakeFundamentalsProvider,
    FakeMarketDataProvider,
)

FIXTURES = Path(__file__).parent / "fixtures" / "companyfacts"
CIKS = {"AAPL": "0000320193", "JPM": "0000019617", "IBM": "0000051143", "WMT": "0000104169"}
CIKS |= {"ASML": "0000937966"}
PRICES = {"AAPL": 200.0, "JPM": 250.0, "IBM": 240.0, "WMT": 90.0, "ASML": 900.0}


@pytest.fixture
def market() -> FakeMarketDataProvider:
    return FakeMarketDataProvider(PRICES, ["IBM", "AAPL", "NOPE", "JPM"])


@pytest.fixture
def client(make_client: Callable[..., TestClient], market: FakeMarketDataProvider) -> TestClient:
    records = [
        CompanyRecord(ticker, ticker, cik, "NYSE", rank)
        for rank, (ticker, cik) in enumerate([*CIKS.items(), ("AAPL2", CIKS["AAPL"])])
    ]
    documents = {
        cik: json.loads((FIXTURES / f"{ticker}.json").read_text()) for ticker, cik in CIKS.items()
    }
    return make_client(
        provider=FakeDirectoryProvider(records),
        fundamentals=FakeFundamentalsProvider(documents),
        market=market,
    )


def compare(client: TestClient, ticker: str, peers: list[str], **prices: float) -> dict[str, Any]:
    response = client.post(
        f"/api/companies/{ticker}/comps", json={"peers": peers, "prices": prices}
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_figures_agree_with_the_dcf_page(client: TestClient) -> None:
    target = compare(client, "AAPL", [])["target"]
    values = client.get("/api/companies/AAPL/dcf").json()["start"]["values"]
    bridge = {name: values[name]["value"] for name in values}
    assert target["revenue"] == bridge["base_revenue"]
    assert target["market_cap"] == 200 * bridge["diluted_shares"]
    assert target["enterprise_value"] == pytest.approx(
        target["market_cap"]
        + bridge["debt"]
        + bridge["preferred_stock"]
        + bridge["outside_owners"]
        - bridge["cash"]
        - bridge["investments"]
    )
    assert target["price"]["origin"] == "market"
    assert target["price"]["as_of"].startswith("2026-01-14T21:00")


def test_the_company_itself_is_not_in_the_statistics(client: TestClient) -> None:
    body = compare(client, "AAPL", ["IBM", "WMT"])
    multiples = [row["multiples"]["price_earnings"]["value"] for row in body["peers"]]
    statistics = body["statistics"]["price_earnings"]
    assert statistics["count"] == 2
    assert statistics["median"] == pytest.approx(sum(multiples) / 2)
    implied = body["implied"]["price_earnings"]
    per_share = body["target"]["net_income"] / (body["target"]["market_cap"] / 200)
    assert implied["median"] == pytest.approx(statistics["median"] * per_share)
    assert implied["median_to_price"] == pytest.approx(implied["median"] / 200 - 1)
    assert "Only 2 peers" in body["notes"][0]["text"]


def test_own_prices_replace_market_prices(
    client: TestClient, market: FakeMarketDataProvider
) -> None:
    target = compare(client, "AAPL", [], aapl=100)["target"]
    assert (target["price"]["value"], target["price"]["origin"]) == (100, "user")
    assert market.calls == []


def test_banks_only_get_equity_multiples(client: TestClient) -> None:
    [bank] = compare(client, "AAPL", ["JPM"])["peers"]
    assert bank["enterprise_value"] is None
    assert bank["multiples"]["ev_revenue"]["status"] == "not_meaningful"
    assert bank["multiples"]["price_book"]["value"] > 0


def test_us_prices_are_not_mixed_with_reports_in_another_currency(client: TestClient) -> None:
    [row] = compare(client, "AAPL", ["ASML"])["peers"]
    assert (row["currency"], row["price"]["value"]) == ("EUR", None)
    assert "in EUR" in row["price"]["problem"]
    [row] = compare(client, "AAPL", ["ASML"], ASML=800)["peers"]
    assert row["multiples"]["price_earnings"]["value"] > 0


def test_problems_of_one_peer_stay_in_its_row(client: TestClient) -> None:
    body = compare(client, "AAPL", ["NOPE", "IBM"])
    assert "No company" in body["peers"][0]["problem"]
    assert body["peers"][0]["company"] is None
    assert body["statistics"]["price_earnings"]["count"] == 1


def test_other_share_classes_and_repetitions_are_left_out(client: TestClient) -> None:
    body = compare(client, "AAPL", ["AAPL2", "IBM", "ibm"])
    assert [row["ticker"] for row in body["peers"]] == ["IBM"]


def test_without_prices_the_figures_still_come(
    client: TestClient, market: FakeMarketDataProvider
) -> None:
    market.error = ProviderUnavailableError("Out of order.")
    body = compare(client, "AAPL", ["IBM"])
    assert body["target"]["price"]["problem"] == "Out of order."
    assert body["target"]["revenue"] > 0
    assert body["implied"]["price_earnings"]["median"] is None
    suggestions = client.get("/api/companies/AAPL/peers").json()
    assert suggestions == {"peers": [], "message": "Out of order."}


def test_an_old_price_is_kept_and_marked(
    client: TestClient, market: FakeMarketDataProvider, clock: FakeClock
) -> None:
    compare(client, "AAPL", [])
    market.error = ProviderUnavailableError("Out of order.")
    clock.advance(minutes=20)
    target = compare(client, "AAPL", [])["target"]
    assert target["price"]["value"] == 200
    assert "couldn't be refreshed" in target["notes"][0]["text"]


def test_gains_outside_the_business_get_a_caution(
    make_client: Callable[..., TestClient], market: FakeMarketDataProvider
) -> None:
    content = json.loads((FIXTURES / "AAPL.json").read_text())
    tags = content["facts"]["us-gaap"]
    for entries in tags["NetIncomeLoss"]["units"].values():
        for entry in entries:
            entry["val"] *= 3
    client = make_client(
        provider=FakeDirectoryProvider([CompanyRecord("AAPL", "A", CIKS["AAPL"], None, 0)]),
        fundamentals=FakeFundamentalsProvider({CIKS["AAPL"]: content}),
        market=market,
    )
    notes = [note["text"] for note in compare(client, "AAPL", [])["target"]["notes"]]
    assert any("gains from outside" in text for text in notes)


def test_suggestions_are_known_other_companies(client: TestClient) -> None:
    body = client.get("/api/companies/AAPL/peers").json()
    assert [peer["ticker"] for peer in body["peers"]] == ["IBM", "JPM"]


@pytest.mark.parametrize(
    "body",
    [
        {"peers": ["IBM"] * 13},
        {"peers": [], "prices": {"AAPL": 0}},
        {"peers": [], "prices": {"AAPL": -3}},
        {"prices": {}},
        {"peers": [], "typo": 1},
    ],
)
def test_malformed_requests_are_refused(client: TestClient, body: dict[str, Any]) -> None:
    assert client.post("/api/companies/AAPL/comps", json=body).status_code == 422


def test_unknown_tickers_get_404(client: TestClient) -> None:
    assert client.post("/api/companies/NOPE/comps", json={"peers": []}).status_code == 404
    assert client.get("/api/companies/NOPE/peers").status_code == 404


def test_mock_companies_use_mock_prices(
    make_client: Callable[..., TestClient], market: FakeMarketDataProvider
) -> None:
    client = make_client(mode="mock", market=market)
    peers = [p["ticker"] for p in client.get("/api/companies/DEMO1/peers").json()["peers"]]
    assert peers == ["DEMO2", "DEMO3", "DEMO4", "DEMO5", "DEMO6"]
    body = compare(client, "DEMO2", ["DEMO1", "DEMO3", "DEMO4", "DEMO5", "DEMO6"])
    assert all(row["source"]["is_mock"] for row in (body["target"], *body["peers"]))
    assert body["implied"]["ev_ebitda"]["median"] > 0
    loss_maker = body["peers"][-1]
    assert loss_maker["multiples"]["price_earnings"]["status"] == "not_meaningful"
    assert market.calls == []


def test_debt_can_be_entered_where_the_report_shows_none(
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client(mode="mock")

    def ask(ticker: str, debts: dict[str, float]) -> dict[str, Any]:
        path = f"/api/companies/{ticker}/comps"
        return client.post(path, json={"peers": ["DEMO3"], "debts": debts}).json()["target"]

    unknown, entered = ask("DEMO1", {}), ask("DEMO1", {"demo1": 0})
    assert (unknown["enterprise_value"], unknown["debt_origin"]) == (None, "none")
    assert "no debt" in unknown["multiples"]["ev_ebitda"]["reason"]
    assert entered["multiples"]["ev_ebitda"]["value"] > 0
    assert entered["debt_origin"] == "user"
    # A reported debt can't be replaced: that would hide the company's own figure.
    assert ask("DEMO2", {"DEMO2": 0}) == ask("DEMO2", {})


def test_the_status_says_whether_there_is_a_key(client: TestClient) -> None:
    status = client.get("/api/status").json()["market_data"]
    assert status == {"provider_name": "Finnhub", "is_configured": True}
