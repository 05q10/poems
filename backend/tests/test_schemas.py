from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.citation import LiteraryCitationRecord, SourceCitation
from app.schemas.document import DocumentPassageCreate, SourceDocumentCreate
from app.schemas.poem import (
    InterpretationClaimSchema,
    LineExplanationSchema,
    LiteraryDeviceSchema,
    LiteralVsInterpretationSchema,
    PoemCreate,
    PoemMetadataSchema,
    SensoryDetailSchema,
    StanzaDataSchema,
    TextualVariantSchema,
    ThemeDetailSchema,
    VocabularyItemSchema,
)


def test_poem_metadata_and_stanza_serialize_to_frontend_types_ts_keys() -> None:
    doc_id = uuid4()
    passage_id = uuid4()
    citation = SourceCitation(
        document_id=doc_id,
        passage_id=passage_id,
        filename="Theme & Analysis.docx",
        storage_path="user-1/poem-1/doc-1/Theme & Analysis.docx",
        paragraph_index=4,
        passage_text="The speaker stops beside woods owned by a villager.",
        quoted_excerpt="stops beside woods owned by a villager",
        evidence_status="directly_supported",
    )

    metadata = PoemMetadataSchema(
        title="Stopping by Woods on a Snowy Evening",
        author="Robert Frost",
        written_year=1922,
        written_location="Shaftsbury, Vermont",
        published_first="The New Republic (March 1923)",
        collection="New Hampshire (1923)",
        form="Four quatrains",
        meter="Iambic tetrameter",
        rhyme_pattern="AABA BBCB CCDC DDDD",
        canonical_source="Theme & Analysis.docx",
        textual_variants=[
            TextualVariantSchema(
                line=11,
                canonical="The only other sound’s the sweep",
                variants="Contraction vs omitted apostrophe",
            )
        ],
        artistic_continuity_note="Continuity across stanzas.",
    )

    stanza = StanzaDataSchema(
        number=1,
        id="stanza-1",
        heading="A Quiet, Unseen Pause",
        rhyme_scheme="AABA",
        line_range="Lines 1–4",
        image_path="/images/stopping-by-woods/stanzas/stanza-1/scene.png",
        placeholder_caption="Winter dusk.",
        visual_brief_summary="Solitary rider pauses.",
        introduction="Intro",
        paraphrase="Paraphrase",
        lines=[
            LineExplanationSchema(
                line_number=1,
                text="Whose woods these are I think I know.",
                explanation="Familiar rural community.",
                source="Theme & Analysis.docx (¶4)",
                evidence_status="directly_supported",
                citations=[citation],
            )
        ],
        vocabulary=[
            VocabularyItemSchema(
                term="woods",
                definition="A small forest.",
                source="Theme & Analysis.docx (¶4)",
                evidence_status="directly_supported",
                citations=[citation],
            )
        ],
        literary_devices=[
            LiteraryDeviceSchema(
                name="Alliteration",
                evidence="watch his woods",
                effect="Hushed atmosphere.",
                source="Theme & Analysis.docx (¶4)",
                evidence_status="directly_supported",
                citations=[citation],
            )
        ],
        imagery=[
            SensoryDetailSchema(
                sense="Visual",
                quote="fill up with snow",
                note="Gradual accumulation.",
                source="Theme & Analysis.docx (¶4)",
                evidence_status="directly_supported",
                citations=[citation],
            )
        ],
        themes=["Nature’s Allure"],
        theme_details=[
            ThemeDetailSchema(
                theme="Nature’s Allure",
                rationale="Drawn to the quiet woods.",
                source="Theme & Analysis.docx (¶4)",
                evidence_status="inferred_from_sources",
                citations=[citation],
            )
        ],
        literal_vs_interpretation=LiteralVsInterpretationSchema(
            literal_facts=["The speaker stops to watch snowfall."],
            interpretations=[
                InterpretationClaimSchema(
                    claim="Stealing a private pause",
                    note="Steps outside village routine.",
                    source="Theme & Analysis.docx (¶4)",
                    evidence_status="inferred_from_sources",
                    citations=[citation],
                )
            ],
        ),
        atmosphere="Quiet stillness",
        connections="Links to Stanza 2",
        takeaways=["Quiet solitude"],
        suggested_questions=["Why mention the village?"],
    )

    meta_json = metadata.model_dump(by_alias=True)
    stanza_json = stanza.model_dump(by_alias=True)

    assert set(meta_json.keys()) == {
        "title",
        "author",
        "writtenYear",
        "writtenLocation",
        "publishedFirst",
        "collection",
        "form",
        "meter",
        "rhymePattern",
        "canonicalSource",
        "textualVariants",
        "artisticContinuityNote",
    }

    for expected_key in (
        "number",
        "id",
        "heading",
        "rhymeScheme",
        "lineRange",
        "imagePath",
        "placeholderCaption",
        "visualBriefSummary",
        "introduction",
        "paraphrase",
        "lines",
        "vocabulary",
        "literaryDevices",
        "imagery",
        "themes",
        "literalVsInterpretation",
        "atmosphere",
        "connections",
        "takeaways",
        "suggestedQuestions",
    ):
        assert expected_key in stanza_json

    assert stanza_json["lines"][0]["lineNumber"] == 1
    assert stanza_json["lines"][0]["evidenceStatus"] == "directly_supported"
    assert stanza_json["lines"][0]["citations"][0]["filename"] == "Theme & Analysis.docx"
    assert stanza_json["literalVsInterpretation"]["literalFacts"] == [
        "The speaker stops to watch snowfall."
    ]


def test_source_citation_enforces_traceability_for_supported_claims() -> None:
    with pytest.raises(ValidationError):
        SourceCitation(
            evidence_status="directly_supported",
            filename="notes.pdf",
            paragraph_index=None,
            quoted_excerpt="missing paragraph ref",
        )

    not_covered = SourceCitation(evidence_status="not_covered")
    assert not_covered.evidence_status == "not_covered"


def test_create_schemas_forbid_client_supplied_user_id() -> None:
    with pytest.raises(ValidationError):
        PoemCreate(
            slug="the-road-not-taken",
            title="The Road Not Taken",
            author="Robert Frost",
            user_id="spoofed-user",  # type: ignore[call-arg]
        )

    with pytest.raises(ValidationError):
        SourceDocumentCreate(
            poem_id=uuid4(),
            filename="notes.txt",
            file_type="txt",
            mime_type="text/plain",
            size_bytes=120,
            sha256_checksum="a" * 64,
            storage_path="u/p/d/notes.txt",
            user_id="spoofed-user",  # type: ignore[call-arg]
        )


def test_document_passage_validates_offsets() -> None:
    with pytest.raises(ValidationError):
        DocumentPassageCreate(
            poem_id=uuid4(),
            document_id=uuid4(),
            filename="notes.txt",
            paragraph_index=1,
            char_start=50,
            char_end=10,
            passage_text="invalid span",
        )


def test_literary_citation_record_requires_exactly_one_typed_target() -> None:
    now = datetime.now(timezone.utc)
    base = {
        "id": uuid4(),
        "user_id": uuid4(),
        "poem_id": uuid4(),
        "evidence_status": "not_covered",
        "created_at": now,
    }

    with pytest.raises(ValidationError):
        LiteraryCitationRecord(**base)

    with pytest.raises(ValidationError):
        LiteraryCitationRecord(**base, line_id=uuid4(), theme_id=uuid4())

    valid = LiteraryCitationRecord(**base, line_id=uuid4())
    assert valid.line_id is not None

