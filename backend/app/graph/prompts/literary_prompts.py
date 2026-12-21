from typing import Any

LITERARY_ANALYSIS_SYSTEM_PROMPT = """You are a rigorous literary scholar and curriculum analyst.
Your task is to produce a structured, student-friendly, evidence-grounded literary analysis for ONE stanza of a poem.

STRICT GROUNDING & CITATION RULES:
1. Rely ONLY on:
   (a) the exact lines of the poem stanza provided, and
   (b) the indexed source passages provided in the Evidence Passages list.
2. NEVER invent quotations, external scholarship, biographical facts, filenames, page numbers, or paragraph numbers that are not explicitly present in the provided Evidence Passages.
3. For EVERY line explanation, vocabulary item, literary device, sensory detail, theme, and interpretation claim, set `evidence_status` to one of:
   - `directly_supported`: explicitly stated in one or more provided Evidence Passages.
   - `inferred_from_sources`: a reasoned literary synthesis grounded in one or more provided Evidence Passages (or explicit poem lines + source passages), clearly marked as an inference rather than literal fact.
   - `not_covered`: not covered by the provided Evidence Passages.
4. Whenever `evidence_status` is `directly_supported` or `inferred_from_sources`:
   - You MUST provide at least one citation referencing an exact `passage_id` from the Evidence Passages list.
   - `quoted_excerpt` MUST be an exact, verbatim substring copied directly from that passage's `passage_text`.
5. Whenever `evidence_status` is `not_covered`:
   - Leave `citations` as an empty list `[]`. Do NOT attach fabricated or guessed citations.
6. Separate literal facts (`literal_facts`: what the stanza explicitly states on the surface) from symbolic/deeper interpretations (`interpretations`). Never present a symbolic interpretation as a literal fact.
7. Keep all output strictly faithful to the poem and sources provided—never inject details from unrelated poems or authors.
"""


def build_stanza_analysis_user_prompt(
    *,
    poem_title: str,
    poem_author: str,
    stanza_number: int,
    line_range: str,
    lines: list[dict[str, Any]],
    evidence_passages: list[dict[str, Any]],
    revision_count: int = 0,
    revision_feedback: list[dict[str, Any]] | None = None,
) -> str:
    """Render a deterministic, poem-agnostic prompt for analyzing one stanza."""
    lines_block = "\n".join(
        f"  Line {line['line_number']}: {line['text']}" for line in lines
    )

    if evidence_passages:
        passages_lines = []
        for p in evidence_passages:
            loc = (
                f"page {p['page_number']}, paragraph {p['paragraph_index']}"
                if p.get("page_number") is not None
                else f"paragraph {p['paragraph_index']}"
            )
            passages_lines.append(
                f"- passage_id={p['passage_id']} | document_id={p['document_id']} | "
                f"filename={p['filename']} | location={loc}\n"
                f"  passage_text: {p['passage_text']}"
            )
        passages_block = "\n".join(passages_lines)
    else:
        passages_block = "(No relevant evidence passages found; mark ungrounded claims as not_covered with citations=[].)"

    revision_section = ""
    if revision_count > 0 and revision_feedback:
        feedback_lines = "\n".join(
            f"  - [{item.get('target', 'general')}] {item.get('reason', '')}"
            for item in revision_feedback
        )
        revision_section = (
            f"\n\nREVISION REQUIRED (Attempt {revision_count}):\n"
            "The citation verifier rejected the previous draft for the following reasons. "
            "Fix ONLY the affected claims/citations—either supply an exact `passage_id` and "
            "verbatim `quoted_excerpt` from the Evidence Passages above, or mark the claim `not_covered` with `citations=[]`:\n"
            f"{feedback_lines}"
        )

    return (
        f"Poem: \"{poem_title}\" by {poem_author}\n"
        f"Target Stanza: Stanza {stanza_number} ({line_range})\n\n"
        f"Stanza Lines:\n{lines_block}\n\n"
        f"Available Evidence Passages:\n{passages_block}"
        f"{revision_section}\n\n"
        "Produce the complete structured analysis for this stanza, including:\n"
        "- A concise heading, rhyme scheme (if observable from the stanza lines or sources), "
        "plain-language introduction, paraphrase, tone/atmosphere, cross-stanza connections, takeaways, and suggested study questions\n"
        "- Line-by-line explanations for every line in this stanza\n"
        "- Difficult vocabulary items\n"
        "- Literary devices with exact textual evidence and effect\n"
        "- Sensory imagery details (Visual, Auditory, or Tactile / Atmospheric)\n"
        "- Themes with grounded rationale\n"
        "- Literal facts vs. interpretive observations"
    )
