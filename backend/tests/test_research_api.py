"""The research page end to end, with a fake language model."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.providers.base import CompanyRecord, ProviderUnavailableError
from tests.fakes import FakeAnnualReportProvider, FakeClock, FakeLanguageModel

PATH = "/api/companies/DEMO2/research"
Make = Callable[..., TestClient]


def ask(client: TestClient, topic: str = "assumptions", question: str = "", path: str = PATH):
    return client.post(path, json={"topic": topic, "question": question})


def test_the_page_works_without_a_key(make_client: Make) -> None:
    client = make_client(mode="mock", model=FakeLanguageModel(is_configured=False))
    body = client.get(PATH).json()
    assert body["assistant"] == {
        "is_configured": False, "model": "test-model", "used": 0, "limit": 3,
    }  # fmt: skip
    assert body["report"] is None
    assert "fictional" in body["report_problem"]
    assert body["answers"] == []


def test_an_answer_shows_stored_figures_and_drops_the_rest(make_client: Make) -> None:
    model = FakeLanguageModel([("Revenue was {F1}.", []), ("Trust me.", []), ("It grew 12%.", [])])
    client = make_client(mode="mock", model=model)
    body = ask(client, "question", "How large is revenue?").json()

    (request,) = model.requests
    assert request["question"] == "How large is revenue?"
    assert "fictional demo company" in request["sources"]
    ((text, fact, _),) = [claim["parts"] for claim in body["claims"]]
    assert text == "Revenue was "
    financials = client.get("/api/companies/DEMO2/financials?periods=6").json()
    revenue = next(m for m in financials["metrics"] if m["id"] == "revenue")["values"]
    assert fact["value"] == revenue[0]["value"]
    assert fact["period"] == financials["periods"][0]["label"]
    assert fact["url"] is None  # a fictional figure has no filing
    assert body["removed"] == {"no_source": 2}
    assert client.get(PATH).json()["answers"] == [body]


def test_assumptions_can_be_quoted_and_follow_the_saved_dcf(make_client: Make) -> None:
    model = FakeLanguageModel()
    client = make_client(mode="mock", model=model)
    saved = {"valuation_date": "2025-12-31", "values": {"wacc": 0.0777}}
    client.put("/api/companies/DEMO2/saved/dcf", json=saved)
    assert ask(client).status_code == 200
    sources = model.requests[0]["sources"]
    assert "= 7.8%" in sources
    assert "Discount rate (WACC): The user entered this assumption." in sources


def test_share_prices_are_never_sent(make_client: Make) -> None:
    model = FakeLanguageModel()
    client = make_client(mode="mock", model=model)
    client.put("/api/companies/DEMO2/saved/comps", json={"peers": [], "prices": {"DEMO2": 98765.4}})
    ask(client, "question", "Is it cheap?")
    assert "98765" not in model.requests[0]["sources"].replace(",", "")
    assert "share price" not in model.requests[0]["sources"].lower()


def test_the_limit_counts_failures_and_deleted_answers(make_client: Make, clock: FakeClock) -> None:
    model = FakeLanguageModel([("Revenue was {F1}.", [])])
    client = make_client(mode="mock", model=model)
    first = ask(client).json()
    assert client.delete(f"{PATH}/{first['id']}").status_code == 204
    assert client.get(PATH).json()["answers"] == []
    model.error = ProviderUnavailableError("Too slow.")
    assert ask(client).status_code == 503
    model.error = None
    assert ask(client).status_code == 200

    refused = ask(client)
    assert refused.status_code == 409
    assert "limit of 3" in refused.json()["detail"]
    assert len(model.requests) == 3
    clock.advance(hours=25)
    assert ask(client).status_code == 200


def test_an_answer_of_another_company_cant_be_deleted(make_client: Make) -> None:
    client = make_client(mode="mock", model=FakeLanguageModel([("Revenue was {F1}.", [])]))
    answer = ask(client).json()
    client.delete(f"/api/companies/DEMO3/research/{answer['id']}")
    assert len(client.get(PATH).json()["answers"]) == 1


def test_no_answer_is_said_plainly(make_client: Make) -> None:
    client = make_client(mode="mock", model=FakeLanguageModel([("Maybe.", [])], answered=False))
    body = ask(client, "question", "Who will win the cup?").json()
    assert (body["claims"], body["removed"]) == ([], {})


@pytest.mark.parametrize("topic", ["business", "risks", "performance"])
def test_topics_need_their_section(make_client: Make, topic: str) -> None:
    model = FakeLanguageModel()
    response = ask(make_client(mode="mock", model=model), topic)
    assert response.status_code == 409
    assert model.requests == []  # nothing was sent, so nothing was paid


@pytest.mark.parametrize(
    "body",
    [
        {"topic": "question"},
        {"topic": "question", "question": "   "},
        {"topic": "risks", "question": "Why?"},
        {"topic": "poems"},
        {"topic": "question", "question": "x" * 501},
    ],
)
def test_malformed_questions(make_client: Make, body: dict[str, Any]) -> None:
    assert make_client(mode="mock").post(PATH, json=body).status_code == 422


def test_unknown_ticker(make_client: Make) -> None:
    client = make_client(mode="mock")
    assert client.get("/api/companies/NOPE/research").status_code == 404
    assert ask(client, path="/api/companies/NOPE/research").status_code == 404


def test_the_annual_report_is_quoted_with_its_link(
    make_client: Make, make_provider: Callable[..., Any], sample_records: list[CompanyRecord]
) -> None:
    company = sample_records[0]
    paragraph = "Competition from larger companies could reduce our margins."
    report = {
        "form": "10-K", "accession": "1-1", "filed": "2026-02-01", "period_end": "2025-12-31",
        "url": "https://www.sec.gov/abc.htm",
        "sections": [{"id": "risk_factors", "paragraphs": [paragraph]}],
    }  # fmt: skip
    model = FakeLanguageModel([("Competitors could hurt margins.", [paragraph])])
    client = make_client(
        provider=make_provider(sample_records),
        reports=FakeAnnualReportProvider({company.cik: report}),
        model=model,
    )
    path = f"/api/companies/{company.ticker}/research"
    body = ask(client, "risks", path=path).json()
    assert body["claims"][0]["quotes"] == [{"text": paragraph, "section_title": "Risk Factors"}]
    assert body["report_url"] == "https://www.sec.gov/abc.htm"
    page = client.get(path).json()
    assert page["report"]["sections"] == ["Risk Factors"]
    assert page["report_problem"] is None


def test_a_report_that_cant_be_downloaded_doesnt_break_the_page(
    make_client: Make, make_provider: Callable[..., Any], sample_records: list[CompanyRecord]
) -> None:
    client = make_client(
        provider=make_provider(sample_records),
        reports=FakeAnnualReportProvider(error=ProviderUnavailableError("The SEC is down.")),
    )
    body = client.get(f"/api/companies/{sample_records[0].ticker}/research").json()
    assert (body["report"], body["report_problem"]) == (None, "The SEC is down.")
