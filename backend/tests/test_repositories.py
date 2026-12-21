from datetime import datetime, timezone
import json
from uuid import uuid4

import httpx
import pytest

from app.db.repositories import (
    AdministrativeAccessError,
    OwnershipViolationError,
    RepositoryNotFoundError,
    AdminMaintenanceRepository,
    UserAnalysisRepository,
    UserChatRepository,
    UserDocumentRepository,
    UserPoemRepository,
    UserVisualAssetRepository,
)
from app.schemas.auth import AuthenticatedUser
from app.schemas.chat import ChatThreadCreate
from app.schemas.citation import SourceCitation
from app.schemas.document import DocumentPassageCreate, SourceDocumentCreate
from app.schemas.poem import (
    LineExplanationSchema,
    PoemCreate,
    StanzaDataSchema,
    VisualBibleCreate,
)
from app.services.supabase_client import SupabaseAdminClient, SupabaseUserClient


def _verified_user(user_id: str | None = None) -> AuthenticatedUser:
    return AuthenticatedUser(
        id=user_id or str(uuid4()),
        email="reader@example.com",
        role="authenticated",
        aud="authenticated",
    )


def _make_user_client(
    access_token: str,
    handler,
) -> SupabaseUserClient:
    return SupabaseUserClient(
        supabase_url="https://example.supabase.co",
        anon_key="test-anon-key",
        access_token=access_token,
        transport=httpx.MockTransport(handler),
    )


def _make_admin_client(handler) -> SupabaseAdminClient:
    return SupabaseAdminClient(
        supabase_url="https://example.supabase.co",
        service_role_key="secret-service-role-key",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_user_poem_repository_binds_authenticated_user_id_and_filters_queries() -> None:
    user = _verified_user()
    poem_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()
    recorded_requests: list[tuple[str, str, dict[str, str], object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        recorded_requests.append(
            (
                request.method,
                request.url.path,
                dict(request.url.params),
                body,
            )
        )
        assert request.headers["apikey"] == "test-anon-key"
        assert request.headers["authorization"] == "Bearer user-jwt-1"
        assert "secret-service-role-key" not in request.headers.values()

        if request.method == "POST":
            return httpx.Response(
                201,
                json=[
                    {
                        "id": str(poem_id),
                        "user_id": body["user_id"],
                        "slug": body["slug"],
                        "title": body["title"],
                        "author": body["author"],
                        "opening_lines": [],
                        "summary": "",
                        "textual_variants": [],
                        "artistic_continuity_note": "",
                        "status": "draft",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )
        return httpx.Response(
            200,
            json=[
                {
                    "id": str(poem_id),
                    "user_id": user.id,
                    "slug": "daffodils",
                    "title": "I Wandered Lonely as a Cloud",
                    "author": "William Wordsworth",
                    "opening_lines": [],
                    "summary": "",
                    "textual_variants": [],
                    "artistic_continuity_note": "",
                    "status": "draft",
                    "created_at": now,
                    "updated_at": now,
                }
            ],
        )

    client = _make_user_client("user-jwt-1", handler)
    repo = UserPoemRepository(current_user=user, client=client)

    created = await repo.create_poem(
        PoemCreate(
            slug="daffodils",
            title="I Wandered Lonely as a Cloud",
            author="William Wordsworth",
        )
    )
    fetched = await repo.get_poem(poem_id)

    assert str(created.user_id) == user.id
    assert fetched.id == poem_id
    assert recorded_requests[0][0] == "POST"
    assert recorded_requests[0][3]["user_id"] == user.id
    assert recorded_requests[1][0] == "GET"
    assert recorded_requests[1][2]["user_id"] == f"eq.{user.id}"
    assert recorded_requests[1][2]["id"] == f"eq.{poem_id}"


@pytest.mark.asyncio
async def test_user_poem_repository_raises_not_found_for_other_users_poem() -> None:
    user = _verified_user()
    other_poem_id = uuid4()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["user_id"] == f"eq.{user.id}"
        return httpx.Response(200, json=[])

    repo = UserPoemRepository(
        current_user=user,
        client=_make_user_client("user-jwt-1", handler),
    )

    with pytest.raises(RepositoryNotFoundError):
        await repo.get_poem(other_poem_id)


def test_user_repository_rejects_admin_client_and_mismatched_owner() -> None:
    user = _verified_user()
    admin_client = _make_admin_client(lambda req: httpx.Response(200, json=[]))

    with pytest.raises(OwnershipViolationError):
        UserPoemRepository(current_user=user, client=admin_client)  # type: ignore[arg-type]

    user_client = _make_user_client("tok", lambda req: httpx.Response(200, json=[]))
    repo = UserPoemRepository(current_user=user, client=user_client)

    with pytest.raises(OwnershipViolationError):
        repo._with_owner({"user_id": str(uuid4()), "title": "Spoofed"})


@pytest.mark.asyncio
async def test_document_repository_supports_deterministic_passage_storage_and_fts() -> None:
    user = _verified_user()
    poem_id = uuid4()
    doc_id = uuid4()
    passage_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()
    seen_queries: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_queries.append(dict(request.url.params))
        if request.url.path.endswith("/source_documents") and request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                201,
                json=[
                    {
                        "id": str(doc_id),
                        "user_id": body["user_id"],
                        "poem_id": body["poem_id"],
                        "filename": body["filename"],
                        "file_type": body["file_type"],
                        "mime_type": body["mime_type"],
                        "size_bytes": body["size_bytes"],
                        "sha256_checksum": body["sha256_checksum"],
                        "storage_bucket": body["storage_bucket"],
                        "storage_path": body["storage_path"],
                        "parse_status": "pending",
                        "created_at": now,
                        "updated_at": now,
                    }
                ],
            )
        if request.url.path.endswith("/document_passages") and request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            assert "embedding" not in body[0]
            return httpx.Response(
                201,
                json=[
                    {
                        "id": str(passage_id),
                        "created_at": now,
                        **body[0],
                    }
                ],
            )
        return httpx.Response(
            200,
            json=[
                {
                    "id": str(passage_id),
                    "user_id": user.id,
                    "poem_id": str(poem_id),
                    "document_id": str(doc_id),
                    "filename": "notes.pdf",
                    "page_number": 2,
                    "paragraph_index": 3,
                    "char_start": 0,
                    "char_end": 35,
                    "passage_text": "Harness bells remind him of duty.",
                    "created_at": now,
                }
            ],
        )

    repo = UserDocumentRepository(
        current_user=user,
        client=_make_user_client("jwt-doc", handler),
    )

    doc = await repo.create_document(
        SourceDocumentCreate(
            poem_id=poem_id,
            filename="notes.pdf",
            file_type="pdf",
            mime_type="application/pdf",
            size_bytes=512,
            sha256_checksum="b" * 64,
            storage_path=f"{user.id}/{poem_id}/{doc_id}/notes.pdf",
        )
    )
    passages = await repo.insert_passages(
        [
            DocumentPassageCreate(
                poem_id=poem_id,
                document_id=doc.id,
                filename="notes.pdf",
                page_number=2,
                paragraph_index=3,
                char_start=0,
                char_end=35,
                passage_text="Harness bells remind him of duty.",
            )
        ]
    )
    hits = await repo.search_passages(poem_id, "harness bells")

    assert len(passages) == 1
    assert len(hits) == 1
    assert hits[0].page_number == 2
    assert seen_queries[-1]["search_tsv"] == "wfts(english).harness bells"
    assert seen_queries[-1]["user_id"] == f"eq.{user.id}"


@pytest.mark.asyncio
async def test_analysis_repository_saves_stanza_lines_and_structured_citations() -> None:
    user = _verified_user()
    poem_id = uuid4()
    version_id = uuid4()
    stanza_id = uuid4()
    line_id = uuid4()
    doc_id = uuid4()
    passage_id = uuid4()
    posted_tables: list[tuple[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        table = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content.decode("utf-8"))
        posted_tables.append((table, body))
        if table == "poem_stanzas":
            return httpx.Response(201, json=[{"id": str(stanza_id), **body}])
        if table == "poem_lines":
            return httpx.Response(201, json=[{"id": str(line_id), **body}])
        return httpx.Response(201, json=[{"id": str(uuid4()), **(body[0] if isinstance(body, list) else body)}])

    repo = UserAnalysisRepository(
        current_user=user,
        client=_make_user_client("jwt-analysis", handler),
    )

    stanza = StanzaDataSchema(
        number=1,
        id="stanza-1",
        heading="Pause",
        lines=[
            LineExplanationSchema(
                line_number=1,
                text="Whose woods these are I think I know.",
                explanation="Speaker recognizes the owner.",
                source="notes.pdf (p. 1, ¶2)",
                evidence_status="directly_supported",
                citations=[
                    SourceCitation(
                        document_id=doc_id,
                        passage_id=passage_id,
                        filename="notes.pdf",
                        page_number=1,
                        paragraph_index=2,
                        quoted_excerpt="Speaker recognizes the owner",
                        evidence_status="directly_supported",
                    )
                ],
            )
        ],
    )

    saved = await repo.save_stanza_analysis(poem_id, version_id, stanza)
    assert saved["id"] == str(stanza_id)
    assert [tbl for tbl, _ in posted_tables] == [
        "poem_stanzas",
        "poem_lines",
        "literary_citations",
    ]
    citation_payload = posted_tables[2][1][0]
    assert citation_payload["user_id"] == user.id
    assert citation_payload["line_id"] == str(line_id)
    assert "target_type" not in citation_payload
    assert "target_id" not in citation_payload
    assert citation_payload["evidence_status"] == "directly_supported"
    assert citation_payload["source_filename"] == "notes.pdf"
    assert citation_payload["page_number"] == 1
    assert citation_payload["paragraph_index"] == 2


@pytest.mark.asyncio
async def test_save_stanza_analysis_compensates_with_delete_on_child_failure() -> None:
    user = _verified_user()
    poem_id = uuid4()
    version_id = uuid4()
    stanza_id = uuid4()
    actions: list[tuple[str, str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        table = request.url.path.rsplit("/", 1)[-1]
        actions.append((request.method, table, dict(request.url.params)))
        if request.method == "POST" and table == "poem_stanzas":
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(201, json=[{"id": str(stanza_id), **body}])
        if request.method == "POST" and table == "poem_lines":
            return httpx.Response(409, text="Simulated constraint error")
        if request.method == "DELETE" and table == "poem_stanzas":
            return httpx.Response(204)
        return httpx.Response(500, text="Unexpected call")

    repo = UserAnalysisRepository(
        current_user=user,
        client=_make_user_client("jwt-rollback", handler),
    )

    stanza = StanzaDataSchema(
        number=1,
        id="stanza-1",
        heading="Pause",
        lines=[
            LineExplanationSchema(
                line_number=1,
                text="Whose woods these are I think I know.",
                explanation="Speaker recognizes the owner.",
                source="notes.pdf (p. 1, ¶2)",
                evidence_status="directly_supported",
            )
        ],
    )

    with pytest.raises(Exception):
        await repo.save_stanza_analysis(poem_id, version_id, stanza)

    assert actions[-1][0] == "DELETE"
    assert actions[-1][1] == "poem_stanzas"
    assert actions[-1][2]["id"] == f"eq.{stanza_id}"
    assert actions[-1][2]["user_id"] == f"eq.{user.id}"


@pytest.mark.asyncio
async def test_user_repository_forbids_user_id_override_in_filters() -> None:
    user = _verified_user()
    repo = UserPoemRepository(
        current_user=user,
        client=_make_user_client("tok", lambda req: httpx.Response(200, json=[])),
    )

    with pytest.raises(OwnershipViolationError):
        await repo._select("poems", filters={"user_id": "eq.other-user"})

    with pytest.raises(OwnershipViolationError):
        await repo._update_one("poems", filters={"user_id": "eq.other-user"}, updates={"status": "ready"})

    with pytest.raises(OwnershipViolationError):
        await repo._delete_one("poems", filters={"user_id": "eq.other-user"})


@pytest.mark.asyncio
async def test_visual_and_chat_repositories_enforce_user_scope() -> None:
    user = _verified_user()
    poem_id = uuid4()
    bible_id = uuid4()
    thread_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["user_id"] == user.id
        if request.url.path.endswith("/visual_bibles"):
            return httpx.Response(
                201,
                json=[{"id": str(bible_id), "created_at": now, "updated_at": now, **body}],
            )
        return httpx.Response(
            201,
            json=[{"id": str(thread_id), "created_at": now, "updated_at": now, **body}],
        )

    client = _make_user_client("jwt-vc", handler)
    visual_repo = UserVisualAssetRepository(current_user=user, client=client)
    chat_repo = UserChatRepository(current_user=user, client=client)

    bible = await visual_repo.create_visual_bible(
        VisualBibleCreate(poem_id=poem_id, version_number=1, style_direction="Noir ink")
    )
    thread = await chat_repo.create_thread(
        ChatThreadCreate(
            poem_id=poem_id,
            langgraph_thread_id=f"chat:{user.id}:{poem_id}:1",
        )
    )

    assert str(bible.user_id) == user.id
    assert str(thread.user_id) == user.id


@pytest.mark.asyncio
async def test_admin_repository_is_explicit_restricted_and_requires_audit_reason() -> None:
    user_client = _make_user_client("tok", lambda req: httpx.Response(200, json=[]))
    with pytest.raises(AdministrativeAccessError):
        AdminMaintenanceRepository(admin_client=user_client)  # type: ignore[arg-type]

    run_id = uuid4()
    poem_id = uuid4()
    user_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    def admin_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["apikey"] == "secret-service-role-key"
        assert request.headers["authorization"] == "Bearer secret-service-role-key"
        body = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=[
                {
                    "id": str(run_id),
                    "user_id": str(user_id),
                    "poem_id": str(poem_id),
                    "workflow_type": "poem_analysis",
                    "status": body["status"],
                    "input_summary": {},
                    "output_summary": {},
                    "error_message": body["error_message"],
                    "created_at": now,
                    "updated_at": now,
                    "completed_at": body["completed_at"],
                }
            ],
        )

    admin_repo = AdminMaintenanceRepository(admin_client=_make_admin_client(admin_handler))

    with pytest.raises(AdministrativeAccessError):
        await admin_repo.mark_stale_workflow_run_failed(
            run_id, error_message="Timeout", audit_reason="no"
        )

    updated = await admin_repo.mark_stale_workflow_run_failed(
        run_id,
        error_message="Worker timed out",
        audit_reason="Reaping stale background analysis job",
    )
    assert updated.status == "failed"
    assert "Reaping stale background analysis job" in (updated.error_message or "")
