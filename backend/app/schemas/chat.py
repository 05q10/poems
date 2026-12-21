from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.citation import EvidenceStatus, SourceCitation

ChatRole = Literal["user", "assistant"]


class ChatThreadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    analysis_version_id: UUID | None = None
    langgraph_thread_id: str = Field(min_length=1)
    active_stanza_number: int = Field(default=1, ge=1)
    title: str = ""


class ChatThreadRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    analysis_version_id: UUID | None = None
    langgraph_thread_id: str
    active_stanza_number: int
    title: str = ""
    created_at: datetime
    updated_at: datetime


class ChatMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    thread_id: UUID
    role: ChatRole
    content: str = Field(min_length=1)
    stanza_number: int = Field(default=1, ge=1)
    model_name: str | None = None
    evidence_status: EvidenceStatus | None = None


class ChatMessageRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    thread_id: UUID
    role: ChatRole
    content: str
    stanza_number: int
    model_name: str | None = None
    evidence_status: EvidenceStatus | None = None
    citations: list[SourceCitation] = Field(default_factory=list)
    created_at: datetime
