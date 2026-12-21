from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver
import pytest

from app.api.deps import get_current_user, get_user_supabase_client
from app.api.routes.poems import (
    get_analysis_repository,
    get_document_repository,
    get_poem_repository,
)
from app.core.config import Settings, get_settings
from app.db.repositories import OwnershipViolationError, RepositoryNotFoundError
from app.main import create_app
from app.schemas.auth import AuthenticatedUser
from app.schemas.document import DocumentPassageRecord, SourceDocumentRecord
from app.schemas.poem import (
    AnalysisVersionCreate,
    AnalysisVersionRecord,
    PoemEntryResponse,
    PoemMetadataSchema,
    PoemRecord,
    StanzaDataSchema,
    WorkflowRunCreate,
    WorkflowRunRecord,
)

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"


class FakePoemRepo:
    def __init__(self, poems: dict[UUID, PoemRecord], viewer_user_id: str):
        self.poems = poems
        self.viewer_user_id = viewer_user_id

    async def get_poem(self, poem_id: UUID) -> PoemRecord:
        poem = self.poems.get(poem_id)
        if poem is None or str(poem.user_id) != self.viewer_user_id:
            raise RepositoryNotFoundError("Poem not found")
        return poem

    async def update_poem(self, poem_id: UUID, updates: dict[str, Any]) -> PoemRecord:
        poem = await self.get_poem(poem_id)
        data = poem.model_dump()
        data.update(updates)
        updated = PoemRecord.model_validate(data)
        self.poems[poem_id] = updated
        return updated


class FakeDocRepo:
    def __init__(self, docs: list[SourceDocumentRecord], passages: list[DocumentPassageRecord]):
        self.docs = docs
        self.passages = passages

    async def list_documents_for_poem(self, poem_id: UUID) -> list[SourceDocumentRecord]:
        return [d for d in self.docs if d.poem_id == poem_id]

    async def list_passages_for_poem(self, poem_id: UUID) -> list[DocumentPassageRecord]:
        return [p for p in self.passages if p.poem_id == poem_id]


class FakeAnalysisRepo:
    def __init__(self, viewer_user_id: str):
        self.viewer_user_id = viewer_user_id
        self.versions: dict[UUID, AnalysisVersionRecord] = {}
        self.runs: dict[UUID, WorkflowRunRecord] = {}
        self.published: dict[UUID, PoemEntryResponse] = {}

    async def create_analysis_version(
        self, payload: AnalysisVersionCreate
    ) -> AnalysisVersionRecord:
        rec = AnalysisVersionRecord(
            id=uuid4(),
            user_id=UUID(self.viewer_user_id),
            poem_id=payload.poem_id,
            version_number=payload.version_number,
            status="running",
            model_name=payload.model_name,
            created_at=datetime.now(timezone.utc),
        )
        self.versions[rec.id] = rec
        return rec

    async def get_next_version_number(self, poem_id: UUID) -> int:
        return max((v.version_number for v in self.versions.values() if v.poem_id == poem_id), default=0) + 1

    async def get_analysis_version(self, version_id: UUID) -> AnalysisVersionRecord:
        rec = self.versions.get(version_id)
        if rec is None or str(rec.user_id) != self.viewer_user_id:
            raise RepositoryNotFoundError("Version not found")
        return rec

    async def update_analysis_version_status(
        self, version_id: UUID, status: str, *, error_message: str | None = None
    ) -> AnalysisVersionRecord:
        rec = await self.get_analysis_version(version_id)
        data = rec.model_dump()
        data["status"] = status
        data["error_message"] = error_message
        updated = AnalysisVersionRecord.model_validate(data)
        self.versions[version_id] = updated
        return updated

    async def create_workflow_run(self, payload: WorkflowRunCreate) -> WorkflowRunRecord:
        now = datetime.now(timezone.utc)
        rec = WorkflowRunRecord(
            id=uuid4(),
            user_id=UUID(self.viewer_user_id),
            poem_id=payload.poem_id,
            analysis_version_id=payload.analysis_version_id,
            workflow_type=payload.workflow_type,
            status="queued",
            langgraph_thread_id=payload.langgraph_thread_id,
            current_step=payload.current_step,
            input_summary=payload.input_summary,
            output_summary={},
            created_at=now,
            updated_at=now,
        )
        self.runs[rec.id] = rec
        return rec

    async def get_workflow_run(self, run_id: UUID) -> WorkflowRunRecord:
        rec = self.runs.get(run_id)
        if rec is None or str(rec.user_id) != self.viewer_user_id:
            raise RepositoryNotFoundError("Run not found")
        return rec

    async def get_latest_workflow_run_for_poem(
        self, poem_id: UUID, workflow_type: str = "poem_analysis"
    ) -> WorkflowRunRecord | None:
        items = [r for r in self.runs.values() if r.poem_id == poem_id]
        return items[-1] if items else None

    async def update_workflow_run(
        self,
        run_id: UUID,
        status: str,
        *,
        current_step: str | None = None,
        output_summary: dict[str, Any] | None = None,
        error_message: str | None = None,
    ) -> WorkflowRunRecord:
        rec = await self.get_workflow_run(run_id)
        data = rec.model_dump()
        data["status"] = status
        if current_step is not None:
            data["current_step"] = current_step
        if output_summary is not None:
            data["output_summary"] = output_summary
        data["error_message"] = error_message
        updated = WorkflowRunRecord.model_validate(data)
        self.runs[run_id] = updated
        return updated

    async def get_published_poem_entry(self, poem_id: UUID) -> PoemEntryResponse:
        entry = self.published.get(poem_id)
        if entry is None:
            raise RepositoryNotFoundError("No verified analysis has been published for this poem yet.")
        return entry


def _build_client(
    *,
    poem_repo: FakePoemRepo,
    doc_repo: FakeDocRepo,
    analysis_repo: FakeAnalysisRepo,
    settings: Settings,
    current_user: AuthenticatedUser | None = AuthenticatedUser(id=USER_A),
) -> TestClient:
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    if current_user is not None:
        app.dependency_overrides[get_current_user] = lambda: current_user
        app.dependency_overrides[get_user_supabase_client] = lambda: object()
    app.dependency_overrides[get_poem_repository] = lambda: poem_repo
    app.dependency_overrides[get_document_repository] = lambda: doc_repo
    app.dependency_overrides[get_analysis_repository] = lambda: analysis_repo
    return TestClient(app)


def test_analyze_requires_authentication() -> None:
    app = create_app(Settings())
    client = TestClient(app)
    resp = client.post(f"/api/v1/poems/{uuid4()}/analyze", json={})
    assert resp.status_code == 401


def test_analyze_returns_503_when_gemini_or_checkpointer_unconfigured() -> None:
    poem_id = uuid4()
    now = datetime.now(timezone.utc)
    poem_repo = FakePoemRepo(
        {
            poem_id: PoemRecord(
                id=poem_id,
                user_id=UUID(USER_A),
                slug="p",
                title="T",
                author="A",
                created_at=now,
                updated_at=now,
            )
        },
        USER_A,
    )
    settings = Settings(gemini_api_key=None, supabase_db_url=None)
    client = _build_client(
        poem_repo=poem_repo,
        doc_repo=FakeDocRepo([], []),
        analysis_repo=FakeAnalysisRepo(USER_A),
        settings=settings,
    )
    resp = client.post(f"/api/v1/poems/{poem_id}/analyze", json={})
    assert resp.status_code == 503


def test_analyze_start_status_and_published_entry_endpoints(monkeypatch) -> None:
    poem_id = uuid4()
    now = datetime.now(timezone.utc)
    poem_repo = FakePoemRepo(
        {
            poem_id: PoemRecord(
                id=poem_id,
                user_id=UUID(USER_A),
                slug="woods",
                title="Stopping by Woods",
                author="R. Frost",
                created_at=now,
                updated_at=now,
            )
        },
        USER_A,
    )
    analysis_repo = FakeAnalysisRepo(USER_A)
    bg_calls: list[dict[str, Any]] = []

    async def fake_execute(**kwargs):
        bg_calls.append(kwargs)
        return {"workflow_status": "completed"}

    monkeypatch.setattr("app.api.routes.poems.execute_analysis_workflow", fake_execute)

    settings = Settings(
        gemini_api_key="test-gemini",
        supabase_db_url="postgresql://postgres:pw@localhost:5432/postgres",
    )
    client = _build_client(
        poem_repo=poem_repo,
        doc_repo=FakeDocRepo([], []),
        analysis_repo=analysis_repo,
        settings=settings,
    )

    # Extra unknown client fields like user_id are rejected (AnalyzePoemRequest extra='forbid')
    rejected = client.post(
        f"/api/v1/poems/{poem_id}/analyze",
        json={"user_id": USER_B},
    )
    assert rejected.status_code == 422

    start_resp = client.post(
        f"/api/v1/poems/{poem_id}/analyze",
        json={"poem_text": "Line 1\nLine 2"},
    )
    assert start_resp.status_code == 202
    body = start_resp.json()
    assert body["poem_id"] == str(poem_id)
    assert body["thread_id"].startswith(f"analysis:{USER_A}:{poem_id}:")
    assert len(bg_calls) == 1

    # Duplicate start while run is queued returns 409 Conflict
    dup_resp = client.post(f"/api/v1/poems/{poem_id}/analyze", json={})
    assert dup_resp.status_code == 409

    # Status endpoint hides checkpoint payloads and exposes run status
    status_resp = client.get(f"/api/v1/poems/{poem_id}/analysis/status")
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["poem_id"] == str(poem_id)
    assert "checkpoints" not in status_data

    # Unpublished entry returns 404
    not_ready = client.get(f"/api/v1/poems/{poem_id}/analysis")
    assert not_ready.status_code == 404

    # Published entry returns frontend-compatible camelCase shape
    analysis_repo.published[poem_id] = PoemEntryResponse(
        id=poem_id,
        slug="woods",
        routePath="/poems/woods",
        openingLines=["Line 1"],
        summary="Summary text",
        metadata=PoemMetadataSchema(
            title="Stopping by Woods",
            author="R. Frost",
            canonicalSource="doc.pdf",
        ),
        stanzas=[
            StanzaDataSchema(
                number=1,
                id="stanza-1",
                heading="Stanza 1",
                rhymeScheme="AABA",
                lineRange="Lines 1-2",
                introduction="Intro",
                paraphrase="Para",
            )
        ],
    )
    published_resp = client.get(f"/api/v1/poems/{poem_id}/analysis")
    assert published_resp.status_code == 200
    pub_json = published_resp.json()
    assert pub_json["routePath"] == "/poems/woods"
    assert pub_json["openingLines"] == ["Line 1"]
    assert pub_json["stanzas"][0]["lineRange"] == "Lines 1-2"


def test_resume_endpoint_cross_user_and_completed_guards(monkeypatch) -> None:
    poem_id = uuid4()
    now = datetime.now(timezone.utc)
    poem_a = PoemRecord(
        id=poem_id,
        user_id=UUID(USER_A),
        slug="poem-a",
        title="Poem A",
        author="Author",
        created_at=now,
        updated_at=now,
    )
    analysis_repo_a = FakeAnalysisRepo(USER_A)
    ver_id = uuid4()
    run_id = uuid4()
    analysis_repo_a.versions[ver_id] = AnalysisVersionRecord(
        id=ver_id,
        user_id=UUID(USER_A),
        poem_id=poem_id,
        version_number=1,
        status="failed",
        created_at=now,
    )
    analysis_repo_a.runs[run_id] = WorkflowRunRecord(
        id=run_id,
        user_id=UUID(USER_A),
        poem_id=poem_id,
        analysis_version_id=ver_id,
        workflow_type="poem_analysis",
        status="failed",
        langgraph_thread_id=f"analysis:{USER_A}:{poem_id}:{ver_id}",
        created_at=now,
        updated_at=now,
    )

    monkeypatch.setattr("app.api.routes.poems.execute_analysis_workflow", lambda **kw: None)
    settings = Settings(
        gemini_api_key="test-gemini",
        supabase_db_url="postgresql://postgres:pw@localhost:5432/postgres",
    )

    # User B cannot resume User A's poem run
    client_b = _build_client(
        poem_repo=FakePoemRepo({poem_id: poem_a}, USER_B),
        doc_repo=FakeDocRepo([], []),
        analysis_repo=FakeAnalysisRepo(USER_B),
        settings=settings,
        current_user=AuthenticatedUser(id=USER_B),
    )
    resp_b = client_b.post(f"/api/v1/poems/{poem_id}/analysis/runs/{run_id}/resume")
    assert resp_b.status_code == 404

    # User A can resume failed run
    client_a = _build_client(
        poem_repo=FakePoemRepo({poem_id: poem_a}, USER_A),
        doc_repo=FakeDocRepo([], []),
        analysis_repo=analysis_repo_a,
        settings=settings,
        current_user=AuthenticatedUser(id=USER_A),
    )
    resp_a = client_a.post(f"/api/v1/poems/{poem_id}/analysis/runs/{run_id}/resume")
    assert resp_a.status_code == 202
    assert resp_a.json()["workflow_status"] == "resuming"

    # Completed run cannot be resumed (409)
    completed_run_id = uuid4()
    analysis_repo_a.runs[completed_run_id] = WorkflowRunRecord(
        id=completed_run_id,
        user_id=UUID(USER_A),
        poem_id=poem_id,
        analysis_version_id=ver_id,
        workflow_type="poem_analysis",
        status="completed",
        langgraph_thread_id=f"analysis:{USER_A}:{poem_id}:{ver_id}",
        created_at=now,
        updated_at=now,
    )
    resp_done = client_a.post(
        f"/api/v1/poems/{poem_id}/analysis/runs/{completed_run_id}/resume"
    )
    assert resp_done.status_code == 409
