import re
from typing import Any

from app.core.config import Settings
from app.core.observability import trace_span
from app.graph.state import AnalysisGraphState
from app.schemas.citation import EvidenceStatus, SourceCitation
from app.schemas.poem import (
    InterpretationClaimSchema,
    LineExplanationSchema,
    LiteraryDeviceSchema,
    LiteralVsInterpretationSchema,
    SensoryDetailSchema,
    StanzaDataSchema,
    ThemeDetailSchema,
    VocabularyItemSchema,
)

_WS_RE = re.compile(r"\s+")
_INTERPRETIVE_VERB_RE = re.compile(
    r"\b(symbolizes|symbolises|metaphor for|allegory|represents death|mortality)\b",
    re.IGNORECASE,
)


def _normalize_ws(text: str) -> str:
    return _WS_RE.sub(" ", text).strip().lower()


def _format_source_summary(passages: list[dict[str, Any]], status: EvidenceStatus) -> str:
    if status == "not_covered" or not passages:
        return "Not covered in uploaded sources"
    labels: list[str] = []
    seen: set[str] = set()
    for p in passages:
        if p.get("page_number") is not None:
            label = f"{p['filename']} (p. {p['page_number']}, ¶{p['paragraph_index']})"
        else:
            label = f"{p['filename']} (¶{p['paragraph_index']})"
        if label not in seen:
            seen.add(label)
            labels.append(label)
    return "; ".join(labels)


def _verify_item_citations(
    *,
    target_label: str,
    evidence_status: str,
    raw_citations: list[dict[str, Any]],
    allowed_evidence: dict[str, dict[str, Any]],
    findings: list[dict[str, Any]],
) -> tuple[EvidenceStatus, list[SourceCitation], str]:
    if evidence_status not in ("directly_supported", "inferred_from_sources", "not_covered"):
        findings.append(
            {
                "target": target_label,
                "code": "INVALID_EVIDENCE_STATUS",
                "reason": f"Invalid evidence_status '{evidence_status}'.",
            }
        )
        return "not_covered", [], "Not covered in uploaded sources"

    typed_status: EvidenceStatus = evidence_status  # type: ignore[assignment]
    if typed_status == "not_covered":
        if raw_citations:
            findings.append(
                {
                    "target": target_label,
                    "code": "NOT_COVERED_WITH_CITATIONS",
                    "reason": "Items marked 'not_covered' must not attach citations.",
                }
            )
        return "not_covered", [], "Not covered in uploaded sources"

    if not raw_citations:
        findings.append(
            {
                "target": target_label,
                "code": "MISSING_CITATIONS",
                "reason": (
                    f"Claim marked '{typed_status}' has no supporting passage citation. "
                    "Provide an exact passage_id and verbatim quoted_excerpt, or mark as 'not_covered'."
                ),
            }
        )
        return typed_status, [], ""

    verified_citations: list[SourceCitation] = []
    matched_passages: list[dict[str, Any]] = []

    for cit in raw_citations:
        passage_id = str(cit.get("passage_id") or "").strip()
        quoted_excerpt = str(cit.get("quoted_excerpt") or "").strip()

        passage = allowed_evidence.get(passage_id)
        if passage is None:
            findings.append(
                {
                    "target": target_label,
                    "code": "UNKNOWN_PASSAGE_ID",
                    "reason": f"Cited passage_id '{passage_id}' does not exist in authorized source passages.",
                }
            )
            continue

        # Reject contradictory LLM-supplied filename/page/paragraph if present
        if cit.get("filename") and str(cit["filename"]).strip() != passage["filename"]:
            findings.append(
                {
                    "target": target_label,
                    "code": "SOURCE_ATTRIBUTION_MISMATCH",
                    "reason": f"Citation filename '{cit['filename']}' does not match passage '{passage['filename']}'.",
                }
            )
            continue
        if cit.get("page_number") is not None and cit.get("page_number") != passage.get("page_number"):
            findings.append(
                {
                    "target": target_label,
                    "code": "PAGE_NUMBER_MISMATCH",
                    "reason": f"Citation page_number does not match passage page {passage.get('page_number')}.",
                }
            )
            continue
        if (
            cit.get("paragraph_index") is not None
            and cit.get("paragraph_index") != passage.get("paragraph_index")
        ):
            findings.append(
                {
                    "target": target_label,
                    "code": "PARAGRAPH_INDEX_MISMATCH",
                    "reason": f"Citation paragraph_index does not match passage ¶{passage.get('paragraph_index')}.",
                }
            )
            continue

        if not quoted_excerpt:
            findings.append(
                {
                    "target": target_label,
                    "code": "EMPTY_QUOTED_EXCERPT",
                    "reason": f"Citation for passage '{passage_id}' must include a verbatim quoted_excerpt.",
                }
            )
            continue

        if _normalize_ws(quoted_excerpt) not in _normalize_ws(passage["passage_text"]):
            findings.append(
                {
                    "target": target_label,
                    "code": "QUOTED_EXCERPT_MISMATCH",
                    "reason": (
                        f"Quoted excerpt '{quoted_excerpt[:80]}' does not appear verbatim "
                        f"in passage '{passage_id}' ({passage['filename']})."
                    ),
                }
            )
            continue

        matched_passages.append(passage)
        verified_citations.append(
            SourceCitation(
                document_id=passage["document_id"],
                passage_id=passage["passage_id"],
                filename=passage["filename"],
                page_number=passage.get("page_number"),
                paragraph_index=passage["paragraph_index"],
                passage_text=passage["passage_text"],
                quoted_excerpt=quoted_excerpt,
                evidence_status=typed_status,
                confidence=cit.get("confidence"),
            )
        )

    source_summary = _format_source_summary(matched_passages, typed_status)
    return typed_status, verified_citations, source_summary


def _verify_single_stanza(
    *,
    expected_stanza: dict[str, Any],
    stanza_result: dict[str, Any] | None,
    allowed_evidence: dict[str, dict[str, Any]],
) -> tuple[StanzaDataSchema | None, list[dict[str, Any]]]:
    stanza_num = int(expected_stanza["stanza_number"])
    findings: list[dict[str, Any]] = []

    if not stanza_result or stanza_result.get("status") != "analyzed" or not stanza_result.get("raw_output"):
        err_msg = (
            (stanza_result or {}).get("error")
            or "Stanza analysis produced no structured output."
        )
        findings.append(
            {
                "target": f"stanza:{stanza_num}",
                "code": (stanza_result or {}).get("error_code") or "MISSING_STANZA_OUTPUT",
                "reason": err_msg,
            }
        )
        return None, findings

    raw = stanza_result["raw_output"]
    expected_lines = expected_stanza["lines"]
    raw_lines_by_num = {int(ln["line_number"]): ln for ln in raw.get("lines", [])}

    verified_lines: list[LineExplanationSchema] = []
    for exp_line in expected_lines:
        lno = int(exp_line["line_number"])
        rline = raw_lines_by_num.get(lno)
        if rline is None:
            findings.append(
                {
                    "target": f"line:{lno}",
                    "code": "MISSING_LINE_EXPLANATION",
                    "reason": f"Missing explanation for line {lno}.",
                }
            )
            continue

        status, cits, source_str = _verify_item_citations(
            target_label=f"line:{lno}",
            evidence_status=rline.get("evidence_status", ""),
            raw_citations=rline.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_lines.append(
            LineExplanationSchema(
                line_number=lno,
                text=exp_line["text"],  # Preserve authoritative verse text
                explanation=rline.get("explanation", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    verified_vocab: list[VocabularyItemSchema] = []
    for idx, item in enumerate(raw.get("vocabulary", [])):
        status, cits, source_str = _verify_item_citations(
            target_label=f"vocabulary:{item.get('term', idx)}",
            evidence_status=item.get("evidence_status", ""),
            raw_citations=item.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_vocab.append(
            VocabularyItemSchema(
                term=item.get("term", ""),
                definition=item.get("definition", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    verified_devices: list[LiteraryDeviceSchema] = []
    for idx, dev in enumerate(raw.get("literary_devices", [])):
        status, cits, source_str = _verify_item_citations(
            target_label=f"literary_device:{dev.get('name', idx)}",
            evidence_status=dev.get("evidence_status", ""),
            raw_citations=dev.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_devices.append(
            LiteraryDeviceSchema(
                name=dev.get("name", ""),
                evidence=dev.get("evidence", ""),
                effect=dev.get("effect", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    verified_imagery: list[SensoryDetailSchema] = []
    for idx, img in enumerate(raw.get("imagery", [])):
        status, cits, source_str = _verify_item_citations(
            target_label=f"imagery:{idx}",
            evidence_status=img.get("evidence_status", ""),
            raw_citations=img.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_imagery.append(
            SensoryDetailSchema(
                sense=img["sense"],
                quote=img.get("quote", ""),
                note=img.get("note", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    verified_themes: list[ThemeDetailSchema] = []
    for idx, th in enumerate(raw.get("themes", [])):
        status, cits, source_str = _verify_item_citations(
            target_label=f"theme:{th.get('theme', idx)}",
            evidence_status=th.get("evidence_status", ""),
            raw_citations=th.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_themes.append(
            ThemeDetailSchema(
                theme=th.get("theme", ""),
                rationale=th.get("rationale", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    literal_facts: list[str] = []
    for idx, fact in enumerate(raw.get("literal_facts", [])):
        fact_str = str(fact).strip()
        if not fact_str:
            continue
        if _INTERPRETIVE_VERB_RE.search(fact_str):
            findings.append(
                {
                    "target": f"literal_fact:{idx}",
                    "code": "INTERPRETATION_AS_LITERAL_FACT",
                    "reason": (
                        f"Literal fact '{fact_str}' states symbolic/interpretive language; "
                        "move symbolic claims to `interpretations`."
                    ),
                }
            )
        literal_facts.append(fact_str)

    verified_interpretations: list[InterpretationClaimSchema] = []
    for idx, interp in enumerate(raw.get("interpretations", [])):
        status, cits, source_str = _verify_item_citations(
            target_label=f"interpretation:{interp.get('claim', idx)}",
            evidence_status=interp.get("evidence_status", ""),
            raw_citations=interp.get("citations", []),
            allowed_evidence=allowed_evidence,
            findings=findings,
        )
        verified_interpretations.append(
            InterpretationClaimSchema(
                claim=interp.get("claim", ""),
                note=interp.get("note", ""),
                source=source_str,
                evidence_status=status,
                citations=cits,
            )
        )

    stanza_schema = StanzaDataSchema(
        number=stanza_num,
        id=expected_stanza["stanza_slug"],
        heading=raw.get("heading") or f"Stanza {stanza_num}",
        rhyme_scheme=raw.get("rhyme_scheme") or "",
        line_range=expected_stanza["line_range"],
        introduction=raw.get("introduction") or "",
        paraphrase=raw.get("paraphrase") or "",
        lines=verified_lines,
        vocabulary=verified_vocab,
        literary_devices=verified_devices,
        imagery=verified_imagery,
        themes=[t.theme for t in verified_themes],
        theme_details=verified_themes,
        literal_vs_interpretation=LiteralVsInterpretationSchema(
            literal_facts=literal_facts,
            interpretations=verified_interpretations,
        ),
        atmosphere=raw.get("atmosphere") or "",
        connections=raw.get("connections") or "",
        takeaways=[str(t).strip() for t in raw.get("takeaways", []) if str(t).strip()],
        suggested_questions=[
            str(q).strip() for q in raw.get("suggested_questions", []) if str(q).strip()
        ],
    )
    return stanza_schema, findings


async def verify_citations_node(
    state: AnalysisGraphState,
    *,
    settings: Settings,
) -> dict[str, Any]:
    """Deterministically verify every stanza analysis against authoritative source passages."""
    with trace_span(
        "verify_citations",
        settings=settings,
        metadata={
            "poem_id": state.get("poem_id"),
            "revision_count": state.get("revision_count", 0),
        },
    ):
        poem_structure = state.get("poem_structure") or {}
        stanzas_meta = sorted(
            poem_structure.get("stanzas") or [],
            key=lambda s: int(s["stanza_number"]),
        )
        stanza_results = state.get("stanza_results") or {}
        evidence_records = state.get("evidence_records") or {}

        findings_by_stanza: dict[int, list[dict[str, Any]]] = {}
        failed_stanzas: list[int] = []
        verified_stanza_payloads: list[dict[str, Any]] = []

        for exp_stanza in stanzas_meta:
            stanza_num = int(exp_stanza["stanza_number"])
            schema_obj, findings = _verify_single_stanza(
                expected_stanza=exp_stanza,
                stanza_result=stanza_results.get(stanza_num),
                allowed_evidence=evidence_records,
            )
            if findings or schema_obj is None:
                findings_by_stanza[stanza_num] = findings
                failed_stanzas.append(stanza_num)
            else:
                verified_stanza_payloads.append(schema_obj.model_dump(by_alias=True))

        passed = len(failed_stanzas) == 0 and len(verified_stanza_payloads) == len(stanzas_meta)
        return {
            "verification_findings": findings_by_stanza,
            "failed_stanza_numbers": failed_stanzas,
            "verification_passed": passed,
            "validated_stanzas": verified_stanza_payloads if passed else [],
            "workflow_status": "validating_output" if passed else "verifying",
        }
