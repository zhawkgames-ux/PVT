"""The mapping from SEC tags to standard metrics.

Most cases come from a real company's report, named in the test, with simpler numbers.
"""

from __future__ import annotations

import ast
import re
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from app.financials import debt, picks, rules
from app.financials.picks import Missing, Pick
from app.financials.rules import METRICS, RULE_TAGS
from tests.builders import facts

CONTRACT = "RevenueFromContractWithCustomerExcludingAssessedTax"
PRETAX = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
)
CASH_TOTAL = "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"
DUE = "LongTermDebtMaturitiesRepaymentsOfPrincipal"


def found(result: Pick | Missing) -> Pick:
    assert isinstance(result, Pick), f"expected a figure, got: {result}"
    return result


def missing(result: Pick | Missing) -> str:
    assert isinstance(result, Missing), f"expected nothing, got: {result}"
    return result.reason


def levels(pick: Pick) -> list[str]:
    return [note.level for note in pick.notes]


def tags(pick: Pick) -> list[str]:
    return [fact.tag for fact in pick.facts]


@pytest.mark.parametrize("metric", METRICS, ids=lambda metric: metric.id)
def test_an_empty_report_gives_a_reason_and_never_a_number(metric: rules.Metric) -> None:
    assert len(missing(metric.find({}))) > 20


def test_every_tag_in_the_rules_is_read_from_the_file() -> None:
    """A tag that a rule mentions but RULE_TAGS doesn't list would silently never be found."""
    texts = {
        node.value
        for module in (debt, picks, rules)
        for node in ast.walk(ast.parse(Path(module.__file__).read_text()))
        if isinstance(node, ast.Constant)
    }
    looks_like_a_tag = re.compile(r"(?:[A-Z][a-z]+){2,}|Revenues|Depreciation|Cash")
    # Pieces from which the code puts longer tags together.
    pieces = re.compile(r"(In|After|Including)[A-Z].*|LongTermDebtMaturitiesRepaymentsOfPrincipal")
    mentioned = {
        text
        for text in texts
        if isinstance(text, str) and looks_like_a_tag.fullmatch(text) and not pieces.match(text)
    }
    assert len(mentioned) > 100  # the pattern still finds them
    assert mentioned - RULE_TAGS == set()


class TestRevenue:
    @pytest.mark.parametrize("tag", rules.REVENUE_TAGS)
    def test_single_tag(self, tag: str) -> None:
        pick = found(rules.revenue(facts(**{tag: 100})))
        assert (pick.value, pick.formula, pick.notes) == (100, None, ())

    def test_income_statement_decides_between_two_totals(self) -> None:
        """Here "Revenues" is one division and the contract tag the whole company."""
        report = facts(Revenues=40, **{CONTRACT: 100}, OperatingIncomeLoss=15, CostsAndExpenses=85)
        pick = found(rules.revenue(report))
        assert pick.value == 100
        assert pick.notes == ()
        assert [fact.value for fact in pick.others] == [40]

    def test_the_total_can_also_be_the_smaller_one(self) -> None:
        """NextEra: contract revenue is above the total, which losses on hedges reduce. Gains
        on sales of assets sit between the lines, so the sum only comes close."""
        report = facts(
            RevenueFromContractWithCustomerIncludingAssessedTax=23_000,
            RegulatedAndUnregulatedOperatingRevenue=20_956,
            OperatingIncomeLoss=4_081,
            OperatingExpenses=17_397,
        )
        assert found(rules.revenue(report)).value == 20_956

    def test_pretax_income_cannot_decide_a_close_call(self) -> None:
        """Berkshire's pre-tax income moves with the stock market, so it proves nothing."""
        report = facts(
            Revenues=93_000, **{CONTRACT: 65_000, PRETAX: -16_000}, CostsAndExpenses=81_500
        )
        assert found(rules.revenue(report)).value == 93_000

    def test_without_evidence_the_larger_one_is_used_with_a_caution(self) -> None:
        pick = found(rules.revenue(facts(Revenues=40, **{CONTRACT: 100})))
        assert pick.value == 100
        assert levels(pick) == ["caution"]

    def test_revenues_wins_a_small_difference(self) -> None:
        """PPL: the total is 1.4% below contract revenue."""
        pick = found(rules.revenue(facts(Revenues=9_042, **{CONTRACT: 9_170})))
        assert pick.value == 9_042
        assert pick.notes == ()

    def test_bank(self) -> None:
        pick = found(rules.revenue(facts(InterestIncomeExpenseNet=70, NoninterestIncome=30)))
        assert pick.value == 100
        assert pick.formula == "Net interest income + noninterest income"

    def test_bank_with_a_tagged_total(self) -> None:
        report = facts(InterestIncomeExpenseNet=70, NoninterestIncome=30, Revenues=101)
        assert tags(found(rules.revenue(report))) == ["Revenues"]

    def test_bank_whose_revenues_tag_is_before_interest_expense(self) -> None:
        report = facts(InterestIncomeExpenseNet=70, NoninterestIncome=30, Revenues=180)
        assert found(rules.revenue(report)).value == 100

    def test_net_revenue_of_a_broker(self) -> None:
        report = facts(RevenuesNetOfInterestExpense=60, Revenues=90)
        assert found(rules.revenue(report)).value == 60

    def test_rent_is_added_to_contract_revenue(self) -> None:
        """Camden Property Trust tags no total. Contract revenue alone is 1% of it."""
        report = facts(OperatingLeaseLeaseIncome=1_574, **{CONTRACT: 13})
        pick = found(rules.revenue(report))
        assert pick.value == 1_587
        assert pick.formula == "Rental income + revenue from customers"

    def test_a_little_rent_is_not_added(self) -> None:
        """Contract revenue is the main line here, and probably already the total."""
        report = facts(OperatingLeaseLeaseIncome=10, **{CONTRACT: 1_000})
        assert found(rules.revenue(report)).value == 1_000

    def test_a_part_cannot_exceed_the_total(self) -> None:
        """Hasbro's 2014 quarters: "Revenues" is the US business, sales of goods the total."""
        assert found(rules.revenue(facts(Revenues=305, SalesRevenueGoodsNet=679))).value == 679

    def test_goods_and_services_are_added(self) -> None:
        report = facts(SalesRevenueGoodsNet=60, SalesRevenueServicesNet=25)
        assert found(rules.revenue(report)).value == 85


class TestOperatingIncome:
    def test_as_reported(self) -> None:
        assert found(rules.operating_income(facts(OperatingIncomeLoss=-5))).value == -5

    def test_is_never_estimated(self) -> None:
        missing(rules.operating_income(facts(**{PRETAX: 50}, InterestExpense=5)))

    def test_bank(self) -> None:
        report = facts(NoninterestIncome=30, InterestExpenseDeposits=5)
        assert "Banks" in missing(rules.operating_income(report))

    def test_segment_total_gets_a_caution(self) -> None:
        """Disney tags the sum of its divisions, before costs they share."""
        pick = found(rules.operating_income(facts(OperatingIncomeLoss=100, **{PRETAX: 70})))
        assert (pick.value, levels(pick)) == (100, ["caution"])

    def test_no_caution_when_interest_explains_the_gap(self) -> None:
        report = facts(OperatingIncomeLoss=100, **{PRETAX: 70}, InterestExpense=28)
        assert found(rules.operating_income(report)).notes == ()

    def test_no_caution_when_the_income_statement_leads_to_the_figure(self) -> None:
        """Walmart in fiscal 2022: one-off losses below operating income explain the gap."""
        report = facts(
            OperatingIncomeLoss=100,
            **{PRETAX: 70},
            Revenues=1_000,
            CostOfRevenue=700,
            SellingGeneralAndAdministrativeExpense=200,
        )
        assert found(rules.operating_income(report)).notes == ()


class TestNetIncome:
    def test_prefers_the_share_of_the_companys_own_shareholders(self) -> None:
        assert found(rules.net_income(facts(NetIncomeLoss=90, ProfitLoss=100))).value == 90

    def test_falls_back_to_total_profit_with_a_note(self) -> None:
        pick = found(rules.net_income(facts(ProfitLoss=100)))
        assert (pick.value, levels(pick)) == (100, ["info"])

    def test_falls_back_to_profit_after_preferred_dividends(self) -> None:
        report = facts(NetIncomeLossAvailableToCommonStockholdersBasic=80)
        assert levels(found(rules.net_income(report))) == ["info"]


class TestIncomeBeforeTaxAndTax:
    def test_reported_directly(self) -> None:
        report = facts(**{PRETAX: 100, "IncomeTaxExpenseBenefit": -5})
        assert found(rules.pretax_income(report)).value == 100
        assert found(rules.income_tax(report)).value == -5

    def test_added_up_from_the_tax_note(self) -> None:
        """Oracle tags income before tax only by region."""
        before_tax = "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
        pick = found(
            rules.pretax_income(facts(**{f"{before_tax}Domestic": 60, f"{before_tax}Foreign": 40}))
        )
        assert (pick.value, pick.formula) == (100, "Domestic + foreign income before tax")
        assert missing(rules.pretax_income(facts(**{f"{before_tax}Domestic": 60})))


class TestEquity:
    TOTAL = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"

    def test_own_shareholders_and_all_owners(self) -> None:
        report = facts(**{"StockholdersEquity": 90, self.TOTAL: 100, "MinorityInterest": 10})
        assert found(rules.shareholders_equity(report)).value == 90
        assert found(rules.total_equity(report)).value == 100

    def test_total_is_added_up_when_it_is_not_reported(self) -> None:
        report = facts(StockholdersEquity=90, MinorityInterest=10)
        assert found(rules.total_equity(report)).value == 100

    def test_without_outside_owners_both_are_the_same(self) -> None:
        pick = found(rules.total_equity(facts(StockholdersEquity=90, MinorityInterest=0)))
        assert (pick.value, pick.formula) == (90, None)

    @pytest.mark.parametrize(("outside", "level"), [(1, "info"), (30, "caution")])
    def test_only_a_total(self, outside: float, level: str) -> None:
        report = facts(**{self.TOTAL: 100, "MinorityInterest": outside})
        pick = found(rules.shareholders_equity(report))
        assert (pick.value, levels(pick)) == (100, [level])

    def test_total_that_is_only_one_part(self) -> None:
        """Nike, 2015: the tag for the total holds $1.2B of $12.7B."""
        report = facts(**{"StockholdersEquity": 127, self.TOTAL: 12})
        assert found(rules.total_equity(report)).value == 127

    def test_negative_equity_is_a_real_figure(self) -> None:
        assert found(rules.shareholders_equity(facts(StockholdersEquity=-5))).value == -5

    def test_partnership(self) -> None:
        assert found(rules.shareholders_equity(facts(PartnersCapital=70))).value == 70


class TestDepreciationAndAmortization:
    find = staticmethod(rules.depreciation_and_amortization)

    def test_the_largest_combined_figure_is_the_total(self) -> None:
        """McDonald's uses one combined tag for a part and another for the total."""
        report = facts(DepreciationAndAmortization=457, DepreciationDepletionAndAmortization=2_199)
        pick = found(self.find(report))
        assert pick.value == 2_199
        assert [fact.value for fact in pick.others] == [457]

    def test_separate_lines_are_added(self) -> None:
        pick = found(self.find(facts(Depreciation=30, AmortizationOfIntangibleAssets=12)))
        assert pick.value == 42
        assert pick.formula == "Depreciation + amortization of intangible assets"
        assert pick.notes == ()

    def test_amortization_inside_the_total_is_not_added_again(self) -> None:
        report = facts(
            DepreciationDepletionAndAmortization=42,
            Depreciation=30,
            AmortizationOfIntangibleAssets=12,
        )
        assert found(self.find(report)).value == 42

    def test_a_combined_tag_that_holds_depreciation_alone(self) -> None:
        """LPL Financial."""
        report = facts(
            DepreciationAndAmortization=30, Depreciation=30, AmortizationOfIntangibleAssets=12
        )
        assert found(self.find(report)).value == 42

    def test_a_total_smaller_than_its_part_is_completed_with_a_caution(self) -> None:
        """AMD's combined figure leaves out the amortization of what it acquired."""
        report = facts(DepreciationAndAmortization=10, AmortizationOfIntangibleAssets=40)
        pick = found(self.find(report))
        assert (pick.value, levels(pick)) == (50, ["caution"])

    def test_depreciation_alone(self) -> None:
        """Right for a railroad with nothing to amortize."""
        pick = found(self.find(facts(Depreciation=30)))
        assert (pick.value, levels(pick)) == (30, ["info"])

    def test_depreciation_alone_beside_large_intangible_assets(self) -> None:
        """Broadcom's 2023 report: amortization sits under a tag of its own."""
        pick = found(self.find(facts(Depreciation=30, FiniteLivedIntangibleAssetsNet=900)))
        assert (pick.value, levels(pick)) == (30, ["caution"])

    def test_amortization_alone_is_not_enough(self) -> None:
        assert "without depreciation" in missing(self.find(facts(AmortizationOfIntangibleAssets=5)))


class TestCashFlow:
    def test_operating_cash_flow(self) -> None:
        tag = "NetCashProvidedByUsedInOperatingActivities"
        continuing = f"{tag}ContinuingOperations"
        both = facts(**{tag: 100, continuing: 90})
        assert found(rules.operating_cash_flow(both)).value == 100
        pick = found(rules.operating_cash_flow(facts(**{continuing: 90})))
        assert (pick.value, levels(pick)) == (90, ["info"])

    def test_capex_prefers_property_and_equipment(self) -> None:
        """Williams: the second tag also contains acquisitions."""
        report = facts(
            PaymentsToAcquirePropertyPlantAndEquipment=50, PaymentsToAcquireProductiveAssets=80
        )
        assert found(rules.capital_expenditures(report)).value == 50

    def test_capex_of_a_producer_is_its_drilling(self) -> None:
        report = facts(
            PaymentsToAcquirePropertyPlantAndEquipment=3,
            PaymentsToExploreAndDevelopOilAndGasProperties=90,
        )
        assert found(rules.capital_expenditures(report)).value == 90

    def test_software_is_mentioned_but_not_added(self) -> None:
        report = facts(PaymentsToAcquirePropertyPlantAndEquipment=50, PaymentsToDevelopSoftware=20)
        pick = found(rules.capital_expenditures(report))
        assert (pick.value, levels(pick)) == (50, ["info"])
        assert [fact.value for fact in pick.others] == [20]


class TestCash:
    def test_main_tag(self) -> None:
        report = facts(CashAndCashEquivalentsAtCarryingValue=10, **{CASH_TOTAL: 14})
        pick = found(rules.cash(report))
        assert (pick.value, pick.notes) == (10, ())

    def test_total_with_restricted_cash_is_marked(self) -> None:
        """GE and most banks tag nothing else."""
        pick = found(rules.cash(facts(**{CASH_TOTAL: 14})))
        assert (pick.value, levels(pick)) == (14, ["info"])

    def test_cash_tag_that_explains_the_total(self) -> None:
        report = facts(Cash=8, RestrictedCash=6, **{CASH_TOTAL: 14})
        assert found(rules.cash(report)).value == 8

    def test_cash_tag_that_is_only_a_part(self) -> None:
        assert found(rules.cash(facts(Cash=3, **{CASH_TOTAL: 14}))).value == 14


class TestDebt:
    """Every borrowing counted once."""

    @pytest.mark.parametrize(
        ("report", "expected"),
        [
            pytest.param({"DebtCurrent": 10, "LongTermDebtNoncurrent": 50}, 60, id="two lines"),
            pytest.param(
                {"ShortTermBorrowings": 4, "LongTermDebtCurrent": 6, "LongTermDebtNoncurrent": 50},
                60,
                id="three lines",
            ),
            pytest.param(
                {
                    "DebtCurrent": 10,
                    "ShortTermBorrowings": 4,
                    "LongTermDebtCurrent": 6,
                    "LongTermDebtNoncurrent": 50,
                },
                60,
                id="current total beside its parts",
            ),
            pytest.param(
                {"LongTermDebtCurrent": 6, "LongTermDebtNoncurrent": 50, "LongTermDebt": 56},
                56,
                id="total beside its parts",
            ),
            pytest.param({"DebtCurrent": 5, "LongTermDebt": 50}, 55, id="Tesla, Xerox"),
            pytest.param(
                {"CommercialPaper": 3, "LongTermDebtCurrent": 6, "LongTermDebtNoncurrent": 50},
                59,
                id="commercial paper",
            ),
            pytest.param(
                {
                    "ShortTermBorrowings": 6,
                    "LongTermDebtCurrent": 6,
                    "LongTermDebtNoncurrent": 50,
                },
                56,
                id="one amount tagged twice",
            ),
            pytest.param({"DebtLongtermAndShorttermCombinedAmount": 70}, 70, id="one tag for all"),
            pytest.param(
                {
                    "ShortTermBorrowings": 51,
                    "CommercialPaper": 1_647,
                    "LongTermDebtCurrent": 939,
                    "LongTermDebtNoncurrent": 6_046,
                },
                8_683,
                id="Honeywell: commercial paper on a line of its own",
            ),
            pytest.param(
                {
                    "ShortTermBorrowings": 0,
                    "CommercialPaper": 1_488,
                    "LongTermDebtCurrent": 440,
                    "LongTermDebtNoncurrent": 22_604,
                },
                24_532,
                id="Con Edison: the short-term tag says zero",
            ),
            pytest.param(
                {
                    "ShortTermBorrowings": 70,
                    "CommercialPaper": 60,
                    "LongTermDebtCurrent": 6,
                    "LongTermDebtNoncurrent": 50,
                },
                126,
                id="commercial paper inside short-term borrowings",
            ),
            pytest.param(
                {
                    "DebtCurrent": 5_040,
                    "CommercialPaper": 2_516,
                    "ShortTermBorrowings": 400,
                    "LongTermDebtCurrent": 2_124,
                    "LongTermDebtNoncurrent": 37_543,
                },
                42_583,
                id="NextEra: every part listed beside the current total",
            ),
            pytest.param(
                {"ConvertibleNotesPayableCurrent": 487, "LongTermDebtNoncurrent": 394},
                881,
                id="Synaptics: convertible notes due within a year",
            ),
        ],
    )
    def test_usual_combinations(self, report: dict[str, float], expected: float) -> None:
        pick = found(rules.debt(facts(**report)))
        assert pick.value == expected
        assert pick.notes == ()

    def test_formula_names_the_parts(self) -> None:
        report = facts(ShortTermBorrowings=4, LongTermDebtCurrent=6, LongTermDebtNoncurrent=50)
        assert found(rules.debt(report)).formula == (
            "Short-term borrowings + Current part of long-term debt + Long-term debt"
        )

    @pytest.mark.parametrize("commercial_paper", [0.5, 4.6])
    def test_current_total_that_was_partly_moved_to_long_term(
        self, commercial_paper: float
    ) -> None:
        """Chevron lists debt due within a year, then reclassifies most of it."""
        report = facts(
            DebtCurrent=10.9,
            CommercialPaper=commercial_paper,
            ShortTermBorrowings=1,
            LongTermDebtCurrent=1,
            LongTermDebtNoncurrent=50,
        )
        assert found(rules.debt(report)).value == 51

    def test_round_amount_of_commercial_paper_may_be_a_limit(self) -> None:
        """National Fuel Gas may issue $500M of commercial paper and had issued none."""
        million = 1_000_000
        tags = {"ShortTermBorrowings": 0, "LongTermDebt": 2_099 * million}
        assert found(rules.debt(facts(CommercialPaper=500 * million, **tags))).value == 2_099e6
        assert found(rules.debt(facts(CommercialPaper=501 * million, **tags))).value == 2_600e6

    def test_at_banks_other_borrowings_contain_the_short_term_line(self) -> None:
        """CVB Financial 2023: borrowings of 2,070, of which 995 under the short-term tag."""
        report = facts(
            ShortTermBorrowings=995, OtherShortTermBorrowings=2_070, NoninterestIncome=59
        )
        assert found(rules.debt(report)).value == 2_070

    def test_minus_sign_from_a_debt_note(self) -> None:
        """Exelon 2020: the note subtracts what's due within a year, so it was filed as -1,819."""
        report = facts(
            ShortTermBorrowings=2_031, LongTermDebtCurrent=-1_819, LongTermDebtNoncurrent=35_093
        )
        pick = found(rules.debt(report))
        assert pick.value == 38_943
        assert "minus sign" in pick.notes[-1].text

    def test_other_negative_amounts_are_ignored(self) -> None:
        """Gap's "commercial paper" of -75 is an investment, not a borrowing."""
        assert missing(rules.debt(facts(CommercialPaper=-75)))

    def test_total_that_is_smaller_than_one_of_its_parts(self) -> None:
        """Essex Property tags its mortgages of $0.6B as "long-term debt" and owes $6.3B."""
        report = facts(LongTermDebt=639, SecuredDebt=639, UnsecuredDebt=5_307, LineOfCredit=341)
        pick = found(rules.debt(report))
        assert (pick.value, levels(pick)) == (6_287, ["caution"])

    def test_total_that_is_one_kind_of_debt(self) -> None:
        """Knight-Swift: the "total" is its unsecured debt, both parts together."""
        report = facts(
            LongTermDebt=232,
            UnsecuredDebtCurrent=52,
            UnsecuredLongTermDebt=180,
            ConvertibleDebtNoncurrent=1_467,
        )
        assert found(rules.debt(report)).value == 1_699

    def test_larger_credit_line_may_be_a_limit(self) -> None:
        """Applied Materials could borrow $1B and hadn't, so nothing is added."""
        report = facts(
            LongTermDebtCurrent=1, LongTermDebtNoncurrent=204, LongTermLineOfCredit=1_000
        )
        pick = found(rules.debt(report))
        assert (pick.value, levels(pick)) == (205, ["caution"])
        assert [fact.value for fact in pick.others] == [1_000]

    def test_short_term_line_that_contains_the_maturities(self) -> None:
        """IBM after 2018: 5,089 of short-term debt includes 5,059 of maturing bonds."""
        report = facts(
            ShortTermBorrowings=5_089, LongTermDebtCurrent=5_059, LongTermDebtNoncurrent=49_884
        )
        pick = found(rules.debt(report))
        assert (pick.value, levels(pick)) == (54_973, ["caution"])
        assert [fact.value for fact in pick.others] == [5_059]

    def test_short_term_line_merely_close_to_the_maturities(self) -> None:
        """Charter: two separate lines that happen to be of similar size."""
        report = facts(
            ShortTermBorrowings=918, LongTermDebtCurrent=750, LongTermDebtNoncurrent=94_006
        )
        pick = found(rules.debt(report))
        assert (pick.value, levels(pick)) == (95_674, ["caution"])

    def test_current_part_from_the_repayment_table(self) -> None:
        """The table adds up to 8 more than the balance sheet line: the part due first."""
        table = dict.fromkeys(("InYearTwo", "InYearThree", "InYearFour", "InYearFive"), 5)
        report = facts(
            LongTermDebtNoncurrent=100,
            **{f"{DUE}InNextTwelveMonths": 8, f"{DUE}AfterYearFive": 80},
            **{f"{DUE}{year}": amount for year, amount in table.items()},
        )
        pick = found(rules.debt(report))
        assert (pick.value, levels(pick)) == (108, ["info"])

    def test_repayment_table_already_inside_the_long_term_figure(self) -> None:
        table = dict.fromkeys(("InYearTwo", "InYearThree", "InYearFour", "InYearFive"), 5)
        report = facts(
            LongTermDebtNoncurrent=100,
            **{f"{DUE}InNextTwelveMonths": 8, f"{DUE}AfterYearFive": 72},
            **{f"{DUE}{year}": amount for year, amount in table.items()},
        )
        assert found(rules.debt(report)).value == 100

    def test_missing_current_part_is_mentioned(self) -> None:
        pick = found(rules.debt(facts(LongTermDebtNoncurrent=100)))
        assert (pick.value, levels(pick)) == (100, ["info"])

    def test_total_that_may_include_future_interest(self) -> None:
        """Netflix 2019: the all-in tag shows 20,723 and the balance sheet 14,759."""
        pick = found(rules.debt(facts(LongTermDebtNoncurrent=14_759, LongTermDebt=20_723)))
        assert (pick.value, levels(pick)) == (14_759, ["caution"])
        assert [fact.value for fact in pick.others] == [20_723]

    def test_total_that_already_contains_commercial_paper(self) -> None:
        """Vivmark Residential: notes 60, mortgages 16, commercial paper 6, "long-term debt" 82."""
        report = {"NotesPayable": 60, "SecuredDebt": 16, "CommercialPaper": 6}
        pick = found(rules.debt(facts(LongTermDebt=82.6, **report)))
        assert pick.value == 82
        assert pick.notes == ()

    def test_total_that_is_complete_without_short_term_borrowings(self) -> None:
        """Conagra: the rest of "long-term debt" is the part that matures within a year."""
        report = facts(
            ShortTermBorrowings=6.6,
            SeniorLongTermNotes=80.8,
            LongTermDebtAndCapitalLeaseObligationsCurrent=5.2,
            LongTermDebt=86,
        )
        assert found(rules.debt(report)).value == pytest.approx(92.6)

    def test_one_loan_under_two_tags(self) -> None:
        """Ubiquiti's whole loan is due within a year. Tesla's two parts only look alike."""
        one_loan = facts(ShortTermBorrowings=133.5, LongTermDebt=133.8)
        two_parts = facts(DebtCurrent=1016, LongTermDebt=1029)
        assert found(rules.debt(one_loan)).value == 133.5
        assert found(rules.debt(two_parts)).value == 2045

    def test_a_line_for_all_notes_and_loans_is_complete(self) -> None:
        pair = {"NotesPayableCurrent": 10, "LongTermNotesAndLoans": 125}
        for report, expected in ((pair, 135), ({"NotesAndLoansPayable": 57}, 57)):
            pick = found(rules.debt(facts(**report)))
            assert (pick.value, pick.notes) == (expected, ())

    def test_notes_from_a_footnote_are_part_of_that_line(self) -> None:
        """Oracle's quarterly reports tag the senior notes it sold, $42.7B, on their own."""
        report = facts(NotesPayableCurrent=10, LongTermNotesAndLoans=125, SeniorNotes=43)
        pick = found(rules.debt(report))
        assert pick.value == 135
        assert [fact.tag for fact in pick.others] == ["SeniorNotes"]
        assert levels(pick) == ["caution"]

    def test_the_current_line_may_be_tagged_in_part_as_well(self) -> None:
        """Corpay: $1.2B of notes due within a year, $2.5B with its securitization facility."""
        report = facts(
            NotesAndLoansPayableCurrent=12,
            LongTermDebtCurrent=25,
            SecuredDebtCurrent=13,
            LongTermNotesAndLoans=53,
        )
        assert found(rules.debt(report)).value == 78

    def test_other_debt_that_is_too_large_to_be_part_of_that_line(self) -> None:
        report = facts(NotesAndLoansPayable=1, ConvertibleDebt=2, LinesOfCreditCurrent=3)
        assert found(rules.debt(report)).value == 6

    def test_separate_kinds_of_debt_are_added_with_a_caution(self) -> None:
        pick = found(rules.debt(facts(SeniorNotes=60, LongTermLineOfCredit=15)))
        assert (pick.value, levels(pick)) == (75, ["caution"])

    def test_only_the_current_part_is_not_a_total(self) -> None:
        """Deere: long-term debt is under a tag of its own, so 40 would be far too low."""
        assert "company-specific" in missing(rules.debt(facts(DebtCurrent=40)))

    def test_no_debt_tag_is_not_the_same_as_no_debt(self) -> None:
        """Ford and Berkshire report debt only per division."""
        assert "may report" in missing(rules.debt(facts(Revenues=100)))

    def test_zero_debt_is_a_real_zero(self) -> None:
        assert found(rules.debt(facts(LongTermDebtCurrent=0, LongTermDebtNoncurrent=0))).value == 0
        assert found(rules.debt(facts(ShortTermBorrowings=0))).value == 0  # lululemon

    def test_bank_debt_gets_an_explanation(self) -> None:
        pick = found(rules.debt(facts(LongTermDebt=100, NoninterestIncome=5)))
        assert pick.value == 100
        assert "Banks and insurers" in pick.notes[-1].text


class TestSharesOutstanding:
    BALANCE = "CommonStockSharesOutstanding"
    COVER = "EntityCommonStockSharesOutstanding"
    ISSUED = "CommonStockSharesIssued"
    AVERAGE = "WeightedAverageNumberOfSharesOutstandingBasic"

    def count(self, **amounts: float) -> Pick:
        report = facts(**{getattr(self, name.upper()): value for name, value in amounts.items()})
        return found(rules.shares_outstanding(report))

    def test_balance_sheet_first(self) -> None:
        pick = self.count(balance=500, cover=498, average=505)
        assert (pick.value, pick.notes) == (500, ())

    def test_issued_shares_tagged_as_outstanding(self) -> None:
        """Boeing bought back a fifth of the shares it ever issued."""
        pick = self.count(balance=1_012, issued=1_012, cover=785, average=770)
        assert (pick.value, levels(pick)) == (785, ["info"])
        assert [fact.value for fact in pick.others] == [1_012]

    def test_typo_on_the_cover_page(self) -> None:
        """Alibaba's 2026 cover page count is missing a digit."""
        pick = self.count(balance=18_580, issued=18_580, cover=1_858, average=18_568)
        assert pick.value == 18_580

    def test_balance_sheet_count_in_the_wrong_scale(self) -> None:
        """Halliburton 2011: 923 instead of 923 million."""
        pick = self.count(balance=923, cover=922_980_000, average=918_000_000)
        assert pick.value == 922_980_000
        assert "wrong scale" in pick.notes[0].text

    def test_average_in_the_wrong_scale_changes_nothing(self) -> None:
        """NVIDIA 2010."""
        pick = self.count(balance=561_000_000, cover=566_000_000, average=549_574)
        assert (pick.value, pick.notes) == (561_000_000, ())

    def test_two_counts_that_contradict_each_other(self) -> None:
        """Simon Property 2012: the balance sheet tag holds a tiny second share class."""
        pick = self.count(balance=8_000, average=303_000_000)
        assert (pick.value, levels(pick)) == (303_000_000, ["caution"])

    def test_cover_page_then_average(self) -> None:
        assert levels(self.count(cover=498, average=505)) == ["info"]
        pick = self.count(average=505)
        assert (pick.value, levels(pick)) == (505, ["caution"])

    def test_the_cover_page_note_gives_its_date(self) -> None:
        report = facts(EntityCommonStockSharesOutstanding=498)
        report[self.COVER] = replace(report[self.COVER], start=None, end=date(2026, 1, 30))
        assert "January 30, 2026" in found(rules.shares_outstanding(report)).notes[0].text

    def test_zero_is_not_a_share_count(self) -> None:
        missing(rules.shares_outstanding(facts(CommonStockSharesOutstanding=0)))


def test_financial_firms_are_recognized() -> None:
    assert picks.is_bank(facts(NoninterestIncome=1))
    assert not picks.is_bank(facts(PremiumsEarnedNet=1))
    assert picks.is_financial_firm(facts(PremiumsEarnedNet=1))
    assert not picks.is_financial_firm(facts(InterestAndDividendIncomeOperating=1))
