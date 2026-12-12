"""Saving entries, and the valuation page made from them."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import SavedModel
from app.finance.latest import StartingValue
from app.finance.starting_point import Overrides, StartingPoint
from app.financials.picks import Note
from app.services.company_valuation import _doubts
from tests.fakes import FakeClock

PATH = "/api/companies/DEMO2"


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client(mode="mock")


def value(client: TestClient, path: str = PATH, **body: Any) -> dict[str, Any]:
    response = client.post(f"{path}/valuation", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def save(client: TestClient, kind: str, body: dict[str, Any], path: str = PATH) -> dict[str, Any]:
    response = client.put(f"{path}/saved/{kind}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def methods(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {method["id"]: method for method in body["methods"]}


def dcf_entries(client: TestClient, **changes: Any) -> dict[str, Any]:
    start = client.get(f"{PATH}/dcf").json()["start"]
    return {"valuation_date": start["valuation_date"], **changes}


def test_without_saved_entries_it_agrees_with_the_other_pages(client: TestClient) -> None:
    body = value(client)
    dcf = client.get(f"{PATH}/dcf").json()["result"]
    assert body["scenarios"]["base"]["value_per_share"] == pytest.approx(dcf["value_per_share"])
    assert body["scenarios_are_general"] is True
    assert body["peers_origin"] == "suggested"

    peers = [peer["ticker"] for peer in client.get(f"{PATH}/peers").json()["peers"]]
    comps = client.post(f"{PATH}/comps", json={"peers": peers}).json()
    implied, shown = comps["implied"]["price_earnings"], methods(body)["price_earnings"]
    assert (shown["low"], shown["middle"], shown["high"]) == (
        implied["low"],
        implied["median"],
        implied["high"],
    )
    assert body["price"]["value"] == 27
    assert list(methods(body))[:2] == ["dcf", "scenarios"]


def test_a_saved_dcf_gives_the_same_value_as_the_dcf_page(client: TestClient) -> None:
    growth, margin = [0.05] * 10, [0.2] * 9 + [0.21]
    changes = {"horizon": 10, "mid_year": False, "values": {"wacc": 0.08, "cash": 5e8}}
    entries = dcf_entries(client, **changes, revenue_growth=growth, ebit_margin=margin)
    saved = save(client, "dcf", entries)
    assert saved["dcf"]["values"] == {"wacc": 0.08, "cash": 5e8}

    start = client.get(f"{PATH}/dcf").json()["start"]["values"]
    inputs = {name: entry["value"] for name, entry in start.items()}
    inputs |= {"wacc": 0.08, "cash": 5e8, "mid_year": False}
    inputs |= {"revenue_growth": growth, "ebit_margin": margin}
    expected = client.post("/api/valuation/dcf", json=inputs).json()

    body = value(client)
    assert body["scenarios"]["base"]["value_per_share"] == pytest.approx(
        expected["value_per_share"]
    )
    table = expected["sensitivity"]["values"]
    near = [cell for row in table[1:4] for cell in row[1:4]]
    assert methods(body)["dcf"]["low"] == pytest.approx(min(near))
    assert methods(body)["dcf"]["high"] == pytest.approx(max(near))
    assert body["assumptions"]["wacc"] == {"value": 0.08, "origin": "yours"}
    assert body["assumptions"]["terminal_growth"]["origin"] == "general"
    assert body["assumptions"]["revenue_growth"]["origin"] == "yours"


def test_deleting_goes_back_to_the_derived_values(client: TestClient) -> None:
    before = value(client)
    save(client, "dcf", dcf_entries(client, values={"wacc": 0.2}))
    assert value(client) != before
    assert client.delete(f"{PATH}/saved/dcf").json()["dcf"] is None
    assert value(client) == before
    assert client.delete(f"{PATH}/saved/dcf").status_code == 200  # nothing left to delete


def test_scenarios_can_be_tried_out_and_saved(client: TestClient) -> None:
    flat = {"growth": 0, "margin": 0, "wacc": 0, "terminal_growth": 0}
    tried = {"bear": flat | {"wacc": 0.02}, "bull": flat | {"margin": 0.01}}
    body = value(client, scenarios=tried)
    assert body["scenarios"]["bear"]["wacc"] == pytest.approx(0.11)
    assert value(client)["scenarios_are_general"] is True  # trying out stores nothing

    save(client, "scenarios", tried)
    again = value(client)
    assert again["scenarios"] == body["scenarios"]
    assert (again["scenarios_are_general"], "scenarios" in again["saved_at"]) == (False, True)
    base = again["scenarios"]["base"]["value_per_share"]
    assert again["scenarios"]["bear"]["value_per_share"] < base
    assert again["scenarios"]["bear"]["to_price"] == pytest.approx(
        again["scenarios"]["bear"]["value_per_share"] / 27 - 1
    )


def test_an_impossible_scenario_says_so_and_keeps_the_others(client: TestClient) -> None:
    flat = {"growth": 0, "margin": 0, "wacc": 0, "terminal_growth": 0}
    body = value(client, scenarios={"bear": flat, "bull": flat | {"wacc": -0.08}})
    assert body["scenarios"]["bull"]["value_per_share"] is None
    assert "lower than the discount rate" in body["scenarios"]["bull"]["problem"]
    assert body["scenarios"]["base"]["value_per_share"] > 0
    assert methods(body)["scenarios"]["reason"] == body["scenarios"]["bull"]["problem"]
    assert methods(body)["dcf"]["low"] > 0


def test_saved_peers_and_prices_are_used(client: TestClient) -> None:
    save(client, "comps", {"peers": ["DEMO3", "NOPE"], "prices": {"DEMO2": 10, "DEMO3": 80}})
    body = value(client)
    assert (body["peers"], body["peers_origin"]) == (["DEMO3"], "saved")
    assert (body["price"]["value"], body["price"]["origin"]) == (10, "user")
    earnings = methods(body)["price_earnings"]
    assert earnings["low"] == earnings["middle"] == earnings["high"]
    assert earnings["price_position"] == "below"


def test_an_empty_list_of_peers_is_a_choice(client: TestClient) -> None:
    save(client, "comps", {"peers": []})
    body = value(client)
    assert (body["peers"], body["peers_origin"]) == ([], "none")
    assert "Comps page" in methods(body)["ev_ebitda"]["reason"]


@pytest.mark.parametrize("where", ["dcf", "comps"])
def test_one_entered_debt_serves_both_models(client: TestClient, where: str) -> None:
    path = "/api/companies/DEMO1"
    before = value(client, path)
    assert "debt isn't known" in methods(before)["dcf"]["reason"]
    assert before["scenarios"]["base"]["enterprise_value"] > 0
    if where == "dcf":
        entries = {"valuation_date": "2025-12-31", "values": {"debt": 0}}
    else:
        entries = {"peers": ["DEMO2", "DEMO3"], "debts": {"DEMO1": 0}}
    save(client, where, entries, path)
    after = methods(value(client, path))
    assert after["dcf"]["middle"] > 0
    assert after["ev_ebitda"]["middle"] > 0


def test_a_bank_has_multiples_but_no_dcf(client: TestClient) -> None:
    body = value(client, "/api/companies/DEMO4")
    assert (body["scenarios"], body["assumptions"]) == ({}, {})
    assert "banks" in methods(body)["dcf"]["reason"]
    assert methods(body)["price_earnings"]["middle"] > 0


def test_a_dcf_from_before_the_latest_report_gets_a_caution(client: TestClient) -> None:
    save(client, "dcf", {"valuation_date": "2024-12-31", "values": {"wacc": 0.08}})
    assert any("before the latest report" in note["text"] for note in value(client)["notes"])


@pytest.mark.parametrize(
    ("kind", "body"),
    [
        ("dcf", {"valuation_date": "2025-12-31", "horizon": 7}),
        ("dcf", {"valuation_date": "2025-12-31", "revenue_growth": [0.1]}),
        ("dcf", {"valuation_date": "2025-12-31", "values": {"base_revenue": 1}}),
        ("dcf", {"valuation_date": "2025-12-31", "values": {"wacc": "high"}}),
        ("comps", {"peers": ["A"] * 13}),
        ("comps", {"peers": [], "prices": {"A": 0}}),
        ("scenarios", {"bear": {"growth": 2}, "bull": {}}),
        ("scenarios", {"bear": {}}),
        ("other", {}),
    ],
)
def test_malformed_entries_are_not_saved(client: TestClient, kind: str, body: dict) -> None:
    assert client.put(f"{PATH}/saved/{kind}", json=body).status_code in (404, 405, 422)
    assert client.get(f"{PATH}/saved").json()["saved_at"] == {}


def test_unknown_tickers_get_404(client: TestClient) -> None:
    path = "/api/companies/NOPE"
    assert client.get(f"{path}/saved").status_code == 404
    assert client.put(f"{path}/saved/comps", json={"peers": []}).status_code == 404
    assert client.delete(f"{path}/saved/comps").status_code == 404
    assert client.post(f"{path}/valuation", json={}).status_code == 404


def test_saving_replaces_and_tells_when(
    client: TestClient, clock: FakeClock, session_factory: sessionmaker[Session]
) -> None:
    save(client, "comps", {"peers": ["DEMO3"]})
    clock.advance(hours=2)
    saved = save(client, "comps", {"peers": ["DEMO5"]})
    assert saved["comps"]["peers"] == ["DEMO5"]
    assert saved["saved_at"]["comps"] == "2026-01-15T14:00:00Z"
    with session_factory() as session:
        # Never under the plain ticker, which could belong to a real company.
        assert [row.company_key for row in session.query(SavedModel)] == ["mock:DEMO2"]


def test_an_unreadable_row_is_ignored(
    client: TestClient, clock: FakeClock, session_factory: sessionmaker[Session]
) -> None:
    with session_factory.begin() as session:
        session.add(
            SavedModel(company_key="mock:DEMO2", kind="dcf", content="{}", saved_at=clock())
        )
    assert client.get(f"{PATH}/saved").json()["dcf"] is None
    assert value(client)["scenarios"]["base"]["value_per_share"] > 0


def test_doubts_about_starting_values_are_shown_until_they_are_replaced() -> None:
    doubtful = StartingValue(0.02, "history", "", (Note("caution", "It moved a lot."),))
    fine = StartingValue(0.2, "history", "", (Note("info", "Just so you know."),))
    others = ("growth_explanation", "tax_rate", "depreciation_rate", "capex_rate")
    values = dict.fromkeys((*others, "working_capital_rate", "debt"), fine)
    start = cast(StartingPoint, SimpleNamespace(ebit_margin=doubtful, **values))
    assert [note.text for note in _doubts(start, Overrides())] == [
        "Operating margin: It moved a lot."
    ]
    assert _doubts(start, Overrides(ebit_margin=(0.15,) * 5)) == []
