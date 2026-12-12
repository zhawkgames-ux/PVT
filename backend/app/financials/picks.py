"""What the mapping rules are made of: their results, and small helpers they share."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, NamedTuple

from app.financials.facts import Fact

Values = Mapping[str, Fact]


class Note(NamedTuple):
    """Something to know about a number. A ``caution`` means it may not be comparable."""

    level: Literal["info", "caution"]
    text: str


@dataclass(frozen=True, slots=True)
class Pick:
    """The value chosen for a metric: one reported fact, or several added together."""

    facts: tuple[Fact, ...]
    formula: str | None = None  # how the facts combine; None when the figure is reported as is
    notes: tuple[Note, ...] = ()
    others: tuple[Fact, ...] = ()  # related figures in the same report that were left out

    @property
    def value(self) -> int | float:
        return sum(fact.value for fact in self.facts)

    def repeated_in(self, values: Values) -> Pick | None:
        """The same tags read from another period, so that the two can be subtracted."""
        if not all(fact.tag in values for fact in self.facts):
            return None
        return Pick(tuple(values[fact.tag] for fact in self.facts), self.formula, self.notes)


@dataclass(frozen=True, slots=True)
class Missing:
    reason: str


Rule = Callable[[Values], Pick | Missing]


# --------------------------------------------------------------- banks and other financial firms

NET_REVENUE_OF_FINANCIAL_FIRMS = "RevenuesNetOfInterestExpense"
NONINTEREST_INCOME = "NoninterestIncome"

# Interest and dividend income isn't in this list: O'Reilly Automotive tags it too.
_BANK_TAGS = ("InterestExpenseDeposits", NONINTEREST_INCOME, NET_REVENUE_OF_FINANCIAL_FIRMS)
FINANCIAL_FIRM_TAGS = (*_BANK_TAGS, "PremiumsEarnedNet")


def is_bank(values: Values) -> bool:
    """Banks and brokers, recognized by lines that practically only they report."""
    return any(tag in values for tag in _BANK_TAGS)


def is_financial_firm(values: Values) -> bool:
    """Banks, brokers and insurers."""
    return any(tag in values for tag in FINANCIAL_FIRM_TAGS)


# ------------------------------------------------------------------------------ helpers


def first(values: Values, tags: Iterable[str]) -> Fact | None:
    return next((values[tag] for tag in tags if tag in values), None)


def largest(values: Values, tags: Iterable[str]) -> Fact | None:
    return max((values[tag] for tag in tags if tag in values), key=amount, default=None)


def amount(fact: Fact) -> float:
    return fact.value


def all_values(values: Values, tags: Iterable[str]) -> list[int | float]:
    return [values[tag].value for tag in tags if tag in values]


def positive(fact: Fact | None) -> Fact | None:
    return fact if fact is not None and fact.value > 0 else None


def close(a: float, b: float, tolerance: float) -> bool:
    """Equal to within a fraction of the larger amount."""
    return abs(a - b) <= tolerance * max(abs(a), abs(b))
