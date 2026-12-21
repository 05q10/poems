from uuid import UUID, uuid4

from app.core.config import Settings
from app.db.repositories import DocumentRepositoryInterface, PoemRepositoryInterface
from app.schemas.auth import AuthenticatedUser
from app.schemas.document import (
    DocumentDeleteResponse,
    DocumentPassageCreate,
    DocumentUploadResponse,
    SourceDocumentCreate,
)
from app.services.document_parser import extract_document_passages
from app.services.storage import (
    SupabaseStorageService,
    build_private_storage_path,
)


class DocumentIngestionError(Exception):
    """Raised when storage or persistence fails during document ingestion or cleanup."""


async def ingest_uploaded_document(
    *,
    poem_id: UUID,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    current_user: AuthenticatedUser,
    settings: Settings,
    poem_repo: PoemRepositoryInterface,
    doc_repo: DocumentRepositoryInterface,
    storage_service: SupabaseStorageService,
) -> DocumentUploadResponse:
    """Validate, extract deterministically, retain in private Storage, and persist passages.

    Transaction & consistency strategy:
    - Storage upload and PostgREST calls span separate services and multiple HTTP
      requests, so cross-service ACID atomicity is NOT guaranteed.
    - Poem ownership and deterministic extraction run *before* Storage upload so
      unsupported, oversized, empty, malformed, or scanned-OCR PDFs fail fast
      without creating orphan Storage objects or partial DB rows.
    - If `create_document` fails after Storage upload succeeds, a best-effort
      compensating delete removes the uploaded Storage object.
    - Passages are inserted in one batch POST (`insert_passages`); if that or
      final status update fails, `source_documents.parse_status` is updated to
      `'failed'` with `parse_error`.
    """
    # 1. Verify poem exists and belongs to the authenticated user.
    await poem_repo.get_poem(poem_id)

    # 2. Validate file metadata/size and run deterministic LLM-free extraction.
    extraction = extract_document_passages(
        filename=filename,
        mime_type=content_type,
        data=data,
        max_upload_size_bytes=settings.max_upload_size_bytes,
        max_docx_uncompressed_bytes=settings.max_docx_uncompressed_bytes,
    )

    # 3. Generate server-side IDs and isolated private storage path.
    document_id = uuid4()
    storage_path = build_private_storage_path(
        user_id=current_user.id,
        poem_id=poem_id,
        document_id=document_id,
        filename=extraction.filename,
    )

    # 4. Retain original binary in private Supabase Storage bucket.
    await storage_service.upload_bytes(
        object_path=storage_path,
        data=data,
        content_type=extraction.mime_type,
    )

    # 5. Persist source_documents metadata; compensate storage on failure.
    try:
        created_doc = await doc_repo.create_document(
            SourceDocumentCreate(
                id=document_id,
                poem_id=poem_id,
                filename=extraction.filename,
                file_type=extraction.file_type,
                mime_type=extraction.mime_type,
                size_bytes=extraction.size_bytes,
                sha256_checksum=extraction.sha256_checksum,
                storage_bucket=storage_service.bucket,
                storage_path=storage_path,
            )
        )
    except Exception as exc:
        cleanup_failed = False
        try:
            await storage_service.delete_object(
                object_path=storage_path,
                ignore_missing_object=True,
            )
        except Exception:
            cleanup_failed = True
        suffix = " (storage cleanup also failed)" if cleanup_failed else ""
        raise DocumentIngestionError(
            f"Failed to persist document metadata{suffix}."
        ) from exc

    # 6. Persist all extracted passages in a single batch insert.
    passage_payloads = [
        DocumentPassageCreate(
            id=passage.deterministic_uuid(created_doc.id),
            poem_id=poem_id,
            document_id=created_doc.id,
            filename=extraction.filename,
            page_number=passage.page_number,
            paragraph_index=passage.paragraph_index,
            line_start=passage.line_start,
            line_end=passage.line_end,
            char_start=passage.char_start,
            char_end=passage.char_end,
            section_heading=passage.section_heading,
            passage_text=passage.passage_text,
        )
        for passage in extraction.passages
    ]

    try:
        inserted_passages = await doc_repo.insert_passages(passage_payloads)
    except Exception as exc:
        try:
            await doc_repo.update_parse_status(
                created_doc.id,
                "failed",
                parse_error="Failed to persist extracted passages.",
            )
        except Exception:
            pass
        raise DocumentIngestionError("Failed to persist extracted passages.") from exc

    # 7. Mark source_documents as parsed with counts.
    try:
        final_doc = await doc_repo.update_parse_status(
            created_doc.id,
            "parsed",
            page_count=extraction.page_count,
            paragraph_count=extraction.paragraph_count,
        )
    except Exception as exc:
        try:
            await doc_repo.update_parse_status(
                created_doc.id,
                "failed",
                parse_error="Failed to finalize document parse status.",
            )
        except Exception:
            pass
        raise DocumentIngestionError("Failed to finalize document parse status.") from exc

    return DocumentUploadResponse(
        document=final_doc,
        passage_count=len(inserted_passages),
    )


async def delete_document_and_file(
    *,
    document_id: UUID,
    doc_repo: DocumentRepositoryInterface,
    storage_service: SupabaseStorageService,
) -> DocumentDeleteResponse:
    """Safely delete a user-owned document's stored file and metadata row.

    Deletes the Storage object *before* deleting the database record so that a
    Storage failure does not leave an untraceable orphaned file in the bucket.
    """
    doc = await doc_repo.get_document(document_id)

    await storage_service.delete_object(
        object_path=doc.storage_path,
        ignore_missing_object=True,
    )

    await doc_repo.delete_document(doc.id)

    return DocumentDeleteResponse(
        deleted=True,
        document_id=doc.id,
        storage_path=doc.storage_path,
    )
