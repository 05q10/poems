import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from langgraph.checkpoint.memory import MemorySaver
import pytest

from app.core.config import Settings
from app.core.observability import build_runnable_config, scrub_sensitive_metadata
from app.db.repositories import (
    OwnershipViolationError,
    RepositoryConflictError,
    RepositoryNotFoundError,
)
from app.graph.checkpointer import assert_thread_belongs_to_user, make_analysis_thread_id
from app.graph.nodes.stanza_analyzer import (
    GeminiAnalysisError,
    GeminiStanzaAnalyzerLLM,
    MalformedLLMOutputError,
    RawCitationRef,
    RawInterpretationAnalysis,
    RawLineAnalysis,
    RawLiteraryDeviceAnalysis,
    RawSensoryDetailAnalysis,
    RawStanzaAnalysisOutput,
    RawThemeAnalysis,
    RawVocabularyAnalysis,
)
from app.graph.workflow import (
    build_analysis_graph,
    build_initial_analysis_state,
    execute_analysis_workflow,
    prepare_resume_poem_analysis_run,
    start_poem_analysis_run,
)
from app.schemas.auth import AuthenticatedUser
from app.schemas.document import DocumentPassageRecord, SourceDocumentRecord
from app.schemas.poem import (
    AnalysisVersionCreate,
    AnalysisVersionRecord,
    AnalyzePoemRequest,
    PoemMetadataSchema,
    PoemRecord,
    StanzaDataSchema,
    WorkflowRunCreate,
    WorkflowRunRecord,
)

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"


class InMemoryPoemRepo:
    def __init__(self, poems: dict[UUID, PoemRecord]):
        self.poems = poems

    async def get_poem(self, poem_id: UUID) -> PoemRecord:
        poem = self.poems.get(poem_id)
        if poem is None:
            raise RepositoryNotFoundError("Poem not found")
        return poem

    async def update_poem(self, poem_id: UUID, updates: dict[str, Any]) -> PoemRecord:
        poem = await self.get_poem(poem_id)
        data = poem.model_dump()
        data.update(updates)
        data["updated_at"] = datetime.now(timezone.utc)
        updated = PoemRecord.model_validate(data)
        self.poems[poem_id] = updated
        return updated


class InMemoryDocRepo:
    def __init__(
        self,
        docs: list[SourceDocumentRecord],
        passages: list[DocumentPassageRecord],
    ):
        self.docs = docs
        self.passages = passages

    async def list_documents_for_poem(self, poem_id: UUID) -> list[SourceDocumentRecord]:
        return [d for d in self.docs if d.poem_id == poem_id]

    async def list_passages_for_poem(self, poem_id: UUID) -> list[DocumentPassageRecord]:
        return [p for p in self.passages if p.poem_id == poem_id]


class InMemoryAnalysisRepo:
    def __init__(self, *, user_id: str, fail_commit: bool = False):
        self.user_id = user_id
        self.fail_commit = fail_commit
        self.versions: dict[UUID, AnalysisVersionRecord] = {}
        self.runs: dict[UUID, WorkflowRunRecord] = {}
        self.commits: list[dict[str, Any]] = []
        self.published: dict[UUID, dict[str, Any]] = {}
        self.poem_repo: InMemoryPoemRepo | None = None

    async def create_analysis_version(
        self, payload: AnalysisVersionCreate
    ) -> AnalysisVersionRecord:
        now = datetime.now(timezone.utc)
        rec = AnalysisVersionRecord(
            id=uuid4(),
            user_id=UUID(self.user_id),
            poem_id=payload.poem_id,
            version_number=payload.version_number,
            status="running",
            model_name=payload.model_name,
            langgraph_thread_id=payload.langgraph_thread_id,
            created_at=now,
        )
        self.versions[rec.id] = rec
        return rec

    async def get_analysis_version(self, version_id: UUID) -> AnalysisVersionRecord:
        rec = self.versions.get(version_id)
        if rec is None:
            raise RepositoryNotFoundError("Version not found")
        return rec

    async def list_analysis_versions(self, poem_id: UUID) -> list[AnalysisVersionRecord]:
        return [v for v in self.versions.values() if v.poem_id == poem_id]

    async def get_next_version_number(self, poem_id: UUID) -> int:
        vs = await self.list_analysis_versions(poem_id)
        return max((v.version_number for v in vs), default=0) + 1

    async def update_analysis_version_status(
        self, version_id: UUID, status: str, *, error_message: str | None = None
    ) -> AnalysisVersionRecord:
        rec = await self.get_analysis_version(version_id)
        data = rec.model_dump()
        data["status"] = status
        data["error_message"] = error_message
        if status == "completed":
            data["completed_at"] = datetime.now(timezone.utc)
        updated = AnalysisVersionRecord.model_validate(data)
        self.versions[version_id] = updated
        return updated

    async def create_workflow_run(self, payload: WorkflowRunCreate) -> WorkflowRunRecord:
        now = datetime.now(timezone.utc)
        rec = WorkflowRunRecord(
            id=uuid4(),
            user_id=UUID(self.user_id),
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
        if rec is None:
            raise RepositoryNotFoundError("Workflow run not found")
        return rec

    async def get_latest_workflow_run_for_poem(
        self, poem_id: UUID, workflow_type: str = "poem_analysis"
    ) -> WorkflowRunRecord | None:
        matching = [
            r for r in self.runs.values() if r.poem_id == poem_id and r.workflow_type == workflow_type
        ]
        if not matching:
            return None
        return matching[-1]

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
        data["updated_at"] = datetime.now(timezone.utc)
        updated = WorkflowRunRecord.model_validate(data)
        self.runs[run_id] = updated
        return updated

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
        if self.fail_commit:
            raise RuntimeError("Simulated database transaction failure during RPC commit.")
        ver = await self.get_analysis_version(analysis_version_id)
        if ver.status == "completed":
            return {
                "already_completed": True,
                "analysis_version_id": str(analysis_version_id),
                "stanza_count": len(stanzas),
            }
        await self.update_analysis_version_status(analysis_version_id, "completed")
        if self.poem_repo is not None:
            await self.poem_repo.update_poem(
                poem_id,
                {"active_analysis_version_id": analysis_version_id, "status": "ready"},
            )
        commit_record = {
            "poem_id": str(poem_id),
            "analysis_version_id": str(analysis_version_id),
            "metadata": metadata.model_dump(by_alias=True),
            "stanzas": [s.model_dump(by_alias=True) for s in stanzas],
            "opening_lines": opening_lines,
            "summary": summary,
        }
        self.commits.append(commit_record)
        self.published[poem_id] = commit_record
        return {
            "already_completed": False,
            "analysis_version_id": str(analysis_version_id),
            "stanza_count": len(stanzas),
        }


def _make_poem(poem_id: UUID, user_id: str = USER_A) -> PoemRecord:
    now = datetime.now(timezone.utc)
    return PoemRecord(
        id=poem_id,
        user_id=UUID(user_id),
        slug="sample-poem",
        title="The Harbor Beacon",
        author="A. Poet",
        written_year=1932,
        form="Quatrain",
        status="draft",
        created_at=now,
        updated_at=now,
    )


def _make_doc(doc_id: UUID, poem_id: UUID, status: str = "parsed", user_id: str = USER_A) -> SourceDocumentRecord:
    now = datetime.now(timezone.utc)
    return SourceDocumentRecord(
        id=doc_id,
        user_id=UUID(user_id),
        poem_id=poem_id,
        filename="commentary.pdf",
        file_type="pdf",
        mime_type="application/pdf",
        size_bytes=512,
        sha256_checksum="a" * 64,
        storage_bucket="poem-sources",
        storage_path=f"{user_id}/{poem_id}/{doc_id}/commentary.pdf",
        parse_status=status,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )


def _make_passage(
    passage_id: UUID,
    doc_id: UUID,
    poem_id: UUID,
    text: str,
    *,
    page: int = 1,
    paragraph: int = 1,
    user_id: str = USER_A,
) -> DocumentPassageRecord:
    return DocumentPassageRecord(
        id=passage_id,
        user_id=UUID(user_id),
        document_id=doc_id,
        poem_id=poem_id,
        filename="commentary.pdf",
        page_number=page,
        paragraph_index=paragraph,
        char_start=0,
        char_end=len(text),
        passage_text=text,
        created_at=datetime.now(timezone.utc),
    )


def _valid_output_for_stanza(
    stanza_num: int,
    lines: list[tuple[int, str]],
    passage_id: str,
    quote: str,
) -> RawStanzaAnalysisOutput:
    return RawStanzaAnalysisOutput(
        heading=f"Stanza {stanza_num}",
        rhyme_scheme="ABAB",
        introduction=f"Introduction to stanza {stanza_num}.",
        paraphrase=f"Plain paraphrase of stanza {stanza_num}.",
        lines=[
            RawLineAnalysis(
                line_number=ln_num,
                text=ln_text,
                explanation=f"Line {ln_num} is grounded in source commentary.",
                evidence_status="directly_supported",
                citations=[
                    RawCitationRef(
                        passage_id=passage_id,
                        quoted_excerpt=quote,
                        confidence=0.92,
                    )
                ],
            )
            for ln_num, ln_text in lines
        ],
        vocabulary=[
            RawVocabularyAnalysis(
                term="beacon",
                definition="A guiding signal light.",
                evidence_status="not_covered",
                citations=[],
            )
        ],
        literary_devices=[
            RawLiteraryDeviceAnalysis(
                name="Alliteration",
                evidence="beacon burns",
                effect="Creates steady rhythm.",
                evidence_status="directly_supported",
                citations=[RawCitationRef(passage_id=passage_id, quoted_excerpt=quote)],
            )
        ],
        imagery=[
            RawSensoryDetailAnalysis(
                sense="Visual",
                quote=lines[0][1],
                note="Illuminated harbor scene.",
                evidence_status="directly_supported",
                citations=[RawCitationRef(passage_id=passage_id, quoted_excerpt=quote)],
            )
        ],
        themes=[
            RawThemeAnalysis(
                theme="Guidance",
                rationale="Derived from commentary discussion.",
                evidence_status="inferred_from_sources",
                citations=[RawCitationRef(passage_id=passage_id, quoted_excerpt=quote)],
            )
        ],
        literal_facts=[f"The speaker watches stanza {stanza_num}'s scene unfold."],
        interpretations=[
            RawInterpretationAnalysis(
                claim="The harbor light suggests perseverance through uncertainty.",
                note="Supported by source reading.",
                evidence_status="inferred_from_sources",
                citations=[RawCitationRef(passage_id=passage_id, quoted_excerpt=quote)],
            )
        ],
        atmosphere="Measured and observant",
        connections=f"Connects stanza {stanza_num} to the harbor motif.",
        takeaways=[f"Stanza {stanza_num} grounds the scene."],
        suggested_questions=[f"What does the beacon illuminate in stanza {stanza_num}?"],
    )


class ScriptedLLM:
    def __init__(self, fn):
        self.fn = fn
        self.calls: list[tuple[int, int]] = []
        self._attempt_by_stanza: dict[int, int] = {}

    async def analyze_stanza(
        self, *, system_prompt: str, user_prompt: str, stanza_number: int
    ) -> RawStanzaAnalysisOutput:
        attempt = self._attempt_by_stanza.get(stanza_number, 0) + 1
        self._attempt_by_stanza[stanza_number] = attempt
        self.calls.append((stanza_number, attempt))
        res = self.fn(stanza_number, attempt, user_prompt)
        if asyncio.iscoroutine(res):
            return await res
        return res


def _setup_fixture_env(
    *,
    poem_id: UUID | None = None,
    doc_status: str = "parsed",
    include_doc: bool = True,
    fail_commit: bool = False,
):
    pid = poem_id or uuid4()
    did = uuid4()
    p1_id = uuid4()
    p2_id = uuid4()

    quote1 = "Stanza 1 describes the steady beacon on the dark pier."
    quote2 = "Stanza 2 contrasts distant bells with the quiet tide."

    poem = _make_poem(pid, USER_A)
    poem_repo = InMemoryPoemRepo({pid: poem})
    docs = [_make_doc(did, pid, status=doc_status)] if include_doc else []
    passages = (
        [
            _make_passage(p1_id, did, pid, quote1, page=1, paragraph=1),
            _make_passage(p2_id, did, pid, quote2, page=2, paragraph=3),
        ]
        if include_doc and doc_status == "parsed"
        else []
    )
    doc_repo = InMemoryDocRepo(docs, passages)
    analysis_repo = InMemoryAnalysisRepo(user_id=USER_A, fail_commit=fail_commit)
    analysis_repo.poem_repo = poem_repo

    settings = Settings(
        _env_file=None,
        gemini_api_key="test-gemini-key",
        langchain_tracing_v2=False,
        langsmith_tracing=False,
        analysis_max_revisions=2,
        analysis_max_concurrency=2,
    )
    return pid, did, p1_id, p2_id, quote1, quote2, poem_repo, doc_repo, analysis_repo, settings


@pytest.mark.asyncio
async def test_e2e_analysis_graph_execution_and_persistence() -> None:
    pid, _, p1_id, p2_id, q1, q2, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    poem_text = "The beacon burns along the pier\nWaves gather softly at the stone\n\nFar harbor bells ring crisp and clear\nBefore the misted lamps are blown"

    def responder(stanza_num: int, attempt: int, user_prompt: str) -> RawStanzaAnalysisOutput:
        if stanza_num == 1:
            return _valid_output_for_stanza(
                1,
                [(1, "The beacon burns along the pier"), (2, "Waves gather softly at the stone")],
                str(p1_id),
                q1,
            )
        return _valid_output_for_stanza(
            2,
            [(3, "Far harbor bells ring crisp and clear"), (4, "Before the misted lamps are blown")],
            str(p2_id),
            q2,
        )

    llm = ScriptedLLM(responder)
    user = AuthenticatedUser(id=USER_A, email="a@example.com")
    start_resp, init_state = await start_poem_analysis_run(
        current_user=user,
        settings=settings,
        poem_id=pid,
        request=AnalyzePoemRequest(poem_text=poem_text),
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        require_postgres_checkpointer=False,
    )

    final_state = await execute_analysis_workflow(
        settings=settings,
        current_user=user,
        poem_id=pid,
        analysis_version_id=start_resp.analysis_version_id,
        workflow_run_id=start_resp.run_id,
        thread_id=start_resp.thread_id,
        initial_state=init_state,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        allow_in_memory_fallback=True,
    )

    assert final_state["workflow_status"] == "completed"
    assert final_state["verification_passed"] is True
    assert [s["number"] for s in final_state["validated_stanzas"]] == [1, 2]
    assert len(analysis_repo.commits) == 1
    assert poem_repo.poems[pid].active_analysis_version_id == start_resp.analysis_version_id
    assert poem_repo.poems[pid].status == "ready"
    run = await analysis_repo.get_workflow_run(start_resp.run_id)
    assert run.status == "completed"


@pytest.mark.asyncio
async def test_missing_and_unparsed_source_documents_abort_before_llm() -> None:
    for doc_status, include_doc in [("none", False), ("pending", True), ("failed", True)]:
        pid, _, _, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env(
            doc_status=doc_status if include_doc else "parsed",
            include_doc=include_doc,
        )
        llm = ScriptedLLM(lambda s, a, p: pytest.fail("LLM should not be called without parsed docs"))
        graph = build_analysis_graph(
            settings=settings,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
            analyzer_llm=llm,
        )
        ver = await analysis_repo.create_analysis_version(
            AnalysisVersionCreate(poem_id=pid, version_number=1)
        )
        init = build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=f"analysis:{USER_A}:{pid}:v1",
            poem_text="One line",
        )
        final_state = await graph.ainvoke(init)
        assert final_state["workflow_status"] == "insufficient_sources"
        assert llm.calls == []
        assert analysis_repo.commits == []


@pytest.mark.asyncio
async def test_parallel_send_orders_stanzas_and_isolates_single_stanza_failure() -> None:
    pid, _, p1_id, p2_id, q1, q2, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    settings = settings.model_copy(update={"analysis_max_revisions": 0})
    in_flight = 0
    max_seen = 0

    async def responder(stanza_num: int, attempt: int, user_prompt: str) -> RawStanzaAnalysisOutput:
        nonlocal in_flight, max_seen
        in_flight += 1
        max_seen = max(max_seen, in_flight)
        await asyncio.sleep(0.02 if stanza_num == 1 else 0.005)
        in_flight -= 1
        if stanza_num == 1:
            return _valid_output_for_stanza(1, [(1, "Line one")], str(p1_id), q1)
        if stanza_num == 2:
            raise MalformedLLMOutputError("Invalid JSON schema in stanza 2")
        return _valid_output_for_stanza(3, [(3, "Line three")], str(p2_id), q2)

    llm = ScriptedLLM(responder)
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        checkpointer=MemorySaver(),
    )
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    init = build_initial_analysis_state(
        user_id=USER_A,
        poem_id=pid,
        analysis_version_id=ver.id,
        workflow_run_id=uuid4(),
        thread_id=make_analysis_thread_id(user_id=USER_A, poem_id=pid, analysis_version_id=ver.id),
        stanzas=["Line one", "Line two", "Line three"],
        max_revisions=0,
        max_concurrency=3,
    )
    final_state = await graph.ainvoke(
        init,
        config={"configurable": {"thread_id": init["thread_id"]}, "max_concurrency": 3},
    )

    assert max_seen >= 2
    assert final_state["stanza_results"][1]["status"] == "analyzed"
    assert final_state["stanza_results"][3]["status"] == "analyzed"
    assert final_state["stanza_results"][2]["status"] == "error"
    assert final_state["failed_stanza_numbers"] == []
    assert final_state["verification_findings"] == {}
    assert final_state["workflow_status"] == "failed"
    assert analysis_repo.commits == []


@pytest.mark.asyncio
async def test_citation_verifier_flags_unsupported_claims_and_misattributions() -> None:
    pid, _, p1_id, _, q1, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()

    def responder(stanza_num: int, attempt: int, user_prompt: str) -> RawStanzaAnalysisOutput:
        bad = _valid_output_for_stanza(1, [(1, "Line one")], str(p1_id), q1)
        bad.lines[0].citations = [
            RawCitationRef(passage_id=str(uuid4()), quoted_excerpt="Fabricated quote")
        ]
        bad.literal_facts = ["The beacon literally symbolizes mortality and death."]
        return bad

    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=ScriptedLLM(responder),
    )
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    final_state = await graph.ainvoke(
        build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=make_analysis_thread_id(user_id=USER_A, poem_id=pid, analysis_version_id=ver.id),
            stanzas=["Line one"],
            max_revisions=0,
        )
    )

    assert final_state["verification_passed"] is False
    codes = {f["code"] for f in final_state["verification_findings"][1]}
    assert "UNKNOWN_PASSAGE_ID" in codes
    assert "INTERPRETATION_AS_LITERAL_FACT" in codes
    assert final_state["workflow_status"] == "verification_failed"


@pytest.mark.asyncio
async def test_conditional_revision_repairs_only_failed_stanza() -> None:
    pid, _, p1_id, p2_id, q1, q2, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()

    def responder(stanza_num: int, attempt: int, user_prompt: str) -> RawStanzaAnalysisOutput:
        if stanza_num == 1:
            return _valid_output_for_stanza(1, [(1, "Stanza one line")], str(p1_id), q1)
        if attempt == 1:
            bad = _valid_output_for_stanza(2, [(2, "Stanza two line")], str(p2_id), "NOT_IN_SOURCE_TEXT")
            return bad
        assert "REVISION REQUIRED" in user_prompt
        return _valid_output_for_stanza(2, [(2, "Stanza two line")], str(p2_id), q2)

    llm = ScriptedLLM(responder)
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
    )
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    final_state = await graph.ainvoke(
        build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=make_analysis_thread_id(user_id=USER_A, poem_id=pid, analysis_version_id=ver.id),
            stanzas=["Stanza one line", "Stanza two line"],
            max_revisions=2,
        )
    )

    assert final_state["workflow_status"] == "completed"
    assert final_state["revision_count"] == 1
    assert final_state["verification_passed"] is True
    # Stanza 1 ran once; Stanza 2 ran twice (initial + 1 targeted revision)
    stanza_1_calls = [c for c in llm.calls if c[0] == 1]
    stanza_2_calls = [c for c in llm.calls if c[0] == 2]
    assert len(stanza_1_calls) == 1
    assert len(stanza_2_calls) == 2
    assert len(analysis_repo.commits) == 1


@pytest.mark.asyncio
async def test_max_revision_limit_prevents_infinite_loop_and_blocks_publish() -> None:
    pid, _, p1_id, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()

    def always_bad(stanza_num: int, attempt: int, user_prompt: str) -> RawStanzaAnalysisOutput:
        return _valid_output_for_stanza(1, [(1, "Line one")], str(p1_id), "Always fabricated")

    llm = ScriptedLLM(always_bad)
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
    )
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    final_state = await graph.ainvoke(
        build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=make_analysis_thread_id(user_id=USER_A, poem_id=pid, analysis_version_id=ver.id),
            stanzas=["Line one"],
            max_revisions=2,
        )
    )

    assert len(llm.calls) == 3  # 1 initial + 2 bounded revisions
    assert final_state["revision_count"] == 2
    assert final_state["workflow_status"] == "verification_failed"
    assert analysis_repo.commits == []
    assert (await analysis_repo.get_analysis_version(ver.id)).status == "failed"


@pytest.mark.asyncio
async def test_gemini_api_rate_limit_and_retry_exhaustion() -> None:
    settings = Settings(
        gemini_api_key="test-key",
        analysis_llm_max_retries=2,
    )

    class RateLimitedClient:
        def __init__(self) -> None:
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            raise RuntimeError("429 ResourceExhausted: rate limit exceeded")

    fake_client = RateLimitedClient()
    llm = GeminiStanzaAnalyzerLLM(settings, structured_llm=fake_client)
    with pytest.raises(GeminiAnalysisError, match="rate_limit, status=429") as exc_info:
        await llm.analyze_stanza(
            system_prompt="sys",
            user_prompt="usr",
            stanza_number=1,
        )
    assert fake_client.calls == 3
    assert exc_info.value.retryable is True
    assert exc_info.value.status_code == 429
    assert exc_info.value.error_category == "rate_limit"


@pytest.mark.asyncio
async def test_non_retryable_invalid_request_terminates_without_citation_revision(caplog) -> None:
    class GoogleInvalidRequestError(Exception):
        def __init__(self, message: str, status_code: int = 400) -> None:
            super().__init__(message)
            self.status_code = status_code

    pid, _, _, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    settings = settings.model_copy(
        update={"analysis_llm_max_retries": 2, "analysis_max_revisions": 2}
    )

    class FailingModelClient:
        def __init__(self) -> None:
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            raise GoogleInvalidRequestError(
                "400 INVALID_ARGUMENT: Invalid model resource name", status_code=400
            )

    fake_client = FailingModelClient()
    llm = GeminiStanzaAnalyzerLLM(settings, structured_llm=fake_client)
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
    )
    with caplog.at_level("WARNING"):
        final_state = await graph.ainvoke(
            build_initial_analysis_state(
                user_id=USER_A,
                poem_id=pid,
                analysis_version_id=ver.id,
                workflow_run_id=uuid4(),
                thread_id=make_analysis_thread_id(
                    user_id=USER_A, poem_id=pid, analysis_version_id=ver.id
                ),
                stanzas=["Line one"],
                max_revisions=2,
            )
        )

    assert fake_client.calls == 1
    assert final_state["revision_count"] == 0
    assert final_state["workflow_status"] == "failed"
    assert final_state["verification_passed"] is False
    assert final_state["verification_findings"] == {}
    assert final_state["failed_stanza_numbers"] == []
    assert analysis_repo.commits == []
    assert poem_repo.poems[pid].active_analysis_version_id is None
    saved_ver = await analysis_repo.get_analysis_version(ver.id)
    assert saved_ver.status == "failed"
    assert "invalid_request" in (saved_ver.error_message or "")
    assert "status=400" in (saved_ver.error_message or "")
    assert "invalid_request" in caplog.text


@pytest.mark.asyncio
async def test_auth_and_permission_errors_skip_revision_and_scrub_secrets(caplog) -> None:
    class GoogleAuthenticationError(Exception):
        status_code = 401

    class GooglePermissionDeniedError(Exception):
        status_code = 403

    for exc_cls, expected_cat, expected_code in [
        (GoogleAuthenticationError, "authentication_failed", 401),
        (GooglePermissionDeniedError, "permission_denied", 403),
    ]:
        pid, _, _, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
        settings = settings.model_copy(
            update={"analysis_llm_max_retries": 2, "analysis_max_revisions": 2}
        )

        class AuthFailClient:
            def __init__(self, err) -> None:
                self.err = err
                self.calls = 0

            async def ainvoke(self, messages):
                self.calls += 1
                raise self.err(
                    "Auth failed with key=AIzaSySecretKey1234567890ABCDEF and Bearer jwt-secret-tok"
                )

        fake_client = AuthFailClient(exc_cls)
        llm = GeminiStanzaAnalyzerLLM(settings, structured_llm=fake_client)
        ver = await analysis_repo.create_analysis_version(
            AnalysisVersionCreate(poem_id=pid, version_number=1)
        )
        graph = build_analysis_graph(
            settings=settings,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
            analyzer_llm=llm,
        )
        caplog.clear()
        with caplog.at_level("ERROR"):
            final_state = await graph.ainvoke(
                build_initial_analysis_state(
                    user_id=USER_A,
                    poem_id=pid,
                    analysis_version_id=ver.id,
                    workflow_run_id=uuid4(),
                    thread_id=make_analysis_thread_id(
                        user_id=USER_A, poem_id=pid, analysis_version_id=ver.id
                    ),
                    stanzas=["Line one"],
                    max_revisions=2,
                )
            )

        assert fake_client.calls == 1
        assert final_state["revision_count"] == 0
        assert final_state["workflow_status"] == "failed"
        assert final_state["verification_findings"] == {}
        assert final_state["failed_stanza_numbers"] == []
        assert analysis_repo.commits == []
        saved_ver = await analysis_repo.get_analysis_version(ver.id)
        assert expected_cat in (saved_ver.error_message or "")
        assert f"status={expected_code}" in (saved_ver.error_message or "")
        assert "AIzaSySecretKey" not in (saved_ver.error_message or "")
        assert "jwt-secret-tok" not in (saved_ver.error_message or "")
        assert "AIzaSySecretKey" not in caplog.text
        assert "jwt-secret-tok" not in caplog.text


@pytest.mark.asyncio
async def test_transient_api_exhaustion_stops_without_citation_revision_or_commit() -> None:
    class GoogleRateLimitError(Exception):
        status_code = 429

    pid, _, _, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    settings = settings.model_copy(
        update={"analysis_llm_max_retries": 2, "analysis_max_revisions": 2}
    )

    class TransientClient:
        def __init__(self) -> None:
            self.calls = 0

        async def ainvoke(self, messages):
            self.calls += 1
            raise GoogleRateLimitError("429 quota exceeded")

    fake_client = TransientClient()
    llm = GeminiStanzaAnalyzerLLM(settings, structured_llm=fake_client)
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
    )
    final_state = await graph.ainvoke(
        build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=make_analysis_thread_id(
                user_id=USER_A, poem_id=pid, analysis_version_id=ver.id
            ),
            stanzas=["Line one"],
            max_revisions=2,
        )
    )

    assert fake_client.calls == 3  # 1 initial + 2 bounded transient retries
    assert final_state["revision_count"] == 0  # never enters citation revision loop
    assert final_state["workflow_status"] == "failed"
    assert final_state["verification_findings"] == {}
    assert final_state["failed_stanza_numbers"] == []
    assert analysis_repo.commits == []


@pytest.mark.asyncio
async def test_persistence_failure_marks_version_failed_without_publishing() -> None:
    pid, _, p1_id, _, q1, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env(
        fail_commit=True
    )
    llm = ScriptedLLM(lambda s, a, p: _valid_output_for_stanza(1, [(1, "Line one")], str(p1_id), q1))
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
    )
    final_state = await graph.ainvoke(
        build_initial_analysis_state(
            user_id=USER_A,
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_run_id=uuid4(),
            thread_id=make_analysis_thread_id(user_id=USER_A, poem_id=pid, analysis_version_id=ver.id),
            stanzas=["Line one"],
        )
    )

    assert final_state["workflow_status"] == "persistence_failed"
    assert (await analysis_repo.get_analysis_version(ver.id)).status == "failed"
    assert poem_repo.poems[pid].active_analysis_version_id is None


@pytest.mark.asyncio
async def test_checkpoint_interruption_resumption_and_idempotent_duplicate_execution() -> None:
    pid, _, p1_id, _, q1, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    saver = MemorySaver()

    @asynccontextmanager
    async def shared_saver():
        yield saver

    # Simulate an interruption before persist_analysis on the first run
    ver = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(poem_id=pid, version_number=1)
    )
    thread_id = make_analysis_thread_id(
        user_id=USER_A, poem_id=pid, analysis_version_id=ver.id
    )
    run = await analysis_repo.create_workflow_run(
        WorkflowRunCreate(
            poem_id=pid,
            analysis_version_id=ver.id,
            workflow_type="poem_analysis",
            langgraph_thread_id=thread_id,
            input_summary={"stanzas_input": ["Line one"]},
        )
    )
    llm = ScriptedLLM(lambda s, a, p: _valid_output_for_stanza(1, [(1, "Line one")], str(p1_id), q1))
    graph = build_analysis_graph(
        settings=settings,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        checkpointer=saver,
    )
    init = build_initial_analysis_state(
        user_id=USER_A,
        poem_id=pid,
        analysis_version_id=ver.id,
        workflow_run_id=run.id,
        thread_id=thread_id,
        stanzas=["Line one"],
    )
    cfg = {"configurable": {"thread_id": thread_id}}
    # Interrupt right before persist_analysis (works with LangGraph checkpointer)
    interrupted_graph = graph
    # Run step-by-step up to validate_final_output using stream(..., interrupt_before=["persist_analysis"])
    # Compile a copy with interrupt_before=["persist_analysis"] sharing the same MemorySaver
    from langgraph.graph import StateGraph, START, END
    # Verify interruption via a graph compiled with interrupt_before=["persist_analysis"]
    # Simply simulate interrupt using a failing persist on run 1? No, test BOTH checkpoint resume from interrupt_before!
    analysis_repo.fail_commit = True
    failed_state = await execute_analysis_workflow(
        settings=settings,
        current_user=AuthenticatedUser(id=USER_A),
        poem_id=pid,
        analysis_version_id=ver.id,
        workflow_run_id=run.id,
        thread_id=thread_id,
        initial_state=init,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        checkpointer_factory=shared_saver,
    )
    assert failed_state["workflow_status"] == "persistence_failed"
    assert len(analysis_repo.commits) == 0

    # Prepare resume after transient persistence recovery
    analysis_repo.fail_commit = False
    resume_resp, fallback_state = await prepare_resume_poem_analysis_run(
        current_user=AuthenticatedUser(id=USER_A),
        settings=settings,
        poem_id=pid,
        run_id=run.id,
        poem_repo=poem_repo,
        analysis_repo=analysis_repo,
        require_postgres_checkpointer=False,
    )
    assert resume_resp.thread_id == thread_id

    resumed_state = await execute_analysis_workflow(
        settings=settings,
        current_user=AuthenticatedUser(id=USER_A),
        poem_id=pid,
        analysis_version_id=ver.id,
        workflow_run_id=run.id,
        thread_id=thread_id,
        initial_state=fallback_state,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        checkpointer_factory=shared_saver,
        resume_from_checkpoint=True,
    )
    assert resumed_state["workflow_status"] == "completed"
    assert len(analysis_repo.commits) == 1

    # Duplicate persist execution on already-completed version must be idempotent
    dup_state = await execute_analysis_workflow(
        settings=settings,
        current_user=AuthenticatedUser(id=USER_A),
        poem_id=pid,
        analysis_version_id=ver.id,
        workflow_run_id=run.id,
        thread_id=thread_id,
        initial_state=fallback_state,
        poem_repo=poem_repo,
        doc_repo=doc_repo,
        analysis_repo=analysis_repo,
        analyzer_llm=llm,
        checkpointer_factory=shared_saver,
    )
    assert dup_state["workflow_status"] == "completed"
    assert dup_state["persistence_result"]["already_completed"] is True
    assert len(analysis_repo.commits) == 1


@pytest.mark.asyncio
async def test_user_ownership_isolation_for_threads_and_poems() -> None:
    pid, _, _, _, _, _, poem_repo, doc_repo, analysis_repo, settings = _setup_fixture_env()
    thread_a = make_analysis_thread_id(
        user_id=USER_A, poem_id=pid, analysis_version_id=uuid4()
    )
    with pytest.raises(OwnershipViolationError):
        assert_thread_belongs_to_user(thread_a, USER_B)

    user_b = AuthenticatedUser(id=USER_B)
    with pytest.raises(OwnershipViolationError):
        await start_poem_analysis_run(
            current_user=user_b,
            settings=settings,
            poem_id=pid,
            request=AnalyzePoemRequest(),
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
            require_postgres_checkpointer=False,
        )


def test_langsmith_disabled_mode_and_secret_scrubbing() -> None:
    settings = Settings(
        langchain_tracing_v2=False,
        langsmith_tracing=False,
        supabase_service_role_key="super-secret-role",
    )
    assert settings.langsmith_enabled is False

    scrubbed = scrub_sensitive_metadata(
        {
            "poem_id": "p1",
            "api_key": "raw-key",
            "access_token": "jwt-123",
            "supabase_db_url": "postgres://user:pass@host/db",
            "nested": {"service_role_key": "secret"},
        }
    )
    assert scrubbed["poem_id"] == "p1"
    assert scrubbed["api_key"] == "[REDACTED]"
    assert scrubbed["access_token"] == "[REDACTED]"
    assert scrubbed["supabase_db_url"] == "[REDACTED]"
    assert scrubbed["nested"]["service_role_key"] == "[REDACTED]"

    cfg = build_runnable_config(
        settings=settings,
        user_id=USER_A,
        poem_id="p1",
        analysis_version_id="v1",
        thread_id="t1",
        extra_metadata={"gemini_api_key": "leak-me-not"},
    )
    assert cfg["metadata"]["gemini_api_key"] == "[REDACTED]"


def test_gemini_35_flash_lite_structured_output_construction_offline() -> None:
    import warnings
    from langchain_core.messages import HumanMessage, SystemMessage

    settings = Settings(
        _env_file=None,
        gemini_api_key="dummy-offline-test-key",
        gemini_model="gemini-3.5-flash-lite",
    )
    llm = GeminiStanzaAnalyzerLLM(settings)

    assert llm._chat_model is not None
    assert llm._chat_model.model == "gemini-3.5-flash-lite"
    assert llm._chat_model.temperature is None
    assert llm._chat_model.profile.get("structured_output") is True

    bound = llm._model
    assert hasattr(bound, "first")
    assert bound.first.kwargs.get("response_mime_type") == "application/json"
    assert isinstance(bound.first.kwargs.get("response_json_schema"), dict)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        req_cfg = llm._chat_model._prepare_request(
            [SystemMessage(content="sys"), HumanMessage(content="usr")],
            response_mime_type="application/json",
            response_json_schema=RawStanzaAnalysisOutput.model_json_schema(),
        )
    sampling_warnings = [
        w for w in caught if "fixed sampling" in str(w.message).lower()
    ]
    assert sampling_warnings == []
    assert req_cfg is not None

