from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.citation import EvidenceStatus, SourceCitation

PoemStatus = Literal["draft", "ingesting", "analyzing", "ready", "failed"]
AnalysisVersionStatus = Literal["pending", "running", "completed", "failed", "superseded"]
WorkflowType = Literal["document_parse", "poem_analysis", "visual_planning", "image_generation"]
WorkflowStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
SensoryType = Literal["Visual", "Auditory", "Tactile / Atmospheric"]
InterpretationKind = Literal["literal_fact", "interpretation"]
ScenePlanStatus = Literal["planned", "generating", "ready", "failed"]
AssetKind = Literal["scene_2d", "depth_map", "splat_3d"]
AssetGenerationStatus = Literal["queued", "generating", "ready", "failed"]


# ---------------------------------------------------------------------------
# Frontend-aligned literary output models (mirrors content/types.ts)
# ---------------------------------------------------------------------------


class TextualVariantSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    line: int = Field(ge=1)
    canonical: str
    variants: str


class PoemMetadataSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    title: str
    author: str
    written_year: int | None = Field(default=None, alias="writtenYear")
    written_location: str = Field(default="", alias="writtenLocation")
    published_first: str = Field(default="", alias="publishedFirst")
    collection: str = ""
    form: str = ""
    meter: str = ""
    rhyme_pattern: str = Field(default="", alias="rhymePattern")
    canonical_source: str = Field(default="", alias="canonicalSource")
    textual_variants: list[TextualVariantSchema] = Field(
        default_factory=list, alias="textualVariants"
    )
    artistic_continuity_note: str = Field(default="", alias="artisticContinuityNote")


class LineExplanationSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    line_number: int = Field(ge=1, alias="lineNumber")
    text: str
    explanation: str
    source: str
    evidence_status: EvidenceStatus = Field(
        default="directly_supported", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class VocabularyItemSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    term: str
    definition: str
    source: str
    evidence_status: EvidenceStatus = Field(
        default="directly_supported", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class LiteraryDeviceSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str
    evidence: str
    effect: str
    source: str
    evidence_status: EvidenceStatus = Field(
        default="directly_supported", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class SensoryDetailSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    sense: SensoryType
    quote: str
    note: str
    source: str
    evidence_status: EvidenceStatus = Field(
        default="directly_supported", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class InterpretationClaimSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    claim: str
    note: str
    source: str
    evidence_status: EvidenceStatus = Field(
        default="inferred_from_sources", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class LiteralVsInterpretationSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    literal_facts: list[str] = Field(default_factory=list, alias="literalFacts")
    interpretations: list[InterpretationClaimSchema] = Field(default_factory=list)


class ThemeDetailSchema(BaseModel):
    """Additive traceable theme record alongside StanzaData.themes: string[]."""

    model_config = ConfigDict(populate_by_name=True)

    theme: str
    rationale: str = ""
    source: str = ""
    evidence_status: EvidenceStatus = Field(
        default="inferred_from_sources", alias="evidenceStatus"
    )
    citations: list[SourceCitation] = Field(default_factory=list)


class StanzaDataSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    number: int = Field(ge=1)
    id: str
    heading: str
    rhyme_scheme: str = Field(default="", alias="rhymeScheme")
    line_range: str = Field(default="", alias="lineRange")
    image_path: str = Field(default="", alias="imagePath")
    placeholder_caption: str = Field(default="", alias="placeholderCaption")
    visual_brief_summary: str = Field(default="", alias="visualBriefSummary")
    introduction: str = ""
    paraphrase: str = ""
    lines: list[LineExplanationSchema] = Field(default_factory=list)
    vocabulary: list[VocabularyItemSchema] = Field(default_factory=list)
    literary_devices: list[LiteraryDeviceSchema] = Field(
        default_factory=list, alias="literaryDevices"
    )
    imagery: list[SensoryDetailSchema] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    theme_details: list[ThemeDetailSchema] = Field(
        default_factory=list, alias="themeDetails"
    )
    literal_vs_interpretation: LiteralVsInterpretationSchema = Field(
        default_factory=LiteralVsInterpretationSchema,
        alias="literalVsInterpretation",
    )
    atmosphere: str = ""
    connections: str = ""
    takeaways: list[str] = Field(default_factory=list)
    suggested_questions: list[str] = Field(
        default_factory=list, alias="suggestedQuestions"
    )


class PoemEntryResponse(BaseModel):
    """Frontend-compatible payload aligned with PoemEntry in content/types.ts."""

    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    slug: str
    route_path: str = Field(alias="routePath")
    manifest_url: str | None = Field(default=None, alias="manifestUrl")
    opening_lines: list[str] = Field(default_factory=list, alias="openingLines")
    summary: str = ""
    metadata: PoemMetadataSchema
    stanzas: list[StanzaDataSchema] = Field(default_factory=list)


class AnalyzePoemRequest(BaseModel):
    """Request payload for starting a grounded literary analysis workflow."""

    model_config = ConfigDict(extra="forbid")

    poem_text: str | None = None
    stanzas: list[str] | None = None
    max_revisions: int | None = Field(default=None, ge=0, le=5)
    max_concurrency: int | None = Field(default=None, ge=1, le=16)


class AnalyzeStartResponse(BaseModel):
    """Response returned when an analysis or resume job is queued."""

    poem_id: UUID
    analysis_version_id: UUID
    run_id: UUID
    thread_id: str
    status: WorkflowStatus
    workflow_status: str


class AnalysisStatusResponse(BaseModel):
    """Status summary for a poem's latest analysis workflow without exposing checkpoints."""

    poem_id: UUID
    poem_status: PoemStatus
    active_analysis_version_id: UUID | None = None
    latest_run: "WorkflowRunRecord | None" = None
    latest_version: "AnalysisVersionRecord | None" = None
    workflow_status: str | None = None
    verification_summary: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Persistence & workflow models (no client-supplied user_id allowed)
# ---------------------------------------------------------------------------


class PoemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=255)
    author: str = Field(min_length=1, max_length=255)
    written_year: int | None = None
    written_location: str | None = None
    published_first: str | None = None
    collection: str | None = None
    form: str | None = None
    meter: str | None = None
    rhyme_pattern: str | None = None
    canonical_source: str | None = None
    opening_lines: list[str] = Field(default_factory=list)
    summary: str = ""
    textual_variants: list[TextualVariantSchema] = Field(default_factory=list)
    artistic_continuity_note: str = ""
    manifest_url: str | None = None


class PoemRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    slug: str
    title: str
    author: str
    written_year: int | None = None
    written_location: str | None = None
    published_first: str | None = None
    collection: str | None = None
    form: str | None = None
    meter: str | None = None
    rhyme_pattern: str | None = None
    canonical_source: str | None = None
    opening_lines: list[str] = Field(default_factory=list)
    summary: str = ""
    textual_variants: list[dict[str, Any]] = Field(default_factory=list)
    artistic_continuity_note: str = ""
    manifest_url: str | None = None
    active_analysis_version_id: UUID | None = None
    status: PoemStatus = "draft"
    created_at: datetime
    updated_at: datetime


class AnalysisVersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    version_number: int = Field(ge=1)
    source_snapshot_hash: str | None = None
    model_name: str | None = None
    langgraph_thread_id: str | None = None


class AnalysisVersionRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    version_number: int
    status: AnalysisVersionStatus
    source_snapshot_hash: str | None = None
    model_name: str | None = None
    langgraph_thread_id: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class WorkflowRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    analysis_version_id: UUID | None = None
    workflow_type: WorkflowType
    langgraph_thread_id: str | None = None
    langsmith_run_id: str | None = None
    current_step: str | None = None
    input_summary: dict[str, Any] = Field(default_factory=dict)


class WorkflowRunRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    analysis_version_id: UUID | None = None
    workflow_type: WorkflowType
    status: WorkflowStatus
    langgraph_thread_id: str | None = None
    langsmith_run_id: str | None = None
    current_step: str | None = None
    input_summary: dict[str, Any] = Field(default_factory=dict)
    output_summary: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class VisualBibleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    analysis_version_id: UUID | None = None
    version_number: int = Field(ge=1)
    style_direction: str = ""
    color_palette: list[str] = Field(default_factory=list)
    lighting_notes: str = ""
    recurring_motifs: list[str] = Field(default_factory=list)
    continuity_notes: str = ""
    is_active: bool = False


class VisualBibleRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    analysis_version_id: UUID | None = None
    version_number: int
    style_direction: str = ""
    color_palette: list[str] = Field(default_factory=list)
    lighting_notes: str = ""
    recurring_motifs: list[str] = Field(default_factory=list)
    continuity_notes: str = ""
    is_active: bool = False
    created_at: datetime
    updated_at: datetime


class StanzaScenePlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    visual_bible_id: UUID
    stanza_id: UUID | None = None
    stanza_number: int = Field(ge=1)
    placeholder_caption: str = ""
    visual_brief_summary: str = ""
    image_prompt: str = ""
    negative_prompt: str = ""
    composition_notes: dict[str, Any] = Field(default_factory=dict)


class StanzaScenePlanRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    visual_bible_id: UUID
    stanza_id: UUID | None = None
    stanza_number: int
    placeholder_caption: str = ""
    visual_brief_summary: str = ""
    image_prompt: str = ""
    negative_prompt: str = ""
    composition_notes: dict[str, Any] = Field(default_factory=dict)
    status: ScenePlanStatus
    created_at: datetime
    updated_at: datetime


class GeneratedImageAssetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poem_id: UUID
    scene_plan_id: UUID
    asset_version: int = Field(default=1, ge=1)
    asset_kind: AssetKind = "scene_2d"
    storage_bucket: str | None = None
    storage_path: str | None = None
    public_or_relative_path: str | None = None
    mime_type: str | None = None
    width: int | None = Field(default=None, ge=1)
    height: int | None = Field(default=None, ge=1)
    model_name: str | None = None
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    is_active: bool = False


class GeneratedImageAssetRecord(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    poem_id: UUID
    scene_plan_id: UUID
    asset_version: int
    asset_kind: AssetKind
    generation_status: AssetGenerationStatus
    storage_bucket: str | None = None
    storage_path: str | None = None
    public_or_relative_path: str | None = None
    mime_type: str | None = None
    width: int | None = None
    height: int | None = None
    model_name: str | None = None
    generation_metadata: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    is_active: bool = False
    created_at: datetime
    updated_at: datetime
