"""Balance sheet items and share counts that a valuation needs on top of the standard metrics.

They're read from the latest report only. The rules follow the same principle as rules.py: a Pick
with its evidence, or Missing with a reason. Some items are different in one way: most companies
have no preferred stock, for example, and then simply don't tag it. ``NoneReported`` says so,
and the valuation then counts the item as zero and tells the reader why.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.financials.facts import Fact
from app.financials.picks import Missing, Note, Pick, Values, close, first, positive


@dataclass(frozen=True, slots=True)
class NoneReported:
    """The report has no such line, which normally means that the company has none."""

    reason: str


# -------------------------------------------------------------------------- investments

_SHORT_TERM_INVESTMENT_TAGS = (
    "MarketableSecuritiesCurrent",
    "ShortTermInvestments",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent",
    "AvailableForSaleSecuritiesCurrent",
    "DebtSecuritiesCurrent",
    "OtherShortTermInvestments",
)
_CASH_AND_SHORT_TERM = "CashCashEquivalentsAndShortTermInvestments"
_CASH = "CashAndCashEquivalentsAtCarryingValue"
_LONG_TERM_SECURITIES_TAGS = (
    "MarketableSecuritiesNoncurrent",
    "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestNoncurrent",
    "AvailableForSaleSecuritiesNoncurrent",
    "DebtSecuritiesNoncurrent",
)
_LONG_TERM_INVESTMENTS = "LongTermInvestments"
_STAKES = "EquityMethodInvestments"
_UNLISTED_STAKES = "EquitySecuritiesWithoutReadilyDeterminableFairValueAmount"


def investments(values: Values) -> Pick | NoneReported:
    """Securities and stakes in other companies, which operating income doesn't contain."""
    parts = [fact for fact in (_short_term(values), *_long_term(values)) if fact is not None]
    if not parts:
        return NoneReported("The latest report tags no investments besides cash.")
    notes: tuple[Note, ...] = ()
    if any(fact.tag in (_STAKES, _UNLISTED_STAKES, _LONG_TERM_INVESTMENTS) for fact in parts):
        text = (
            "Includes stakes in other companies at the amount in the balance sheet. If the company "
            "counts their profit in its operating income, take them out, or they count twice."
        )
        notes = (Note("info", text),)
    formula = "Investments of different kinds, added" if len(parts) > 1 else None
    return Pick(tuple(parts), formula, notes)


def _short_term(values: Values) -> Fact | None:
    return positive(first(values, _SHORT_TERM_INVESTMENT_TAGS))


def _long_term(values: Values) -> tuple[Fact, ...]:
    """The total, or securities + stakes when those are larger or there is no total."""
    total = positive(values.get(_LONG_TERM_INVESTMENTS))
    securities = positive(first(values, _LONG_TERM_SECURITIES_TAGS))
    stakes = positive(values.get(_STAKES))
    unlisted = positive(values.get(_UNLISTED_STAKES))  # $144B at Amazon
    separate = tuple(fact for fact in (securities, stakes, unlisted) if fact is not None)
    if total is not None and total.value >= sum(fact.value for fact in separate):
        return (total,)
    return separate


def cash_total_with_investments(values: Values) -> tuple[Fact, Fact] | None:
    """Cash with short-term investments, and cash alone, where only the sum shows investments."""
    total, only_cash = values.get(_CASH_AND_SHORT_TERM), values.get(_CASH)
    if total is None or only_cash is None or _short_term(values) or _long_term(values):
        return None
    return (total, only_cash) if total.value > 1.001 * only_cash.value else None


# ------------------------------------------------------------------- claims of others

_PREFERRED_TAGS = ("PreferredStockValueOutstanding", "PreferredStockValue")
_REDEEMABLE_PREFERRED = "TemporaryEquityCarryingAmountAttributableToParent"
_OUTSIDE_OWNERS = "MinorityInterest"
_REDEEMABLE_OUTSIDE_OWNERS = "RedeemableNoncontrollingInterestEquityCarryingAmount"
_AT_BOOK_VALUE = Note(
    "info", "The amount in the balance sheet. What it would cost to buy it out can be higher."
)


def preferred_stock(values: Values) -> Pick | NoneReported:
    ordinary = positive(first(values, _PREFERRED_TAGS))
    redeemable = positive(values.get(_REDEEMABLE_PREFERRED))
    parts = tuple(fact for fact in (ordinary, redeemable) if fact is not None)
    if not parts:
        return NoneReported("The latest report shows no preferred stock.")
    if len(parts) == 2 and close(parts[0].value, parts[1].value, 0.001):
        parts = parts[:1]  # the same stock under two tags
    formula = "Preferred + redeemable preferred stock" if len(parts) > 1 else None
    return Pick(parts, formula, (_AT_BOOK_VALUE,))


def preferred_in_equity(values: Values) -> float:
    """Preferred stock inside shareholders' equity. Redeemable stock is reported outside of it."""
    ordinary = positive(first(values, _PREFERRED_TAGS))
    redeemable = positive(values.get(_REDEEMABLE_PREFERRED))
    if ordinary is None or (redeemable and close(ordinary.value, redeemable.value, 0.001)):
        return 0
    return ordinary.value


def outside_owners(values: Values) -> Pick | NoneReported:
    """Non-controlling interests: the part of subsidiaries that belongs to someone else."""
    tags = (_OUTSIDE_OWNERS, _REDEEMABLE_OUTSIDE_OWNERS)
    parts = tuple(values[tag] for tag in tags if tag in values and values[tag].value)
    if not parts:
        return NoneReported("The latest report shows no outside owners of subsidiaries.")
    formula = "Ordinary + redeemable interests of outside owners" if len(parts) > 1 else None
    return Pick(parts, formula, (_AT_BOOK_VALUE,))


# ------------------------------------------------------------------------------ shares

_DILUTED_TAGS = (
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
)


_FEWEST_SHARES = 100_000
_WRONG_SCALE = "The diluted share count in the latest report has the wrong scale."


def diluted_shares(values: Values, outstanding: float | None) -> Pick | Missing:
    """Shares including those that options and convertible bonds would add.

    It's the average over the latest reported period, the number behind diluted earnings per share.
    """
    fact = positive(first(values, _DILUTED_TAGS))
    if fact is None:
        return Missing("The latest report has no diluted share count.")
    if fact.value < _FEWEST_SHARES:  # EHang files this number in thousands
        return Missing(_WRONG_SCALE)
    if outstanding is None:
        return Pick((fact,))
    ratio = fact.value / outstanding
    if not 1 / 30 < ratio < 30:  # McDonald's files this number in millions
        return Missing(_WRONG_SCALE)
    if 0.85 < ratio < 1.15:
        return Pick((fact,))
    text = (
        f"The report counts {outstanding / 1e6:,.1f} million shares outstanding at the end of the "
        "period, which is clearly different. Reasons can be several share classes, a recent "
        "offering or a large buyback. Check which count fits."
    )
    return Pick((fact,), notes=(Note("caution", text),))


# --------------------------------------------------------------------- working capital

_RECEIVABLE_TAGS = (
    "AccountsReceivableNetCurrent",
    "ReceivablesNetCurrent",
    "AccountsAndOtherReceivablesNetCurrent",
    "AccountsNotesAndLoansReceivableNetCurrent",
    "AccountsReceivableNet",
)
_INVENTORY_TAGS = (
    "InventoryNet",
    "InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings",
    "InventoryFinishedGoods",
)
_PAYABLE_TAGS = (
    "AccountsPayableCurrent",
    "AccountsPayableTradeCurrent",
    "AccountsPayableCurrentAndNoncurrent",
    "AccountsPayableAndAccruedLiabilitiesCurrent",
)


def trade_working_capital(values: Values) -> float | None:
    """Receivables + inventory - payables, or None when the report lacks one of the main two."""
    receivables, payables = first(values, _RECEIVABLE_TAGS), first(values, _PAYABLE_TAGS)
    if receivables is None or payables is None:
        return None
    inventory = first(values, _INVENTORY_TAGS)  # service companies have none
    return receivables.value + (inventory.value if inventory else 0) - payables.value


VALUATION_TAGS = frozenset(
    {
        *_SHORT_TERM_INVESTMENT_TAGS,
        _CASH_AND_SHORT_TERM,
        _CASH,
        *_LONG_TERM_SECURITIES_TAGS,
        _LONG_TERM_INVESTMENTS,
        _STAKES,
        _UNLISTED_STAKES,
        *_PREFERRED_TAGS,
        _REDEEMABLE_PREFERRED,
        _OUTSIDE_OWNERS,
        _REDEEMABLE_OUTSIDE_OWNERS,
        *_DILUTED_TAGS,
        *_RECEIVABLE_TAGS,
        *_INVENTORY_TAGS,
        *_PAYABLE_TAGS,
    }
)
