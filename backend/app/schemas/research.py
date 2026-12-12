"""API models for the research page."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.research.changes import Change
from app.research.check import Reason
from app.research.questions import TEXT_TITLES, Topic
from app.schemas.common import DataSource
from app.schemas.company import CompanyDetail
from app.services.company_research import (
    AnswerRecord,
    AssistantStatus,
    CompanyResearch,
    StoredFact,
)


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: Topic
    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        "", description="Only for the topic 'question'."
    )

    @model_validator(mode="after")
    def _question_fits_topic(self) -> Self:
        if (self.topic == "question") != bool(self.question):
            raise ValueError("A question is needed for the topic 'question', and only there.")
        return self


class QuoteModel(BaseModel):
    text: str
    section_title: str


class ClaimModel(BaseModel):
    parts: list[str | StoredFact] = Field(description="Text, and stored figures in between.")
    quotes: list[QuoteModel] = Field(description="Found word for word in the source.")


class AnswerModel(BaseModel):
    id: int
    asked_at: datetime
    topic: Topic
    question: str
    claims: list[ClaimModel] = Field(description="Empty when the sources gave no answer.")
    removed: dict[Reason, int] = Field(description="Claims that failed a check, by reason.")
    left_out: list[str] = Field(description="Texts that were too long to include.")
    report_url: str | None
    report_period_end: date | None
    currency: str | None
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None = Field(description="An estimate. Null if the price isn't known.")

    @classmethod
    def from_record(cls, record: AnswerRecord) -> AnswerModel:
        answer = record.answer
        return cls(
            id=record.id,
            asked_at=record.asked_at,
            claims=[
                ClaimModel(
                    parts=claim.parts,
                    quotes=[
                        QuoteModel(text=q.text, section_title=TEXT_TITLES.get(q.section, q.section))
                        for q in claim.quotes
                    ],
                )
                for claim in answer.claims
            ],
            **answer.model_dump(exclude={"claims"}),
        )


class ReportModel(BaseModel):
    url: str
    filed: date
    period_end: date
    sections: list[str] = Field(description="Titles of the sections that could be read.")


class ChangeModel(BaseModel):
    metric_id: str
    label: str
    unit: Literal["percent", "currency", "shares"]
    period: str
    before_period: str
    before: float
    after: float
    difference: float | None = Field(
        description="A fraction: points if 'kind' says so, otherwise relative. Null when the sign "
        "changed, because there is no meaningful percentage then."
    )
    kind: Literal["points", "percent"]
    threshold: float
    is_doubtful: bool

    @classmethod
    def from_change(cls, change: Change) -> ChangeModel:
        return cls(**{name: getattr(change, name) for name in cls.model_fields})


class AssistantModel(BaseModel):
    is_configured: bool
    model: str
    used: int = Field(description="Questions within the last 24 hours.")
    limit: int

    @classmethod
    def from_status(cls, status: AssistantStatus) -> AssistantModel:
        return cls(**{name: getattr(status, name) for name in cls.model_fields})


class ResearchResponse(BaseModel):
    company: CompanyDetail
    currency: str | None
    report: ReportModel | None
    report_problem: str | None
    changes: list[ChangeModel]
    message: str | None = Field(description="Why there are no figures.")
    answers: list[AnswerModel] = Field(description="Newest first.")
    assistant: AssistantModel
    source: DataSource

    @classmethod
    def from_research(cls, research: CompanyResearch) -> ResearchResponse:
        report = research.report
        return cls(
            company=CompanyDetail.from_record(research.company),
            currency=research.currency,
            report=(
                ReportModel(
                    url=report.url,
                    filed=report.filed,
                    period_end=report.period_end,
                    sections=[TEXT_TITLES[section.id] for section in report.sections],
                )
                if report
                else None
            ),
            report_problem=research.report_problem,
            changes=[ChangeModel.from_change(change) for change in research.changes],
            message=research.message,
            answers=[AnswerModel.from_record(record) for record in research.answers],
            assistant=AssistantModel.from_status(research.assistant),
            source=DataSource.from_report(research.source),
        )
