"""Comps service: a company next to its peers, with market values and multiples.

A peer that can't be read gets a row that says why. One broken download never hides the others.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Literal

from app.finance.comps import (
    MULTIPLE_IDS,
    Figures,
    ImpliedValue,
    MarketValue,
    MultipleId,
    Statistics,
    implied_value,
    market_value,
    review_peers,
    summarize,
)
from app.finance.dcf import Remark
from app.finance.latest import LatestFigures, read_latest_figures
from app.financials.checks import check_statements, describe_record
from app.financials.periods import build_history
from app.financials.picks import Note
from app.financials.statements import annual_statements, quarterly_statements
from app.financials.valuation_items import VALUATION_TAGS
from app.providers.base import CompanyRecord, ProviderError
from app.services.company_financials import (
    CompanyDocuments,
    CompanyFinancialsService,
    no_data_message,
    why_empty,
)
from app.services.market_data import MarketDataService, is_same_company
from app.services.provenance import SourceReport

MOST_PEERS = 12
OLD_PRICE = timedelta(days=7)
_REMEMBERED_COMPANIES = 100


@dataclass(frozen=True, slots=True)
class Reading:
    """What a company's reports say, apart from any share price."""

    currency: str | None = None
    latest: LatestFigures | None = None
    notes: tuple[Note, ...] = ()
    problem: str | None = None  # why there are no figures


@dataclass(frozen=True, slots=True)
class Price:
    value: float | None
    origin: Literal["market", "user", "none"]
    as_of: datetime | None = None
    problem: str | None = None  # why there is no market price
    notes: tuple[Note, ...] = ()


@dataclass(frozen=True, slots=True)
class Entries:
    """What the user entered, by ticker."""

    prices: Mapping[str, float]
    debts: Mapping[str, float]  # only used where the latest report shows no debt

    @classmethod
    def of(cls, prices: Mapping[str, float], debts: Mapping[str, float]) -> Entries:
        return cls(
            {ticker.upper(): price for ticker, price in prices.items()},
            {ticker.upper(): debt for ticker, debt in debts.items()},
        )


@dataclass(frozen=True, slots=True)
class CompsRow:
    ticker: str  # as requested, which matters when the company isn't known
    company: CompanyRecord | None
    reading: Reading
    price: Price
    figures: Figures | None = None
    market: MarketValue | None = None
    source: SourceReport | None = None


@dataclass(frozen=True, slots=True)
class Comps:
    target: CompsRow
    peers: tuple[CompsRow, ...]
    statistics: Mapping[MultipleId, Statistics | None]
    implied: Mapping[MultipleId, ImpliedValue]
    remarks: tuple[Remark, ...]


class CompsService:
    def __init__(
        self,
        financials: CompanyFinancialsService,
        market: MarketDataService,
        *,
        workers: int = 6,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._financials = financials
        self._market = market
        self._workers = workers
        self._clock = clock
        # Reading a company takes about 0.15 s, and the page asks again after every change.
        self._readings: OrderedDict[tuple[str, datetime], Reading] = OrderedDict()
        self._lock = threading.Lock()

    def compare(
        self, ticker: str, peers: Sequence[str], entries: Entries
    ) -> tuple[Comps | None, SourceReport]:
        """Compare a company with its peers, or return None when the directory doesn't know it.

        Prices the user entered replace market prices. Raises a ProviderError when the company
        itself can't be read.
        """
        found, directory_report = self._financials.documents(ticker)
        if found is None:
            return None, directory_report
        target = self._row(ticker, found, entries)
        with ThreadPoolExecutor(self._workers) as pool:
            rows = list(pool.map(lambda peer: self._peer_row(peer, entries), peers))

        unique: list[CompsRow] = []
        for row in rows:
            known = [r.company for r in (target, *unique) if r.company is not None]
            if row.company is None or not any(is_same_company(row.company, c) for c in known):
                unique.append(row)

        statistics = {
            multiple_id: summarize(
                [row.market.multiples[multiple_id] for row in unique if row.market is not None]
            )
            for multiple_id in MULTIPLE_IDS
        }
        implied = {}
        if target.figures is not None:
            implied = {
                multiple_id: implied_value(multiple_id, statistics[multiple_id], target.figures)
                for multiple_id in MULTIPLE_IDS
            }
        usable = [row for row in unique if row.market and row.market.equity is not None]
        figures = [row.figures for row in usable if row.figures is not None]
        remarks = review_peers(target.figures, figures, len(usable))
        return Comps(target, tuple(unique), statistics, implied, tuple(remarks)), directory_report

    # ------------------------------------------------------------------- internals

    def _peer_row(self, ticker: str, entries: Entries) -> CompsRow:
        try:
            found, _ = self._financials.documents(ticker)
            if found is not None:
                return self._row(ticker, found, entries)
            problem = "No company with this ticker."
        except ProviderError as exc:
            problem = str(exc)
        return CompsRow(ticker, None, Reading(problem=problem), Price(None, "none"))

    def _row(self, ticker: str, found: CompanyDocuments, entries: Entries) -> CompsRow:
        company = found.company
        reading = self._reading(found)
        if reading.latest is None:
            return CompsRow(ticker, company, reading, Price(None, "none"), source=found.source)
        price = self._price(company, reading, entries.prices, is_mock=found.source.provider.is_mock)
        figures = _figures(reading.latest)
        if figures.bridge.debt is None:
            entered = entries.debts.get(company.ticker)
            figures = replace(figures, bridge=replace(figures.bridge, debt=entered))
        market = market_value(price.value, figures)
        return CompsRow(ticker, company, reading, price, figures, market, found.source)

    def _reading(self, found: CompanyDocuments) -> Reading:
        retrieved_at = found.source.retrieved_at
        if retrieved_at is None:  # mock data
            return self._read(found)
        key = (found.company.ticker, retrieved_at)
        with self._lock:
            if key in self._readings:
                self._readings.move_to_end(key)
                return self._readings[key]
        reading = self._read(found)
        with self._lock:
            self._readings[key] = reading
            while len(self._readings) > _REMEMBERED_COMPANIES:
                self._readings.popitem(last=False)
        return reading

    def _read(self, found: CompanyDocuments) -> Reading:
        if not found.documents:
            return Reading(problem=no_data_message(found.source))
        facts = found.read(VALUATION_TAGS)
        history = build_history(facts)
        if not history.years:
            return Reading(problem=why_empty(facts, "annual", has_years=False)[1])
        annual = check_statements(annual_statements(history), history)
        quarterly = check_statements(quarterly_statements(history), history)
        latest = read_latest_figures(annual, quarterly, history)
        record_notes = describe_record(
            facts, history, since=latest.year.end.start, today=self._clock().date()
        )
        items = (latest.debt, latest.cash, latest.diluted_shares)
        notes = [note for item in items for note in item.notes if note.level == "caution"]
        if latest.preferred_stock.value:
            text = "Net income is before dividends on preferred stock, so P/E is slightly too low."
            notes.append(Note("info", text))
        ebit, net_income = latest.year.operating_income, latest.year.net_income
        if not latest.is_financial and ebit and net_income and net_income > ebit > 0:
            text = (
                "Net income is higher than operating income, so it contains gains from outside the "
                "business, such as investments or a tax effect. P/E looks lower than it normally "
                "would be."
            )
            notes.append(Note("caution", text))
        return Reading(facts.currency, latest, tuple(dict.fromkeys((*record_notes, *notes))))

    def _price(
        self,
        company: CompanyRecord,
        reading: Reading,
        prices: Mapping[str, float],
        *,
        is_mock: bool,
    ) -> Price:
        entered = prices.get(company.ticker)
        if entered is not None:
            return Price(entered, "user")
        assert reading.latest is not None
        currency = reading.currency
        if currency != "USD" or reading.latest.form.startswith("20-F"):
            # The US price can be in another currency and for a different number of shares.
            text = (
                "The US price of a foreign company can stand for several ordinary shares. Enter "
                f"the price of one ordinary share in {currency or 'the currency of its reports'}."
            )
            return Price(None, "none", problem=text)
        try:
            report = self._market.price(company, is_mock=is_mock)
        except ProviderError as exc:
            return Price(None, "none", problem=str(exc))
        if report is None:
            text = f"{self._market.provider_name} has no price for this company."
            return Price(None, "none", problem=text)
        quote = report.quote
        notes = [Note("caution", report.notice)] if report.notice else []
        if not is_mock and self._clock() - quote.as_of > OLD_PRICE:
            notes.append(Note("caution", f"The last trade was on {quote.as_of:%Y-%m-%d}."))
        return Price(quote.price, "market", quote.as_of, notes=tuple(notes))


def _figures(latest: LatestFigures) -> Figures:
    year = latest.year
    ebit, depreciation = year.operating_income, year.depreciation
    return Figures(
        revenue=year.revenue,
        ebitda=None if ebit is None or depreciation is None else ebit + depreciation,
        ebit=ebit,
        net_income=year.net_income,
        book_equity=latest.book_equity,
        bridge=latest.bridge(),
        is_financial=latest.is_financial,
    )
