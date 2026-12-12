"""Check every claim of the language model against the sources before anyone sees it.

A claim is kept only if
* it has at least one source: a figure, or a quote from a text;
* every figure it refers to exists;
* every quote is in one of the texts, word for word;
* every number it spells out itself is in its quotes, or is the period of a figure it uses.

This catches invented figures, quotes and sources. It can't tell whether a claim is a fair reading
of a correct quote. That's why the page shows the quotes next to the claims.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from app.research.facts import Fact

SHORTEST_QUOTE = 20  # characters. A few words prove nothing
LONGEST_QUOTE = 600

Reason = Literal["no_source", "unknown_figure", "quote_not_found", "unsupported_number"]

_PLACEHOLDER = re.compile(r"\{(F\d+)\}")
_NUMBER = re.compile(
    r"(?<![\w.])\$?(\d[\d,]*(?:\.\d+)?)\s*(%|percent\b|thousand\b|million\b|billion\b|trillion\b)?"
)
_SPELLED_OUT = re.compile(
    r"\b(doubl\w+|tripl\w+|quadrupl\w+|halv\w+|half|twice|thrice|(?:two|three|four|five|ten)fold"
    r"|(?:two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|sixty|seventy"
    r"|eighty|ninety|hundred)\s+(?:percent|thousand|million|billion|trillion))\b"
)
_SAME = str.maketrans(  # curly quotes, dashes and the non-breaking hyphen
    {0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2011: "-", 0x2013: "-", 0x2014: "-"}
)


@dataclass(frozen=True, slots=True)
class DraftClaim:
    """As the language model wrote it."""

    text: str  # with placeholders: "Revenue rose to {F3}."
    quotes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Quote:
    text: str
    section: str  # id of the text it was found in


@dataclass(frozen=True, slots=True)
class CheckedClaim:
    parts: tuple[str | Fact, ...]  # text, and figures from the database
    quotes: tuple[Quote, ...]


class SourceTexts:
    """Texts that can be quoted, prepared for searching."""

    def __init__(self, texts: Mapping[str, Sequence[str]]) -> None:
        self._texts = {name: _plain(" ".join(lines)) for name, lines in texts.items()}

    def find(self, quote: str) -> Quote | None:
        needle = _plain(quote)
        if not SHORTEST_QUOTE <= len(needle) <= LONGEST_QUOTE:
            return None
        for name, text in self._texts.items():
            if needle in text:
                return Quote(quote.strip(), name)
        return None


def check_claim(
    claim: DraftClaim, facts: Mapping[str, Fact], texts: SourceTexts
) -> CheckedClaim | Reason:
    """The claim with its sources, or the reason why it can't be shown."""
    ids = _PLACEHOLDER.findall(claim.text)
    own_words = _PLACEHOLDER.sub(" ", claim.text)
    is_malformed = "{" in own_words or "}" in own_words
    if is_malformed or any(fact_id not in facts for fact_id in ids):
        return "unknown_figure"
    quotes = [texts.find(quote) for quote in claim.quotes]
    found = tuple(quote for quote in quotes if quote is not None)
    if len(found) < len(quotes):
        return "quote_not_found"
    if not ids and not found:
        return "no_source"
    supported = [quote.text for quote in found]
    supported += [facts[fact_id].period for fact_id in ids]
    if not _numbers([own_words]) <= _numbers(supported):
        return "unsupported_number"
    return CheckedClaim(tuple(_split(claim.text, facts)), found)


def _split(text: str, facts: Mapping[str, Fact]) -> Iterable[str | Fact]:
    for index, piece in enumerate(_PLACEHOLDER.split(text.strip())):
        if index % 2:
            yield facts[piece]
        elif piece:
            yield piece


def _numbers(texts: Iterable[str]) -> set[str]:
    """Numbers with their scale: "$6.7 billion" is "6.7 billion", and not "6.7" or "6.7%"."""
    found = set()
    for text in texts:
        plain = _plain(text).replace(")%", "%").replace(") %", "%")
        # The name of the form isn't a figure, and "FY2025" means 2025.
        plain = re.sub(r"\b10-k\b|\bfy(?=\d)|\bq(?=[1-4]\b)", "", plain)
        for number, scale in _NUMBER.findall(plain):
            value = number.replace(",", "")
            if "." in value:
                value = value.rstrip("0").rstrip(".")
            found.add(f"{value} {'%' if scale == 'percent' else scale}".strip())
        found.update(_SPELLED_OUT.findall(plain))
    return found


def _plain(text: str) -> str:
    """The same words, whatever the typography. Table cells are separated by a space."""
    text = unicodedata.normalize("NFKC", text).translate(_SAME).lower()
    return " ".join(text.replace("|", " ").split())
