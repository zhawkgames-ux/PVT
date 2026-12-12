"""Finnhub provider. All traffic goes through httpx2.MockTransport, never to the network."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest

from app.config import Settings
from app.providers.base import (
    CompanyRecord,
    ProviderDataError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderNotFoundError,
    ProviderUnavailableError,
)
from app.providers.finnhub import FinnhubProvider

KEY = "testkey123"
BERKSHIRE = CompanyRecord("BRK-B", "Berkshire Hathaway", "0001067983", "NYSE", 0)
QUOTE = {"c": 261.74, "d": 2.29, "dp": 0.88, "h": 263, "l": 260, "o": 261, "pc": 259.45}
QUOTE |= {"t": 1582641000}


def provider(status: int = 200, body: Any = None, seen: list | None = None) -> FinnhubProvider:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(request)
        return httpx2.Response(status, json=body)

    return FinnhubProvider(KEY, transport=httpx2.MockTransport(answer))


def test_reads_the_price_and_keeps_the_key_out_of_the_address() -> None:
    seen: list[httpx2.Request] = []
    finnhub = provider(body=QUOTE, seen=seen)
    quote = finnhub.read_quote(finnhub.fetch_quote(BERKSHIRE))
    assert (quote.price, quote.currency) == (261.74, "USD")
    assert quote.as_of == datetime(2020, 2, 25, 14, 30, tzinfo=UTC)
    assert str(seen[0].url) == "https://finnhub.io/api/v1/quote?symbol=BRK.B"
    assert seen[0].headers["X-Finnhub-Token"] == KEY


def test_a_price_of_zero_means_an_unknown_symbol() -> None:
    with pytest.raises(ProviderNotFoundError):
        provider(body={"c": 0, "d": None, "t": 0}).fetch_quote(BERKSHIRE)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, ProviderNotConfiguredError),
        (403, ProviderUnavailableError),
        (429, ProviderUnavailableError),
        (500, ProviderUnavailableError),
        (302, ProviderUnavailableError),
    ],
)
def test_http_errors_are_readable_and_never_show_the_key(
    status: int, error: type[ProviderError]
) -> None:
    with pytest.raises(error) as caught:
        provider(status, {}).fetch_quote(BERKSHIRE)
    assert KEY not in str(caught.value)


def test_timeouts_become_provider_errors() -> None:
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    finnhub = FinnhubProvider(KEY, transport=httpx2.MockTransport(too_slow))
    with pytest.raises(ProviderUnavailableError):
        finnhub.fetch_quote(BERKSHIRE)


@pytest.mark.parametrize("body", [[], "text", {"c": "261"}, {"c": 5}, {"c": -1, "t": 1}])
def test_unexpected_answers_are_refused(body: Any) -> None:
    finnhub = provider(body=body)
    with pytest.raises(ProviderDataError):
        finnhub.read_quote(finnhub.fetch_quote(BERKSHIRE))


def test_peers_use_the_secs_spelling() -> None:
    finnhub = provider(body=["BRK.B", "AIG", None])
    assert finnhub.read_peers(finnhub.fetch_peers(BERKSHIRE)) == ["BRK-B", "AIG"]


@pytest.mark.parametrize("key", ["", "  ", "“quoted”", "two words"])
def test_without_a_usable_key_nothing_is_sent(key: str) -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise AssertionError("no request may be sent")

    finnhub = FinnhubProvider(key, transport=httpx2.MockTransport(refuse))
    assert not finnhub.is_configured
    with pytest.raises(ProviderNotConfiguredError):
        finnhub.fetch_quote(BERKSHIRE)


def test_printing_the_settings_hides_the_key() -> None:
    assert KEY not in repr(Settings(_env_file=None, finnhub_api_key=KEY))
