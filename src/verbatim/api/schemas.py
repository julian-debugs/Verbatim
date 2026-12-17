"""What goes over the wire."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from verbatim.answering.pipeline import (
    ABSTENTIONS,
    CHECK_NOTE,
    DISCLAIMER,
    Answer,
)

MIN_QUESTION_CHARS = 3
HARD_MAX_QUESTION_CHARS = 2000  # the limit of the service is lower and set by the operator


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=HARD_MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def _stripped(cls, value: str) -> str:
        value = value.strip()
        if len(value) < MIN_QUESTION_CHARS:
            raise ValueError(f"the question needs at least {MIN_QUESTION_CHARS} characters")
        return value


class CitationOut(BaseModel):
    act: str
    ref: str
    quote: str
    url: str
    version_date: str


class StatementOut(BaseModel):
    text: str
    citations: list[CitationOut]


class SourceOut(BaseModel):
    act: str
    ref: str
    url: str


class AskResponse(BaseModel):
    question: str
    as_of: str
    statements: list[StatementOut]
    abstention: str | None
    abstention_reason: str | None
    rejected_citations: int
    sources: list[SourceOut]
    provider: str | None
    model: str | None
    seconds: float
    disclaimer: str
    check_note: str


def to_response(answer: Answer, seconds: float) -> AskResponse:
    """The notices are set here and never depend on the model."""
    return AskResponse(
        question=answer.question,
        as_of=answer.as_of,
        statements=[
            StatementOut(
                text=s.text,
                citations=[
                    CitationOut(
                        act=c.citation.act,
                        ref=c.citation.ref,
                        quote=c.citation.quote,
                        url=c.url,
                        version_date=c.version_date,
                    )
                    for c in s.citations
                ],
            )
            for s in answer.statements
        ],
        abstention=answer.abstention,
        abstention_reason=ABSTENTIONS[answer.abstention] if answer.abstention else None,
        rejected_citations=len(answer.rejected),
        sources=[SourceOut(act=s.act, ref=s.ref, url=s.url) for s in answer.sources],
        provider=answer.provider,
        model=answer.model,
        seconds=round(seconds, 1),
        disclaimer=DISCLAIMER,
        check_note=CHECK_NOTE,
    )
