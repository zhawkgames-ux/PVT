"""SEC EDGAR provider: parsing the ticker directory, Company Facts, and HTTP failures.

All HTTP traffic goes through httpx2.MockTransport, so nothing touches the network.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.providers.base import (
    CompanyRecord,
    ProviderDataError,
    ProviderNotConfiguredError,
    ProviderNotFoundError,
    ProviderUnavailableError,
)
from app.providers.sec_edgar import (
    MAX_REQUESTS_PER_SECOND,
    PREDECESSOR_FILERS,
    RETRY_DELAYS,
    SEC_TICKER_DIRECTORY_URL,
    SecCompanyDirectoryProvider,
    SecEdgarClient,
    SecFundamentalsProvider,
    edgar_company_url,
    edgar_filing_url,
    parse_ticker_directory,
)

USER_AGENT = "Test Suite test@example.com"
FIELDS = ["cik", "name", "ticker", "exchange"]


def client_with(
    handler: Callable[[httpx2.Request], httpx2.Response], sleeps: list[float] | None = None
) -> SecEdgarClient:
    """A client whose traffic goes to ``handler``. It records its waits instead of sleeping."""
    record = sleeps.append if sleeps is not None else lambda seconds: None
    return SecEdgarClient(
        USER_AGENT, transport=httpx2.MockTransport(handler), sleep=record, clock=lambda: 0.0
    )


def test_parses_sample_directory(sec_payload: dict[str, Any]) -> None:
    records = parse_ticker_directory(sec_payload)
    assert len(records) == len(sec_payload["data"])
    apple = next(r for r in records if r.ticker == "AAPL")
    assert (apple.cik, apple.name, apple.exchange) == ("0000320193", "Apple Inc.", "Nasdaq")
    assert [r.source_rank for r in records] == list(range(len(records)))


def test_skips_incomplete_and_duplicate_rows() -> None:
    payload = {
        "fields": FIELDS,
        "data": [
            [320193, "Apple Inc.", "aapl", "Nasdaq"],  # kept, ticker upper-cased
            [320193, "Apple Inc.", "AAPL", "Nasdaq"],  # duplicate ticker
            [None, "No CIK Corp", "NOCIK", "NYSE"],  # missing CIK
            [0, "Zero CIK Corp", "ZERO", "NYSE"],  # invalid CIK
            [456, "", "NONAME", "NYSE"],  # missing name
            [789, "No Ticker Inc", None, "NYSE"],  # missing ticker
            [790, "Short Row Inc", "SHORT"],  # wrong number of columns
            [21344, "COCA COLA CO", "KO", None],  # kept, exchange unknown
        ],
    }
    records = parse_ticker_directory(payload)
    assert [(r.ticker, r.cik, r.exchange, r.source_rank) for r in records] == [
        ("AAPL", "0000320193", "Nasdaq", 0),
        ("KO", "0000021344", None, 1),
    ]


def test_column_order_comes_from_the_payload() -> None:
    payload = {
        "fields": ["ticker", "exchange", "name", "cik"],
        "data": [["KO", "NYSE", "COCA COLA CO", 21344]],
    }
    assert parse_ticker_directory(payload)[0].cik == "0000021344"


@pytest.mark.parametrize(
    "payload",
    [
        "not an object",
        [],
        {"fields": FIELDS},
        {"fields": ["cik", "name"], "data": []},
        {"fields": FIELDS, "data": []},
        {"fields": FIELDS, "data": [[None, None, None, None]]},
    ],
)
def test_rejects_unexpected_or_empty_payloads(payload: Any) -> None:
    with pytest.raises(ProviderDataError):
        parse_ticker_directory(payload)


def test_client_requires_a_user_agent() -> None:
    with pytest.raises(ProviderNotConfiguredError, match="SEC_USER_AGENT"):
        SecEdgarClient("   ")


@pytest.mark.parametrize(
    "user_agent",
    [
        "\u201cJane Doe jane.doe@example.com\u201d",  # curly quotes, as some text editors insert
        "Jos\u00e9 D\u00edaz jose.diaz@example.com",
        "Jane Doe\njane.doe@example.com",
    ],
)
def test_user_agent_that_cannot_be_a_header_is_a_configuration_error(user_agent: str) -> None:
    with pytest.raises(ProviderNotConfiguredError, match="SEC_USER_AGENT contains"):
        SecEdgarClient(user_agent)


def test_fetch_sends_user_agent_and_parses(sec_payload: dict[str, Any]) -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["url"] = str(request.url)
        seen["user_agent"] = request.headers["user-agent"]
        return httpx2.Response(200, json=sec_payload)

    records = SecCompanyDirectoryProvider(client_with(handler)).fetch_companies()
    assert seen == {"url": SEC_TICKER_DIRECTORY_URL, "user_agent": USER_AGENT}
    assert len(records) == len(sec_payload["data"])


@pytest.mark.parametrize(
    ("status", "message"),
    [(403, "SEC_USER_AGENT"), (429, "rate limit"), (503, "HTTP 503")],
)
def test_http_errors_become_provider_errors(status: int, message: str) -> None:
    client = client_with(lambda request: httpx2.Response(status))
    with pytest.raises(ProviderUnavailableError, match=message):
        client.get_json(SEC_TICKER_DIRECTORY_URL)


def test_connection_failures_become_provider_errors() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderUnavailableError, match="Could not reach"):
        client_with(handler).get_json(SEC_TICKER_DIRECTORY_URL)


def test_timeouts_become_provider_errors() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("too slow", request=request)

    with pytest.raises(ProviderUnavailableError, match="Timed out"):
        client_with(handler).get_json(SEC_TICKER_DIRECTORY_URL)


def test_non_json_response_is_a_data_error() -> None:
    client = client_with(lambda request: httpx2.Response(200, text="<html>maintenance</html>"))
    with pytest.raises(ProviderDataError):
        client.get_json(SEC_TICKER_DIRECTORY_URL)


def test_edgar_company_url_strips_zero_padding() -> None:
    assert edgar_company_url("0000320193") == "https://www.sec.gov/edgar/browse/?CIK=320193"


# ------------------------------------------------------------ retries and rate limit


def test_brief_outages_are_retried() -> None:
    answers = [httpx2.Response(503), httpx2.Response(502), httpx2.Response(200, json={"ok": 1})]
    client = client_with(lambda request: answers.pop(0))
    assert client.get_json(SEC_TICKER_DIRECTORY_URL) == {"ok": 1}


def test_gives_up_after_three_attempts() -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(ProviderUnavailableError):
        client_with(handler).get_json(SEC_TICKER_DIRECTORY_URL)
    assert len(calls) == len(RETRY_DELAYS) + 1 == 3


@pytest.mark.parametrize("status", [403, 404, 429])
def test_refusals_are_not_retried(status: int) -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        return httpx2.Response(status)

    with pytest.raises((ProviderUnavailableError, ProviderNotFoundError)):
        client_with(handler).get_json(SEC_TICKER_DIRECTORY_URL)
    assert len(calls) == 1


def test_rate_limit_page_sent_as_403_is_recognized() -> None:
    page = "<title>SEC.gov | Request Rate Threshold Exceeded</title>"
    client = client_with(lambda request: httpx2.Response(403, text=page))
    with pytest.raises(ProviderUnavailableError, match="rate limit"):
        client.get_json(SEC_TICKER_DIRECTORY_URL)


def test_requests_are_spaced_to_respect_the_sec_limit() -> None:
    sleeps: list[float] = []
    client = client_with(lambda request: httpx2.Response(200, json={}), sleeps)
    for _ in range(4):  # the clock stands still, so each request must wait for its own slot
        client.get_json(SEC_TICKER_DIRECTORY_URL)
    gap = 1 / MAX_REQUESTS_PER_SECOND
    assert sleeps == pytest.approx([gap, 2 * gap, 3 * gap])
    assert MAX_REQUESTS_PER_SECOND < 10  # the SEC's published limit


# ---------------------------------------------------------------------- Company Facts


def company(cik: str | None) -> CompanyRecord:
    return CompanyRecord(ticker="TEST", name="Test Co", cik=cik, exchange=None, source_rank=0)


def facts_provider(status: int = 200, **response: Any) -> SecFundamentalsProvider:
    return SecFundamentalsProvider(client_with(lambda request: httpx2.Response(status, **response)))


def test_company_facts_are_returned_exactly_as_received() -> None:
    body = b'{"cik": 320193, "entityName": "Apple Inc.", "facts": {"us-gaap": {}}}'
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(str(request.url))
        return httpx2.Response(200, content=body)

    provider = SecFundamentalsProvider(client_with(handler))
    assert provider.fetch_company_facts("0000320193") == body
    assert seen == ["https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"]


def test_company_without_financial_data_is_not_an_outage() -> None:
    with pytest.raises(ProviderNotFoundError):
        facts_provider(404).fetch_company_facts("0000320193")


@pytest.mark.parametrize(
    "response",
    [
        {"text": "<html>maintenance</html>"},
        {"json": []},
        {"json": {"cik": 320193}},
        {"json": {"cik": 320193, "facts": "none"}},
        {"json": {"cik": 999, "facts": {}}},  # someone else's document
    ],
)
def test_unusable_company_facts_are_rejected(response: dict[str, Any]) -> None:
    with pytest.raises(ProviderDataError):
        facts_provider(**response).fetch_company_facts("0000320193")


def test_history_includes_a_previous_filer_after_a_reorganization() -> None:
    provider = facts_provider(json={})
    assert provider.filer_ids(company("0000320193")) == ("0000320193",)
    # ExxonMobil moved under a new holding company in 2026 and got a new CIK.
    assert provider.filer_ids(company("0002115436")) == ("0002115436", "0000034088")
    assert provider.filer_ids(company(None)) == ()
    assert all(len(cik) == 10 for pair in PREDECESSOR_FILERS.items() for cik in pair)


def test_filing_link() -> None:
    assert edgar_filing_url("0000320193", "0000320193-18-000145") == (
        "https://www.sec.gov/Archives/edgar/data/320193/000032019318000145/"
        "0000320193-18-000145-index.htm"
    )
