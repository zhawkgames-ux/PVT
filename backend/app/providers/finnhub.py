"""Finnhub market data provider: share prices and suggestions for similar companies.

Documentation:  https://finnhub.io/docs/api
Free plan:      60 requests per minute, US prices, for personal use only
Terms:          https://finnhub.io/terms-of-service  The data and results derived from it may not
                be shared with others without Finnhub's approval. A public version of this app
                therefore needs a different agreement or has to leave the prices out.

The API key is sent in a header and never in the address, so it can't end up in logs or in the
database, where the address of every download is stored.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

import httpx2

from app.providers.base import (
    CompanyRecord,
    ProviderDataError,
    ProviderError,
    ProviderInfo,
    ProviderNotConfiguredError,
    ProviderNotFoundError,
    ProviderUnavailableError,
    Quote,
)

FINNHUB_INFO = ProviderInfo(id="finnhub", name="Finnhub", is_mock=False, url="https://finnhub.io/")
BASE_URL = "https://finnhub.io/api/v1"
NO_KEY = (
    "No API key for share prices is set. Enter prices by hand, or add a free Finnhub key to "
    "backend/.env."
)


class FinnhubProvider:
    """MarketDataProvider backed by Finnhub's free plan. Without a key, every request fails."""

    info = FINNHUB_INFO

    def __init__(
        self,
        api_key: str,
        *,
        timeout: float = 10.0,
        transport: httpx2.BaseTransport | None = None,  # tests pass httpx2.MockTransport
    ) -> None:
        key = api_key.strip()
        self._problem = NO_KEY
        if key and not (key.isascii() and key.isalnum()):
            self._problem = (
                "FINNHUB_API_KEY in backend/.env contains a character that a key never has. Copy "
                "the key again and restart the backend."
            )
            key = ""
        self.is_configured = bool(key)
        self._http = httpx2.Client(
            headers={"X-Finnhub-Token": key, "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
        )

    def quote_url(self, company: CompanyRecord) -> str:
        return f"{BASE_URL}/quote?symbol={_symbol(company)}"

    def fetch_quote(self, company: CompanyRecord) -> bytes:
        content = self._get(self.quote_url(company))
        if not _parse(content).get("c"):  # an unknown symbol gets a price of zero
            raise ProviderNotFoundError(f"Finnhub has no price for {company.ticker}.")
        return content

    def read_quote(self, content: bytes) -> Quote:
        payload = _parse(content)
        price, seconds = payload.get("c"), payload.get("t")
        if not _is_positive(price) or not _is_positive(seconds):
            raise ProviderDataError("Finnhub answered without a usable price.")
        return Quote(float(price), "USD", datetime.fromtimestamp(seconds, UTC))

    def peers_url(self, company: CompanyRecord) -> str:
        return f"{BASE_URL}/stock/peers?symbol={_symbol(company)}"

    def fetch_peers(self, company: CompanyRecord) -> bytes:
        return self._get(self.peers_url(company))

    def read_peers(self, content: bytes) -> list[str]:
        payload = _load(content)
        if not isinstance(payload, list):
            raise ProviderDataError("Finnhub's list of similar companies has an unknown format.")
        return [symbol.replace(".", "-") for symbol in payload if isinstance(symbol, str)]

    def close(self) -> None:
        self._http.close()

    def _get(self, url: str) -> bytes:
        if not self.is_configured:
            raise ProviderNotConfiguredError(self._problem)
        try:
            response = self._http.get(url)
        except httpx2.TimeoutException as exc:
            raise ProviderUnavailableError("Finnhub took too long to answer.") from exc
        except httpx2.HTTPError as exc:
            raise ProviderUnavailableError(f"Could not reach Finnhub: {exc}") from exc
        if response.status_code != 200:
            raise _http_error(response.status_code)
        return response.content


def _symbol(company: CompanyRecord) -> str:
    return company.ticker.replace("-", ".")  # the SEC writes BRK-B, Finnhub BRK.B


def _http_error(status: int) -> ProviderError:
    if status == 401:
        return ProviderNotConfiguredError(
            "Finnhub doesn't accept the API key. Check FINNHUB_API_KEY in backend/.env and "
            "restart the backend."
        )
    if status == 403:
        return ProviderUnavailableError("The free Finnhub plan doesn't cover this request.")
    if status == 429:
        return ProviderUnavailableError("Finnhub's limit per minute is reached. Wait a minute.")
    return ProviderUnavailableError(f"Finnhub returned HTTP {status}.")


def _load(content: bytes) -> Any:
    try:
        return json.loads(content)
    except ValueError as exc:
        raise ProviderDataError("Finnhub's answer isn't valid JSON.") from exc


def _parse(content: bytes) -> dict[str, Any]:
    payload = _load(content)
    if not isinstance(payload, dict):
        raise ProviderDataError("Finnhub's price has an unknown format.")
    return payload


def _is_positive(value: object) -> bool:
    is_number = isinstance(value, int | float) and not isinstance(value, bool)
    return is_number and math.isfinite(value) and value > 0  # type: ignore[arg-type]
