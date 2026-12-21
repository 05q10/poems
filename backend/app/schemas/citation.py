from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

EvidenceStatus = Literal[
    "directly_supported",
    "inferred_from_sources",
    "not_covered",
]

CitationTargetType = Literal[
    "poem_line",
    "stanza_vocabulary",
    "stanza_literary_device",
    "stanza_sensory_detail",
    "stanza_theme",
    "stanza_interpretation",
    "chat_message",
]


class SourceCitation(BaseModel):
    """Structured source citation linking a claim to an exact stored passage."""

    model_config = ConfigDict(populate_by_name=True)

    document_id: UUID | None = Field(default=None, alias="documentId")
    passage_id: UUID | None = Field(default=None, alias="passageId")
    filename: str | None = None
    storage_path: str | None = Field(default=None, alias="storagePath")
    page_number: int | None = Field(default=None, ge=1, alias="pageNumber")
    paragraph_index: int | None = Field(default=None, ge=1, alias="paragraphIndex")
    passage_text: str | None = Field(default=None, alias="passageText")
    quoted_excerpt: str | None = Field(default=None, alias="quotedExcerpt")
    evidence_status: EvidenceStatus = Field(alias="evidenceStatus")
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_traceability(self) -> "SourceCitation":
        if self.evidence_status != "not_covered":
            if not self.filename or not self.paragraph_index or not self.quoted_excerpt:
                raise ValueError(
                    "Citations with evidence_status 'directly_supported' or "
                    "'inferred_from_sources' must include filename, paragraph_index, "
                    "and quoted_excerpt."
                )
        return self


class LiteraryCitationRecord(BaseModel):
    """Database row representation for public.literary_citations (typed FK targets)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    analysis_version_id: UUID | None = None
    stanza_id: UUID | None = None
    line_id: UUID | None = None
    vocabulary_id: UUID | None = None
    literary_device_id: UUID | None = None
    sensory_detail_id: UUID | None = None
    theme_id: UUID | None = None
    interpretation_id: UUID | None = None
    chat_message_id: UUID | None = None
    evidence_status: EvidenceStatus
    document_id: UUID | None = None
    passage_id: UUID | None = None
    source_filename: str | None = None
    page_number: int | None = None
    paragraph_index: int | None = None
    quoted_excerpt: str | None = None
    confidence: float | None = None
    created_at: datetime

    @model_validator(mode="after")
    def _validate_single_target_fk(self) -> "LiteraryCitationRecord":
        target_ids = [
            self.line_id,
            self.vocabulary_id,
            self.literary_device_id,
            self.sensory_detail_id,
            self.theme_id,
            self.interpretation_id,
            self.chat_message_id,
        ]
        if sum(1 for item in target_ids if item is not None) != 1:
            raise ValueError(
                "LiteraryCitationRecord must reference exactly one typed target FK."
            )
        return self
