"""The mapping rule for total debt, the metric that companies tag in the most different ways.

No single tag reaches more than 36% of companies. The rule therefore looks for a complete set of
parts, and most of the code below makes sure that no part is missing or counted twice. Company
names in the comments are cases that shaped it (docs/DATA_MAPPING.md).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from itertools import chain
from typing import NamedTuple

from app.financials.facts import Fact
from app.financials.picks import (
    Missing,
    Note,
    Pick,
    Values,
    amount,
    close,
    first,
    is_financial_firm,
    largest,
    positive,
)

_NONCURRENT_DEBT = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
_CURRENT_MATURITIES = {  # each with the noncurrent tag it belongs to
    "LongTermDebtNoncurrent": "LongTermDebtCurrent",
    "LongTermDebtAndCapitalLeaseObligations": "LongTermDebtAndCapitalLeaseObligationsCurrent",
}
_ALL_LONG_TERM_DEBT = (
    "LongTermDebt",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
)
_ALL_DEBT = ("DebtLongtermAndShorttermCombinedAmount", "DebtAndCapitalLeaseObligations")
_REPAYMENT_TAGS = tuple(  # the table in the debt note, next twelve months first
    f"LongTermDebtMaturitiesRepaymentsOfPrincipal{period}"
    for period in (
        "InNextTwelveMonths",
        "InYearTwo",
        "InYearThree",
        "InYearFour",
        "InYearFive",
        "AfterYearFive",
    )
)


class _DebtLine(NamedTuple):
    """One kind of borrowing, tagged either as a total or as current and long-term parts."""

    total: tuple[str, ...]
    current: tuple[str, ...]
    long_term: tuple[str, ...]


_NOTES = _DebtLine(
    ("NotesPayable", "NotesAndLoansPayable"),
    ("NotesPayableCurrent", "NotesAndLoansPayableCurrent"),
    ("LongTermNotesPayable", "LongTermNotesAndLoans"),
)
_LONG_TERM_KINDS = (
    _DebtLine(("SeniorNotes",), ("SeniorNotesCurrent",), ("SeniorLongTermNotes",)),
    _DebtLine(
        ("ConvertibleNotesPayable", "ConvertibleDebt"),
        ("ConvertibleNotesPayableCurrent", "ConvertibleDebtCurrent"),
        ("ConvertibleLongTermNotesPayable", "ConvertibleDebtNoncurrent"),
    ),
    _DebtLine(
        ("LoansPayable", "LoansPayableToBank"),
        ("LoansPayableCurrent", "LoansPayableToBankCurrent"),
        ("LongTermLoansPayable", "LongTermLoansFromBank"),
    ),
    _DebtLine(("SecuredDebt",), ("SecuredDebtCurrent",), ("SecuredLongTermDebt",)),
    _DebtLine(("UnsecuredDebt",), ("UnsecuredDebtCurrent",), ("UnsecuredLongTermDebt",)),
    _DebtLine(
        ("SubordinatedDebt", "JuniorSubordinatedNotes"),
        ("SubordinatedDebtCurrent",),
        ("SubordinatedLongTermDebt", "JuniorSubordinatedLongTermNotes"),
    ),
)
# Some companies use these tags for the most they could borrow instead of what they borrowed.
_POSSIBLE_LIMITS = (
    _DebtLine(("LineOfCredit",), ("LinesOfCreditCurrent",), ("LongTermLineOfCredit",)),
    _DebtLine(("AdvancesFromFederalHomeLoanBanks",), (), ("FederalHomeLoanBankAdvancesLongTerm",)),
)
_OTHER_DEBT_LINES = (*_LONG_TERM_KINDS, *_POSSIBLE_LIMITS)
_DEBT_LINES = (_NOTES, *_OTHER_DEBT_LINES)


def debt(values: Values) -> Pick | Missing:
    """Borrowings of every maturity: short-term, the current part of long-term, and long-term.

    No single tag reaches more than 36% of companies, so this rule looks for a complete set of
    parts and is careful not to count one twice. Operating leases are never included. Finance
    leases are included only where the company's own debt line contains them.
    """
    filed, values = values, _with_debt_as_positive(values)
    pick = _debt_from_current_and_noncurrent(values) or _debt_from_totals(values)
    if pick is not None:
        pick = _checked_against_lines(values, pick)
    else:
        pick = _debt_from_notes_and_loans(values)
    if pick is None:
        result = _debt_from_separate_lines(values)
        if isinstance(result, Missing):
            return result
        pick = result

    notes = pick.notes
    if any(filed[fact.tag].value < 0 for fact in pick.facts):
        text = (
            "The part due within a year was filed with a minus sign, because the debt note "
            "subtracts it. It's counted as debt here."
        )
        notes = (*notes, Note("info", text))
    if is_financial_firm(values):
        text = (
            "Banks and insurers borrow to fund lending and investments, so their debt isn't "
            "comparable with other companies' debt. Customer deposits aren't included."
        )
        notes = (*notes, Note("info", text))
    return replace(pick, notes=notes)


def _with_debt_as_positive(values: Values) -> Values:
    """Undo the minus signs of debt notes.

    Such a note ends with "less: due within a year (1,819)", and Exelon filed that amount as
    -1,819. It's the maturing part of long-term debt, whichever tag it has. Other negative
    amounts of debt make no sense and are ignored.
    """
    negative = {tag: values[tag] for tag in _DEBT_NAMES if tag in values and values[tag].value < 0}
    result = {tag: fact for tag, fact in values.items() if tag not in negative}
    for tag in ("DebtCurrent", *_CURRENT_MATURITIES.values()):
        if tag in negative and first(result, _CURRENT_MATURITIES.values()) is None:
            fact = negative[tag]
            result["LongTermDebtCurrent"] = replace(fact, value=-fact.value)
    return result


def _checked_against_lines(values: Values, pick: Pick) -> Pick:
    """Compare a total with the kinds of debt in the same report: no part can be larger.

    Essex Property tags only its mortgages as "long-term debt", next to $5.3B of unsecured
    notes. Salesforce once left its convertible notes out.
    """
    total = sum(fact.value for fact in pick.facts)
    kinds = [_of_kind(values, kind) for kind in _DEBT_LINES]
    lines = [fact for kind in kinds for fact in kind]
    larger = [f for f in lines if f.value > 1.1 * total and f not in pick.facts]
    if not larger:
        return pick
    possible_limits = {tag for kind in _POSSIBLE_LIMITS for tag in chain(*kind)}
    if any(f.value > 1.5 * total and f.tag not in possible_limits for f in larger):
        text = (
            "The report's own total covers only a part of its debt, because another debt line is "
            "larger. All lines are added up here, so some debt may be counted twice."
        )
        is_one_kind = any(close(sum(f.value for f in kind), total, 0.005) for kind in kinds)
        own = () if is_one_kind else pick.facts
        return _debt_sum((*own, *lines), Note("caution", text))
    text = (
        "Another debt tag in this report shows a larger amount. It may be the limit of a credit "
        "line, or debt that this total leaves out."
    )
    return Pick(pick.facts, pick.formula, (*pick.notes, Note("caution", text)), tuple(larger))


def _debt_from_current_and_noncurrent(values: Values) -> Pick | None:
    """The usual case: long-term debt, plus everything due within a year."""
    noncurrent = first(values, _NONCURRENT_DEBT)
    if noncurrent is None:
        return None
    borrowings = _short_term_borrowings(values)
    own_tag = _CURRENT_MATURITIES[noncurrent.tag]
    maturities = first(values, (own_tag, *_CURRENT_MATURITIES.values()))

    current = values.get("DebtCurrent")
    if current is not None and borrowings and maturities is not None:
        listed = sum(fact.value for fact in (*borrowings, maturities))
        short_term = borrowings[0]
        unexplained = current.value > 1.10 * (short_term.value + maturities.value)
        if unexplained and not close(current.value, listed, 0.001):
            # Chevron lists $10.9B as due within a year, then moves $9.9B of it to long-term
            # debt because it can refinance that part. The short-term line is what remains.
            return _debt_sum((short_term, noncurrent))
    if current is not None:
        return _debt_sum((current, noncurrent))
    if maturities is not None:
        return _debt_from_three_lines(borrowings, maturities, noncurrent)
    tags = [kind.current for kind in _LONG_TERM_KINDS] + [("NotesAndLoansPayableCurrent",)]
    due = [positive(first(values, current_tags)) for current_tags in tags]
    if any(due):
        # Synaptics: convertible notes of $487M due within a year, on a line of their own.
        return _debt_sum((*borrowings, *due, noncurrent))
    return _debt_without_current_part(values, borrowings, noncurrent)


def _debt_from_three_lines(borrowings: list[Fact], maturities: Fact, noncurrent: Fact) -> Pick:
    """Short-term borrowings + maturing long-term debt + the rest of long-term debt.

    Normally these are three separate lines. At IBM and GE HealthCare the first already contains
    the second, and the only visible sign is that the two amounts are nearly the same. That can
    also happen by chance (Duke Energy, Dominion), so close amounts always get a caution.
    """
    short_term = sum(fact.value for fact in borrowings)
    if not 0.8 * short_term <= maturities.value < short_term:
        return _debt_sum((*borrowings, maturities, noncurrent))
    if maturities.value >= 0.98 * short_term:
        text = (
            "Short-term borrowings and maturing long-term debt are almost the same amount, so "
            "the first is taken to include the second. If not, total debt is higher by that "
            "amount."
        )
        pick = _debt_sum((*borrowings, noncurrent), Note("caution", text))
        return Pick(pick.facts, pick.formula, pick.notes, others=(maturities,))
    text = (
        "Short-term borrowings and maturing long-term debt are close in size. They're counted as "
        "two separate lines, but the first may include the second."
    )
    return _debt_sum((*borrowings, maturities, noncurrent), Note("caution", text))


def _debt_without_current_part(values: Values, borrowings: list[Fact], noncurrent: Fact) -> Pick:
    """Long-term debt is reported, but no line says how much is due within a year."""
    known = (*borrowings, noncurrent)
    subtotal = sum(fact.value for fact in known)
    everything = first(values, _ALL_LONG_TERM_DEBT)
    if everything is not None and close(everything.value, subtotal, 0.005):
        return _debt_sum(known)  # nothing is missing
    if everything is not None and everything.value > subtotal:
        if everything.value <= 1.10 * subtotal:
            return _debt_sum((everything,))  # covers the missing part as well (Targa Resources)
        text = (
            "Another tag in this report shows much more long-term debt. It may include future "
            "interest (Netflix did this), or debt due within a year that has no line of its own."
        )
        pick = _debt_sum(known, Note("caution", text))
        return Pick(pick.facts, pick.formula, pick.notes, others=(everything,))

    due = values.get(_REPAYMENT_TAGS[0])
    if due is None:
        text = (
            "This report has no standard line for long-term debt due within a year. If there is "
            "any, it isn't included."
        )
        return _debt_sum(known, Note("info", text))
    if not due.value or any(close(due.value, fact.value, 0.02) for fact in borrowings):
        return _debt_sum(known)
    on_top = _comes_on_top(values, noncurrent, due)
    if on_top:
        text = "The part due within a year comes from the repayment table in the debt note."
        return _debt_sum((*borrowings, due, noncurrent), Note("info", text))
    if on_top is None:
        text = (
            "The debt note shows repayments due within a year, but no balance sheet line under "
            "a standard tag. Total debt may be higher by that amount."
        )
        pick = _debt_sum(known, Note("caution", text))
        return Pick(pick.facts, pick.formula, pick.notes, others=(due,))
    return _debt_sum(known)


def _comes_on_top(values: Values, long_term: Fact, due: Fact) -> bool | None:
    """Whether debt due within a year is missing from the long-term figure.

    The debt note lists repayments year by year. If they add up to the long-term figure, that
    figure already contains the part due first. If they add up to more, by that same part, it
    doesn't. Returns None when there's no such table or it describes something else.
    """
    table = [values[tag].value for tag in _REPAYMENT_TAGS if tag in values]
    if len(table) < 4:
        return None
    total = sum(table)
    inside = abs(total - long_term.value)
    on_top = abs(total - long_term.value - due.value)
    return None if min(inside, on_top) > 0.03 * total else on_top < inside


def _debt_from_totals(values: Values) -> Pick | None:
    """No noncurrent line, but a tag that covers long-term debt as a whole."""
    everything = first(values, _ALL_DEBT)
    if everything is not None:
        return Pick((everything,))
    long_term = first(values, _ALL_LONG_TERM_DEBT)
    if long_term is None:
        return None
    current = positive(values.get("DebtCurrent"))
    borrowings = [current] if current is not None else _short_term_borrowings(values)
    same_amount = len(borrowings) == 1 and close(borrowings[0].value, long_term.value, 0.005)
    if same_amount and not is_financial_firm(values):
        return _debt_sum(borrowings)  # one loan, all of it due within a year (Ubiquiti)
    if current is not None:
        # Beside "current debt", the long-term tag holds the rest (Tesla, Xerox).
        return _debt_sum((current, long_term))
    lines = _lines_inside_total(values, long_term, borrowings)
    if lines:
        return _debt_sum(lines)
    maturities = first(values, _CURRENT_MATURITIES.values())
    if maturities is None or maturities.value <= 0.005 * long_term.value:
        return _debt_sum((*borrowings, long_term))
    on_top = _comes_on_top(values, long_term, maturities)
    if on_top:
        return _debt_sum((*borrowings, maturities, long_term))
    pick = _debt_sum((*borrowings, long_term))
    if on_top is None:
        text = (
            "Assumes that long-term debt includes the part due within a year, as it does at "
            "most companies."
        )
        return Pick(pick.facts, pick.formula, (Note("info", text),), others=(maturities,))
    return pick


def _lines_inside_total(values: Values, total: Fact, borrowings: list[Fact]) -> list[Fact]:
    """Every line of debt, if they only add up to "long-term debt" with short-term ones included.

    That tag matches Vivmark Residential's notes, mortgages and commercial paper together, so
    adding commercial paper to it would count it twice. Banks use it for long-term debt only.
    """
    rest = [f for kind in _DEBT_LINES for f in _of_kind(values, kind) if f not in borrowings]
    if not rest or not borrowings or is_financial_firm(values):
        return []
    maturities = largest(values, _CURRENT_MATURITIES.values())
    listed = sum(fact.value for fact in rest)
    listed_and_maturities = listed + (maturities.value if maturities is not None else 0)
    if any(close(x, total.value, 0.02) for x in (listed, listed_and_maturities)):
        return []  # complete without short-term borrowings (Conagra)
    everything = [*borrowings, *rest]
    matches = close(sum(fact.value for fact in everything), total.value, 0.02)
    return everything if matches else []


def _debt_from_notes_and_loans(values: Values) -> Pick | None:
    """A line for notes and loans of every kind (Oracle, Howard Hughes).

    Other debt tags in such a report describe parts of that line. Oracle's senior notes of
    $42.7B, from a footnote, are already inside the $124.7B on its balance sheet.
    """
    # Some reports tag a part of the current line or of the total as well, hence "largest".
    current = largest(values, ("DebtCurrent", *_NOTES.current, *_CURRENT_MATURITIES.values()))
    long_term = values.get("LongTermNotesAndLoans")
    if current is not None and long_term is not None:
        line = [current, long_term]
    elif "NotesAndLoansPayable" in values:
        line = [fact for fact in (largest(values, _NOTES.total),) if fact is not None]
    else:
        return None
    others = [fact for kind in _OTHER_DEBT_LINES for fact in _of_kind(values, kind) if fact.value]
    if sum(fact.value for fact in others) > 1.02 * sum(fact.value for fact in line):
        return None  # too much to be a part of it
    facts = line
    if line[0].tag != "DebtCurrent":  # that one contains all short-term borrowings
        facts = [*_short_term_borrowings(values, only_clear_cases=True), *line]
    if not others:
        return _debt_sum(facts)
    text = (
        "Taken from the line for notes and loans of every kind. The other debt tags in this "
        "report are assumed to be part of it."
    )
    pick = _debt_sum(facts, Note("caution", text))
    return Pick(pick.facts, pick.formula, pick.notes, others=tuple(others))


def _of_kind(values: Values, kind: _DebtLine) -> list[Fact]:
    """What a report says about one kind of borrowing: its two parts, or else its total."""
    current = first(values, kind.current)
    rest = first(values, kind.long_term)
    if rest is None:
        total = first(values, kind.total)
        return [fact for fact in (total or current,) if fact is not None]
    return [current, rest] if current is not None else [rest]


def _debt_from_separate_lines(values: Values) -> Pick | Missing:
    """Add up the kinds of borrowing the company lists, such as notes, loans and credit lines."""
    found: list[Fact] = list(_short_term_borrowings(values, only_clear_cases=True))
    has_long_term = False
    for kind in _DEBT_LINES:
        found += _of_kind(values, kind)
        has_long_term = has_long_term or first(values, kind.long_term + kind.total) is not None

    current_total = first(values, ("DebtCurrent", *_CURRENT_MATURITIES.values()))
    counted = current_total is None or any(
        close(fact.value, current_total.value, 0.001) for fact in found
    )
    if current_total is not None and current_total.value and not counted:
        # Deere: its long-term debt sits under a company-specific tag.
        return Missing(
            "Only debt due within a year was found. Long-term debt seems to use a "
            "company-specific tag, which the SEC's data leaves out."
        )
    if not found:
        # Ford and Berkshire Hathaway report debt per division only. The SEC's file has no trace
        # of it, so "no debt tag" must never be read as "no debt".
        return Missing(
            "No standard debt tag in this report. The company may have no debt, or may report "
            "it only per division or under its own tags, which the SEC's data leaves out."
        )
    if has_long_term:
        text = "Added up from separate debt lines, because the report tags no total."
    else:
        text = "Only short-term borrowings were found in this report."
    return _debt_sum(found, Note("caution", text))


def _short_term_borrowings(values: Values, *, only_clear_cases: bool = False) -> list[Fact]:
    """Borrowings that were short-term from the start, unlike maturing long-term debt.

    Notes and credit lines due within a year can be either, so ``only_clear_cases`` skips them.
    """
    total = values.get("ShortTermBorrowings")
    parts = [values[t] for t in ("CommercialPaper", "OtherShortTermBorrowings") if t in values]
    if len(parts) == 2 and is_financial_firm(values):
        # At banks "other" already contains commercial paper (Bank of America, Schwab).
        parts = [max(parts, key=amount)]
    if total is not None:
        # Honeywell, NextEra: commercial paper is a line of its own, beside this "total". A round
        # amount is left out, because it can be the limit of a program (National Fuel Gas).
        parts = [
            fact
            for fact in parts
            if fact.value > 1.02 * total.value and fact.value % 100_000_000 != 0
        ]
        other_contains_total = [fact.tag for fact in parts] == ["OtherShortTermBorrowings"]
        if other_contains_total and is_financial_firm(values):
            return parts  # CVB Financial
        if parts or total.value or only_clear_cases:
            return [total, *parts]
    elif parts or only_clear_cases:
        return parts
    other = first(
        values,
        (
            "NotesPayableCurrent",
            "LinesOfCreditCurrent",
            "ShortTermBankLoansAndNotesPayable",
        ),
    )
    return [fact for fact in (other or total,) if fact is not None]


def _debt_sum(parts: Iterable[Fact | None], *notes: Note) -> Pick:
    """Add the parts up. Identical amounts are one borrowing tagged twice (IBM, AMD)."""
    unique: list[Fact] = []
    for part in parts:
        if part is not None and not any(close(part.value, u.value, 0.0001) for u in unique):
            unique.append(part)
    nonzero = tuple(part for part in unique if part.value) or tuple(unique[:1])
    formula = " + ".join(_DEBT_NAMES.get(part.tag, part.tag) for part in nonzero)
    return Pick(nonzero, formula if len(nonzero) > 1 else None, notes)


_DEBT_NAMES = {
    "ShortTermBorrowings": "Short-term borrowings",
    "CommercialPaper": "Commercial paper",
    "OtherShortTermBorrowings": "Other short-term borrowings",
    "ShortTermBankLoansAndNotesPayable": "Short-term bank loans and notes",
    "DebtCurrent": "Debt due within a year",
    "LongTermDebtCurrent": "Current part of long-term debt",
    "LongTermDebtAndCapitalLeaseObligationsCurrent": "Current part of long-term debt",
    "LongTermDebtNoncurrent": "Long-term debt",
    "LongTermDebtAndCapitalLeaseObligations": "Long-term debt",
    "LongTermDebt": "Long-term debt",
    "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths": "Due within a year",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities": "Long-term debt",
    "NotesPayable": "Notes payable",
    "NotesAndLoansPayable": "Notes and loans payable",
    "NotesPayableCurrent": "Notes payable within a year",
    "NotesAndLoansPayableCurrent": "Notes and loans payable within a year",
    "LongTermNotesPayable": "Long-term notes payable",
    "LongTermNotesAndLoans": "Long-term notes and loans",
    "SeniorNotes": "Senior notes",
    "SeniorNotesCurrent": "Senior notes due within a year",
    "SeniorLongTermNotes": "Long-term senior notes",
    "ConvertibleNotesPayable": "Convertible notes",
    "ConvertibleDebt": "Convertible debt",
    "ConvertibleNotesPayableCurrent": "Convertible notes due within a year",
    "ConvertibleDebtCurrent": "Convertible debt due within a year",
    "ConvertibleLongTermNotesPayable": "Long-term convertible notes",
    "ConvertibleDebtNoncurrent": "Long-term convertible debt",
    "LoansPayable": "Loans",
    "LoansPayableToBank": "Bank loans",
    "LoansPayableCurrent": "Loans due within a year",
    "LoansPayableToBankCurrent": "Bank loans due within a year",
    "LongTermLoansPayable": "Long-term loans",
    "LongTermLoansFromBank": "Long-term bank loans",
    "LineOfCredit": "Credit lines",
    "LinesOfCreditCurrent": "Credit lines due within a year",
    "LongTermLineOfCredit": "Long-term credit lines",
    "SecuredDebt": "Secured debt",
    "SecuredDebtCurrent": "Secured debt due within a year",
    "SecuredLongTermDebt": "Long-term secured debt",
    "UnsecuredDebt": "Unsecured debt",
    "UnsecuredDebtCurrent": "Unsecured debt due within a year",
    "UnsecuredLongTermDebt": "Long-term unsecured debt",
    "SubordinatedDebt": "Subordinated debt",
    "JuniorSubordinatedNotes": "Junior subordinated notes",
    "SubordinatedDebtCurrent": "Subordinated debt due within a year",
    "SubordinatedLongTermDebt": "Long-term subordinated debt",
    "JuniorSubordinatedLongTermNotes": "Long-term junior subordinated notes",
    "AdvancesFromFederalHomeLoanBanks": "Federal Home Loan Bank advances",
    "FederalHomeLoanBankAdvancesLongTerm": "Long-term Federal Home Loan Bank advances",
}


DEBT_TAGS = frozenset(
    {
        *_DEBT_NAMES,
        *_ALL_DEBT,
        *_REPAYMENT_TAGS,
        *(tag for kind in _DEBT_LINES for tag in chain(*kind)),
    }
)
