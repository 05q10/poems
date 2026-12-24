from contextlib import AsyncExitStack
from datetime import datetime, timezone
import logging
from typing import Any, Awaitable, Callable
from uuid import UUID

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from app.core.config import Settings
from app.core.observability import (
    build_runnable_config,
    langsmith_tracing_scope,
    trace_span,
)
from app.db.repositories import (
    AnalysisRepositoryInterface,
    DocumentRepositoryInterface,
    OwnershipViolationError,
    PoemRepositoryInterface,
    RepositoryConflictError,
    RepositoryNotFoundError,
)
from app.graph.checkpointer import (
    CheckpointConfigurationError,
    assert_thread_belongs_to_user,
    make_analysis_thread_id,
    open_analysis_checkpointer,
)
from app.graph.nodes.citation_verifier import verify_citations_node
from app.graph.nodes.ingestion import load_and_validate_node, prepare_evidence_node
from app.graph.nodes.stanza_analyzer import (
    GeminiConfigurationError,
    GeminiStanzaAnalyzerLLM,
    StanzaAnalyzerLLM,
    analyze_stanza_worker,
    sanitize_provider_error_message,
)
from app.graph.state import AnalysisGraphState, StanzaTaskInput
from app.schemas.auth import AuthenticatedUser
from app.schemas.poem import (
    AnalyzePoemRequest,
    AnalyzeStartResponse,
    AnalysisStatusResponse,
    PoemMetadataSchema,
    StanzaDataSchema,
)


logger = logging.getLogger(__name__)


class WorkflowConflictError(Exception):
    """Raised when an analysis run is already active or already completed."""


def _sanitize_error_message(message: str) -> str:
    return sanitize_provider_error_message(message, max_length=400)


def _make_stanza_task(
    *,
    state: AnalysisGraphState,
    stanza_num: int,
    revision_count: int,
    revision_feedback: list[dict[str, Any]] | None = None,
) -> StanzaTaskInput:
    poem_structure = state.get("poem_structure") or {}
    metadata = poem_structure.get("metadata") or {}
    stanza_input = (state.get("stanza_inputs") or {})[stanza_num]
    return {
        "user_id": state["user_id"],
        "poem_id": state["poem_id"],
        "analysis_version_id": state["analysis_version_id"],
        "poem_title": str(metadata.get("title") or ""),
        "poem_author": str(metadata.get("author") or ""),
        "stanza_number": int(stanza_input["stanza_number"]),
        "stanza_slug": str(stanza_input["stanza_slug"]),
        "line_range": str(stanza_input["line_range"]),
        "lines": list(stanza_input.get("lines") or []),
        "evidence_passages": list(stanza_input.get("evidence_passages") or []),
        "revision_count": revision_count,
        "revision_feedback": list(revision_feedback or []),
    }


def _route_after_load(state: AnalysisGraphState) -> str:
    if state.get("workflow_status") in ("failed", "insufficient_sources"):
        return "handle_terminal_failure"
    return "prepare_evidence"


def _route_after_evidence(state: AnalysisGraphState) -> str | list[Send]:
    if state.get("workflow_status") in ("failed", "insufficient_sources"):
        return "handle_terminal_failure"
    stanza_inputs = state.get("stanza_inputs") or {}
    if not stanza_inputs:
        return "handle_terminal_failure"

    revision_count = int(state.get("revision_count", 0))
    return [
        Send(
            "analyze_stanza",
            _make_stanza_task(
                state=state,
                stanza_num=stanza_num,
                revision_count=revision_count,
                revision_feedback=[],
            ),
        )
        for stanza_num in sorted(stanza_inputs.keys())
    ]


def _route_after_analyze(state: AnalysisGraphState) -> str:
    """Ensure API/model/output failures terminate cleanly instead of entering citation verification."""
    stanza_inputs = state.get("stanza_inputs") or {}
    stanza_results = state.get("stanza_results") or {}
    if not stanza_results or len(stanza_results) < len(stanza_inputs):
        return "handle_terminal_failure"

    for result in stanza_results.values():
        if not result or result.get("status") != "analyzed" or not result.get("raw_output"):
            return "handle_terminal_failure"

    return "verify_citations"


def _route_after_verification(state: AnalysisGraphState) -> str:
    if state.get("verification_passed"):
        return "validate_final_output"

    revision_count = int(state.get("revision_count", 0))
    max_revisions = int(state.get("max_revisions", 0))
    failed_stanzas = state.get("failed_stanza_numbers") or []
    if failed_stanzas and revision_count < max_revisions:
        return "prepare_revision"
    return "handle_terminal_failure"


def _dispatch_revisions(state: AnalysisGraphState) -> str | list[Send]:
    failed_stanzas = sorted(set(state.get("failed_stanza_numbers") or []))
    stanza_inputs = state.get("stanza_inputs") or {}
    findings = state.get("verification_findings") or {}
    revision_count = int(state.get("revision_count", 0))

    sends: list[Send] = []
    for stanza_num in failed_stanzas:
        if stanza_num in stanza_inputs:
            sends.append(
                Send(
                    "analyze_stanza",
                    _make_stanza_task(
                        state=state,
                        stanza_num=stanza_num,
                        revision_count=revision_count,
                        revision_feedback=findings.get(stanza_num, []),
                    ),
                )
            )
    if not sends:
        return "handle_terminal_failure"
    return sends


def _route_after_validation(state: AnalysisGraphState) -> str:
    if state.get("workflow_status") == "persisting":
        return "persist_analysis"
    return "handle_terminal_failure"


def _route_after_persist(state: AnalysisGraphState) -> str:
    if state.get("workflow_status") == "completed":
        return END
    return "handle_terminal_failure"


def build_analysis_graph(
    *,
    settings: Settings,
    poem_repo: PoemRepositoryInterface,
    doc_repo: DocumentRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
    analyzer_llm: StanzaAnalyzerLLM,
    checkpointer: Any = None,
):
    """Build and compile the literary analysis LangGraph StateGraph."""

    async def load_and_validate(state: AnalysisGraphState) -> dict[str, Any]:
        run_id = state.get("workflow_run_id")
        if run_id:
            try:
                await analysis_repo.update_workflow_run(
                    UUID(run_id), "running", current_step="load_and_validate"
                )
            except Exception:
                pass
        return await load_and_validate_node(
            state,
            settings=settings,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
        )

    async def prepare_evidence(state: AnalysisGraphState) -> dict[str, Any]:
        run_id = state.get("workflow_run_id")
        if run_id:
            try:
                await analysis_repo.update_workflow_run(
                    UUID(run_id), "running", current_step="prepare_evidence"
                )
            except Exception:
                pass
        return await prepare_evidence_node(state, settings=settings)

    async def analyze_stanza(task: StanzaTaskInput) -> dict[str, Any]:
        return await analyze_stanza_worker(
            task,
            settings=settings,
            analyzer_llm=analyzer_llm,
        )

    async def collect_stanza_results(state: AnalysisGraphState) -> dict[str, Any]:
        """Barrier node joining parallel Send branches before routing API errors vs verification."""
        return {}

    async def verify_citations(state: AnalysisGraphState) -> dict[str, Any]:
        run_id = state.get("workflow_run_id")
        if run_id:
            try:
                await analysis_repo.update_workflow_run(
                    UUID(run_id), "running", current_step="verify_citations"
                )
            except Exception:
                pass
        return await verify_citations_node(state, settings=settings)

    async def prepare_revision(state: AnalysisGraphState) -> dict[str, Any]:
        next_rev = int(state.get("revision_count", 0)) + 1
        run_id = state.get("workflow_run_id")
        if run_id:
            try:
                await analysis_repo.update_workflow_run(
                    UUID(run_id),
                    "running",
                    current_step=f"prepare_revision_{next_rev}",
                )
            except Exception:
                pass
        return {
            "revision_count": next_rev,
            "workflow_status": "revising",
        }

    async def validate_final_output(state: AnalysisGraphState) -> dict[str, Any]:
        with trace_span(
            "validate_final_output",
            settings=settings,
            metadata={"poem_id": state.get("poem_id")},
        ):
            if not state.get("verification_passed"):
                return {
                    "workflow_status": "verification_failed",
                    "errors": [
                        {
                            "code": "UNVERIFIED_ANALYSIS",
                            "message": "Refusing to validate unverified stanza output.",
                        }
                    ],
                }

            poem_structure = state.get("poem_structure") or {}
            expected_stanzas = poem_structure.get("stanzas") or []
            raw_stanzas = state.get("validated_stanzas") or []

            try:
                metadata_obj = PoemMetadataSchema.model_validate(
                    poem_structure.get("metadata") or {}
                )
                ordered_stanzas = [
                    StanzaDataSchema.model_validate(item) for item in raw_stanzas
                ]
                ordered_stanzas.sort(key=lambda s: s.number)
                if len(ordered_stanzas) != len(expected_stanzas) or not ordered_stanzas:
                    raise ValueError(
                        f"Expected {len(expected_stanzas)} validated stanzas, got {len(ordered_stanzas)}."
                    )
                expected_numbers = sorted(int(s["stanza_number"]) for s in expected_stanzas)
                actual_numbers = [s.number for s in ordered_stanzas]
                if actual_numbers != expected_numbers:
                    raise ValueError(
                        f"Stanza ordering/completeness mismatch: expected {expected_numbers}, got {actual_numbers}."
                    )
            except Exception as exc:
                return {
                    "workflow_status": "failed",
                    "errors": [
                        {
                            "code": "OUTPUT_VALIDATION_ERROR",
                            "message": _sanitize_error_message(str(exc)),
                        }
                    ],
                }

            return {
                "validated_metadata": metadata_obj.model_dump(by_alias=True),
                "validated_stanzas": [s.model_dump(by_alias=True) for s in ordered_stanzas],
                "workflow_status": "persisting",
            }

    async def persist_analysis(state: AnalysisGraphState) -> dict[str, Any]:
        with trace_span(
            "persist_analysis",
            settings=settings,
            metadata={
                "poem_id": state.get("poem_id"),
                "analysis_version_id": state.get("analysis_version_id"),
            },
        ):
            if not state.get("verification_passed"):
                return {
                    "workflow_status": "verification_failed",
                    "errors": [
                        {
                            "code": "PERSISTENCE_BLOCKED_UNVERIFIED",
                            "message": "Cannot publish analysis that did not pass citation verification.",
                        }
                    ],
                }

            poem_id = UUID(state["poem_id"])
            version_id = UUID(state["analysis_version_id"])
            run_id = state.get("workflow_run_id")
            if run_id:
                try:
                    await analysis_repo.update_workflow_run(
                        UUID(run_id), "running", current_step="persist_analysis"
                    )
                except Exception:
                    pass

            try:
                existing_version = await analysis_repo.get_analysis_version(version_id)
                if existing_version.status == "completed":
                    return {
                        "workflow_status": "completed",
                        "persistence_result": {
                            "already_completed": True,
                            "analysis_version_id": str(version_id),
                            "stanza_count": len(state.get("validated_stanzas") or []),
                        },
                    }

                metadata_obj = PoemMetadataSchema.model_validate(
                    state.get("validated_metadata") or {}
                )
                stanzas_objs = [
                    StanzaDataSchema.model_validate(item)
                    for item in (state.get("validated_stanzas") or [])
                ]
                poem_structure = state.get("poem_structure") or {}
                rpc_result = await analysis_repo.commit_analysis_atomically(
                    poem_id=poem_id,
                    analysis_version_id=version_id,
                    metadata=metadata_obj,
                    stanzas=stanzas_objs,
                    opening_lines=poem_structure.get("opening_lines"),
                    summary=str(poem_structure.get("summary") or ""),
                )
                return {
                    "workflow_status": "completed",
                    "persistence_result": rpc_result,
                }
            except Exception as exc:
                return {
                    "workflow_status": "persistence_failed",
                    "errors": [
                        {
                            "code": "PERSISTENCE_FAILED",
                            "message": _sanitize_error_message(str(exc)),
                        }
                    ],
                }

    async def handle_terminal_failure(state: AnalysisGraphState) -> dict[str, Any]:
        stanza_results = state.get("stanza_results") or {}
        has_api_or_model_error = any(
            (res or {}).get("status") == "error" for res in stanza_results.values()
        )
        current_status = state.get("workflow_status")

        if has_api_or_model_error:
            terminal_status = "failed"
        elif current_status in ("verifying",):
            terminal_status = "verification_failed"
        elif current_status in (
            "insufficient_sources",
            "verification_failed",
            "persistence_failed",
            "failed",
        ):
            terminal_status = current_status
        else:
            terminal_status = "failed"

        error_messages: list[str] = []
        for err in state.get("errors") or []:
            msg = str(err.get("message") or err.get("code") or "").strip()
            if msg and msg not in error_messages:
                error_messages.append(msg)

        if terminal_status == "verification_failed" and not error_messages:
            failed_nums = state.get("failed_stanza_numbers") or []
            error_messages.append(
                f"Citation verification remained unresolved after {state.get('revision_count', 0)} "
                f"revision(s) for stanza(s): {failed_nums}."
            )

        summary_error = _sanitize_error_message("; ".join(error_messages) or terminal_status)
        logger.error(
            "Analysis workflow terminated without publishing "
            "(poem_id=%s, version_id=%s, status=%s, detail=%s)",
            state.get("poem_id"),
            state.get("analysis_version_id"),
            terminal_status,
            summary_error,
        )

        version_id_str = state.get("analysis_version_id")
        poem_id_str = state.get("poem_id")
        if version_id_str:
            try:
                version = await analysis_repo.get_analysis_version(UUID(version_id_str))
                if version.status != "completed":
                    await analysis_repo.update_analysis_version_status(
                        UUID(version_id_str),
                        "failed",
                        error_message=summary_error,
                    )
            except Exception:
                pass

        if poem_id_str:
            try:
                poem = await poem_repo.get_poem(UUID(poem_id_str))
                if poem.active_analysis_version_id is None and poem.status != "ready":
                    await poem_repo.update_poem(
                        UUID(poem_id_str),
                        {"status": "failed"},
                    )
            except Exception:
                pass

        return {
            "workflow_status": terminal_status,
        }

    builder = StateGraph(AnalysisGraphState)
    builder.add_node("load_and_validate", load_and_validate)
    builder.add_node("prepare_evidence", prepare_evidence)
    builder.add_node("analyze_stanza", analyze_stanza)
    builder.add_node("collect_stanza_results", collect_stanza_results)
    builder.add_node("verify_citations", verify_citations)
    builder.add_node("prepare_revision", prepare_revision)
    builder.add_node("validate_final_output", validate_final_output)
    builder.add_node("persist_analysis", persist_analysis)
    builder.add_node("handle_terminal_failure", handle_terminal_failure)

    builder.add_edge(START, "load_and_validate")
    builder.add_conditional_edges(
        "load_and_validate",
        _route_after_load,
        {
            "prepare_evidence": "prepare_evidence",
            "handle_terminal_failure": "handle_terminal_failure",
        },
    )
    builder.add_conditional_edges(
        "prepare_evidence",
        _route_after_evidence,
    )
    builder.add_edge("analyze_stanza", "collect_stanza_results")
    builder.add_conditional_edges(
        "collect_stanza_results",
        _route_after_analyze,
        {
            "verify_citations": "verify_citations",
            "handle_terminal_failure": "handle_terminal_failure",
        },
    )
    builder.add_conditional_edges(
        "verify_citations",
        _route_after_verification,
        {
            "validate_final_output": "validate_final_output",
            "prepare_revision": "prepare_revision",
            "handle_terminal_failure": "handle_terminal_failure",
        },
    )
    builder.add_conditional_edges(
        "prepare_revision",
        _dispatch_revisions,
    )
    builder.add_conditional_edges(
        "validate_final_output",
        _route_after_validation,
        {
            "persist_analysis": "persist_analysis",
            "handle_terminal_failure": "handle_terminal_failure",
        },
    )
    builder.add_conditional_edges(
        "persist_analysis",
        _route_after_persist,
        {
            END: END,
            "handle_terminal_failure": "handle_terminal_failure",
        },
    )
    builder.add_edge("handle_terminal_failure", END)

    return builder.compile(checkpointer=checkpointer)


def build_initial_analysis_state(
    *,
    user_id: str,
    poem_id: UUID,
    analysis_version_id: UUID,
    workflow_run_id: UUID,
    thread_id: str,
    poem_text: str | None = None,
    stanzas: list[str] | None = None,
    max_revisions: int = 2,
    max_concurrency: int = 4,
) -> AnalysisGraphState:
    return {
        "user_id": user_id,
        "poem_id": str(poem_id),
        "analysis_version_id": str(analysis_version_id),
        "workflow_run_id": str(workflow_run_id),
        "thread_id": thread_id,
        "poem_text_input": poem_text,
        "stanzas_input": stanzas,
        "revision_count": 0,
        "max_revisions": max_revisions,
        "max_concurrency": max_concurrency,
        "verification_passed": False,
        "verification_findings": {},
        "failed_stanza_numbers": [],
        "stanza_results": {},
        "validated_stanzas": [],
        "workflow_status": "queued",
        "errors": [],
    }


def _extract_error_summary(final_state: dict[str, Any]) -> str | None:
    messages: list[str] = []
    for err in final_state.get("errors") or []:
        text = str(err.get("message") or err.get("code") or "").strip()
        if text and text not in messages:
            messages.append(text)
    if messages:
        return _sanitize_error_message("; ".join(messages))
    status = str(final_state.get("workflow_status") or "")
    if status != "completed":
        return f"Workflow ended with status '{status}'."
    return None


async def execute_analysis_workflow(
    *,
    settings: Settings,
    current_user: AuthenticatedUser,
    poem_id: UUID,
    analysis_version_id: UUID,
    workflow_run_id: UUID,
    thread_id: str,
    initial_state: AnalysisGraphState | None,
    poem_repo: PoemRepositoryInterface,
    doc_repo: DocumentRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
    analyzer_llm: StanzaAnalyzerLLM | None = None,
    checkpointer_factory: Callable[..., Any] | None = None,
    allow_in_memory_fallback: bool = False,
    resume_from_checkpoint: bool = False,
) -> dict[str, Any]:
    """Run or resume the LangGraph workflow and update durable workflow_runs state."""
    assert_thread_belongs_to_user(thread_id, current_user.id)

    resolved_llm = analyzer_llm or GeminiStanzaAnalyzerLLM(settings)
    max_concurrency = (
        int(initial_state.get("max_concurrency", settings.analysis_max_concurrency))
        if initial_state
        else settings.analysis_max_concurrency
    )
    runnable_config = build_runnable_config(
        settings=settings,
        user_id=current_user.id,
        poem_id=str(poem_id),
        analysis_version_id=str(analysis_version_id),
        thread_id=thread_id,
        extra_metadata={
            "workflow_run_id": str(workflow_run_id),
            "resume": resume_from_checkpoint,
        },
    )
    runnable_config["max_concurrency"] = max_concurrency

    final_state: dict[str, Any] = {}
    async with AsyncExitStack() as stack:
        if checkpointer_factory is not None:
            checkpointer = await stack.enter_async_context(checkpointer_factory())
        else:
            checkpointer = await stack.enter_async_context(
                open_analysis_checkpointer(
                    settings,
                    allow_in_memory_fallback=allow_in_memory_fallback,
                )
            )

        graph = build_analysis_graph(
            settings=settings,
            poem_repo=poem_repo,
            doc_repo=doc_repo,
            analysis_repo=analysis_repo,
            analyzer_llm=resolved_llm,
            checkpointer=checkpointer,
        )

        with langsmith_tracing_scope(
            settings=settings,
            tags=["poem_analysis", f"poem:{poem_id}"],
            metadata={
                "user_id": current_user.id,
                "poem_id": str(poem_id),
                "analysis_version_id": str(analysis_version_id),
                "workflow_run_id": str(workflow_run_id),
            },
        ):
            try:
                await analysis_repo.update_workflow_run(
                    workflow_run_id,
                    "running",
                    current_step="starting",
                )

                graph_input: Any = initial_state
                if resume_from_checkpoint:
                    snapshot = await graph.aget_state(runnable_config)
                    if snapshot is not None and snapshot.values and getattr(snapshot, "next", ()):
                        graph_input = None
                    elif initial_state is None:
                        raise RuntimeError(
                            "No resumable checkpoint state found and no fallback input provided."
                        )

                final_state = await graph.ainvoke(graph_input, config=runnable_config)
                wf_status = str(final_state.get("workflow_status") or "failed")
                output_summary = {
                    "workflow_status": wf_status,
                    "revision_count": int(final_state.get("revision_count", 0)),
                    "verification_passed": bool(final_state.get("verification_passed", False)),
                    "failed_stanza_numbers": list(
                        final_state.get("failed_stanza_numbers") or []
                    ),
                    "stanza_count": len(final_state.get("validated_stanzas") or []),
                    "persistence_result": final_state.get("persistence_result"),
                }

                if wf_status == "completed":
                    await analysis_repo.update_workflow_run(
                        workflow_run_id,
                        "completed",
                        current_step="completed",
                        output_summary=output_summary,
                        error_message=None,
                    )
                else:
                    await analysis_repo.update_workflow_run(
                        workflow_run_id,
                        "failed",
                        current_step=wf_status,
                        output_summary=output_summary,
                        error_message=_extract_error_summary(final_state),
                    )
            except Exception as exc:
                safe_msg = _sanitize_error_message(str(exc))
                try:
                    version = await analysis_repo.get_analysis_version(analysis_version_id)
                    if version.status != "completed":
                        await analysis_repo.update_analysis_version_status(
                            analysis_version_id,
                            "failed",
                            error_message=safe_msg,
                        )
                except Exception:
                    pass
                try:
                    await analysis_repo.update_workflow_run(
                        workflow_run_id,
                        "failed",
                        current_step="crashed",
                        output_summary={"workflow_status": "failed"},
                        error_message=safe_msg,
                    )
                except Exception:
                    pass
                final_state = {
                    "workflow_status": "failed",
                    "errors": [{"code": "WORKFLOW_CRASH", "message": safe_msg}],
                }

    return final_state


async def start_poem_analysis_run(
    *,
    current_user: AuthenticatedUser,
    settings: Settings,
    poem_id: UUID,
    request: AnalyzePoemRequest,
    poem_repo: PoemRepositoryInterface,
    doc_repo: DocumentRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
    require_postgres_checkpointer: bool = True,
    require_gemini_key: bool = True,
) -> tuple[AnalyzeStartResponse, AnalysisGraphState]:
    """Validate prerequisites and create queued analysis_version + workflow_run records."""
    if require_gemini_key and not settings.gemini_api_key:
        raise GeminiConfigurationError(
            "GEMINI_API_KEY must be configured to run literary analysis."
        )
    if require_postgres_checkpointer and not settings.postgres_checkpoint_configured:
        raise CheckpointConfigurationError(
            "SUPABASE_DB_URL must be configured for persistent LangGraph checkpointing."
        )

    poem = await poem_repo.get_poem(poem_id)
    if poem.user_id != UUID(current_user.id):
        raise OwnershipViolationError("Poem does not belong to the authenticated user.")

    latest_run = await analysis_repo.get_latest_workflow_run_for_poem(
        poem_id, workflow_type="poem_analysis"
    )
    if latest_run is not None and latest_run.status in ("queued", "running"):
        raise WorkflowConflictError(
            "An analysis workflow is already queued or running for this poem."
        )

    max_revisions = (
        request.max_revisions
        if request.max_revisions is not None
        else settings.analysis_max_revisions
    )
    max_concurrency = (
        request.max_concurrency
        if request.max_concurrency is not None
        else settings.analysis_max_concurrency
    )

    next_version = await analysis_repo.get_next_version_number(poem_id)
    from app.schemas.poem import AnalysisVersionCreate, WorkflowRunCreate

    version = await analysis_repo.create_analysis_version(
        AnalysisVersionCreate(
            poem_id=poem_id,
            version_number=next_version,
            model_name=settings.gemini_model,
        )
    )
    thread_id = make_analysis_thread_id(
        user_id=current_user.id,
        poem_id=poem_id,
        analysis_version_id=version.id,
    )
    run = await analysis_repo.create_workflow_run(
        WorkflowRunCreate(
            poem_id=poem_id,
            analysis_version_id=version.id,
            workflow_type="poem_analysis",
            langgraph_thread_id=thread_id,
            current_step="queued",
            input_summary={
                "poem_text_input": request.poem_text,
                "stanzas_input": request.stanzas,
                "max_revisions": max_revisions,
                "max_concurrency": max_concurrency,
                "queued_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    )

    if poem.active_analysis_version_id is None and poem.status != "ready":
        try:
            await poem_repo.update_poem(poem_id, {"status": "analyzing"})
        except Exception:
            pass

    initial_state = build_initial_analysis_state(
        user_id=current_user.id,
        poem_id=poem_id,
        analysis_version_id=version.id,
        workflow_run_id=run.id,
        thread_id=thread_id,
        poem_text=request.poem_text,
        stanzas=request.stanzas,
        max_revisions=max_revisions,
        max_concurrency=max_concurrency,
    )
    response = AnalyzeStartResponse(
        poem_id=poem_id,
        analysis_version_id=version.id,
        run_id=run.id,
        thread_id=thread_id,
        status=run.status,
        workflow_status="queued",
    )
    return response, initial_state


async def get_poem_analysis_status(
    *,
    current_user: AuthenticatedUser,
    poem_id: UUID,
    poem_repo: PoemRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
) -> AnalysisStatusResponse:
    """Return user-scoped analysis status summary without leaking checkpoint internals."""
    poem = await poem_repo.get_poem(poem_id)
    if poem.user_id != UUID(current_user.id):
        raise OwnershipViolationError("Poem does not belong to the authenticated user.")

    latest_run = await analysis_repo.get_latest_workflow_run_for_poem(
        poem_id, workflow_type="poem_analysis"
    )
    latest_version = None
    if latest_run and latest_run.analysis_version_id:
        try:
            latest_version = await analysis_repo.get_analysis_version(
                latest_run.analysis_version_id
            )
        except RepositoryNotFoundError:
            latest_version = None
    elif poem.active_analysis_version_id:
        try:
            latest_version = await analysis_repo.get_analysis_version(
                poem.active_analysis_version_id
            )
        except RepositoryNotFoundError:
            latest_version = None

    output_summary = latest_run.output_summary if latest_run else {}
    workflow_status = (
        output_summary.get("workflow_status")
        if isinstance(output_summary, dict) and output_summary.get("workflow_status")
        else (latest_run.current_step if latest_run else None)
    )
    verification_summary = (
        {
            "verification_passed": output_summary.get("verification_passed"),
            "revision_count": output_summary.get("revision_count"),
            "failed_stanza_numbers": output_summary.get("failed_stanza_numbers", []),
            "stanza_count": output_summary.get("stanza_count", 0),
        }
        if isinstance(output_summary, dict) and "verification_passed" in output_summary
        else None
    )

    return AnalysisStatusResponse(
        poem_id=poem.id,
        poem_status=poem.status,
        active_analysis_version_id=poem.active_analysis_version_id,
        latest_run=latest_run,
        latest_version=latest_version,
        workflow_status=workflow_status,
        verification_summary=verification_summary,
    )


async def prepare_resume_poem_analysis_run(
    *,
    current_user: AuthenticatedUser,
    settings: Settings,
    poem_id: UUID,
    run_id: UUID,
    poem_repo: PoemRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
    require_postgres_checkpointer: bool = True,
    require_gemini_key: bool = True,
) -> tuple[AnalyzeStartResponse, AnalysisGraphState]:
    """Validate ownership and prepare an interrupted/failed analysis run for resumption."""
    if require_gemini_key and not settings.gemini_api_key:
        raise GeminiConfigurationError(
            "GEMINI_API_KEY must be configured to resume literary analysis."
        )
    if require_postgres_checkpointer and not settings.postgres_checkpoint_configured:
        raise CheckpointConfigurationError(
            "SUPABASE_DB_URL must be configured for persistent LangGraph checkpointing."
        )

    poem = await poem_repo.get_poem(poem_id)
    if poem.user_id != UUID(current_user.id):
        raise OwnershipViolationError("Poem does not belong to the authenticated user.")

    run = await analysis_repo.get_workflow_run(run_id)
    if run.poem_id != poem_id:
        raise RepositoryNotFoundError("Workflow run not found for this poem.")
    if run.user_id != UUID(current_user.id):
        raise OwnershipViolationError("Workflow run does not belong to the authenticated user.")
    if not run.langgraph_thread_id:
        raise WorkflowConflictError("Workflow run has no resumable thread_id.")

    assert_thread_belongs_to_user(run.langgraph_thread_id, current_user.id)

    if run.status == "completed":
        raise WorkflowConflictError("Workflow run is already completed.")
    if run.status == "running":
        raise WorkflowConflictError("Workflow run is currently executing.")

    if run.analysis_version_id is None:
        raise WorkflowConflictError("Workflow run is missing an analysis_version_id.")

    version = await analysis_repo.get_analysis_version(run.analysis_version_id)
    if version.status == "completed":
        raise WorkflowConflictError("Analysis version is already completed.")

    if version.status != "running":
        await analysis_repo.update_analysis_version_status(
            version.id,
            "running",
            error_message=None,
        )
    await analysis_repo.update_workflow_run(
        run.id,
        "queued",
        current_step="resuming",
        error_message=None,
    )

    input_summary = run.input_summary if isinstance(run.input_summary, dict) else {}
    fallback_state = build_initial_analysis_state(
        user_id=current_user.id,
        poem_id=poem_id,
        analysis_version_id=version.id,
        workflow_run_id=run.id,
        thread_id=run.langgraph_thread_id,
        poem_text=input_summary.get("poem_text_input"),
        stanzas=input_summary.get("stanzas_input"),
        max_revisions=int(
            input_summary.get("max_revisions", settings.analysis_max_revisions)
        ),
        max_concurrency=int(
            input_summary.get("max_concurrency", settings.analysis_max_concurrency)
        ),
    )

    response = AnalyzeStartResponse(
        poem_id=poem_id,
        analysis_version_id=version.id,
        run_id=run.id,
        thread_id=run.langgraph_thread_id,
        status="queued",
        workflow_status="resuming",
    )
    return response, fallback_state
