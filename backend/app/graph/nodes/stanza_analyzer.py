import asyncio
from typing import Any, Literal, Protocol

from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Settings
from app.core.observability import trace_span
from app.graph.prompts.literary_prompts import (
    LITERARY_ANALYSIS_SYSTEM_PROMPT,
    build_stanza_analysis_user_prompt,
)
from app.graph.state import StanzaTaskInput
from app.schemas.citation import EvidenceStatus
from app.schemas.poem import SensoryType


class GeminiConfigurationError(RuntimeError):
    """Raised when Gemini API credentials are missing."""


class GeminiAnalysisError(Exception):
    """Raised when Gemini fails or hits rate limits during stanza analysis."""


class MalformedLLMOutputError(Exception):
    """Raised when the model returns empty or schema-invalid structured output."""


class RawCitationRef(BaseModel):
    passage_id: str
    quoted_excerpt: str = ""
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class RawLineAnalysis(BaseModel):
    line_number: int = Field(ge=1)
    text: str
    explanation: str
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawVocabularyAnalysis(BaseModel):
    term: str
    definition: str
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawLiteraryDeviceAnalysis(BaseModel):
    name: str
    evidence: str
    effect: str
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawSensoryDetailAnalysis(BaseModel):
    sense: SensoryType
    quote: str
    note: str
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawThemeAnalysis(BaseModel):
    theme: str
    rationale: str = ""
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawInterpretationAnalysis(BaseModel):
    claim: str
    note: str = ""
    evidence_status: EvidenceStatus
    citations: list[RawCitationRef] = Field(default_factory=list)


class RawStanzaAnalysisOutput(BaseModel):
    """Structured LLM output schema before deterministic citation hydration."""

    heading: str
    rhyme_scheme: str = ""
    introduction: str
    paraphrase: str
    lines: list[RawLineAnalysis] = Field(default_factory=list)
    vocabulary: list[RawVocabularyAnalysis] = Field(default_factory=list)
    literary_devices: list[RawLiteraryDeviceAnalysis] = Field(default_factory=list)
    imagery: list[RawSensoryDetailAnalysis] = Field(default_factory=list)
    themes: list[RawThemeAnalysis] = Field(default_factory=list)
    literal_facts: list[str] = Field(default_factory=list)
    interpretations: list[RawInterpretationAnalysis] = Field(default_factory=list)
    atmosphere: str = ""
    connections: str = ""
    takeaways: list[str] = Field(default_factory=list)
    suggested_questions: list[str] = Field(default_factory=list)


class StanzaAnalyzerLLM(Protocol):
    async def analyze_stanza(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        stanza_number: int,
    ) -> RawStanzaAnalysisOutput: ...


class GeminiStanzaAnalyzerLLM:
    """LangChain Gemini structured-output adapter with bounded retry handling."""

    def __init__(self, settings: Settings) -> None:
        if not settings.gemini_configured:
            raise GeminiConfigurationError(
                "GEMINI_API_KEY must be configured to run literary analysis."
            )
        assert settings.gemini_api_key is not None
        self._settings = settings
        self._model = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            google_api_key=settings.gemini_api_key,
            temperature=0.2,
            timeout=settings.analysis_llm_timeout_seconds,
            max_retries=0,
        ).with_structured_output(RawStanzaAnalysisOutput)

    async def analyze_stanza(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        stanza_number: int,
    ) -> RawStanzaAnalysisOutput:
        messages = [
            ("system", system_prompt),
            ("human", user_prompt),
        ]
        max_attempts = max(1, self._settings.analysis_llm_max_retries + 1)
        last_exc: Exception | None = None

        for attempt in range(max_attempts):
            try:
                raw_result = await self._model.ainvoke(messages)
                if raw_result is None:
                    raise MalformedLLMOutputError(
                        f"Gemini returned empty structured output for stanza {stanza_number}."
                    )
                if isinstance(raw_result, RawStanzaAnalysisOutput):
                    return raw_result
                return RawStanzaAnalysisOutput.model_validate(raw_result)
            except ValidationError as exc:
                raise MalformedLLMOutputError(
                    f"Malformed structured output for stanza {stanza_number}: {exc}"
                ) from exc
            except MalformedLLMOutputError:
                raise
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                is_transient = any(
                    marker in msg
                    for marker in ("429", "rate", "quota", "timeout", "503", "unavailable")
                )
                if is_transient and attempt + 1 < max_attempts:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise GeminiAnalysisError(
                    f"Gemini analysis failed for stanza {stanza_number}: {exc.__class__.__name__}"
                ) from exc

        raise GeminiAnalysisError(
            f"Gemini analysis exhausted retries for stanza {stanza_number}: {last_exc}"
        )


async def analyze_stanza_worker(
    task: StanzaTaskInput,
    *,
    settings: Settings,
    analyzer_llm: StanzaAnalyzerLLM,
) -> dict[str, Any]:
    """Map worker executed per stanza (in parallel or targeted revision)."""
    stanza_num = int(task["stanza_number"])
    revision_count = int(task.get("revision_count", 0))

    with trace_span(
        f"analyze_stanza_{stanza_num}",
        settings=settings,
        run_type="chain",
        metadata={
            "poem_id": task["poem_id"],
            "stanza_number": stanza_num,
            "revision_count": revision_count,
        },
    ):
        user_prompt = build_stanza_analysis_user_prompt(
            poem_title=task["poem_title"],
            poem_author=task["poem_author"],
            stanza_number=stanza_num,
            line_range=task["line_range"],
            lines=task["lines"],
            evidence_passages=task["evidence_passages"],
            revision_count=revision_count,
            revision_feedback=task.get("revision_feedback"),
        )

        try:
            structured = await analyzer_llm.analyze_stanza(
                system_prompt=LITERARY_ANALYSIS_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                stanza_number=stanza_num,
            )
            return {
                "stanza_results": {
                    stanza_num: {
                        "stanza_number": stanza_num,
                        "stanza_slug": task["stanza_slug"],
                        "line_range": task["line_range"],
                        "status": "analyzed",
                        "raw_output": structured.model_dump(),
                        "error": None,
                    }
                }
            }
        except (MalformedLLMOutputError, GeminiAnalysisError, ValidationError, Exception) as exc:
            error_code: Literal["MALFORMED_LLM_OUTPUT", "GEMINI_API_ERROR"] = (
                "MALFORMED_LLM_OUTPUT"
                if isinstance(exc, (MalformedLLMOutputError, ValidationError))
                else "GEMINI_API_ERROR"
            )
            return {
                "stanza_results": {
                    stanza_num: {
                        "stanza_number": stanza_num,
                        "stanza_slug": task["stanza_slug"],
                        "line_range": task["line_range"],
                        "status": "error",
                        "raw_output": None,
                        "error_code": error_code,
                        "error": str(exc)[:400],
                    }
                },
                "errors": [
                    {
                        "code": error_code,
                        "stanza_number": stanza_num,
                        "message": str(exc)[:400],
                    }
                ],
            }
