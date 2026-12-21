from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, TypeVar
from uuid import UUID

from pydantic import BaseModel

from app.schemas.auth import AuthenticatedUser
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageRecord,
    ChatThreadCreate,
    ChatThreadRecord,
)
from app.schemas.citation import CitationTargetType, EvidenceStatus, SourceCitation
from app.schemas.document import (
    DocumentParseStatus,
    DocumentPassageCreate,
    DocumentPassageRecord,
    SourceDocumentCreate,
    SourceDocumentRecord,
)
from app.schemas.poem import (
    AnalysisVersionCreate,
    AnalysisVersionRecord,
    AnalysisVersionStatus,
    GeneratedImageAssetCreate,
    GeneratedImageAssetRecord,
    InterpretationClaimSchema,
    LineExplanationSchema,
    LiteraryDeviceSchema,
    LiteralVsInterpretationSchema,
    PoemCreate,
    PoemEntryResponse,
    PoemMetadataSchema,
    PoemRecord,
    PoemStatus,
    SensoryDetailSchema,
    StanzaDataSchema,
    StanzaScenePlanCreate,
    StanzaScenePlanRecord,
    TextualVariantSchema,
    ThemeDetailSchema,
    VisualBibleCreate,
    VisualBibleRecord,
    VocabularyItemSchema,
    WorkflowRunCreate,
    WorkflowRunRecord,
    WorkflowStatus,
    WorkflowType,
)
from app.services.supabase_client import SupabaseAdminClient, SupabaseUserClient

ModelT = TypeVar("ModelT", bound=BaseModel)


class RepositoryError(Exception):
    """Base exception for repository persistence failures."""


class RepositoryNotFoundError(RepositoryError):
    """Raised when a requested record does not exist or is not owned by the caller."""


class RepositoryConflictError(RepositoryError):
    """Raised when a unique constraint or state conflict occurs."""


class OwnershipViolationError(RepositoryError):
    """Raised when an ownership invariant or authorization boundary is violated."""


class AdministrativeAccessError(RepositoryError):
    """Raised when an administrative repository is misused or improperly initialized."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_json(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    if isinstance(value, dict):
        return {k: _sanitize_json(v) for k, v in value.items()}
    return value


class UserScopedRepository:
    """Base class for all normal user-scoped PostgREST repositories.

    Every operation derives ownership strictly from the verified AuthenticatedUser
    and executes with a user-scoped SupabaseUserClient (RLS enforced).
    """

    def __init__(
        self,
        current_user: AuthenticatedUser,
        client: SupabaseUserClient,
    ) -> None:
        if not isinstance(current_user, AuthenticatedUser) or not current_user.id.strip():
            raise OwnershipViolationError("A verified AuthenticatedUser is required.")
        if not isinstance(client, SupabaseUserClient):
            raise OwnershipViolationError(
                "User-scoped repositories require a SupabaseUserClient."
            )
        self._user_id: str = current_user.id.strip()
        self._client: SupabaseUserClient = client

    @property
    def user_id(self) -> str:
        return self._user_id

    def _with_owner(self, payload: dict[str, Any]) -> dict[str, Any]:
        if "user_id" in payload and str(payload["user_id"]) != self._user_id:
            raise OwnershipViolationError(
                "Client-supplied user_id does not match authenticated user."
            )
        enriched = _sanitize_json(payload)
        enriched["user_id"] = self._user_id
        return enriched

    @staticmethod
    def _handle_error_response(status_code: int, body_text: str) -> None:
        if status_code in (401, 403):
            raise OwnershipViolationError("Access denied by database ownership policy.")
        if status_code == 409:
            raise RepositoryConflictError(f"Database conflict: {body_text[:200]}")
        if status_code == 404:
            raise RepositoryNotFoundError("Requested record was not found.")
        if status_code >= 400:
            raise RepositoryError(f"Database request failed with status {status_code}.")

    async def _select(
        self,
        table: str,
        *,
        filters: dict[str, str] | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict[str, Any]]:
        rows, _ = await self._select_with_count(
            table,
            filters=filters,
            order=order,
            limit=limit,
            offset=offset,
            count_exact=False,
        )
        return rows

    async def _select_with_count(
        self,
        table: str,
        *,
        filters: dict[str, str] | None = None,
        order: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
        count_exact: bool = True,
    ) -> tuple[list[dict[str, Any]], int]:
        if filters and "user_id" in filters:
            raise OwnershipViolationError("Caller filters cannot override user_id.")

        params: dict[str, str] = {"select": "*"}
        if filters:
            params.update(filters)
        params["user_id"] = f"eq.{self._user_id}"
        if order:
            params["order"] = order
        if limit is not None:
            params["limit"] = str(limit)
        if offset is not None:
            params["offset"] = str(offset)

        headers = {"Prefer": "count=exact"} if count_exact else None
        async with self._client.create_http_client() as http:
            response = await http.get(f"/rest/v1/{table}", params=params, headers=headers)

        if response.status_code >= 400:
            self._handle_error_response(response.status_code, response.text)
        data = response.json()
        rows = data if isinstance(data, list) else []

        total = len(rows)
        if count_exact:
            content_range = response.headers.get("content-range", "")
            if "/" in content_range:
                suffix = content_range.rsplit("/", 1)[-1].strip()
                if suffix.isdigit():
                    total = int(suffix)
        return rows, total

    async def _select_one(
        self,
        table: str,
        *,
        filters: dict[str, str],
    ) -> dict[str, Any]:
        rows = await self._select(table, filters=filters, limit=1)
        if not rows:
            raise RepositoryNotFoundError(f"Record not found in {table}.")
        return rows[0]

    async def _insert(
        self,
        table: str,
        payload: dict[str, Any] | list[dict[str, Any]],
        *,
        upsert: bool = False,
        ignore_duplicates: bool = False,
        on_conflict: str | None = None,
    ) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            body: Any = [self._with_owner(item) for item in payload]
        else:
            body = self._with_owner(payload)

        prefer = "return=representation"
        if upsert:
            resolution = "ignore-duplicates" if ignore_duplicates else "merge-duplicates"
            prefer = f"resolution={resolution},return=representation"

        params: dict[str, str] = {}
        if on_conflict:
            params["on_conflict"] = on_conflict

        async with self._client.create_http_client() as http:
            response = await http.post(
                f"/rest/v1/{table}",
                params=params or None,
                headers={"Prefer": prefer},
                json=body,
            )

        if response.status_code >= 400:
            self._handle_error_response(response.status_code, response.text)
        data = response.json()
        return data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])

    async def _update_one(
        self,
        table: str,
        *,
        filters: dict[str, str],
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        if "user_id" in updates:
            raise OwnershipViolationError("Ownership user_id cannot be reassigned.")
        if "user_id" in filters:
            raise OwnershipViolationError("Caller filters cannot override user_id.")

        params: dict[str, str] = {**filters, "user_id": f"eq.{self._user_id}"}
        async with self._client.create_http_client() as http:
            response = await http.patch(
                f"/rest/v1/{table}",
                params=params,
                headers={"Prefer": "return=representation"},
                json=_sanitize_json(updates),
            )

        if response.status_code >= 400:
            self._handle_error_response(response.status_code, response.text)
        data = response.json()
        if not isinstance(data, list) or not data:
            raise RepositoryNotFoundError(f"Record not found in {table}.")
        return data[0]

    async def _delete_one(
        self,
        table: str,
        *,
        filters: dict[str, str],
        require_deleted: bool = False,
    ) -> None:
        if "user_id" in filters:
            raise OwnershipViolationError("Caller filters cannot override user_id.")

        params: dict[str, str] = {**filters, "user_id": f"eq.{self._user_id}"}
        headers = {"Prefer": "return=representation"} if require_deleted else None
        async with self._client.create_http_client() as http:
            response = await http.delete(
                f"/rest/v1/{table}",
                params=params,
                headers=headers,
            )

        if response.status_code >= 400:
            self._handle_error_response(response.status_code, response.text)
        if require_deleted:
            if response.status_code == 204 or not response.content:
                raise RepositoryNotFoundError(f"Record not found in {table}.")
            deleted = response.json()
            if not isinstance(deleted, list) or not deleted:
                raise RepositoryNotFoundError(f"Record not found in {table}.")

    async def _rpc(self, fn_name: str, payload: dict[str, Any]) -> Any:
        async with self._client.create_http_client() as http:
            response = await http.post(
                f"/rest/v1/rpc/{fn_name}",
                json=_sanitize_json(payload),
            )
        if response.status_code >= 400:
            self._handle_error_response(response.status_code, response.text)
        return response.json() if response.content else None


# ---------------------------------------------------------------------------
# Repository Interfaces
# ---------------------------------------------------------------------------


class PoemRepositoryInterface(ABC):
    @abstractmethod
    async def create_poem(self, payload: PoemCreate) -> PoemRecord: ...

    @abstractmethod
    async def get_poem(self, poem_id: UUID) -> PoemRecord: ...

    @abstractmethod
    async def get_poem_by_slug(self, slug: str) -> PoemRecord: ...

    @abstractmethod
    async def list_poems(self) -> list[PoemRecord]: ...

    @abstractmethod
    async def update_poem_status(
        self,
        poem_id: UUID,
        status: PoemStatus,
        active_analysis_version_id: UUID | None = None,
    ) -> PoemRecord: ...


class DocumentRepositoryInterface(ABC):
    @abstractmethod
    async def create_document(self, payload: SourceDocumentCreate) -> SourceDocumentRecord: ...

    @abstractmethod
    async def get_document(self, document_id: UUID) -> SourceDocumentRecord: ...

    @abstractmethod
    async def list_documents(
        self,
        *,
        poem_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SourceDocumentRecord], int]: ...

    @abstractmethod
    async def list_documents_for_poem(self, poem_id: UUID) -> list[SourceDocumentRecord]: ...

    @abstractmethod
    async def list_recoverable_documents(
        self,
        *,
        stale_before: datetime,
        include_failed: bool = True,
        poem_id: UUID | None = None,
        limit: int = 50,
    ) -> list[SourceDocumentRecord]: ...

    @abstractmethod
    async def delete_document(self, document_id: UUID) -> None: ...

    @abstractmethod
    async def update_parse_status(
        self,
        document_id: UUID,
        parse_status: DocumentParseStatus,
        *,
        page_count: int | None = None,
        paragraph_count: int | None = None,
        parse_error: str | None = None,
    ) -> SourceDocumentRecord: ...

    @abstractmethod
    async def insert_passages(
        self, passages: list[DocumentPassageCreate]
    ) -> list[DocumentPassageRecord]: ...

    @abstractmethod
    async def insert_passages_idempotent(
        self, passages: list[DocumentPassageCreate]
    ) -> list[DocumentPassageRecord]: ...

    @abstractmethod
    async def list_passages_for_document(
        self, document_id: UUID
    ) -> list[DocumentPassageRecord]: ...

    @abstractmethod
    async def list_passages_for_document_paginated(
        self, document_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[DocumentPassageRecord], int]: ...

    @abstractmethod
    async def list_passages_for_poem(self, poem_id: UUID) -> list[DocumentPassageRecord]: ...

    @abstractmethod
    async def search_passages(
        self, poem_id: UUID, query: str, limit: int = 20
    ) -> list[DocumentPassageRecord]: ...


class AnalysisRepositoryInterface(ABC):
    @abstractmethod
    async def create_analysis_version(
        self, payload: AnalysisVersionCreate
    ) -> AnalysisVersionRecord: ...

    @abstractmethod
    async def get_analysis_version(self, version_id: UUID) -> AnalysisVersionRecord: ...

    @abstractmethod
    async def list_analysis_versions(self, poem_id: UUID) -> list[AnalysisVersionRecord]: ...

    @abstractmethod
    async def update_analysis_version_status(
        self,
        version_id: UUID,
        status: AnalysisVersionStatus,
        error_message: str | None = None,
    ) -> AnalysisVersionRecord: ...

    @abstractmethod
    async def create_workflow_run(self, payload: WorkflowRunCreate) -> WorkflowRunRecord: ...

    @abstractmethod
    async def update_workflow_run(
        self,
        run_id: UUID,
        status: WorkflowStatus,
        *,
        current_step: str | None = None,
        output_summary: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> WorkflowRunRecord: ...

    @abstractmethod
    async def save_stanza_analysis(
        self,
        poem_id: UUID,
        analysis_version_id: UUID,
        stanza: StanzaDataSchema,
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def get_next_version_number(self, poem_id: UUID) -> int: ...

    @abstractmethod
    async def get_workflow_run(self, run_id: UUID) -> WorkflowRunRecord: ...

    @abstractmethod
    async def get_latest_workflow_run_for_poem(
        self,
        poem_id: UUID,
        workflow_type: WorkflowType = "poem_analysis",
    ) -> WorkflowRunRecord | None: ...

    @abstractmethod
    async def commit_analysis_atomically(
        self,
        *,
        poem_id: UUID,
        analysis_version_id: UUID,
        metadata: PoemMetadataSchema,
        stanzas: list[StanzaDataSchema],
        opening_lines: list[str] | None = None,
        summary: str = "",
    ) -> dict[str, Any]: ...

    @abstractmethod
    async def get_published_poem_entry(self, poem_id: UUID) -> PoemEntryResponse: ...


class VisualAssetRepositoryInterface(ABC):
    @abstractmethod
    async def create_visual_bible(self, payload: VisualBibleCreate) -> VisualBibleRecord: ...

    @abstractmethod
    async def list_visual_bibles(self, poem_id: UUID) -> list[VisualBibleRecord]: ...

    @abstractmethod
    async def upsert_scene_plan(
        self, payload: StanzaScenePlanCreate
    ) -> StanzaScenePlanRecord: ...

    @abstractmethod
    async def list_scene_plans(self, visual_bible_id: UUID) -> list[StanzaScenePlanRecord]: ...

    @abstractmethod
    async def register_image_asset(
        self, payload: GeneratedImageAssetCreate
    ) -> GeneratedImageAssetRecord: ...

    @abstractmethod
    async def list_image_assets(
        self, scene_plan_id: UUID
    ) -> list[GeneratedImageAssetRecord]: ...


class ChatRepositoryInterface(ABC):
    @abstractmethod
    async def create_thread(self, payload: ChatThreadCreate) -> ChatThreadRecord: ...

    @abstractmethod
    async def get_thread(self, thread_id: UUID) -> ChatThreadRecord: ...

    @abstractmethod
    async def list_threads_for_poem(self, poem_id: UUID) -> list[ChatThreadRecord]: ...

    @abstractmethod
    async def append_message(self, payload: ChatMessageCreate) -> ChatMessageRecord: ...

    @abstractmethod
    async def list_messages(self, thread_id: UUID) -> list[ChatMessageRecord]: ...


# ---------------------------------------------------------------------------
# User-Scoped PostgREST Implementations
# ---------------------------------------------------------------------------


class UserPoemRepository(UserScopedRepository, PoemRepositoryInterface):
    async def create_poem(self, payload: PoemCreate) -> PoemRecord:
        rows = await self._insert("poems", payload.model_dump())
        return PoemRecord.model_validate(rows[0])

    async def get_poem(self, poem_id: UUID) -> PoemRecord:
        row = await self._select_one("poems", filters={"id": f"eq.{poem_id}"})
        return PoemRecord.model_validate(row)

    async def get_poem_by_slug(self, slug: str) -> PoemRecord:
        row = await self._select_one("poems", filters={"slug": f"eq.{slug}"})
        return PoemRecord.model_validate(row)

    async def list_poems(self) -> list[PoemRecord]:
        rows = await self._select("poems", order="updated_at.desc")
        return [PoemRecord.model_validate(row) for row in rows]

    async def update_poem_status(
        self,
        poem_id: UUID,
        status: PoemStatus,
        active_analysis_version_id: UUID | None = None,
    ) -> PoemRecord:
        updates: dict[str, Any] = {"status": status}
        if active_analysis_version_id is not None:
            updates["active_analysis_version_id"] = str(active_analysis_version_id)
        row = await self._update_one(
            "poems",
            filters={"id": f"eq.{poem_id}"},
            updates=updates,
        )
        return PoemRecord.model_validate(row)


class UserDocumentRepository(UserScopedRepository, DocumentRepositoryInterface):
    async def create_document(self, payload: SourceDocumentCreate) -> SourceDocumentRecord:
        body = payload.model_dump()
        if body.get("id") is None:
            body.pop("id", None)
        rows = await self._insert("source_documents", body)
        return SourceDocumentRecord.model_validate(rows[0])

    async def get_document(self, document_id: UUID) -> SourceDocumentRecord:
        row = await self._select_one(
            "source_documents", filters={"id": f"eq.{document_id}"}
        )
        return SourceDocumentRecord.model_validate(row)

    async def list_documents(
        self,
        *,
        poem_id: UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SourceDocumentRecord], int]:
        filters: dict[str, str] = {}
        if poem_id is not None:
            filters["poem_id"] = f"eq.{poem_id}"
        rows, total = await self._select_with_count(
            "source_documents",
            filters=filters or None,
            order="created_at.desc",
            limit=limit,
            offset=offset,
        )
        return [SourceDocumentRecord.model_validate(row) for row in rows], total

    async def list_documents_for_poem(self, poem_id: UUID) -> list[SourceDocumentRecord]:
        rows = await self._select(
            "source_documents",
            filters={"poem_id": f"eq.{poem_id}"},
            order="created_at.desc",
        )
        return [SourceDocumentRecord.model_validate(row) for row in rows]

    async def list_recoverable_documents(
        self,
        *,
        stale_before: datetime,
        include_failed: bool = True,
        poem_id: UUID | None = None,
        limit: int = 50,
    ) -> list[SourceDocumentRecord]:
        stale_iso = stale_before.astimezone(timezone.utc).isoformat()
        pending_branch = f"and(parse_status.in.(pending,parsing),updated_at.lt.{stale_iso})"
        or_expr = (
            f"({pending_branch},parse_status.eq.failed)"
            if include_failed
            else f"({pending_branch})"
        )
        filters: dict[str, str] = {"or": or_expr}
        if poem_id is not None:
            filters["poem_id"] = f"eq.{poem_id}"

        rows = await self._select(
            "source_documents",
            filters=filters,
            order="updated_at.asc",
            limit=limit,
        )
        return [SourceDocumentRecord.model_validate(row) for row in rows]

    async def delete_document(self, document_id: UUID) -> None:
        await self._delete_one(
            "source_documents",
            filters={"id": f"eq.{document_id}"},
            require_deleted=True,
        )

    async def update_parse_status(
        self,
        document_id: UUID,
        parse_status: DocumentParseStatus,
        *,
        page_count: int | None = None,
        paragraph_count: int | None = None,
        parse_error: str | None = None,
    ) -> SourceDocumentRecord:
        updates: dict[str, Any] = {"parse_status": parse_status}
        if page_count is not None:
            updates["page_count"] = page_count
        if paragraph_count is not None:
            updates["paragraph_count"] = paragraph_count
        if parse_error is not None:
            updates["parse_error"] = parse_error
        elif parse_status == "parsed":
            updates["parse_error"] = None
        if parse_status == "parsed":
            updates["parsed_at"] = _utc_now_iso()

        row = await self._update_one(
            "source_documents",
            filters={"id": f"eq.{document_id}"},
            updates=updates,
        )
        return SourceDocumentRecord.model_validate(row)

    async def insert_passages(
        self, passages: list[DocumentPassageCreate]
    ) -> list[DocumentPassageRecord]:
        if not passages:
            return []
        all_have_ids = all(item.id is not None for item in passages)
        payloads: list[dict[str, Any]] = []
        for item in passages:
            raw = item.model_dump()
            if not all_have_ids:
                raw.pop("id", None)
            payloads.append(raw)
        rows = await self._insert("document_passages", payloads)
        return [DocumentPassageRecord.model_validate(row) for row in rows]

    async def insert_passages_idempotent(
        self, passages: list[DocumentPassageCreate]
    ) -> list[DocumentPassageRecord]:
        if not passages:
            return []
        if not all(item.id is not None for item in passages):
            raise RepositoryError(
                "Idempotent passage insertion requires deterministic passage IDs."
            )
        payloads = [item.model_dump() for item in passages]
        rows = await self._insert(
            "document_passages",
            payloads,
            upsert=True,
            ignore_duplicates=True,
            on_conflict="id",
        )
        return [DocumentPassageRecord.model_validate(row) for row in rows]

    async def list_passages_for_document(
        self, document_id: UUID
    ) -> list[DocumentPassageRecord]:
        rows = await self._select(
            "document_passages",
            filters={"document_id": f"eq.{document_id}"},
            order="page_number.asc.nullsfirst,paragraph_index.asc",
        )
        return [DocumentPassageRecord.model_validate(row) for row in rows]

    async def list_passages_for_document_paginated(
        self, document_id: UUID, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[DocumentPassageRecord], int]:
        rows, total = await self._select_with_count(
            "document_passages",
            filters={"document_id": f"eq.{document_id}"},
            order="page_number.asc.nullsfirst,paragraph_index.asc",
            limit=limit,
            offset=offset,
        )
        return [DocumentPassageRecord.model_validate(row) for row in rows], total

    async def list_passages_for_poem(self, poem_id: UUID) -> list[DocumentPassageRecord]:
        rows = await self._select(
            "document_passages",
            filters={"poem_id": f"eq.{poem_id}"},
            order="created_at.asc,page_number.asc.nullsfirst,paragraph_index.asc",
        )
        return [DocumentPassageRecord.model_validate(row) for row in rows]

    async def search_passages(
        self, poem_id: UUID, query: str, limit: int = 20
    ) -> list[DocumentPassageRecord]:
        cleaned_query = query.strip()
        if not cleaned_query:
            return []
        rows = await self._select(
            "document_passages",
            filters={
                "poem_id": f"eq.{poem_id}",
                "search_tsv": f"wfts(english).{cleaned_query}",
            },
            limit=limit,
        )
        return [DocumentPassageRecord.model_validate(row) for row in rows]


class UserAnalysisRepository(UserScopedRepository, AnalysisRepositoryInterface):
    async def create_analysis_version(
        self, payload: AnalysisVersionCreate
    ) -> AnalysisVersionRecord:
        rows = await self._insert("analysis_versions", payload.model_dump())
        return AnalysisVersionRecord.model_validate(rows[0])

    async def get_analysis_version(self, version_id: UUID) -> AnalysisVersionRecord:
        row = await self._select_one(
            "analysis_versions", filters={"id": f"eq.{version_id}"}
        )
        return AnalysisVersionRecord.model_validate(row)

    async def list_analysis_versions(self, poem_id: UUID) -> list[AnalysisVersionRecord]:
        rows = await self._select(
            "analysis_versions",
            filters={"poem_id": f"eq.{poem_id}"},
            order="version_number.desc",
        )
        return [AnalysisVersionRecord.model_validate(row) for row in rows]

    async def update_analysis_version_status(
        self,
        version_id: UUID,
        status: AnalysisVersionStatus,
        error_message: str | None = None,
    ) -> AnalysisVersionRecord:
        updates: dict[str, Any] = {"status": status}
        if error_message is not None:
            updates["error_message"] = error_message
        if status == "completed":
            updates["completed_at"] = _utc_now_iso()
        row = await self._update_one(
            "analysis_versions",
            filters={"id": f"eq.{version_id}"},
            updates=updates,
        )
        return AnalysisVersionRecord.model_validate(row)

    async def create_workflow_run(self, payload: WorkflowRunCreate) -> WorkflowRunRecord:
        rows = await self._insert("workflow_runs", payload.model_dump())
        return WorkflowRunRecord.model_validate(rows[0])

    async def update_workflow_run(
        self,
        run_id: UUID,
        status: WorkflowStatus,
        *,
        current_step: str | None = None,
        output_summary: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> WorkflowRunRecord:
        updates: dict[str, Any] = {"status": status}
        if current_step is not None:
            updates["current_step"] = current_step
        if output_summary is not None:
            updates["output_summary"] = output_summary
        if error_message is not None:
            updates["error_message"] = error_message
        if status == "running":
            updates["started_at"] = _utc_now_iso()
        if status in ("completed", "failed", "cancelled"):
            updates["completed_at"] = _utc_now_iso()

        row = await self._update_one(
            "workflow_runs",
            filters={"id": f"eq.{run_id}"},
            updates=updates,
        )
        return WorkflowRunRecord.model_validate(row)

    _CITATION_TARGET_COLUMN: dict[CitationTargetType, str] = {
        "poem_line": "line_id",
        "stanza_vocabulary": "vocabulary_id",
        "stanza_literary_device": "literary_device_id",
        "stanza_sensory_detail": "sensory_detail_id",
        "stanza_theme": "theme_id",
        "stanza_interpretation": "interpretation_id",
        "chat_message": "chat_message_id",
    }

    async def _insert_citations(
        self,
        *,
        poem_id: UUID,
        analysis_version_id: UUID,
        stanza_id: UUID,
        target_type: CitationTargetType,
        target_id: Any,
        evidence_status: EvidenceStatus,
        citations: list[SourceCitation],
    ) -> None:
        if not citations:
            return
        target_column = self._CITATION_TARGET_COLUMN[target_type]
        rows_to_insert: list[dict[str, Any]] = []
        for citation in citations:
            rows_to_insert.append(
                {
                    "poem_id": poem_id,
                    "analysis_version_id": analysis_version_id,
                    "stanza_id": stanza_id,
                    target_column: target_id,
                    "evidence_status": citation.evidence_status or evidence_status,
                    "document_id": citation.document_id,
                    "passage_id": citation.passage_id,
                    "source_filename": citation.filename,
                    "page_number": citation.page_number,
                    "paragraph_index": citation.paragraph_index,
                    "quoted_excerpt": citation.quoted_excerpt,
                    "confidence": citation.confidence,
                }
            )
        await self._insert("literary_citations", rows_to_insert)

    async def save_stanza_analysis(
        self,
        poem_id: UUID,
        analysis_version_id: UUID,
        stanza: StanzaDataSchema,
    ) -> dict[str, Any]:
        """Persist a stanza and its child literary items/citations over PostgREST.

        IMPORTANT: Sequential PostgREST HTTP requests are NOT an atomic single
        database transaction. On child insertion failure, this method performs a
        best-effort compensating delete of the created `poem_stanzas` row (which
        cascades to child rows). Full ACID atomicity for final analysis commits
        should use a PostgreSQL RPC or direct psycopg transaction in the
        analysis module.
        """
        stanza_rows = await self._insert(
            "poem_stanzas",
            {
                "poem_id": poem_id,
                "analysis_version_id": analysis_version_id,
                "stanza_number": stanza.number,
                "stanza_slug": stanza.id,
                "heading": stanza.heading,
                "rhyme_scheme": stanza.rhyme_scheme,
                "line_range": stanza.line_range,
                "introduction": stanza.introduction,
                "paraphrase": stanza.paraphrase,
                "atmosphere": stanza.atmosphere,
                "connections": stanza.connections,
                "takeaways": stanza.takeaways,
                "suggested_questions": stanza.suggested_questions,
            },
        )
        saved_stanza = stanza_rows[0]
        stanza_id = saved_stanza["id"]

        try:
            await self._persist_stanza_children(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                stanza=stanza,
            )
        except Exception:
            try:
                await self._delete_one("poem_stanzas", filters={"id": f"eq.{stanza_id}"})
            except Exception:
                pass
            raise

        return saved_stanza

    async def get_next_version_number(self, poem_id: UUID) -> int:
        versions = await self.list_analysis_versions(poem_id)
        if not versions:
            return 1
        return max(v.version_number for v in versions) + 1

    async def get_workflow_run(self, run_id: UUID) -> WorkflowRunRecord:
        row = await self._select_one("workflow_runs", filters={"id": f"eq.{run_id}"})
        return WorkflowRunRecord.model_validate(row)

    async def get_latest_workflow_run_for_poem(
        self,
        poem_id: UUID,
        workflow_type: WorkflowType = "poem_analysis",
    ) -> WorkflowRunRecord | None:
        rows = await self._select(
            "workflow_runs",
            filters={
                "poem_id": f"eq.{poem_id}",
                "workflow_type": f"eq.{workflow_type}",
            },
            order="created_at.desc",
            limit=1,
        )
        if not rows:
            return None
        return WorkflowRunRecord.model_validate(rows[0])

    async def commit_analysis_atomically(
        self,
        *,
        poem_id: UUID,
        analysis_version_id: UUID,
        metadata: PoemMetadataSchema,
        stanzas: list[StanzaDataSchema],
        opening_lines: list[str] | None = None,
        summary: str = "",
    ) -> dict[str, Any]:
        """Commit a verified poem analysis in one atomic PostgreSQL transaction via RPC."""
        meta_payload = metadata.model_dump(by_alias=True)
        if opening_lines is not None:
            meta_payload["openingLines"] = opening_lines
        if summary:
            meta_payload["summary"] = summary
        stanzas_payload = [stanza.model_dump(by_alias=True) for stanza in stanzas]
        result = await self._rpc(
            "commit_poem_analysis",
            {
                "p_poem_id": poem_id,
                "p_analysis_version_id": analysis_version_id,
                "p_metadata": meta_payload,
                "p_stanzas": stanzas_payload,
            },
        )
        return result if isinstance(result, dict) else {"result": result}

    @staticmethod
    def _row_to_source_citation(row: dict[str, Any]) -> SourceCitation:
        return SourceCitation(
            document_id=row.get("document_id"),
            passage_id=row.get("passage_id"),
            filename=row.get("source_filename"),
            page_number=row.get("page_number"),
            paragraph_index=row.get("paragraph_index"),
            quoted_excerpt=row.get("quoted_excerpt"),
            evidence_status=row["evidence_status"],
            confidence=row.get("confidence"),
        )

    async def get_published_poem_entry(self, poem_id: UUID) -> PoemEntryResponse:
        poem_row = await self._select_one("poems", filters={"id": f"eq.{poem_id}"})
        poem = PoemRecord.model_validate(poem_row)
        if poem.active_analysis_version_id is None:
            raise RepositoryNotFoundError(
                "No verified analysis has been published for this poem yet."
            )
        version_id = poem.active_analysis_version_id

        stanza_rows = await self._select(
            "poem_stanzas",
            filters={
                "poem_id": f"eq.{poem_id}",
                "analysis_version_id": f"eq.{version_id}",
            },
            order="stanza_number.asc",
        )
        line_rows = await self._select(
            "poem_lines",
            filters={
                "poem_id": f"eq.{poem_id}",
                "analysis_version_id": f"eq.{version_id}",
            },
            order="line_number.asc",
        )
        vocab_rows = await self._select(
            "stanza_vocabulary",
            filters={"poem_id": f"eq.{poem_id}"},
            order="sort_order.asc",
        )
        device_rows = await self._select(
            "stanza_literary_devices",
            filters={"poem_id": f"eq.{poem_id}"},
            order="sort_order.asc",
        )
        sensory_rows = await self._select(
            "stanza_sensory_details",
            filters={"poem_id": f"eq.{poem_id}"},
            order="sort_order.asc",
        )
        theme_rows = await self._select(
            "stanza_themes",
            filters={"poem_id": f"eq.{poem_id}"},
            order="sort_order.asc",
        )
        interp_rows = await self._select(
            "stanza_interpretations",
            filters={"poem_id": f"eq.{poem_id}"},
            order="sort_order.asc",
        )
        citation_rows = await self._select(
            "literary_citations",
            filters={
                "poem_id": f"eq.{poem_id}",
                "analysis_version_id": f"eq.{version_id}",
            },
        )

        citations_by_target: dict[tuple[str, str], list[SourceCitation]] = {}
        fk_columns = (
            ("poem_line", "line_id"),
            ("stanza_vocabulary", "vocabulary_id"),
            ("stanza_literary_device", "literary_device_id"),
            ("stanza_sensory_detail", "sensory_detail_id"),
            ("stanza_theme", "theme_id"),
            ("stanza_interpretation", "interpretation_id"),
        )
        for crow in citation_rows:
            cit = self._row_to_source_citation(crow)
            for kind, col in fk_columns:
                tid = crow.get(col)
                if tid:
                    citations_by_target.setdefault((kind, str(tid)), []).append(cit)
                    break

        stanzas: list[StanzaDataSchema] = []
        for srow in stanza_rows:
            sid = str(srow["id"])
            s_lines = [
                LineExplanationSchema(
                    line_number=lr["line_number"],
                    text=lr["line_text"],
                    explanation=lr["explanation"],
                    source=lr.get("source_summary") or "",
                    evidence_status=lr["evidence_status"],
                    citations=citations_by_target.get(("poem_line", str(lr["id"])), []),
                )
                for lr in line_rows
                if str(lr["stanza_id"]) == sid
            ]
            s_vocab = [
                VocabularyItemSchema(
                    term=vr["term"],
                    definition=vr["definition"],
                    source=vr.get("source_summary") or "",
                    evidence_status=vr["evidence_status"],
                    citations=citations_by_target.get(
                        ("stanza_vocabulary", str(vr["id"])), []
                    ),
                )
                for vr in vocab_rows
                if str(vr["stanza_id"]) == sid
            ]
            s_devices = [
                LiteraryDeviceSchema(
                    name=dr["device_name"],
                    evidence=dr["evidence_quote"],
                    effect=dr["effect"],
                    source=dr.get("source_summary") or "",
                    evidence_status=dr["evidence_status"],
                    citations=citations_by_target.get(
                        ("stanza_literary_device", str(dr["id"])), []
                    ),
                )
                for dr in device_rows
                if str(dr["stanza_id"]) == sid
            ]
            s_imagery = [
                SensoryDetailSchema(
                    sense=ir["sense"],
                    quote=ir["quote"],
                    note=ir["note"],
                    source=ir.get("source_summary") or "",
                    evidence_status=ir["evidence_status"],
                    citations=citations_by_target.get(
                        ("stanza_sensory_detail", str(ir["id"])), []
                    ),
                )
                for ir in sensory_rows
                if str(ir["stanza_id"]) == sid
            ]
            s_theme_details = [
                ThemeDetailSchema(
                    theme=tr["theme_name"],
                    rationale=tr.get("rationale") or "",
                    source=tr.get("source_summary") or "",
                    evidence_status=tr["evidence_status"],
                    citations=citations_by_target.get(("stanza_theme", str(tr["id"])), []),
                )
                for tr in theme_rows
                if str(tr["stanza_id"]) == sid
            ]
            literal_facts = [
                ir["claim"]
                for ir in interp_rows
                if str(ir["stanza_id"]) == sid and ir["kind"] == "literal_fact"
            ]
            interpretations = [
                InterpretationClaimSchema(
                    claim=ir["claim"],
                    note=ir.get("note") or "",
                    source=ir.get("source_summary") or "",
                    evidence_status=ir["evidence_status"],
                    citations=citations_by_target.get(
                        ("stanza_interpretation", str(ir["id"])), []
                    ),
                )
                for ir in interp_rows
                if str(ir["stanza_id"]) == sid and ir["kind"] == "interpretation"
            ]
            stanzas.append(
                StanzaDataSchema(
                    number=srow["stanza_number"],
                    id=srow["stanza_slug"],
                    heading=srow["heading"],
                    rhyme_scheme=srow.get("rhyme_scheme") or "",
                    line_range=srow.get("line_range") or "",
                    introduction=srow.get("introduction") or "",
                    paraphrase=srow.get("paraphrase") or "",
                    lines=s_lines,
                    vocabulary=s_vocab,
                    literary_devices=s_devices,
                    imagery=s_imagery,
                    themes=[t.theme for t in s_theme_details],
                    theme_details=s_theme_details,
                    literal_vs_interpretation=LiteralVsInterpretationSchema(
                        literal_facts=literal_facts,
                        interpretations=interpretations,
                    ),
                    atmosphere=srow.get("atmosphere") or "",
                    connections=srow.get("connections") or "",
                    takeaways=list(srow.get("takeaways") or []),
                    suggested_questions=list(srow.get("suggested_questions") or []),
                )
            )

        metadata = PoemMetadataSchema(
            title=poem.title,
            author=poem.author,
            written_year=poem.written_year,
            written_location=poem.written_location or "",
            published_first=poem.published_first or "",
            collection=poem.collection or "",
            form=poem.form or "",
            meter=poem.meter or "",
            rhyme_pattern=poem.rhyme_pattern or "",
            canonical_source=poem.canonical_source or "",
            textual_variants=[
                TextualVariantSchema.model_validate(v)
                for v in (poem.textual_variants or [])
            ],
            artistic_continuity_note=poem.artistic_continuity_note or "",
        )
        return PoemEntryResponse(
            id=poem.id,
            slug=poem.slug,
            route_path=f"/{poem.slug}",
            manifest_url=poem.manifest_url,
            opening_lines=poem.opening_lines,
            summary=poem.summary,
            metadata=metadata,
            stanzas=stanzas,
        )

    async def _persist_stanza_children(
        self,
        *,
        poem_id: UUID,
        analysis_version_id: UUID,
        stanza_id: UUID,
        stanza: StanzaDataSchema,
    ) -> None:

        for line in stanza.lines:
            inserted_line = await self._insert(
                "poem_lines",
                {
                    "poem_id": poem_id,
                    "analysis_version_id": analysis_version_id,
                    "stanza_id": stanza_id,
                    "line_number": line.line_number,
                    "line_text": line.text,
                    "explanation": line.explanation,
                    "evidence_status": line.evidence_status,
                    "source_summary": line.source,
                },
            )
            await self._insert_citations(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                target_type="poem_line",
                target_id=inserted_line[0]["id"],
                evidence_status=line.evidence_status,
                citations=line.citations,
            )

        for idx, item in enumerate(stanza.vocabulary):
            inserted_vocab = await self._insert(
                "stanza_vocabulary",
                {
                    "poem_id": poem_id,
                    "stanza_id": stanza_id,
                    "term": item.term,
                    "definition": item.definition,
                    "evidence_status": item.evidence_status,
                    "source_summary": item.source,
                    "sort_order": idx,
                },
            )
            await self._insert_citations(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                target_type="stanza_vocabulary",
                target_id=inserted_vocab[0]["id"],
                evidence_status=item.evidence_status,
                citations=item.citations,
            )

        for idx, device in enumerate(stanza.literary_devices):
            inserted_device = await self._insert(
                "stanza_literary_devices",
                {
                    "poem_id": poem_id,
                    "stanza_id": stanza_id,
                    "device_name": device.name,
                    "evidence_quote": device.evidence,
                    "effect": device.effect,
                    "evidence_status": device.evidence_status,
                    "source_summary": device.source,
                    "sort_order": idx,
                },
            )
            await self._insert_citations(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                target_type="stanza_literary_device",
                target_id=inserted_device[0]["id"],
                evidence_status=device.evidence_status,
                citations=device.citations,
            )

        for idx, detail in enumerate(stanza.imagery):
            inserted_detail = await self._insert(
                "stanza_sensory_details",
                {
                    "poem_id": poem_id,
                    "stanza_id": stanza_id,
                    "sense": detail.sense,
                    "quote": detail.quote,
                    "note": detail.note,
                    "evidence_status": detail.evidence_status,
                    "source_summary": detail.source,
                    "sort_order": idx,
                },
            )
            await self._insert_citations(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                target_type="stanza_sensory_detail",
                target_id=inserted_detail[0]["id"],
                evidence_status=detail.evidence_status,
                citations=detail.citations,
            )

        if stanza.theme_details:
            for idx, theme in enumerate(stanza.theme_details):
                inserted_theme = await self._insert(
                    "stanza_themes",
                    {
                        "poem_id": poem_id,
                        "stanza_id": stanza_id,
                        "theme_name": theme.theme,
                        "rationale": theme.rationale,
                        "evidence_status": theme.evidence_status,
                        "source_summary": theme.source,
                        "sort_order": idx,
                    },
                )
                await self._insert_citations(
                    poem_id=poem_id,
                    analysis_version_id=analysis_version_id,
                    stanza_id=stanza_id,
                    target_type="stanza_theme",
                    target_id=inserted_theme[0]["id"],
                    evidence_status=theme.evidence_status,
                    citations=theme.citations,
                )

        for idx, fact in enumerate(stanza.literal_vs_interpretation.literal_facts):
            await self._insert(
                "stanza_interpretations",
                {
                    "poem_id": poem_id,
                    "stanza_id": stanza_id,
                    "kind": "literal_fact",
                    "claim": fact,
                    "note": "",
                    "evidence_status": "directly_supported",
                    "source_summary": "",
                    "sort_order": idx,
                },
            )

        for idx, interp in enumerate(stanza.literal_vs_interpretation.interpretations):
            inserted_interp = await self._insert(
                "stanza_interpretations",
                {
                    "poem_id": poem_id,
                    "stanza_id": stanza_id,
                    "kind": "interpretation",
                    "claim": interp.claim,
                    "note": interp.note,
                    "evidence_status": interp.evidence_status,
                    "source_summary": interp.source,
                    "sort_order": idx,
                },
            )
            await self._insert_citations(
                poem_id=poem_id,
                analysis_version_id=analysis_version_id,
                stanza_id=stanza_id,
                target_type="stanza_interpretation",
                target_id=inserted_interp[0]["id"],
                evidence_status=interp.evidence_status,
                citations=interp.citations,
            )


class UserVisualAssetRepository(UserScopedRepository, VisualAssetRepositoryInterface):
    async def create_visual_bible(self, payload: VisualBibleCreate) -> VisualBibleRecord:
        rows = await self._insert("visual_bibles", payload.model_dump())
        return VisualBibleRecord.model_validate(rows[0])

    async def list_visual_bibles(self, poem_id: UUID) -> list[VisualBibleRecord]:
        rows = await self._select(
            "visual_bibles",
            filters={"poem_id": f"eq.{poem_id}"},
            order="version_number.desc",
        )
        return [VisualBibleRecord.model_validate(row) for row in rows]

    async def upsert_scene_plan(
        self, payload: StanzaScenePlanCreate
    ) -> StanzaScenePlanRecord:
        rows = await self._insert(
            "stanza_scene_plans",
            payload.model_dump(),
            upsert=True,
            on_conflict="visual_bible_id,stanza_number",
        )
        return StanzaScenePlanRecord.model_validate(rows[0])

    async def list_scene_plans(self, visual_bible_id: UUID) -> list[StanzaScenePlanRecord]:
        rows = await self._select(
            "stanza_scene_plans",
            filters={"visual_bible_id": f"eq.{visual_bible_id}"},
            order="stanza_number.asc",
        )
        return [StanzaScenePlanRecord.model_validate(row) for row in rows]

    async def register_image_asset(
        self, payload: GeneratedImageAssetCreate
    ) -> GeneratedImageAssetRecord:
        rows = await self._insert("generated_image_assets", payload.model_dump())
        return GeneratedImageAssetRecord.model_validate(rows[0])

    async def list_image_assets(
        self, scene_plan_id: UUID
    ) -> list[GeneratedImageAssetRecord]:
        rows = await self._select(
            "generated_image_assets",
            filters={"scene_plan_id": f"eq.{scene_plan_id}"},
            order="asset_version.desc",
        )
        return [GeneratedImageAssetRecord.model_validate(row) for row in rows]


class UserChatRepository(UserScopedRepository, ChatRepositoryInterface):
    async def create_thread(self, payload: ChatThreadCreate) -> ChatThreadRecord:
        rows = await self._insert("chat_threads", payload.model_dump())
        return ChatThreadRecord.model_validate(rows[0])

    async def get_thread(self, thread_id: UUID) -> ChatThreadRecord:
        row = await self._select_one("chat_threads", filters={"id": f"eq.{thread_id}"})
        return ChatThreadRecord.model_validate(row)

    async def list_threads_for_poem(self, poem_id: UUID) -> list[ChatThreadRecord]:
        rows = await self._select(
            "chat_threads",
            filters={"poem_id": f"eq.{poem_id}"},
            order="updated_at.desc",
        )
        return [ChatThreadRecord.model_validate(row) for row in rows]

    async def append_message(self, payload: ChatMessageCreate) -> ChatMessageRecord:
        rows = await self._insert("chat_messages", payload.model_dump())
        return ChatMessageRecord.model_validate(rows[0])

    async def list_messages(self, thread_id: UUID) -> list[ChatMessageRecord]:
        rows = await self._select(
            "chat_messages",
            filters={"thread_id": f"eq.{thread_id}"},
            order="created_at.asc",
        )
        return [ChatMessageRecord.model_validate(row) for row in rows]


# ---------------------------------------------------------------------------
# Restricted Server-Side Administrative Repository
# ---------------------------------------------------------------------------


class AdminMaintenanceRepository:
    """Explicitly restricted administrative repository using SupabaseAdminClient.

    Must never be exposed to normal user endpoints or constructed from a user client.
    Every administrative operation requires a non-empty audit_reason.
    """

    def __init__(self, admin_client: SupabaseAdminClient) -> None:
        if not isinstance(admin_client, SupabaseAdminClient):
            raise AdministrativeAccessError(
                "AdminMaintenanceRepository requires a SupabaseAdminClient."
            )
        self._admin_client = admin_client

    @staticmethod
    def _validate_audit_reason(audit_reason: str) -> str:
        cleaned = audit_reason.strip()
        if len(cleaned) < 5:
            raise AdministrativeAccessError(
                "Administrative operations require a descriptive audit_reason."
            )
        return cleaned

    async def mark_stale_workflow_run_failed(
        self,
        run_id: UUID,
        *,
        error_message: str,
        audit_reason: str,
    ) -> WorkflowRunRecord:
        reason = self._validate_audit_reason(audit_reason)
        cleaned_error = error_message.strip()
        if not cleaned_error:
            raise AdministrativeAccessError("error_message cannot be empty.")

        async with self._admin_client.create_http_client() as http:
            response = await http.patch(
                "/rest/v1/workflow_runs",
                params={"id": f"eq.{run_id}"},
                headers={"Prefer": "return=representation"},
                json={
                    "status": "failed",
                    "error_message": f"{cleaned_error} [admin_audit: {reason}]",
                    "completed_at": _utc_now_iso(),
                },
            )
        if response.status_code in (401, 403):
            raise AdministrativeAccessError("Administrative credentials rejected by database.")
        if response.status_code == 409:
            raise RepositoryConflictError("Administrative workflow update conflicted.")
        if response.status_code >= 400:
            raise RepositoryError(
                f"Admin workflow update failed with status {response.status_code}."
            )
        data = response.json()
        if not isinstance(data, list) or not data:
            raise RepositoryNotFoundError("Workflow run was not found.")
        return WorkflowRunRecord.model_validate(data[0])
