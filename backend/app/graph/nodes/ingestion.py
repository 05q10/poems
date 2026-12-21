import re
from typing import Any
from uuid import UUID

from app.core.config import Settings
from app.core.observability import trace_span
from app.db.repositories import (
    AnalysisRepositoryInterface,
    DocumentRepositoryInterface,
    PoemRepositoryInterface,
    RepositoryNotFoundError,
)
from app.graph.state import AnalysisGraphState

_BLANK_LINES_RE = re.compile(r"(?:\r?\n)[ \t]*(?:\r?\n)+")
_WORD_RE = re.compile(r"[a-z0-9']+")


def split_poem_into_stanzas(
    *,
    poem_text: str | None = None,
    stanzas: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Convert raw poem text or explicit stanza blocks into numbered stanza/line structures."""
    raw_blocks: list[str] = []
    if stanzas:
        raw_blocks = [block.strip() for block in stanzas if block and block.strip()]
    elif poem_text and poem_text.strip():
        normalized = poem_text.replace("\r\n", "\n").replace("\r", "\n").strip()
        raw_blocks = [
            block.strip()
            for block in _BLANK_LINES_RE.split(normalized)
            if block.strip()
        ]

    parsed_stanzas: list[dict[str, Any]] = []
    global_line = 1
    for stanza_idx, block in enumerate(raw_blocks, start=1):
        line_texts = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not line_texts:
            continue
        start_line = global_line
        lines = []
        for text in line_texts:
            lines.append({"line_number": global_line, "text": text})
            global_line += 1
        end_line = global_line - 1
        line_range = (
            f"Line {start_line}"
            if start_line == end_line
            else f"Lines {start_line}–{end_line}"
        )
        parsed_stanzas.append(
            {
                "stanza_number": stanza_idx,
                "stanza_slug": f"stanza-{stanza_idx}",
                "line_range": line_range,
                "lines": lines,
            }
        )
    return parsed_stanzas


def _infer_stanzas_from_passages(passages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fallback stanza detection when passages include explicit `[STANZA N]` or verse blocks."""
    verse_blocks: list[str] = []
    for passage in passages:
        text = str(passage.get("passage_text") or "").strip()
        if not text:
            continue
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        # Detect multi-line verse blocks (2–14 short poetic lines) if caller omitted poem_text
        if 2 <= len(lines) <= 14 and all(len(ln) <= 110 for ln in lines):
            if not any(ln.lower().startswith(("page ", "figure ", "table ", "source:")) for ln in lines):
                verse_blocks.append("\n".join(lines))
    return split_poem_into_stanzas(stanzas=verse_blocks)


async def load_and_validate_node(
    state: AnalysisGraphState,
    *,
    settings: Settings,
    poem_repo: PoemRepositoryInterface,
    doc_repo: DocumentRepositoryInterface,
    analysis_repo: AnalysisRepositoryInterface,
) -> dict[str, Any]:
    """Load the user's poem, source documents, passages, and validate analysis readiness."""
    with trace_span(
        "load_and_validate",
        settings=settings,
        metadata={
            "poem_id": state.get("poem_id"),
            "analysis_version_id": state.get("analysis_version_id"),
        },
    ):
        poem_id = UUID(state["poem_id"])
        version_id = UUID(state["analysis_version_id"])

        try:
            poem = await poem_repo.get_poem(poem_id)
        except RepositoryNotFoundError:
            return {
                "workflow_status": "failed",
                "errors": [
                    {
                        "code": "POEM_NOT_FOUND",
                        "message": "Poem does not exist or is not accessible to the authenticated user.",
                    }
                ],
            }

        if str(poem.user_id) != state["user_id"]:
            return {
                "workflow_status": "failed",
                "errors": [
                    {
                        "code": "OWNERSHIP_VIOLATION",
                        "message": "Authenticated user does not own this poem.",
                    }
                ],
            }

        try:
            version = await analysis_repo.get_analysis_version(version_id)
        except RepositoryNotFoundError:
            return {
                "workflow_status": "failed",
                "errors": [
                    {
                        "code": "ANALYSIS_VERSION_NOT_FOUND",
                        "message": "Target analysis version does not exist for this user.",
                    }
                ],
            }

        if str(version.poem_id) != str(poem.id):
            return {
                "workflow_status": "failed",
                "errors": [
                    {
                        "code": "VERSION_POEM_MISMATCH",
                        "message": "Analysis version does not belong to the requested poem.",
                    }
                ],
            }

        documents = await doc_repo.list_documents_for_poem(poem_id)
        if not documents:
            return {
                "workflow_status": "insufficient_sources",
                "errors": [
                    {
                        "code": "MISSING_SOURCE_DOCUMENTS",
                        "message": "No source documents have been uploaded for this poem.",
                    }
                ],
            }

        parsed_docs = [doc for doc in documents if doc.parse_status == "parsed"]
        if not parsed_docs:
            return {
                "workflow_status": "insufficient_sources",
                "errors": [
                    {
                        "code": "UNPARSED_SOURCE_DOCUMENTS",
                        "message": "Source documents exist but none are in 'parsed' status.",
                    }
                ],
            }

        parsed_doc_ids = {str(doc.id) for doc in parsed_docs}
        raw_passages = await doc_repo.list_passages_for_poem(poem_id)
        passages = [
            {
                "passage_id": str(p.id),
                "document_id": str(p.document_id),
                "filename": p.filename,
                "page_number": p.page_number,
                "paragraph_index": p.paragraph_index,
                "line_start": p.line_start,
                "line_end": p.line_end,
                "char_start": p.char_start,
                "char_end": p.char_end,
                "section_heading": p.section_heading,
                "passage_text": p.passage_text,
            }
            for p in raw_passages
            if str(p.document_id) in parsed_doc_ids
        ]

        if not passages:
            return {
                "workflow_status": "insufficient_sources",
                "errors": [
                    {
                        "code": "NO_SOURCE_PASSAGES",
                        "message": "Parsed source documents contain zero extracted passages.",
                    }
                ],
            }

        stanzas = split_poem_into_stanzas(
            poem_text=state.get("poem_text_input"),
            stanzas=state.get("stanzas_input"),
        )
        if not stanzas:
            stanzas = _infer_stanzas_from_passages(passages)

        if not stanzas:
            return {
                "workflow_status": "insufficient_sources",
                "errors": [
                    {
                        "code": "MISSING_POEM_TEXT",
                        "message": (
                            "Could not determine poem stanzas. Provide poem_text or stanzas "
                            "when starting analysis, or upload a source containing stanza blocks."
                        ),
                    }
                ],
            }

        evidence_records = {p["passage_id"]: p for p in passages}
        poem_metadata = {
            "title": poem.title,
            "author": poem.author,
            "writtenYear": poem.written_year,
            "writtenLocation": poem.written_location or "",
            "publishedFirst": poem.published_first or "",
            "collection": poem.collection or "",
            "form": poem.form or "",
            "meter": poem.meter or "",
            "rhymePattern": poem.rhyme_pattern or "",
            "canonicalSource": parsed_docs[0].filename,
            "textualVariants": poem.textual_variants or [],
            "artisticContinuityNote": poem.artistic_continuity_note or "",
        }
        opening_lines = (
            [ln["text"] for ln in stanzas[0]["lines"][:2]]
            if stanzas and stanzas[0]["lines"]
            else list(poem.opening_lines or [])
        )

        return {
            "source_document_ids": [str(doc.id) for doc in parsed_docs],
            "source_passages": passages,
            "evidence_records": evidence_records,
            "poem_structure": {
                "metadata": poem_metadata,
                "opening_lines": opening_lines,
                "summary": poem.summary or "",
                "stanzas": stanzas,
            },
            "workflow_status": "preparing_evidence",
        }


def _score_passage_for_stanza(
    *,
    stanza: dict[str, Any],
    passage: dict[str, Any],
) -> tuple[int, int]:
    """Deterministically rank a passage's relevance to a stanza by lexical overlap."""
    stanza_num = stanza["stanza_number"]
    stanza_tokens: set[str] = set()
    for line in stanza["lines"]:
        stanza_tokens.update(_WORD_RE.findall(str(line["text"]).lower()))

    passage_text_lower = str(passage["passage_text"]).lower()
    passage_tokens = set(_WORD_RE.findall(passage_text_lower))
    overlap = len(stanza_tokens & passage_tokens)

    # Boost passages explicitly mentioning this stanza or any of its line numbers
    boost = 0
    if re.search(rf"\bstanza\s+{stanza_num}\b", passage_text_lower):
        boost += 5
    for line in stanza["lines"]:
        if re.search(rf"\bline\s+{line['line_number']}\b", passage_text_lower):
            boost += 3

    return (overlap + boost, -int(passage.get("paragraph_index") or 1))


async def prepare_evidence_node(
    state: AnalysisGraphState,
    *,
    settings: Settings,
) -> dict[str, Any]:
    """Prepare exact, unmodified passage slices for every stanza."""
    with trace_span(
        "prepare_evidence",
        settings=settings,
        metadata={"poem_id": state.get("poem_id")},
    ):
        passages = state.get("source_passages") or []
        poem_structure = state.get("poem_structure") or {}
        stanzas = poem_structure.get("stanzas") or []
        metadata = poem_structure.get("metadata") or {}

        if not passages or not stanzas:
            return {
                "workflow_status": "insufficient_sources",
                "errors": [
                    {
                        "code": "INSUFFICIENT_EVIDENCE",
                        "message": "No source passages or stanzas available for evidence preparation.",
                    }
                ],
            }

        top_k = settings.analysis_passages_per_stanza
        stanza_inputs: dict[int, dict[str, Any]] = {}

        for stanza in stanzas:
            ranked = sorted(
                passages,
                key=lambda p: _score_passage_for_stanza(stanza=stanza, passage=p),
                reverse=True,
            )
            selected = ranked[:top_k]
            stanza_num = int(stanza["stanza_number"])
            stanza_inputs[stanza_num] = {
                "user_id": state["user_id"],
                "poem_id": state["poem_id"],
                "analysis_version_id": state["analysis_version_id"],
                "poem_title": metadata.get("title", ""),
                "poem_author": metadata.get("author", ""),
                "stanza_number": stanza_num,
                "stanza_slug": stanza["stanza_slug"],
                "line_range": stanza["line_range"],
                "lines": stanza["lines"],
                "evidence_passages": selected,
                "revision_count": state.get("revision_count", 0),
                "revision_feedback": [],
            }

        return {
            "stanza_inputs": stanza_inputs,
            "workflow_status": "analyzing",
        }
