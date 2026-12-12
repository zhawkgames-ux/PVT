"""The mapping: which SEC tags stand for which standard metric.

Companies choose their tags from thousands of options, so every metric has a small rule instead
of a single tag. A rule looks at the tags of ONE report for ONE period and returns either

* a ``Pick``: the fact or facts that make up the value, plus notes on how to read it, or
* ``Missing``: a plain-language reason. A missing number is never replaced by zero.

The rules rest on two measurements (docs/DATA_MAPPING.md): how often 5,156 companies used each
tag in 2025, and how the rules' answers compare with the statements in real annual reports.
Company names in the comments are cases that shaped a rule. The rule for debt is in debt.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.financials.debt import DEBT_TAGS, debt
from app.financials.facts import Fact
from app.financials.picks import (
    FINANCIAL_FIRM_TAGS,
    NET_REVENUE_OF_FINANCIAL_FIRMS,
    NONINTEREST_INCOME,
    Missing,
    Note,
    Pick,
    Rule,
    Values,
    all_values,
    amount,
    close,
    first,
    is_financial_firm,
    positive,
)

# ---------------------------------------------------------------------------- revenue

_CONTRACT_REVENUE_TAGS = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
_RENTAL_INCOME = "OperatingLeaseLeaseIncome"
_NET_INTEREST_INCOME = "InterestIncomeExpenseNet"

# Totals, in order of preference.
REVENUE_TAGS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",  # since 2018
    "SalesRevenueNet",  # until 2018
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "RegulatedAndUnregulatedOperatingRevenue",  # utilities
)
# Totals for some companies and parts for others. They count only when no total is tagged, or when
# they're larger than what is tagged as the total.
REVENUE_LAST_RESORT_TAGS = (
    "SalesRevenueGoodsNet",
    "SalesRevenueServicesNet",
    "RegulatedOperatingRevenue",
    "RealEstateRevenueNet",
    _RENTAL_INCOME,
    "GrossInvestmentIncomeOperating",
    "FoodAndBeverageRevenue",
    "HealthCareOrganizationRevenue",
    "OilAndGasRevenue",
)

_COST_OF_SALES_TAGS = ("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
_PRETAX_INCOME_TAGS = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
)
# Lines of the income statement that add up to revenue, strongest evidence first.
_INCOME_STATEMENT_SUMS = (
    (("OperatingIncomeLoss",), ("CostsAndExpenses", "OperatingExpenses")),
    (_PRETAX_INCOME_TAGS, ("BenefitsLossesAndExpenses", "CostsAndExpenses")),
    (("GrossProfit",), _COST_OF_SALES_TAGS),
)


def revenue(values: Values) -> Pick | Missing:
    """Total revenue.

    Two thirds of large companies tag several revenue figures. When those differ, the income
    statement decides: only the true total satisfies "operating income + all costs = revenue".
    """
    net_revenue = values.get(NET_REVENUE_OF_FINANCIAL_FIRMS)
    if net_revenue is not None:
        return Pick((net_revenue,))
    interest, other_income = values.get(_NET_INTEREST_INCOME), values.get(NONINTEREST_INCOME)
    if interest is not None and other_income is not None:
        return _bank_revenue(values, interest, other_income)

    candidates = [values[tag] for tag in REVENUE_TAGS if tag in values]
    if not candidates:
        return _last_resort_revenue(values)
    largest = max(candidates, key=amount)
    rent = values.get(_RENTAL_INCOME)
    if rent is not None and rent.value > largest.value and largest.tag in _CONTRACT_REVENUE_TAGS:
        # Contract revenue never contains rent. At Camden Property Trust it's 1% of the total.
        return Pick((rent, largest), "Rental income + revenue from customers")
    # A part can't be larger than the whole, so these must be totals (Hasbro's 2014 quarters).
    parts = [values[tag] for tag in REVENUE_LAST_RESORT_TAGS if tag in values]
    candidates += [fact for fact in parts if fact.value > 1.005 * largest.value]
    preferred = candidates[0]
    rivals = tuple(fact for fact in candidates if not close(fact.value, preferred.value, 0.005))
    if not rivals:
        return Pick((preferred,))

    chosen = _settled_by_income_statement(values, candidates)
    notes: tuple[Note, ...] = ()
    if chosen is None:
        # The larger one is normally the total and the smaller a part of it. "Revenues" keeps
        # priority within 2%: at utilities it can be slightly below contract revenue (PPL).
        largest = max(candidates, key=amount)  # now with the parts above
        has_total_tag = preferred.tag == "Revenues"
        small_gap = close(preferred.value, largest.value, 0.02)
        chosen = preferred if has_total_tag and small_gap else largest
        if has_total_tag and not small_gap and chosen is not preferred:
            notes = (
                Note(
                    "caution",
                    "This report tags two revenue totals and its other lines don't show which "
                    "is complete. The larger one is used.",
                ),
            )
    others = tuple(f for f in candidates if not close(f.value, chosen.value, 0.005))
    return Pick((chosen,), notes=notes, others=others)


def _bank_revenue(values: Values, interest: Fact, other_income: Fact) -> Pick:
    """Banks: revenue after interest expense, the figure banks themselves call net revenue."""
    total = interest.value + other_income.value
    for tag in REVENUE_TAGS:
        if tag in values and close(values[tag].value, total, 0.02):
            return Pick((values[tag],))
    return Pick((interest, other_income), "Net interest income + noninterest income")


def _last_resort_revenue(values: Values) -> Pick | Missing:
    goods, services = values.get("SalesRevenueGoodsNet"), values.get("SalesRevenueServicesNet")
    if goods is not None and services is not None:
        return Pick((goods, services), "Sales of goods + sales of services")
    found = [values[tag] for tag in REVENUE_LAST_RESORT_TAGS if tag in values]
    if found:
        return Pick((max(found, key=amount),))
    return Missing(
        "No standard revenue tag in this report. The company may have no revenue, or may use "
        "its own tag, which the SEC's data leaves out."
    )


def _settled_by_income_statement(values: Values, candidates: list[Fact]) -> Fact | None:
    """The candidate that equals profit plus costs.

    If none matches exactly, operating income plus costs may also come close, provided the
    others are much further off: gains on sales can sit between the lines (NextEra Energy).
    Pre-tax income can't be used that way, because it contains investment gains (Berkshire).
    """
    sums = [
        (profit.tag, profit.value + values[cost_tag].value)
        for profit_tags, cost_tags in _INCOME_STATEMENT_SUMS
        if (profit := first(values, profit_tags)) is not None
        for cost_tag in cost_tags
        if cost_tag in values
    ]
    for _, total in sums:
        best = min(candidates, key=lambda fact: abs(fact.value - total))
        if best.value and close(best.value, total, 0.001):
            return best
    for profit_tag, total in sums:
        if profit_tag != "OperatingIncomeLoss":
            continue
        best = min(candidates, key=lambda fact: abs(fact.value - total))
        rivals = [fact for fact in candidates if not close(fact.value, best.value, 0.005)]
        runner_up = min((abs(fact.value - total) for fact in rivals), default=0)
        if close(best.value, total, 0.03) and runner_up > 2 * abs(best.value - total):
            return best
    return None


# ------------------------------------------------------------- operating and net income


_INTEREST_TAGS = (
    "InterestExpense",
    "InterestExpenseNonoperating",
    "InterestExpenseDebt",
    "InterestExpenseOperating",
    "InterestAndDebtExpense",
    "InterestIncomeExpenseNonoperatingNet",
    _NET_INTEREST_INCOME,
    "InterestPaidNet",
    "InterestPaid",
)
_INTEREST_EXPENSE_TAGS = (
    "InterestExpense",
    "InterestExpenseDebt",
    "InterestExpenseNonoperating",
    "InterestAndDebtExpense",
    "InterestPaidNet",
    "InterestPaid",
)
_DEBT_REPAID_TAGS = (
    "RepaymentsOfDebt",
    "RepaymentsOfDebtAndCapitalLeaseObligations",
    "RepaymentsOfLongTermDebt",
    "RepaymentsOfLongTermDebtAndCapitalSecurities",
    "RepaymentsOfSeniorDebt",
    "RepaymentsOfSecuredDebt",
    "RepaymentsOfConvertibleDebt",
    "RepaymentsOfNotesPayable",
    "RepaymentsOfBankDebt",
    "RepaymentsOfLinesOfCredit",
    "RepaymentsOfOtherDebt",
)
_NONOPERATING_INCOME = "NonoperatingIncomeExpense"


def operating_income(values: Values) -> Pick | Missing:
    """Operating income, only as reported.

    We tested pre-tax income plus interest expense as a stand-in. It missed the reported figure
    by more than 24% at one company in four, so a missing value stays missing.
    """
    fact = values.get("OperatingIncomeLoss")
    if fact is not None:
        if not _may_be_segment_total(values, fact):
            return Pick((fact,))
        text = (
            "Higher than the rest of the income statement explains. It may be the total of the "
            "company's business segments, before costs they share."
        )
        return Pick((fact,), notes=(Note("caution", text),))
    if is_financial_firm(values):
        return Missing(
            "Banks and insurers don't report operating income, because interest and claims are "
            "part of their main business."
        )
    return Missing("This report has no operating income line.")


def _may_be_segment_total(values: Values, operating: Fact) -> bool:
    """Whether the figure looks like a sum over segments (Disney, Honeywell, MetLife).

    Such a total leaves out shared costs, so it's higher than pre-tax income plus interest. The
    same gap can have other causes: in real reports this test was right about half the time.
    That's enough for a warning, but not for removing the figure.
    """
    pretax = first(values, _PRETAX_INCOME_TAGS)
    if pretax is None or _income_statement_confirms(values, operating, pretax):
        return False
    interest = max((abs(values[tag].value) for tag in _INTEREST_TAGS if tag in values), default=0)
    unexplained = operating.value - pretax.value - interest
    size = abs(operating.value)
    if unexplained > 0.10 * size:
        return True
    total_costs = first(values, ("CostsAndExpenses", "BenefitsLossesAndExpenses"))
    sales = [values[tag].value for tag in REVENUE_TAGS if tag in values]
    if total_costs is None or not sales:
        return False
    shortfall = operating.value - (max(sales) - total_costs.value)
    return unexplained > 0.03 * size and shortfall > 0.03 * size


def _income_statement_confirms(values: Values, operating: Fact, pretax: Fact) -> bool:
    """True when other lines of the income statement lead to exactly this figure."""
    other = values.get(_NONOPERATING_INCOME)
    if other is not None and close(operating.value + other.value, pretax.value, 0.005):
        return True
    cost_of_sales = first(values, _COST_OF_SALES_TAGS)
    sales = [values[tag].value for tag in REVENUE_TAGS if tag in values]
    after_cost_of_sales = [amount - cost_of_sales.value for amount in sales if cost_of_sales]
    if "GrossProfit" in values:
        after_cost_of_sales.append(values["GrossProfit"].value)
    total_costs = all_values(values, ("CostsAndExpenses", "BenefitsLossesAndExpenses"))
    overhead = all_values(values, ("OperatingExpenses", "SellingGeneralAndAdministrativeExpense"))
    results = [
        *after_cost_of_sales,
        *(top - cost for top in sales for cost in (*total_costs, *overhead)),
        *(top - cost for top in after_cost_of_sales for cost in overhead),
    ]
    return any(close(result, operating.value, 0.005) for result in results)


def net_income(values: Values) -> Pick | Missing:
    """Net income that belongs to the company's shareholders."""
    fact = values.get("NetIncomeLoss")
    if fact is not None:
        return Pick((fact,))
    total = values.get("ProfitLoss")
    if total is not None:
        text = "Includes any share of profit that belongs to outside owners of subsidiaries."
        return Pick((total,), notes=(Note("info", text),))
    common = values.get("NetIncomeLossAvailableToCommonStockholdersBasic")
    if common is not None:
        text = "After dividends on preferred stock, so slightly below net income."
        return Pick((common,), notes=(Note("info", text),))
    return Missing("No standard net income tag in this report.")


_PRETAX_INCOME_BY_REGION = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeign",
)


def pretax_income(values: Values) -> Pick | Missing:
    """Income before income tax. Some reports tag it only in the tax note, split by region."""
    fact = first(values, _PRETAX_INCOME_TAGS)
    if fact is not None:
        return Pick((fact,))
    domestic, foreign = (values.get(tag) for tag in _PRETAX_INCOME_BY_REGION)
    if domestic is not None and foreign is not None:  # Oracle, Broadridge
        return Pick((domestic, foreign), "Domestic + foreign income before tax")
    return Missing("No standard tag for income before tax in this report.")


def income_tax(values: Values) -> Pick | Missing:
    fact = values.get("IncomeTaxExpenseBenefit")
    if fact is not None:
        return Pick((fact,))
    return Missing(
        "No standard income tax tag in this report. Some companies, such as real-estate trusts "
        "and partnerships, pay little or no income tax themselves."
    )


# --------------------------------------------------------------------------- cash flow

_COMBINED_DEPRECIATION_TAGS = (
    "DepreciationDepletionAndAmortization",
    "DepreciationAmortizationAndAccretionNet",
    "DepreciationAndAmortization",
    "OtherDepreciationAndAmortization",
)
_INTANGIBLE_ASSETS_TAGS = ("FiniteLivedIntangibleAssetsNet", "IntangibleAssetsNetExcludingGoodwill")


def depreciation_and_amortization(values: Values) -> Pick | Missing:
    """Depreciation and amortization: the most complete figure in the report.

    Companies use the combined tags for the cash flow total, but also for parts of it. At
    McDonald's one of them is $457M and another $2,199M, and the larger is the total. A combined
    tag can even hold depreciation alone, and then amortization has to be added.
    """
    combined_facts = [values[tag] for tag in _COMBINED_DEPRECIATION_TAGS if tag in values]
    combined = max(combined_facts, key=amount, default=None)
    depreciation = first(values, ("Depreciation", "DepreciationNonproduction"))
    amortization = first(values, ("AmortizationOfIntangibleAssets", "AdjustmentForAmortization"))

    if amortization is not None:
        base = _needs_amortization(combined, depreciation, amortization)
        if base is not None:
            name = "Depreciation" if base is depreciation else "Depreciation and other amortization"
            notes: tuple[Note, ...] = ()
            if combined is not None and amortization.value > combined.value:
                text = (
                    "The report's combined figure is smaller than its amortization of intangible "
                    "assets, so the two are added. The result may be incomplete."
                )
                notes = (Note("caution", text),)
            return Pick((base, amortization), f"{name} + amortization of intangible assets", notes)
    if combined is not None:
        others = [f for f in combined_facts if not close(f.value, combined.value, 0.005)]
        return Pick((combined,), others=tuple(others))
    utility = values.get("UtilitiesOperatingExpenseDepreciationAndAmortization")
    if utility is not None:
        return Pick((utility,))
    if depreciation is not None:
        return Pick((depreciation,), notes=(_depreciation_only(values, depreciation),))
    if amortization is not None:
        return Missing("Only amortization of intangible assets was found, without depreciation.")
    return Missing("No standard depreciation or amortization tag in this report.")


def _depreciation_only(values: Values, depreciation: Fact) -> Note:
    """Complete for a railroad (Union Pacific), far too low for Broadcom, whose amortization of
    acquired technology is many times larger and sits under its own tag."""
    intangibles = first(values, _INTANGIBLE_ASSETS_TAGS)
    if intangibles is not None and intangibles.value > depreciation.value:
        text = (
            "Depreciation only, so probably too low: the company also has intangible assets, but "
            "the report has no standard tag for their amortization."
        )
        return Note("caution", text)
    return Note("info", "Depreciation only. No amortization figure was found in this report.")


def _needs_amortization(
    combined: Fact | None, depreciation: Fact | None, amortization: Fact
) -> Fact | None:
    """The figure that amortization of intangibles must be added to, or None if it's included."""
    if combined is None:
        return depreciation  # may be None too
    if amortization.value > combined.value:
        # A total can't be smaller than one of its parts (AMD, Cisco).
        if depreciation is not None and depreciation.value > combined.value:
            return depreciation
        return combined
    if depreciation is None:
        return None
    if close(depreciation.value, combined.value, 0.005):
        return combined  # the combined tag holds depreciation alone (LPL Financial)
    if depreciation.value + amortization.value > 1.10 * combined.value:
        return depreciation  # Home Depot's combined line leaves out most amortization
    return None


def operating_cash_flow(values: Values) -> Pick | Missing:
    fact = values.get("NetCashProvidedByUsedInOperatingActivities")
    if fact is not None:
        return Pick((fact,))
    continuing = values.get("NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")
    if continuing is not None:
        text = "Continuing operations only: businesses being sold are left out."
        return Pick((continuing,), notes=(Note("info", text),))
    return Missing("No standard operating cash flow tag in this report.")


# In order of preference. When two are present the first is the capital expenditure line, and
# the second usually adds acquisitions (Williams, SBA Communications).
_CAPEX_TAGS = (
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",  # Amazon
    "PaymentsToAcquireOtherPropertyPlantAndEquipment",  # Eli Lilly
    "PaymentsToAcquireOtherProductiveAssets",  # Verizon
    "PaymentsForProceedsFromProductiveAssets",  # net of sales: Morgan Stanley
    "PaymentsForCapitalImprovements",  # real-estate companies
    "PaymentsForConstructionInProcess",  # Consolidated Edison
    "PaymentsToAcquireMachineryAndEquipment",
)
# Oil and gas producers report drilling separately, and small "other equipment" under the above.
_OIL_AND_GAS_CAPEX_TAGS = (
    "PaymentsToExploreAndDevelopOilAndGasProperties",
    "PaymentsToAcquireOilAndGasPropertyAndEquipment",
    "PaymentsToAcquireOilAndGasProperty",
)
# Spending minus money received from sales, so it can be negative.
NET_CAPEX_TAGS = ("PaymentsForProceedsFromProductiveAssets",)
_SOFTWARE_TAGS = ("PaymentsToDevelopSoftware", "PaymentsForSoftware")


def capital_expenditures(values: Values) -> Pick | Missing:
    """Cash spent on property and equipment, shown as a positive number."""
    general = first(values, _CAPEX_TAGS)
    drilling = first(values, _OIL_AND_GAS_CAPEX_TAGS)
    chosen = max(filter(None, (general, drilling)), key=amount, default=None)
    if chosen is None:
        if is_financial_firm(values):
            return Missing("This report has no separate capital expenditure line.")
        return Missing(
            "No standard capital expenditure tag in this report. The company may use its own "
            "tag, which the SEC's data leaves out."
        )
    software = first(values, _SOFTWARE_TAGS)
    if software is not None and software.value > 0.05 * abs(chosen.value):
        text = "Software development costs are reported on their own line and not included here."
        return Pick((chosen,), notes=(Note("info", text),), others=(software,))
    return Pick((chosen,))


# ------------------------------------------------------------------------ balance sheet

_CASH_TOTAL = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
_CASH_TOTAL_TAGS = (  # cash including restricted cash, from the cash flow statement
    _CASH_TOTAL,
    f"{_CASH_TOTAL}IncludingDisposalGroupAndDiscontinuedOperations",
)
_RESTRICTED_CASH_TAGS = (
    "RestrictedCash",
    "RestrictedCashCurrent",
    "RestrictedCashNoncurrent",
    "RestrictedCashAndCashEquivalents",
    "RestrictedCashAndCashEquivalentsAtCarryingValue",
    "RestrictedCashAndCashEquivalentsNoncurrent",
)


def cash(values: Values) -> Pick | Missing:
    """Cash and cash equivalents."""
    fact = values.get("CashAndCashEquivalentsAtCarryingValue")
    if fact is not None:
        return Pick((fact,))
    with_investments = values.get("CashCashEquivalentsAndShortTermInvestments")
    if with_investments is not None:  # Target
        text = "Includes short-term investments."
        return Pick((with_investments,), notes=(Note("info", text),))
    total = first(values, _CASH_TOTAL_TAGS)
    plain = values.get("Cash")
    if plain is not None and (total is None or _is_all_unrestricted_cash(values, plain, total)):
        return Pick((plain,))
    if total is not None:
        # Procter & Gamble, GE and most banks tag nothing else. Subtracting restricted cash
        # sounds better but was wrong for 24 of 35 companies we checked.
        text = "May include restricted cash, which isn't freely available."
        return Pick((total,), notes=(Note("info", text),))
    due_from_banks = values.get("CashAndDueFromBanks")
    if due_from_banks is not None:
        text = "Cash on hand and at other banks only. Interest-bearing deposits aren't included."
        return Pick((due_from_banks,), notes=(Note("info", text),))
    return Missing("No standard cash tag in this report.")


def _is_all_unrestricted_cash(values: Values, plain: Fact, total: Fact) -> bool:
    """Some companies use the "Cash" tag for the whole line, others for one part of it."""
    if plain.value >= 0.9 * total.value:
        return True
    restricted = {values[tag].value for tag in _RESTRICTED_CASH_TAGS if tag in values}
    return close(plain.value + sum(restricted), total.value, 0.01)


# ------------------------------------------------------------------------------- equity

_SHAREHOLDERS_EQUITY = "StockholdersEquity"
_TOTAL_EQUITY = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
_OUTSIDE_OWNERS = "MinorityInterest"
_PARTNERS_EQUITY_TAGS = (
    "PartnersCapitalIncludingPortionAttributableToNoncontrollingInterest",
    "PartnersCapital",
    "MembersEquity",
)


def shareholders_equity(values: Values) -> Pick | Missing:
    """Equity that belongs to the company's own shareholders."""
    fact = values.get(_SHAREHOLDERS_EQUITY)
    if fact is not None:
        return Pick((fact,))
    total = first(values, (_TOTAL_EQUITY, *_PARTNERS_EQUITY_TAGS))
    if total is None:
        return Missing("No standard equity tag in this report.")
    outside = values.get(_OUTSIDE_OWNERS)
    if outside is not None and abs(outside.value) > 0.05 * abs(total.value):
        text = "Includes a large share that belongs to outside owners of subsidiaries."
        return Pick((total,), notes=(Note("caution", text),), others=(outside,))
    text = "Includes any share that belongs to outside owners of subsidiaries."
    return Pick((total,), notes=(Note("info", text),))


def total_equity(values: Values) -> Pick | Missing:
    """Equity of all owners, including outside owners of subsidiaries."""
    total = values.get(_TOTAL_EQUITY)
    own, outside = values.get(_SHAREHOLDERS_EQUITY), values.get(_OUTSIDE_OWNERS)
    is_one_part = (  # Nike's 2015 report uses the tag for one column of the equity statement
        total is not None
        and own is not None
        and outside is None
        and 0 <= total.value < 0.5 * own.value
    )
    if total is not None and not is_one_part:
        return Pick((total,))
    if own is not None and outside is not None and outside.value:
        return Pick((own, outside), "Shareholders' equity + outside owners' share")
    fact = own or first(values, _PARTNERS_EQUITY_TAGS)
    return Pick((fact,)) if fact is not None else Missing("No standard equity tag in this report.")


# ------------------------------------------------------------------------------- shares

_BALANCE_SHEET_SHARES = "CommonStockSharesOutstanding"
_ISSUED_SHARES = "CommonStockSharesIssued"
_COVER_PAGE_SHARES = "EntityCommonStockSharesOutstanding"
_AVERAGE_SHARES_TAGS = (
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
)


def shares_outstanding(values: Values) -> Pick | Missing:
    """Common shares held by investors at the end of the period."""
    balance_sheet = positive(values.get(_BALANCE_SHEET_SHARES))
    cover = positive(values.get(_COVER_PAGE_SHARES))
    average = positive(first(values, _AVERAGE_SHARES_TAGS))
    if balance_sheet is not None:
        problem = _balance_sheet_count_problem(values, balance_sheet, cover, average)
        if problem is None:
            return Pick((balance_sheet,))
        if cover is not None:
            text = f"{problem} The count on the report's cover page is used ({_long_date(cover)})."
            return Pick((cover,), notes=(Note("info", text),), others=(balance_sheet,))
        assert average is not None
        text = f"{problem} The average over the period is used."
        return Pick((average,), notes=(Note("caution", text),), others=(balance_sheet,))
    if cover is not None:
        text = f"Counted on {_long_date(cover)}, as stated on the report's cover page."
        return Pick((cover,), notes=(Note("info", text),))
    if average is not None:
        text = (
            "Average over the period, not the count at its end. Companies with several share "
            "classes report the count per class, which the SEC's data leaves out."
        )
        return Pick((average,), notes=(Note("caution", text),))
    return Missing(
        "No total share count in this report. Companies with several share classes report the "
        "count per class, which the SEC's data leaves out."
    )


def _balance_sheet_count_problem(
    values: Values, count: Fact, cover: Fact | None, average: Fact | None
) -> str | None:
    """Why the balance sheet count can't be used, or None if it's fine."""
    issued = values.get(_ISSUED_SHARES)
    if cover is not None:
        all_issued = issued is not None and close(count.value, issued.value, 0.001)
        if all_issued and cover.value < 0.95 * count.value and _nearer(cover, count, average):
            # Boeing tags 1,012M issued shares as outstanding. 785M are in investors' hands; the
            # company bought the rest back. The average has to agree, because cover pages contain
            # typos: Alibaba's 2026 count is missing a digit.
            return (
                "The balance sheet count equals all shares ever issued, including ones bought back."
            )
        # Halliburton's 2011 count was tagged as 923 instead of 923 million. The average shows
        # which of the two counts is off.
        wrong = average is not None and _far_apart(count, cover) and not _far_apart(cover, average)
    else:
        wrong = average is not None and _far_apart(count, average) and count.value < average.value
    return "The balance sheet count was filed in the wrong scale." if wrong else None


def _nearer(a: Fact, b: Fact, target: Fact | None) -> bool:
    """Whether ``a`` is closer to the target than ``b``. Without a target, we can't object."""
    return target is None or abs(a.value - target.value) < abs(b.value - target.value)


def _far_apart(a: Fact, b: Fact) -> bool:
    return not 1 / 30 < a.value / b.value < 30


# ---------------------------------------------------------------------- the metric list

StatementName = Literal["income_statement", "cash_flow", "balance_sheet", "shares"]


@dataclass(frozen=True, slots=True)
class Metric:
    id: str
    label: str
    statement: StatementName
    definition: str
    find: Rule

    @property
    def is_balance(self) -> bool:
        """True for amounts at a point in time, False for amounts over a period."""
        return self.statement in ("balance_sheet", "shares")


METRICS = (
    Metric(
        "revenue",
        "Revenue",
        "income_statement",
        "Total revenue. For banks: net interest income plus noninterest income.",
        revenue,
    ),
    Metric(
        "operating_income",
        "Operating income",
        "income_statement",
        "Profit from the business before interest and tax, only where the company reports it.",
        operating_income,
    ),
    Metric(
        "pretax_income",
        "Income before tax",
        "income_statement",
        "Profit after all costs except income tax.",
        pretax_income,
    ),
    Metric(
        "income_tax",
        "Income tax",
        "income_statement",
        "Income tax for the period. Negative when the company gets a tax benefit.",
        income_tax,
    ),
    Metric(
        "net_income",
        "Net income",
        "income_statement",
        "Profit after all costs and tax that belongs to the company's shareholders.",
        net_income,
    ),
    Metric(
        "depreciation_and_amortization",
        "Depreciation and amortization",
        "cash_flow",
        "The yearly cost of using up buildings, equipment and intangible assets. It reduces "
        "profit but not cash.",
        depreciation_and_amortization,
    ),
    Metric(
        "operating_cash_flow",
        "Operating cash flow",
        "cash_flow",
        "Cash generated by running the business.",
        operating_cash_flow,
    ),
    Metric(
        "capital_expenditures",
        "Capital expenditures",
        "cash_flow",
        "Cash spent on property and equipment, shown as a positive number.",
        capital_expenditures,
    ),
    Metric(
        "cash",
        "Cash and equivalents",
        "balance_sheet",
        "Cash and investments that can be turned into cash within about three months.",
        cash,
    ),
    Metric(
        "debt",
        "Total debt",
        "balance_sheet",
        "Short-term borrowings plus long-term debt, including the part due within a year. "
        "Operating leases aren't included.",
        debt,
    ),
    Metric(
        "shareholders_equity",
        "Shareholders' equity",
        "balance_sheet",
        "What would be left for the shareholders if all assets were sold and all debts paid at "
        "the amounts in the balance sheet.",
        shareholders_equity,
    ),
    Metric(
        "total_equity",
        "Total equity",
        "balance_sheet",
        "Shareholders' equity plus the share of outside owners in subsidiaries that the company "
        "doesn't own completely.",
        total_equity,
    ),
    Metric(
        "shares_outstanding",
        "Shares outstanding",
        "shares",
        "Common shares held by investors, as reported at the time. Earlier counts aren't "
        "adjusted for later stock splits.",
        shares_outstanding,
    ),
)


# ------------------------------------------------------------------------------ helpers


def interest_expense(values: Values) -> Fact | None:
    """Interest on borrowings, for a check. None at banks and insurers, which owe far more."""
    if is_financial_firm(values):
        return None
    return first(values, _INTEREST_EXPENSE_TAGS)


def debt_repaid(values: Values) -> float:
    """The largest repayment of debt in the cash flow statement, for a check. Zero if none."""
    return max(all_values(values, _DEBT_REPAID_TAGS), default=0)


def _long_date(fact: Fact) -> str:
    return f"{fact.end:%B} {fact.end.day}, {fact.end.year}"


def _all_tags() -> frozenset[str]:
    """Every tag a rule can use, so that nothing else has to be read from the SEC's file."""
    tags = {
        *REVENUE_TAGS,
        *REVENUE_LAST_RESORT_TAGS,
        NET_REVENUE_OF_FINANCIAL_FIRMS,
        _NET_INTEREST_INCOME,
        "OperatingIncomeLoss",
        "SellingGeneralAndAdministrativeExpense",
        _NONOPERATING_INCOME,
        *_INTEREST_TAGS,
        *_DEBT_REPAID_TAGS,
        "NetIncomeLoss",
        "ProfitLoss",
        *_PRETAX_INCOME_BY_REGION,
        "IncomeTaxExpenseBenefit",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
        *_COMBINED_DEPRECIATION_TAGS,
        *_INTANGIBLE_ASSETS_TAGS,
        "Depreciation",
        "DepreciationNonproduction",
        "AmortizationOfIntangibleAssets",
        "AdjustmentForAmortization",
        "UtilitiesOperatingExpenseDepreciationAndAmortization",
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        *_CAPEX_TAGS,
        *_OIL_AND_GAS_CAPEX_TAGS,
        *_SOFTWARE_TAGS,
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsAndShortTermInvestments",
        *_CASH_TOTAL_TAGS,
        *_RESTRICTED_CASH_TAGS,
        "Cash",
        "CashAndDueFromBanks",
        *DEBT_TAGS,
        _SHAREHOLDERS_EQUITY,
        _TOTAL_EQUITY,
        _OUTSIDE_OWNERS,
        *_PARTNERS_EQUITY_TAGS,
        _BALANCE_SHEET_SHARES,
        _ISSUED_SHARES,
        _COVER_PAGE_SHARES,
        *_AVERAGE_SHARES_TAGS,
        *FINANCIAL_FIRM_TAGS,
    }
    for profit_tags, cost_tags in _INCOME_STATEMENT_SUMS:
        tags.update(profit_tags, cost_tags)
    return frozenset(tags)


RULE_TAGS = _all_tags()
