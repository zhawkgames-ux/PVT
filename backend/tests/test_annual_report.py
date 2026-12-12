"""Finding the sections of a 10-K, and the report itself among a company's filings."""

from __future__ import annotations

import json
from typing import Any

import httpx2
import pytest

from app.filings.annual_report import html_to_lines, read_sections
from app.providers.base import CompanyRecord, ProviderDataError, ProviderNotFoundError
from app.providers.sec_edgar import SecAnnualReportProvider, SecEdgarClient, find_annual_report

LONG = "<p>" + "We sell things to people in many countries. " * 60 + "</p>"
COMPANY = CompanyRecord("ABC", "ABC Inc.", "0000000123", None, 0)


def page(*parts: str) -> str:
    return f"<html><head><title>Hidden</title></head><body>{''.join(parts)}</body></html>"


TABLE_OF_CONTENTS = (
    "<table><tr><td>Item 1.</td><td>Business</td><td>3</td></tr>"
    "<tr><td>Item 1A.</td><td>Risk Factors</td><td>9</td></tr>"
    "<tr><td>Item 7.</td><td>Management&rsquo;s Discussion and Analysis</td><td>20</td></tr>"
    "</table>"
)


def ids(html: str) -> list[str]:
    return [section.id for section in read_sections(html)]


def test_sections_are_found_behind_the_table_of_contents() -> None:
    html = page(
        TABLE_OF_CONTENTS,
        "<p>ITEM 1. BUSINESS</p><p>About us</p>", LONG,
        "<p>Item&#160;1A.&nbsp;Risk Factors</p><p>It may rain.</p>", LONG,
        "<p>Item 1B. Unresolved Staff Comments</p><p>None.</p>",
        "<p>Item 7. Management&rsquo;s Discussion and Analysis of Financial Condition</p>", LONG,
        "<p>Item 7A. Quantitative Disclosures</p><p>Secret</p>",
    )  # fmt: skip
    business, risks, mdna = read_sections(html)
    assert (business.id, risks.id, mdna.id) == ("business", "risk_factors", "mdna")
    assert business.paragraphs[0] == "About us"
    assert risks.paragraphs[0] == "It may rain."
    assert len(risks.paragraphs) == 2
    assert "Secret" not in " ".join(mdna.paragraphs)


def test_headings_repeated_on_every_page_dont_end_a_section() -> None:
    html = page(
        "<p>Item 1A. Risk Factors</p>", LONG,
        "<p>PART I</p><p>Item 1A</p><p>Item 1 of this report has more.</p>", LONG,
        "<p>Second page</p><p>Item 1B. Unresolved Staff Comments</p>",
    )  # fmt: skip
    (risks,) = read_sections(html)
    assert risks.paragraphs[-1] == "Second page"
    assert "PART I" not in risks.paragraphs


def test_a_section_that_only_refers_elsewhere_is_missing() -> None:
    html = page("<p>Item 7. Management's Discussion and Analysis</p><p>See page 46.</p>")
    assert ids(html) == []
    assert ids(page("<p>Our own headings</p>", LONG)) == []


def test_text_is_read_as_a_person_sees_it() -> None:
    lines = html_to_lines(
        page(
            "<ix:header><p>machine data</p></ix:header>",
            "<div style='DISPLAY: none'><p>hidden<br>too</p></div>",
            "<p>Net <b>sales</b>\n rose &amp; fell</p><p>17</p>",
            "<table><tr><td>Sales</td><td>$</td><td>1,200</td><td></td><td>(3.5</td><td>)%</td>"
            "</tr></table>",
        )
    )
    assert lines == ["Net sales rose & fell", "Sales | $1,200 | (3.5)%"]


def filings(*rows: tuple[str, str, str]) -> dict[str, Any]:
    columns = {
        "form": [form for form, _, _ in rows],
        "accessionNumber": [accession for _, accession, _ in rows],
        "filingDate": ["2026-02-01"] * len(rows),
        "reportDate": ["2025-12-31"] * len(rows),
        "primaryDocument": [document for _, _, document in rows],
    }
    return {"filings": {"recent": columns}}


def test_the_newest_full_annual_report_is_used() -> None:
    payload = filings(
        ("10-Q", "1-1", "q.htm"),
        ("10-K/A", "1-2", "amendment.htm"),
        ("10-K", "1-3", "new.htm"),
        ("10-K", "1-4", "old.htm"),
    )
    report = find_annual_report(payload, "url")
    assert report is not None
    assert (report["accession"], report["document"]) == ("1-3", "new.htm")
    assert find_annual_report(filings(("20-F", "1-1", "f.htm")), "url") is None
    with pytest.raises(ProviderDataError):
        find_annual_report({"filings": {}}, "url")


def provider(pages: dict[str, Any]) -> SecAnnualReportProvider:
    def answer(request: httpx2.Request) -> httpx2.Response:
        content = pages.get(str(request.url))
        if content is None:
            return httpx2.Response(404)
        if isinstance(content, str):
            return httpx2.Response(200, text=content)
        return httpx2.Response(200, json=content)

    transport = httpx2.MockTransport(answer)
    return SecAnnualReportProvider(
        SecEdgarClient("Test test@example.com", transport=transport, sleep=lambda _: None)
    )


def test_download_keeps_the_sections_and_the_address() -> None:
    list_url = "https://data.sec.gov/submissions/CIK0000000123.json"
    url = "https://www.sec.gov/Archives/edgar/data/123/000000012326000003/abc.htm"
    html = page("<p>Item 1A. Risk Factors</p>", LONG, "<p>Item 2. Properties</p>")
    source = provider({list_url: filings(("10-K", "0000000123-26-000003", "abc.htm")), url: html})
    report = json.loads(source.fetch_annual_report(COMPANY))
    assert report["url"] == url
    assert [section["id"] for section in report["sections"]] == ["risk_factors"]

    with pytest.raises(ProviderNotFoundError):
        provider({list_url: filings()}).fetch_annual_report(COMPANY)
