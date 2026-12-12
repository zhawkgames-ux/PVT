"""Research service: notable changes, and an assistant whose claims all have a source.

The assistant gets numbered figures and the text of the annual report, and answers with a list of
claims. ``app/research/check.py`` decides which of them are shown. Everything except the answers
works without an API key.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ResearchAnswer
from app.finance.dcf import DcfInputError, value_company
from app.finance.starting_point import Overrides, StartingPoint, with_overrides
from app.providers.base import CompanyRecord, ProviderError
from app.providers.claude import LanguageModel, ModelAnswer
from app.research.changes import Change, find_changes
from app.research.check import CheckedClaim, DraftClaim, Reason, SourceTexts, check_claim
from app.research.facts import Fact, Unit, as_table, dcf_facts, numbered, reported_facts
from app.research.questions import (
    DCF_NOTES,
    INSTRUCTIONS,
    PLANS,
    Topic,
    choose_sections,
    write_sources,
)
from app.services.annual_reports import AnnualReport, AnnualReportService
from app.services.company_dcf import CompanyDcf, CompanyDcfService
from app.services.company_financials import CompanyFinancials, CompanyFinancialsService, Frequency
from app.services.provenance import SourceReport
from app.services.saved_models import SavedModelsService

logger = logging.getLogger(__name__)

YEARS = 6
QUARTERS = 5  # the latest one and the same one a year earlier
SHOWN_ANSWERS = 10
LIMIT_WINDOW = timedelta(hours=24)


class ResearchRefused(Exception):
    """The question can't be asked now. The message says why."""


class StoredFact(BaseModel):
    id: str
    label: str
    period: str
    value: float
    unit: Unit
    page: Literal["financials", "dcf"]
    url: str | None
    is_doubtful: bool


class StoredQuote(BaseModel):
    text: str
    section: str


class StoredClaim(BaseModel):
    parts: list[str | StoredFact]  # text, and figures in between
    quotes: list[StoredQuote]


class StoredAnswer(BaseModel):
    """An answer as it was shown. It keeps its figures, even if a report is corrected later."""

    topic: Topic
    question: str
    claims: list[StoredClaim]
    removed: dict[Reason, int]  # claims that failed a check, by reason
    left_out: list[str]  # texts that were too long to include
    report_url: str | None
    report_period_end: date | None
    currency: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


@dataclass(frozen=True, slots=True)
class AnswerRecord:
    id: int
    asked_at: datetime
    answer: StoredAnswer


@dataclass(frozen=True, slots=True)
class AssistantStatus:
    is_configured: bool
    model: str
    used: int  # questions within the last 24 hours
    limit: int


@dataclass(frozen=True, slots=True)
class CompanyResearch:
    company: CompanyRecord
    source: SourceReport
    currency: str | None
    report: AnnualReport | None
    report_problem: str | None  # why there is no text to read
    changes: tuple[Change, ...]
    message: str | None  # why there are no figures
    answers: tuple[AnswerRecord, ...]
    assistant: AssistantStatus


class CompanyResearchService:
    def __init__(
        self,
        *,
        financials: CompanyFinancialsService,
        dcf: CompanyDcfService,
        saved_models: SavedModelsService,
        reports: AnnualReportService,
        model: LanguageModel,
        session_factory: sessionmaker[Session],
        daily_limit: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._financials = financials
        self._dcf = dcf
        self._saved = saved_models
        self._reports = reports
        self._model = model
        self._session_factory = session_factory
        self._daily_limit = daily_limit
        self._clock = clock
        self._busy = threading.Lock()

    def status(self) -> AssistantStatus:
        since = self._clock().astimezone(UTC) - LIMIT_WINDOW
        with self._session_factory() as session:
            used = session.scalar(
                select(func.count())
                .select_from(ResearchAnswer)
                .where(ResearchAnswer.asked_at > since)
            )
        model = self._model
        return AssistantStatus(model.is_configured, model.name, used or 0, self._daily_limit)

    def get(self, ticker: str) -> tuple[CompanyResearch | None, SourceReport]:
        """What is known without asking the assistant. None for an unknown ticker."""
        annual, directory_report = self._financials.get(ticker, "annual", YEARS)
        if annual is None:
            return None, directory_report
        report, problem = self._report(annual)
        key = _key(annual)
        result = CompanyResearch(
            company=annual.company,
            source=annual.source,
            currency=annual.currency,
            report=report,
            report_problem=problem,
            changes=self._changes(ticker, annual),
            message=annual.message,
            answers=self._answers(key),
            assistant=self.status(),
        )
        return result, directory_report

    def ask(
        self, ticker: str, topic: Topic, question: str = ""
    ) -> tuple[AnswerRecord | None, SourceReport]:
        """Ask the assistant and keep the answer. None for an unknown ticker.

        Raises ResearchRefused when the limit is reached, and a ProviderError when a source or the
        model fails.
        """
        annual, directory_report = self._financials.get(ticker, "annual", YEARS)
        if annual is None:
            return None, directory_report
        # One at a time: a double click must not cost twice or slip past the limit.
        if not self._busy.acquire(blocking=False):
            raise ResearchRefused("The assistant is still working on another question.")
        try:
            status = self.status()
            if status.is_configured and status.used >= status.limit:
                raise ResearchRefused(
                    f"The limit of {status.limit} questions within 24 hours is reached. It can be "
                    "changed with RESEARCH_DAILY_LIMIT in backend/.env."
                )
            return self._ask(annual, topic, question), directory_report
        finally:
            self._busy.release()

    def delete_answer(self, ticker: str, answer_id: int) -> None:
        """Take an answer off the page. It still counts against the limit, because it cost money."""
        annual, _ = self._financials.get(ticker, "annual", 1)
        if annual is None:
            return
        with self._session_factory.begin() as session:
            row = session.get(ResearchAnswer, answer_id)
            if row is not None and row.company_key == _key(annual):
                row.content = None

    # ------------------------------------------------------------------- internals

    def _ask(self, annual: CompanyFinancials, topic: Topic, question: str) -> AnswerRecord:
        plan = PLANS[topic]
        question = question.strip() if topic == "question" else plan.question
        ticker = annual.company.ticker
        is_mock = annual.source.provider.is_mock

        facts: list[Fact] = []
        for financials in (annual, self._quarterly(ticker)):
            if financials and financials.statements:
                ratios = financials.ratios or {}
                facts += reported_facts(financials.statements, ratios, is_mock=is_mock)
        available: dict[str, Sequence[str]] = {}
        report = None
        if plan.sections:
            report, problem = self._report(annual)
            if report:
                available = {section.id: section.paragraphs for section in report.sections}
            if topic != "question" and not set(plan.sections) & set(available):
                raise ResearchRefused(problem or "The annual report doesn't have this section.")
        texts, left_out = choose_sections(plan, available)
        if plan.needs_dcf:
            more_facts, notes = self._dcf_sources(ticker)
            if topic == "assumptions" and not more_facts:
                raise ResearchRefused("There is no complete DCF for this company to explain.")
            facts += more_facts
            if notes:
                texts[DCF_NOTES] = notes
        changes = self._changes(ticker, annual) if topic == "changes" else ()
        if topic == "changes" and not changes:
            raise ResearchRefused("There are no notable changes to explain.")
        if not facts and not texts:
            raise ResearchRefused(annual.message or "There is nothing to read for this company.")

        by_id = numbered(facts)
        sources = write_sources(
            company=f"{annual.company.name} ({ticker})",
            figures=as_table(by_id.values(), annual.currency),
            texts=texts,
            changes=[_describe(change, by_id) for change in changes],
            is_mock=is_mock,
        )
        # Counted first: a request that fails halfway may be billed as well.
        answer_id, asked_at = self._start(_key(annual))
        try:
            reply = self._model.ask(
                instructions=INSTRUCTIONS,
                sources=sources,
                question=question,
                more_to_come=topic == "question",
            )
        except ProviderError:
            if not self._model.is_configured:
                self._forget(answer_id)  # nothing was sent
            raise
        answer = _checked_answer(reply, topic, question, by_id, texts, left_out, report, annual)
        with self._session_factory.begin() as session:
            row = session.get(ResearchAnswer, answer_id)
            if row is not None:
                row.content = answer.model_dump_json()
        return AnswerRecord(answer_id, asked_at, answer)

    def _report(self, annual: CompanyFinancials) -> tuple[AnnualReport | None, str | None]:
        is_mock = annual.source.provider.is_mock
        try:
            report = self._reports.get(annual.company, is_mock=is_mock).report
        except ProviderError as exc:
            return None, str(exc)
        if report is None:
            if is_mock:
                return None, "Demo companies are fictional and have no annual report."
            return None, "The SEC has no recent annual report on Form 10-K for this company."
        if not report.sections:
            return report, (
                "The report doesn't use the standard section headings, so its text can't be "
                "divided into sections."
            )
        return report, None

    def _quarterly(self, ticker: str) -> CompanyFinancials | None:
        frequency: Frequency = "quarterly"
        return self._financials.get(ticker, frequency, QUARTERS)[0]

    def _changes(self, ticker: str, annual: CompanyFinancials) -> tuple[Change, ...]:
        """Of the latest fiscal year, and of the latest quarter unless it ended that year."""
        found: list[Change] = []
        if annual.statements:
            found += find_changes(annual.statements, annual.ratios or {})
        quarterly = self._quarterly(ticker)
        if quarterly and quarterly.statements and quarterly.statements.periods:
            year_end = annual.statements.periods[-1].end if annual.statements else date.min
            if quarterly.statements.periods[-1].end > year_end:
                found += find_changes(quarterly.statements, quarterly.ratios or {})
        return tuple(found)

    def _dcf_sources(self, ticker: str) -> tuple[list[Fact], list[str]]:
        dcf, _ = self._dcf.get(ticker)
        if dcf is None or dcf.start is None:
            return [], []
        saved, _ = self._saved.get(ticker)
        overrides = saved.dcf.overrides() if saved and saved.dcf else Overrides()
        assumptions, bridge = with_overrides(dcf.start, overrides)
        if assumptions is None:
            return [], []
        try:
            valuation = value_company(assumptions, bridge)
        except DcfInputError:
            return [], []
        return dcf_facts(assumptions, valuation), _dcf_notes(dcf, dcf.start, overrides)

    def _start(self, key: str) -> tuple[int, datetime]:
        asked_at = self._clock().astimezone(UTC)
        with self._session_factory.begin() as session:
            row = ResearchAnswer(company_key=key, asked_at=asked_at, content=None)
            session.add(row)
            session.flush()
            return row.id, asked_at

    def _forget(self, answer_id: int) -> None:
        with self._session_factory.begin() as session:
            session.execute(delete(ResearchAnswer).where(ResearchAnswer.id == answer_id))

    def _answers(self, key: str) -> tuple[AnswerRecord, ...]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ResearchAnswer)
                .where(ResearchAnswer.company_key == key, ResearchAnswer.content.is_not(None))
                .order_by(ResearchAnswer.id.desc())
                .limit(SHOWN_ANSWERS)
            ).all()
        answers = []
        for row in rows:
            try:
                answer = StoredAnswer.model_validate_json(row.content or "")
            except ValidationError:
                logger.exception("Can't read research answer %s", row.id)  # from another version
                continue
            answers.append(AnswerRecord(row.id, row.asked_at.replace(tzinfo=UTC), answer))
        return tuple(answers)


def _checked_answer(
    reply: ModelAnswer,
    topic: Topic,
    question: str,
    facts: Mapping[str, Fact],
    texts: Mapping[str, Sequence[str]],
    left_out: list[str],
    report: AnnualReport | None,
    annual: CompanyFinancials,
) -> StoredAnswer:
    searchable = SourceTexts(texts)
    claims: list[StoredClaim] = []
    removed: Counter[Reason] = Counter()
    for draft in reply.answer.claims if reply.answer.answered else []:
        checked = check_claim(DraftClaim(draft.text, tuple(draft.quotes)), facts, searchable)
        if isinstance(checked, CheckedClaim):
            claims.append(_stored(checked))
        else:
            removed[checked] += 1
            logger.info("Removed a claim (%s): %s", checked, draft.text)
    return StoredAnswer(
        topic=topic,
        question=question,
        claims=claims,
        removed=dict(removed),
        left_out=left_out,
        report_url=report.url if report else None,
        report_period_end=report.period_end if report else None,
        currency=annual.currency,
        model=reply.model,
        input_tokens=reply.usage.input_tokens,
        output_tokens=reply.usage.output_tokens,
        cost_usd=reply.usage.cost_usd,
    )


def _stored(claim: CheckedClaim) -> StoredClaim:
    return StoredClaim(
        parts=[
            part if isinstance(part, str) else StoredFact(**_fields(part)) for part in claim.parts
        ],
        quotes=[StoredQuote(text=quote.text, section=quote.section) for quote in claim.quotes],
    )


def _fields(fact: Fact) -> dict[str, object]:
    return {name: getattr(fact, name) for name in StoredFact.model_fields}


def _describe(change: Change, facts: Mapping[str, Fact]) -> str:
    """ "Total debt: {F3} in FY2024, {F4} in FY2025", so that the model cites these figures."""
    ids = {(fact.label, fact.period): fact.id for fact in facts.values()}
    before = ids.get((change.label, change.before_period))
    after = ids.get((change.label, change.period))
    return f"{change.label}: {{{before}}} in {change.before_period}, {{{after}}} in {change.period}"


def _dcf_notes(dcf: CompanyDcf, start: StartingPoint, overrides: Overrides) -> list[str]:
    """The explanations of the DCF page, as a text that can be quoted."""
    names = {
        "revenue_growth": ("Revenue growth", start.growth_explanation),
        "ebit_margin": ("Operating margin", start.ebit_margin),
        "tax_rate": ("Tax rate", start.tax_rate),
        "depreciation_rate": ("Depreciation and amortization", start.depreciation_rate),
        "capex_rate": ("Capital expenditures", start.capex_rate),
        "working_capital_rate": ("Working capital", start.working_capital_rate),
        "wacc": ("Discount rate (WACC)", start.wacc),
        "terminal_growth": ("Terminal growth", start.terminal_growth),
    }
    lines = []
    for name, (label, value) in names.items():
        replaced = name in overrides.values or getattr(overrides, name, None) is not None
        if replaced:
            lines.append(f"{label}: The user entered this assumption.")
            continue
        notes = " ".join(note.text for note in value.notes if note.level == "caution")
        lines.append(f"{label}: {value.explanation} {notes}".strip())
    return lines + [note.text for note in dcf.notes]


def _key(financials: CompanyFinancials) -> str:
    """Answers about a mock company can never end up with a real one of the same ticker."""
    ticker = financials.company.ticker
    return f"mock:{ticker}" if financials.source.provider.is_mock else ticker
