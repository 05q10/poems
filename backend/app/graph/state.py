from operator import add
from typing import Annotated, Any, Literal, TypedDict

AnalysisWorkflowStatus = Literal[
    "queued",
    "validating",
    "preparing_evidence",
    "analyzing",
    "verifying",
    "revising",
    "validating_output",
    "persisting",
    "completed",
    "insufficient_sources",
    "verification_failed",
    "persistence_failed",
    "failed",
]


def merge_stanza_results(
    left: dict[int, dict[str, Any]] | None,
    right: dict[int, dict[str, Any]] | None,
) -> dict[int, dict[str, Any]]:
    """Reducer merging per-stanza analysis outputs keyed by 1-indexed stanza_number."""
    merged = dict(left or {})
    if right:
        merged.update(right)
    return merged


def append_errors(
    left: list[dict[str, Any]] | None,
    right: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Reducer accumulating structured workflow error records."""
    return list(left or []) + list(right or [])


class StanzaTaskInput(TypedDict):
    """Targeted payload sent via LangGraph Send to analyze or revise a single stanza."""

    user_id: str
    poem_id: str
    analysis_version_id: str
    poem_title: str
    poem_author: str
    stanza_number: int
    stanza_slug: str
    line_range: str
    lines: list[dict[str, Any]]
    evidence_passages: list[dict[str, Any]]
    revision_count: int
    revision_feedback: list[dict[str, Any]]


class AnalysisGraphState(TypedDict, total=False):
    """Serializable shared state for the literary analysis LangGraph workflow.

    Note: All values are pure JSON-serializable primitives/collections suitable for
    PostgreSQL checkpointing. Non-serializable clients/repositories are never stored here.
    """

    # Identity & run scope
    user_id: str
    poem_id: str
    analysis_version_id: str
    workflow_run_id: str | None
    thread_id: str

    # Caller-provided poem text / stanza split (optional if present in source passages)
    poem_text_input: str | None
    stanzas_input: list[str] | None

    # Loaded sources & deterministic poem structure
    source_document_ids: list[str]
    source_passages: list[dict[str, Any]]
    poem_structure: dict[str, Any]
    evidence_records: dict[str, dict[str, Any]]
    stanza_inputs: dict[int, dict[str, Any]]

    # Parallel map-reduce stanza outputs (reduced by stanza_number)
    stanza_results: Annotated[dict[int, dict[str, Any]], merge_stanza_results]

    # Verification & bounded revision loop
    verification_findings: dict[int, list[dict[str, Any]]]
    failed_stanza_numbers: list[int]
    verification_passed: bool
    revision_count: int
    max_revisions: int
    max_concurrency: int

    # Final validated output & persistence result
    validated_metadata: dict[str, Any] | None
    validated_stanzas: list[dict[str, Any]]
    persistence_result: dict[str, Any] | None

    # Explicit workflow status & diagnostics
    workflow_status: AnalysisWorkflowStatus
    errors: Annotated[list[dict[str, Any]], append_errors]
