"""Typed boundaries shared by API, retrieval, inference, and review."""
from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator
from decimal import Decimal


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Chunk(Strict):
    id: str
    document_id: str
    page: int = Field(ge=1)
    source: Literal["native", "table", "vision", "ocr"]
    text: str


class Citation(Strict):
    chunk_id: str
    quote: str = Field(min_length=1, max_length=1200)


class Claim(Strict):
    text: str = Field(min_length=1, max_length=1200)
    citations: list[Citation] = Field(min_length=1, max_length=5)


class AnswerDraft(Strict):
    claims: list[Claim] = Field(default_factory=list, max_length=12)
    abstain_reason: str | None = Field(default=None, max_length=500)


class BOQDraft(Strict):
    description: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(ge=0, le=1000000000000, max_digits=18, decimal_places=6)
    unit: str = Field(min_length=1, max_length=24)
    rate: Decimal | None = Field(default=None, ge=0, le=1000000000000, max_digits=18, decimal_places=6)
    amount: Decimal | None = Field(default=None, ge=0, le=1000000000000000000, max_digits=24, decimal_places=6)
    currency: str | None = Field(default=None, max_length=12)
    citations: list[Citation] = Field(min_length=1, max_length=5)


class BOQDrafts(Strict):
    items: list[BOQDraft] = Field(default_factory=list, max_length=100)


class ReviewPatch(Strict):
    action: Literal["approve", "reject", "revise"]
    reviewer: str = Field(min_length=1, max_length=80)
    note: str = Field(min_length=1, max_length=1000)
    expected_version: int = Field(ge=1)
    corrected: BOQDraft | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "revise" and self.corrected is None:
            raise ValueError("Revision requires corrected item")
        if self.action != "revise" and self.corrected is not None:
            raise ValueError("Only revise accepts corrected item")
        return self


class AskRequest(Strict):
    question: str = Field(min_length=3, max_length=1500)
    document_ids: list[str] = Field(default_factory=list, max_length=50)
    k: int = Field(default=6, ge=1, le=12)


class ExtractRequest(Strict):
    document_ids: list[str] = Field(min_length=1, max_length=50)
