"""Find the main sections in a 10-K, the annual report of a US company.

A 10-K is one long web page without any markup for its sections. They are found by their
headings, which the SEC's form prescribes: "Item 1A. Risk Factors". The same words also appear in
the table of contents and in cross-references, so of all candidates the one followed by the most
text is used. Some companies only refer to another document or page there. Then the section is
reported as missing, and nothing is guessed.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal

SectionId = Literal["business", "risk_factors", "mdna"]

SECTION_TITLES: dict[SectionId, str] = {
    "business": "Business",
    "risk_factors": "Risk Factors",
    "mdna": "Management's Discussion and Analysis",
}
SHORTEST_SECTION = 1_500  # characters; a reference to another page is shorter

_STARTS: dict[SectionId, re.Pattern[str]] = {
    "business": re.compile(
        r"(items?\s*1\b(?!\d)[\s.:|\u2013\u2014-]*(and\s*2[\s.:|\u2013\u2014-]*)?)(our\s+)?business\b"
    ),
    "risk_factors": re.compile(r"(item\s*1a[\s.:|\u2013\u2014-]*)risk\s+factors\b"),
    "mdna": re.compile(
        r"(items?\s*7[\s.:|\u2013\u2014-]*)(and\s*7a[\s.:|\u2013\u2014-]*)?management\W{0,3}s\s+discussion"
    ),
}
_ANY_ITEM = re.compile(r"items?\s*(\d{1,2})(?:\s*([a-c])\b)?(?!\w)")
_LONGEST_HEADING = 200
_PAGE_HEADERS = frozenset(("table of contents", "part i", "part ii"))
_BLOCKS = frozenset(
    [
        "address",
        "article",
        "blockquote",
        "br",
        "center",
        "dd",
        "div",
        "dl",
        "dt",
        "fieldset",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tr",
        "ul",
    ]
)
_VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)
_SKIPPED = frozenset(("script", "style", "head", "title", "ix:header"))


@dataclass(frozen=True, slots=True)
class Section:
    id: SectionId
    paragraphs: tuple[str, ...]


def read_sections(html: str) -> tuple[Section, ...]:
    """The sections that were found, in the order of the report."""
    lines = html_to_lines(html)
    headings = [(index, line.lower()) for index, line in enumerate(lines) if _is_heading(line)]
    found = []
    for section_id, pattern in _STARTS.items():
        best: tuple[str, ...] = ()
        for index, heading in headings:
            if pattern.match(heading):
                end = _next_item(headings, index, _number(heading))
                body = tuple(
                    line
                    for line in lines[index + 1 : end]
                    if not _is_heading(line) and line.lower() not in _PAGE_HEADERS
                )
                if _length(body) > _length(best):
                    best = body
        if _length(best) >= SHORTEST_SECTION:
            found.append(Section(section_id, best))
    return tuple(found)


def html_to_lines(html: str) -> list[str]:
    """Visible text, one line per paragraph or table row. Cells are separated by " | "."""
    reader = _TextReader()
    reader.feed(html)
    reader.close()
    return list(reader.lines())


def _is_heading(line: str) -> bool:
    return len(line) <= _LONGEST_HEADING and _ANY_ITEM.match(line.lower()) is not None


def _number(heading: str) -> tuple[int, str]:
    match = _ANY_ITEM.match(heading)
    assert match is not None  # only headings get here
    return int(match[1]), match[2] or ""


def _next_item(headings: list[tuple[int, str]], start: int, number: tuple[int, str]) -> int | None:
    """Where the next section begins.

    Headings repeated at the top of each page and lines that refer to an earlier item don't count.
    """
    for index, heading in headings:
        if index > start and _number(heading) > number:
            return index
    return None


def _length(lines: tuple[str, ...]) -> int:
    return sum(map(len, lines))


class _TextReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[str] = []
        self._hidden = 0  # how many hidden elements we are inside of
        self._open: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self._pieces.append("\n")
        elif tag in ("td", "th"):
            self._pieces.append("\t")
        if tag in _VOID:
            return
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        hides = tag in _SKIPPED or "display:none" in style
        self._open.append((tag, hides))
        self._hidden += hides

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCKS:
            self._pieces.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _BLOCKS:
            self._pieces.append("\n")
        if not any(name == tag for name, _ in self._open):
            return
        while self._open:  # elements someone forgot to close end here too
            name, hides = self._open.pop()
            self._hidden -= hides
            if name == tag:
                return

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._pieces.append(re.sub(r"\s", " ", data))

    def lines(self) -> Iterator[str]:
        for line in "".join(self._pieces).split("\n"):
            cells = [" ".join(cell.split()) for cell in line.split("\t")]
            text = " | ".join(cell for cell in cells if cell)
            # Amounts in tables have their currency and brackets in cells of their own.
            text = re.sub(r"([$(]) \| ", r"\1", text)
            text = re.sub(r" \| ([)%])", r"\1", text)
            if text and not text.isdigit():  # page numbers
                yield text
