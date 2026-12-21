from datetime import datetime, timedelta, timezone
import hashlib
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.core.config import Settings
from app.db.repositories import DocumentRepositoryInterface, OwnershipViolationError
from app.schemas.auth import AuthenticatedUser
from app.schemas.document import DocumentPassageCreate
from app.services.document_parser import (
    DocumentExtractionError,
    extract_document_passages,
)
from app.services.storage import (
    StorageServiceError,
    SupabaseStorageService,
)

RecoveryActionStatus = Literal[
    "recovered",
    "skipped_already_parsed",
    "skipped_not_stale",
    "failed",
]


class DocumentRecoveryItemResult(BaseModel):
    document_id: UUID
    poem_id: UUID
    filename: str
    status: RecoveryActionStatus
    passages_inserted: int = Field(default=0, ge=0)
    total_passages: int = Field(default=0, ge=0)
    error: str | None = None


class DocumentRecoveryBatchResult(BaseModel):
    scanned_count: int = Field(default=0, ge=0)
    recovered_count: int = Field(default=0, ge=0)
    skipped_count: int = Field(default=0, ge=0)
    failed_count: int = Field(default=0, ge=0)
    items: list[DocumentRecoveryItemResult] = Field(default_factory=list)


class DocumentRecoveryService:
    """User-scoped recovery service for incomplete ('pending'/'parsing') and 'failed' documents.

    Designed to be invoked by a future scheduled job per authenticated user context.
    Cross-service Storage + PostgREST operations are NOT a distributed ACID transaction;
    this service ensures idempotent convergence by:
    - Never modifying documents already in `parse_status == 'parsed'`.
    - Downloading the retained file from private Storage and verifying its SHA-256 checksum.
    - Recomputing deterministic passage IDs (`uuid5`) and filtering/upserting idempotently
      so retries never create duplicate passages.
    - Recording meaningful failure diagnostics on `source_documents.parse_error`.
    """

    def __init__(
        self,
        *,
        current_user: AuthenticatedUser,
        settings: Settings,
        doc_repo: DocumentRepositoryInterface,
        storage_service: SupabaseStorageService,
    ) -> None:
        if not isinstance(current_user, AuthenticatedUser) or not current_user.id.strip():
            raise OwnershipViolationError("Recovery requires a verified AuthenticatedUser.")
        self._user_id = current_user.id.strip()
        self._settings = settings
        self._doc_repo = doc_repo
        self._storage = storage_service

    @staticmethod
    def _format_failure_message(exc: Exception) -> str:
        text = str(exc).strip() or exc.__class__.__name__
        return text[:500]

    async def recover_document(
        self,
        document_id: UUID,
        *,
        stale_before: datetime | None = None,
        force_retry_pending: bool = False,
    ) -> DocumentRecoveryItemResult:
        """Recover a single stale pending/parsing or failed document owned by the caller."""
        doc = await self._doc_repo.get_document(document_id)
        if str(doc.user_id) != self._user_id:
            raise OwnershipViolationError(
                "Document ownership does not match authenticated recovery user."
            )

        if doc.parse_status == "parsed":
            return DocumentRecoveryItemResult(
                document_id=doc.id,
                poem_id=doc.poem_id,
                filename=doc.filename,
                status="skipped_already_parsed",
                total_passages=doc.paragraph_count or 0,
            )

        cutoff = stale_before or (
            datetime.now(timezone.utc)
            - timedelta(seconds=self._settings.document_recovery_stale_seconds)
        )
        if (
            doc.parse_status in ("pending", "parsing")
            and not force_retry_pending
            and doc.updated_at >= cutoff
        ):
            return DocumentRecoveryItemResult(
                document_id=doc.id,
                poem_id=doc.poem_id,
                filename=doc.filename,
                status="skipped_not_stale",
            )

        try:
            raw_bytes = await self._storage.download_bytes(object_path=doc.storage_path)

            actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
            if actual_sha256 != doc.sha256_checksum:
                raise ValueError(
                    "Stored file SHA-256 checksum mismatch; refusing to re-extract corrupted content."
                )

            extraction = extract_document_passages(
                filename=doc.filename,
                mime_type=doc.mime_type,
                data=raw_bytes,
                max_upload_size_bytes=self._settings.max_upload_size_bytes,
                max_docx_uncompressed_bytes=self._settings.max_docx_uncompressed_bytes,
            )

            existing_passages = await self._doc_repo.list_passages_for_document(doc.id)
            existing_ids = {p.id for p in existing_passages}
            existing_locations = {
                (p.page_number, p.paragraph_index) for p in existing_passages
            }

            missing_payloads = []
            for passage in extraction.passages:
                det_id = passage.deterministic_uuid(doc.id)
                loc = (passage.page_number, passage.paragraph_index)
                if det_id in existing_ids or loc in existing_locations:
                    continue
                missing_payloads.append(
                    DocumentPassageCreate(
                        id=det_id,
                        poem_id=doc.poem_id,
                        document_id=doc.id,
                        filename=doc.filename,
                        page_number=passage.page_number,
                        paragraph_index=passage.paragraph_index,
                        line_start=passage.line_start,
                        line_end=passage.line_end,
                        char_start=passage.char_start,
                        char_end=passage.char_end,
                        section_heading=passage.section_heading,
                        passage_text=passage.passage_text,
                    )
                )

            inserted = (
                await self._doc_repo.insert_passages_idempotent(missing_payloads)
                if missing_payloads
                else []
            )

            await self._doc_repo.update_parse_status(
                doc.id,
                "parsed",
                page_count=extraction.page_count,
                paragraph_count=extraction.paragraph_count,
            )

            return DocumentRecoveryItemResult(
                document_id=doc.id,
                poem_id=doc.poem_id,
                filename=doc.filename,
                status="recovered",
                passages_inserted=len(inserted),
                total_passages=extraction.paragraph_count,
            )
        except (DocumentExtractionError, StorageServiceError, Exception) as exc:
            failure_msg = self._format_failure_message(exc)
            try:
                await self._doc_repo.update_parse_status(
                    doc.id,
                    "failed",
                    parse_error=failure_msg,
                )
            except Exception:
                pass
            return DocumentRecoveryItemResult(
                document_id=doc.id,
                poem_id=doc.poem_id,
                filename=doc.filename,
                status="failed",
                error=failure_msg,
            )

    async def recover_incomplete_documents(
        self,
        *,
        poem_id: UUID | None = None,
        include_failed: bool = True,
        limit: int | None = None,
        now: datetime | None = None,
    ) -> DocumentRecoveryBatchResult:
        """Identify stale pending/parsing and failed user-owned documents and recover them."""
        reference_now = now or datetime.now(timezone.utc)
        stale_before = reference_now - timedelta(
            seconds=self._settings.document_recovery_stale_seconds
        )
        candidates = await self._doc_repo.list_recoverable_documents(
            stale_before=stale_before,
            include_failed=include_failed,
            poem_id=poem_id,
            limit=limit or self._settings.document_recovery_batch_limit,
        )

        items: list[DocumentRecoveryItemResult] = []
        recovered_count = 0
        skipped_count = 0
        failed_count = 0

        for doc in candidates:
            result = await self.recover_document(
                doc.id,
                stale_before=stale_before,
            )
            items.append(result)
            if result.status == "recovered":
                recovered_count += 1
            elif result.status == "failed":
                failed_count += 1
            else:
                skipped_count += 1

        return DocumentRecoveryBatchResult(
            scanned_count=len(candidates),
            recovered_count=recovered_count,
            skipped_count=skipped_count,
            failed_count=failed_count,
            items=items,
        )
