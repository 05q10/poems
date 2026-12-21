from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status

from app.api.deps import get_current_user, get_user_supabase_client
from app.core.config import Settings, get_settings
from app.db.repositories import (
    DocumentRepositoryInterface,
    OwnershipViolationError,
    PoemRepositoryInterface,
    RepositoryConflictError,
    RepositoryError,
    RepositoryNotFoundError,
    UserDocumentRepository,
    UserPoemRepository,
)
from app.schemas.auth import AuthenticatedUser
from app.schemas.document import (
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentUploadResponse,
    PaginatedPassagesResponse,
    SourceDocumentRecord,
)
from app.services.document_ingestion import (
    DocumentIngestionError,
    delete_document_and_file,
    ingest_uploaded_document,
)
from app.services.document_parser import (
    DocumentExtractionError,
    DocumentTooLargeError,
    UnsupportedDocumentTypeError,
)
from app.services.storage import (
    StorageBucketNotFoundError,
    StorageConfigurationError,
    StorageConflictError,
    StorageOperationError,
    StoragePermissionError,
    StorageServiceError,
    SupabaseStorageService,
)
from app.services.supabase_client import SupabaseUserClient

router = APIRouter(tags=["documents"])

_READ_CHUNK_BYTES = 64 * 1024


def get_poem_repository(
    current_user: AuthenticatedUser = Depends(get_current_user),
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
) -> PoemRepositoryInterface:
    return UserPoemRepository(current_user=current_user, client=user_client)


def get_document_repository(
    current_user: AuthenticatedUser = Depends(get_current_user),
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
) -> DocumentRepositoryInterface:
    return UserDocumentRepository(current_user=current_user, client=user_client)


def get_storage_service(
    user_client: SupabaseUserClient = Depends(get_user_supabase_client),
    settings: Settings = Depends(get_settings),
) -> SupabaseStorageService:
    try:
        return SupabaseStorageService(
            client=user_client,
            bucket=settings.supabase_storage_bucket,
        )
    except StorageConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Read uploaded bytes incrementally and abort early if max_bytes is exceeded."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise DocumentTooLargeError(
                f"Uploaded file exceeds maximum allowed limit ({max_bytes} bytes)."
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _raise_for_service_error(exc: Exception) -> None:
    if isinstance(exc, DocumentTooLargeError):
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, UnsupportedDocumentTypeError):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, DocumentExtractionError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": exc.code, "message": str(exc)},
        ) from exc
    if isinstance(exc, (StorageBucketNotFoundError, StorageConfigurationError)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (StoragePermissionError, OwnershipViolationError)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    if isinstance(exc, RepositoryNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (RepositoryConflictError, StorageConflictError)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, (StorageOperationError, DocumentIngestionError, RepositoryError, StorageServiceError)):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    raise exc


@router.post(
    "/poems/{poem_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and extract a source document (PDF, DOCX, or TXT)",
)
async def upload_document(
    poem_id: UUID,
    file: UploadFile = File(...),
    current_user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    poem_repo: PoemRepositoryInterface = Depends(get_poem_repository),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
    storage_service: SupabaseStorageService = Depends(get_storage_service),
) -> DocumentUploadResponse:
    try:
        raw_bytes = await _read_upload_bounded(file, settings.max_upload_size_bytes)
        return await ingest_uploaded_document(
            poem_id=poem_id,
            filename=file.filename,
            content_type=file.content_type,
            data=raw_bytes,
            current_user=current_user,
            settings=settings,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            storage_service=storage_service,
        )
    except Exception as exc:
        _raise_for_service_error(exc)


@router.get(
    "/documents",
    response_model=DocumentListResponse,
    summary="List source documents belonging to the authenticated user",
)
async def list_user_documents(
    poem_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
) -> DocumentListResponse:
    try:
        items, total = await doc_repo.list_documents(
            poem_id=poem_id,
            limit=limit,
            offset=offset,
        )
        return DocumentListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )
    except Exception as exc:
        _raise_for_service_error(exc)


@router.get(
    "/poems/{poem_id}/documents",
    response_model=DocumentListResponse,
    summary="List source documents for a specific user-owned poem",
)
async def list_poem_documents(
    poem_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    poem_repo: PoemRepositoryInterface = Depends(get_poem_repository),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
) -> DocumentListResponse:
    try:
        await poem_repo.get_poem(poem_id)
        items, total = await doc_repo.list_documents(
            poem_id=poem_id,
            limit=limit,
            offset=offset,
        )
        return DocumentListResponse(
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )
    except Exception as exc:
        _raise_for_service_error(exc)


@router.get(
    "/documents/{document_id}",
    response_model=SourceDocumentRecord,
    summary="Retrieve metadata and extraction status for a source document",
)
async def get_document_metadata(
    document_id: UUID,
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
) -> SourceDocumentRecord:
    try:
        return await doc_repo.get_document(document_id)
    except Exception as exc:
        _raise_for_service_error(exc)


@router.get(
    "/documents/{document_id}/passages",
    response_model=PaginatedPassagesResponse,
    summary="Retrieve extracted passages for a document with pagination",
)
async def list_document_passages(
    document_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
) -> PaginatedPassagesResponse:
    try:
        doc = await doc_repo.get_document(document_id)
        items, total = await doc_repo.list_passages_for_document_paginated(
            doc.id,
            limit=limit,
            offset=offset,
        )
        return PaginatedPassagesResponse(
            document_id=doc.id,
            items=items,
            total=total,
            limit=limit,
            offset=offset,
        )
    except Exception as exc:
        _raise_for_service_error(exc)


@router.delete(
    "/documents/{document_id}",
    response_model=DocumentDeleteResponse,
    summary="Safely delete a document and its retained file from private Storage",
)
async def delete_document(
    document_id: UUID,
    doc_repo: DocumentRepositoryInterface = Depends(get_document_repository),
    storage_service: SupabaseStorageService = Depends(get_storage_service),
) -> DocumentDeleteResponse:
    try:
        return await delete_document_and_file(
            document_id=document_id,
            doc_repo=doc_repo,
            storage_service=storage_service,
        )
    except Exception as exc:
        _raise_for_service_error(exc)
