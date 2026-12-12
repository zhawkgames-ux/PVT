"""SEC EDGAR data provider.

API overview:   https://www.sec.gov/search-filings/edgar-application-programming-interfaces
Access policy:  https://www.sec.gov/os/accessing-edgar-data
  * Every request must send a User-Agent naming the requester and a contact email.
    Requests without one are refused with HTTP 403 (we verified this).
  * At most 10 requests per second. ``SecEdgarClient`` spaces requests to stay below that.

Four datasets are used:
  * the company ticker directory, one file mapping every ticker to a name, CIK and exchange;
  * Company Facts, one file per company with every number it tagged in its filings;
  * Submissions, one file per company with its industry code and a list of its filings;
  * the annual report (Form 10-K) itself, a web page, for its text.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx2

from app.filings.annual_report import read_sections
from app.providers.base import (
    CompanyProfile,
    CompanyRecord,
    ProviderDataError,
    ProviderError,
    ProviderInfo,
    ProviderNotConfiguredError,
    ProviderNotFoundError,
    ProviderUnavailableError,
)

logger = logging.getLogger(__name__)

SEC_TICKER_DIRECTORY_URL = "https://www.sec.gov/files/company_tickers_exchange.json"

SEC_COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"

# A company that reorganizes under a new holding company gets a new SEC filer number (CIK), and
# its ticker moves there. The SEC doesn't link the two records in its data files, so the history
# would appear to start from zero. Each entry here was confirmed by a Form 8-K12B, the notice a
# successor company files. New filer -> previous filer.
PREDECESSOR_FILERS = {
    # ExxonMobil Holdings Corp <- Exxon Mobil Corp. 8-K12B 0001193125-26-291990, 2026-07-01.
    "0002115436": "0000034088",
}

MAX_REQUESTS_PER_SECOND = 8.0  # the SEC allows 10
RETRY_DELAYS = (0.5, 2.0)  # seconds to wait before the second and the third attempt

SEC_EDGAR_INFO = ProviderInfo(
    id="sec_edgar",
    name="SEC EDGAR",
    is_mock=False,
    url="https://www.sec.gov/edgar/search/",
)


def edgar_company_url(cik: str) -> str:
    """Link to a company's filing index on EDGAR."""
    return f"https://www.sec.gov/edgar/browse/?CIK={int(cik)}"


def edgar_document_url(cik: str, accession: str, document: str) -> str:
    """Link to one document of a filing."""
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{folder}/{document}"


def edgar_filing_url(cik: str, accession: str) -> str:
    """Link to one filing's index page, which lists every document in it."""
    folder = accession.replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{folder}/{accession}-index.htm"


class _RequestPacer:
    """Spaces requests out so that all threads together stay under the SEC's limit."""

    def __init__(
        self, per_second: float, sleep: Callable[[float], None], clock: Callable[[], float]
    ) -> None:
        self._interval = 1 / per_second
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self._interval
        if slot > now:
            self._sleep(slot - now)


class SecEdgarClient:
    """Small HTTP client for SEC endpoints.

    It sends the required User-Agent, keeps under the rate limit, retries brief outages, and
    turns network or HTTP problems into ProviderErrors with messages a person can act on.
    """

    def __init__(
        self,
        user_agent: str,
        *,
        timeout: float = 15.0,
        transport: httpx2.BaseTransport | None = None,  # tests pass httpx2.MockTransport
        sleep: Callable[[float], None] = time.sleep,  # tests don't want to wait
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        user_agent = user_agent.strip()
        if not user_agent:
            raise ProviderNotConfiguredError(
                "SEC_USER_AGENT is not set. The SEC requires automated requests to identify "
                "the requester. Add a line like this to backend/.env:\n"
                '  SEC_USER_AGENT="Jane Doe jane.doe@example.com"'
            )
        if not (user_agent.isascii() and user_agent.isprintable()):
            # HTTP headers are plain ASCII; anything else would crash the HTTP library.
            raise ProviderNotConfiguredError(
                "SEC_USER_AGENT contains a character that can't be sent in a web request, such "
                "as a curly quote or an accented letter. Use plain letters in backend/.env:\n"
                '  SEC_USER_AGENT="Jane Doe jane.doe@example.com"'
            )
        self._http = httpx2.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=timeout,
            transport=transport,
            follow_redirects=True,
        )
        self._sleep = sleep
        self._pacer = _RequestPacer(MAX_REQUESTS_PER_SECOND, sleep, clock)

    def get_json(self, url: str) -> Any:
        return parse_json(self.get_bytes(url), url)

    def get_bytes(self, url: str) -> bytes:
        """Download ``url``. Connection failures and server errors (5xx) are tried three times.

        Timeouts aren't retried, because the caller has already waited. Neither is a rate-limit
        refusal: the SEC lifts those only after requests stop for a while.
        """
        for delay in (*RETRY_DELAYS, None):
            self._pacer.wait()
            try:
                response = self._http.get(url)
            except httpx2.TimeoutException as exc:
                raise ProviderUnavailableError(f"Timed out contacting the SEC ({url}).") from exc
            except httpx2.HTTPError as exc:
                error = ProviderUnavailableError(f"Could not reach the SEC: {exc}")
            else:
                if response.status_code < 400:
                    return response.content
                error = _http_error(response, url)
                if response.status_code < 500:
                    raise error
            if delay is None:
                raise error
            logger.info("Retrying in %.1f s: %s", delay, error)
            self._sleep(delay)
        raise AssertionError("unreachable: the last attempt returns or raises")

    def close(self) -> None:
        self._http.close()


def parse_json(content: bytes, url: str) -> Any:
    try:
        return json.loads(content)
    except ValueError as exc:
        raise ProviderDataError(f"The SEC response is not valid JSON ({url}).") from exc


def _http_error(response: httpx2.Response, url: str) -> ProviderError:
    status = response.status_code
    if status == 404:
        return ProviderNotFoundError(f"The SEC has nothing at {url}.")
    if status == 429 or (status == 403 and b"Rate Threshold" in response.content):
        return ProviderUnavailableError(
            f"SEC rate limit reached (HTTP {status}). Try again in about ten minutes."
        )
    if status == 403:
        return ProviderUnavailableError(
            "The SEC refused the request (HTTP 403). This usually means SEC_USER_AGENT is "
            "not in the 'Name email@domain' format the SEC requires."
        )
    return ProviderUnavailableError(f"The SEC returned HTTP {status} for {url}.")


class SecCompanyDirectoryProvider:
    """CompanyDirectoryProvider backed by the SEC's company_tickers_exchange.json."""

    info = SEC_EDGAR_INFO
    source_url = SEC_TICKER_DIRECTORY_URL

    def __init__(self, client: SecEdgarClient) -> None:
        self._client = client

    def fetch_companies(self) -> list[CompanyRecord]:
        return parse_ticker_directory(self._client.get_json(SEC_TICKER_DIRECTORY_URL))

    def close(self) -> None:
        self._client.close()


class SecFundamentalsProvider:
    """FundamentalsProvider backed by the SEC's Company Facts API.

    Without a client, because SEC_USER_AGENT isn't set, it can still say where a company's data
    is, so copies that are already stored stay usable. Only downloading fails.
    """

    info = SEC_EDGAR_INFO

    def __init__(self, client: SecEdgarClient | None, *, disabled_reason: str = "") -> None:
        self._client = client
        self._disabled_reason = disabled_reason

    def filer_ids(self, company: CompanyRecord) -> tuple[str, ...]:
        if company.cik is None:
            return ()
        previous = PREDECESSOR_FILERS.get(company.cik)
        return (company.cik, previous) if previous else (company.cik,)

    def company_facts_url(self, filer_id: str) -> str:
        return SEC_COMPANY_FACTS_URL.format(cik=filer_id)

    def fetch_company_facts(self, filer_id: str) -> bytes:
        if self._client is None:
            raise ProviderNotConfiguredError(self._disabled_reason or "SEC access is switched off.")
        url = self.company_facts_url(filer_id)
        content = self._client.get_bytes(url)
        # Check the document before it can replace a good copy in the cache.
        payload = parse_json(content, url)
        if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
            raise ProviderDataError(f"Unexpected SEC Company Facts format: no 'facts' ({url}).")
        if str(payload.get("cik", "")).zfill(10) != filer_id:
            raise ProviderDataError(f"The SEC returned facts for a different company ({url}).")
        return content


class SecProfileProvider:
    """CompanyProfileProvider backed by the SEC's submissions API."""

    info = SEC_EDGAR_INFO

    def __init__(self, client: SecEdgarClient | None, *, disabled_reason: str = "") -> None:
        self._client = client
        self._disabled_reason = disabled_reason

    def profile_url(self, company: CompanyRecord) -> str | None:
        return SEC_SUBMISSIONS_URL.format(cik=company.cik) if company.cik else None

    def fetch_profile(self, company: CompanyRecord) -> bytes:
        url = self.profile_url(company)
        if url is None:
            raise ProviderNotFoundError("This company has no SEC filer number.")
        if self._client is None:
            raise ProviderNotConfiguredError(self._disabled_reason or "SEC access is switched off.")
        payload = self._client.get_json(url)
        if not isinstance(payload, dict) or "sic" not in payload:
            raise ProviderDataError(f"Unexpected SEC submissions format: no 'sic' ({url}).")
        if str(payload.get("cik", "")).zfill(10) != company.cik:
            raise ProviderDataError(f"The SEC returned a different company's profile ({url}).")
        # Nearly all of the file is the list of filings: 4.5 MB for a large bank. We don't use it.
        payload.pop("filings", None)
        return json.dumps(payload).encode()

    def read_profile(self, content: bytes) -> CompanyProfile:
        return parse_company_profile(json.loads(content))


class SecAnnualReportProvider:
    """AnnualReportProvider backed by the 10-K documents on EDGAR.

    Only the sections are passed on. The page itself can have more than 10 MB, nearly all of it
    formatting.
    """

    info = SEC_EDGAR_INFO

    def __init__(self, client: SecEdgarClient | None, *, disabled_reason: str = "") -> None:
        self._client = client
        self._disabled_reason = disabled_reason

    def annual_report_url(self, company: CompanyRecord) -> str | None:
        return SEC_SUBMISSIONS_URL.format(cik=company.cik) if company.cik else None

    def fetch_annual_report(self, company: CompanyRecord) -> bytes:
        if company.cik is None:
            raise ProviderNotFoundError("This company has no SEC filer number.")
        if self._client is None:
            raise ProviderNotConfiguredError(self._disabled_reason or "SEC access is switched off.")
        for cik in filter(None, (company.cik, PREDECESSOR_FILERS.get(company.cik))):
            url = SEC_SUBMISSIONS_URL.format(cik=cik)
            report = find_annual_report(self._client.get_json(url), url)
            if report is None:
                continue
            address = edgar_document_url(cik, report["accession"], report.pop("document"))
            html = self._client.get_bytes(address).decode("utf-8", errors="replace")
            sections = [
                {"id": section.id, "paragraphs": section.paragraphs}
                for section in read_sections(html)
            ]
            return json.dumps({**report, "url": address, "sections": sections}).encode()
        raise ProviderNotFoundError("The SEC has no recent annual report on Form 10-K.")


def find_annual_report(payload: Any, url: str) -> dict[str, str] | None:
    """The newest 10-K in a submissions document. It lists the newest filings first."""
    try:
        recent = payload["filings"]["recent"]
        rows = zip(
            recent["form"],
            recent["accessionNumber"],
            recent["filingDate"],
            recent["reportDate"],
            recent["primaryDocument"],
            strict=True,
        )
        for form, accession, filed, period_end, document in rows:
            # Not 10-K/A: amendments often contain only the part that changed.
            if form in ("10-K", "10-KT") and document.lower().endswith((".htm", ".html")):
                return {
                    "form": form,
                    "accession": accession,
                    "filed": filed,
                    "period_end": period_end,
                    "document": document,
                }
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ProviderDataError(f"Unexpected SEC submissions format ({url}).") from exc
    return None


def parse_company_profile(payload: dict[str, Any]) -> CompanyProfile:
    """Read the sector and industry from a submissions document.

    The industry is the SIC code the SEC assigned. The sector is the SEC's industry group that
    reviews the company's filings, "06 Technology" for example. A few foreign companies are
    reviewed by an office that isn't an industry group and has no number: they get no sector.
    """
    group = re.fullmatch(r"\d\d (.+)", _clean_text(payload.get("ownerOrg")))
    return CompanyProfile(
        sector=group[1] if group else None,
        industry=" ".join(_clean_text(payload.get("sicDescription")).split()) or None,
        sic_code=_clean_text(payload.get("sic")) or None,
    )


_REQUIRED_FIELDS = ("cik", "name", "ticker", "exchange")


def parse_ticker_directory(payload: Any) -> list[CompanyRecord]:
    """Turn the SEC's ``{"fields": [...], "data": [[...], ...]}`` payload into CompanyRecords.

    * Rows missing a ticker, name or valid CIK are skipped (and counted in the log) instead of
      being filled with placeholder values.
    * A duplicated ticker keeps its first occurrence.
    * ``source_rank`` keeps the SEC's row order, which we use only to break search ties.
    """
    if not isinstance(payload, dict):
        raise ProviderDataError("Unexpected SEC ticker directory format: expected a JSON object.")
    fields, rows = payload.get("fields"), payload.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list):
        raise ProviderDataError("Unexpected SEC ticker directory format: missing 'fields'/'data'.")
    missing = [name for name in _REQUIRED_FIELDS if name not in fields]
    if missing:
        raise ProviderDataError(f"SEC ticker directory is missing fields: {', '.join(missing)}.")
    position = {name: fields.index(name) for name in _REQUIRED_FIELDS}

    records: list[CompanyRecord] = []
    seen: set[str] = set()
    skipped = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != len(fields):
            skipped += 1
            continue
        ticker = _clean_text(row[position["ticker"]]).upper()
        name = _clean_text(row[position["name"]])
        cik = _format_cik(row[position["cik"]])
        if not ticker or not name or cik is None or ticker in seen:
            skipped += 1
            continue
        seen.add(ticker)
        records.append(
            CompanyRecord(
                ticker=ticker,
                name=name,
                cik=cik,
                exchange=_clean_text(row[position["exchange"]]) or None,
                source_rank=len(records),
            )
        )

    if skipped:
        logger.info("SEC ticker directory: skipped %d incomplete or duplicate rows", skipped)
    if not records:
        raise ProviderDataError("SEC ticker directory contained no usable rows.")
    return records


def _clean_text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _format_cik(value: Any) -> str | None:
    """CIKs are positive integers. EDGAR shows them zero-padded to 10 digits."""
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return f"{number:010d}" if number > 0 else None
