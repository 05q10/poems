from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

DocumentFileType = Literal["pdf", "docx", "txt"]
DocumentParseStatus = Literal["pending", "parsing", "parsed", "failed"]


class SourceDocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    poem_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    file_type: DocumentFileType
    mime_type: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=0)
    sha256_checksum: str = Field(min_length=64, max_length=64)
    storage_bucket: str = "poem-sources"
    storage_path: str = Field(min_length=1)


class SourceDocumentRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    filename: str
    file_type: DocumentFileType
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    storage_bucket: str
    storage_path: str
    parse_status: DocumentParseStatus
    page_count: int | None = None
    paragraph_count: int | None = None
    parse_error: str | None = None
    parsed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DocumentPassageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    poem_id: UUID
    document_id: UUID
    filename: str = Field(min_length=1)
    page_number: int | None = Field(default=None, ge=1)
    paragraph_index: int = Field(ge=1)
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    section_heading: str | None = None
    passage_text: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_offsets(self) -> "DocumentPassageCreate":
        if self.char_end < self.char_start:
            raise ValueError("char_end must be greater than or equal to char_start.")
        if self.line_start is not None and self.line_end is not None and self.line_end < self.line_start:
            raise ValueError("line_end must be greater than or equal to line_start.")
        return self


class DocumentPassageRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    document_id: UUID
    filename: str
    page_number: int | None = None
    paragraph_index: int
    line_start: int | None = None
    line_end: int | None = None
    char_start: int
    char_end: int
    section_heading: str | None = None
    passage_text: str
    created_at: datetime


class DocumentUploadResponse(BaseModel):
    """API response returned after uploading and extracting a source document."""

    document: SourceDocumentRecord
    passage_count: int = Field(ge=0)


class DocumentListResponse(BaseModel):
    """Paginated list of user-owned source documents."""

    items: list[SourceDocumentRecord]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class PaginatedPassagesResponse(BaseModel):
    """Paginated list of extracted passages for a document."""

    document_id: UUID
    items: list[DocumentPassageRecord]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class DocumentDeleteResponse(BaseModel):
    """Confirmation returned after removing a document and its retained file."""

    deleted: bool = True
    document_id: UUID
    storage_path: str
