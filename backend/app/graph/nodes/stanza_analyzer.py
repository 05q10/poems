import asyncio
import logging
import re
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

logger = logging.getLogger(__name__)

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"AIza[0-9A-Za-z_-]{16,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._-]+"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)([?&](?:key|api_key|token|access_token)=)[^&\s]+"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api_key|apikey|token|password|secret|service_role)\s*[:=]\s*)([^\s,;]+)"), r"\1[REDACTED]"),
    (re.compile(r"(?i)(https?|postgres(?:ql)?)://[^/\s:@]+:[^@\s]+@"), r"\1://[REDACTED]:[REDACTED]@"),
)
_STATUS_CODE_RE = re.compile(r"\b(400|401|403|404|408|422|429|500|502|503|504)\b")


def sanitize_provider_error_message(text: str, *, max_length: int = 300) -> str:
    """Scrub potential API keys, bearer tokens, and database credentials from provider errors."""
    cleaned = str(text or "").strip()
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_length:
        return f"{cleaned[: max_length - 3]}..."
    return cleaned


def _extract_provider_status_code(exc: BaseException) -> int | None:
    for candidate in (exc, getattr(exc, "__cause__", None)):
        if candidate is None:
            continue
        for attr in ("status_code", "code"):
            raw = getattr(candidate, attr, None)
            if isinstance(raw, int) and 100 <= raw <= 599:
                return raw
    match = _STATUS_CODE_RE.search(str(exc))
    if match:
        return int(match.group(1))
    return None


def classify_gemini_exception(exc: BaseException) -> dict[str, Any]:
    """Classify a Gemini/LangChain provider error into safe category, HTTP status, and retryability."""
    exc_type = exc.__class__.__name__
    status_code = _extract_provider_status_code(exc)
    sanitized = sanitize_provider_error_message(str(exc))
    lowered = sanitized.lower()

    if isinstance(exc, GeminiConfigurationError):
        return {
            "exception_type": exc_type,
            "status_code": status_code,
            "error_category": "configuration_error",
            "retryable": False,
            "sanitized_message": sanitized,
        }

    if exc_type in ("GoogleAuthenticationError",) or status_code == 401:
        return {
            "exception_type": exc_type,
            "status_code": status_code or 401,
            "error_category": "authentication_failed",
            "retryable": False,
            "sanitized_message": sanitized,
        }

    if exc_type in ("GooglePermissionDeniedError",) or status_code == 403:
        return {
            "exception_type": exc_type,
            "status_code": status_code or 403,
            "error_category": "permission_denied",
            "retryable": False,
            "sanitized_message": sanitized,
        }

    if exc_type in ("GoogleModelNotFoundError",) or status_code == 404:
        return {
            "exception_type": exc_type,
            "status_code": status_code or 404,
            "error_category": "model_not_found",
            "retryable": False,
            "sanitized_message": sanitized,
        }

    if exc_type in ("GoogleInvalidRequestError",) or status_code in (400, 422):
        return {
            "exception_type": exc_type,
            "status_code": status_code or 400,
            "error_category": "invalid_request",
            "retryable": False,
            "sanitized_message": sanitized,
        }

    if exc_type in ("GoogleRateLimitError",) or status_code == 429 or any(
        marker in lowered for marker in ("429", "rate limit", "resourceexhausted", "quota")
    ):
        return {
            "exception_type": exc_type,
            "status_code": status_code or 429,
            "error_category": "rate_limit",
            "retryable": True,
            "sanitized_message": sanitized,
        }

    if (
        exc_type in ("GoogleTimeoutError", "GoogleConnectionError", "ServerError", "GoogleAPIError")
        or status_code in (408, 500, 502, 503, 504)
        or any(marker in lowered for marker in ("timeout", "timed out", "503", "unavailable"))
    ):
        return {
            "exception_type": exc_type,
            "status_code": status_code,
            "error_category": "transient_provider_error",
            "retryable": True,
            "sanitized_message": sanitized,
        }

    return {
        "exception_type": exc_type,
        "status_code": status_code,
        "error_category": "provider_error",
        "retryable": False,
        "sanitized_message": sanitized,
    }


class GeminiConfigurationError(RuntimeError):
    """Raised when Gemini API credentials are missing."""


class GeminiAnalysisError(Exception):
    """Raised when Gemini fails during stanza analysis, carrying safe classification."""

    def __init__(
        self,
        message: str,
        *,
        error_category: str = "provider_error",
        status_code: int | None = None,
        retryable: bool = False,
        sanitized_message: str = "",
    ) -> None:
        super().__init__(message)
        self.error_category = error_category
        self.status_code = status_code
        self.retryable = retryable
        self.sanitized_message = sanitized_message or message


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


_FIXED_SAMPLING_GEMINI_MODELS = frozenset(
    {
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.7-flash",
        "gemini-3.8-flash",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-4-neon",
    }
)


def _uses_fixed_sampling_model(model_name: str) -> bool:
    normalized = model_name.strip().lower().rsplit("/", 1)[-1]
    normalized = re.sub(r"-\d{3}$", "", normalized)
    return normalized in _FIXED_SAMPLING_GEMINI_MODELS


class GeminiStanzaAnalyzerLLM:
    """LangChain Gemini structured-output adapter with bounded retry handling."""

    def __init__(self, settings: Settings, structured_llm: Any | None = None) -> None:
        self._settings = settings
        self._chat_model: ChatGoogleGenerativeAI | None = None
        if structured_llm is not None:
            self._model = structured_llm
            return
        if not settings.gemini_configured:
            raise GeminiConfigurationError(
                "GEMINI_API_KEY must be configured to run literary analysis."
            )
        assert settings.gemini_api_key is not None
        llm_kwargs: dict[str, Any] = {
            "model": settings.gemini_model,
            "google_api_key": settings.gemini_api_key,
            "timeout": settings.analysis_llm_timeout_seconds,
            "max_retries": 0,
        }
        if not _uses_fixed_sampling_model(settings.gemini_model):
            llm_kwargs["temperature"] = 0.2
        self._chat_model = ChatGoogleGenerativeAI(**llm_kwargs)
        self._model = self._chat_model.with_structured_output(RawStanzaAnalysisOutput)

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
        last_info: dict[str, Any] | None = None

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
                safe_detail = sanitize_provider_error_message(str(exc), max_length=220)
                logger.warning(
                    "Gemini structured output validation failed",
                    extra={
                        "stanza_number": stanza_number,
                        "error_category": "malformed_output",
                    },
                )
                raise MalformedLLMOutputError(
                    f"Malformed structured output for stanza {stanza_number}: {safe_detail}"
                ) from exc
            except MalformedLLMOutputError:
                raise
            except Exception as exc:
                info = classify_gemini_exception(exc)
                last_info = info
                is_transient = bool(info["retryable"])
                status_part = (
                    f", status={info['status_code']}" if info["status_code"] is not None else ""
                )
                if is_transient and attempt + 1 < max_attempts:
                    logger.warning(
                        "Transient Gemini error (stanza=%s, attempt=%s/%s, category=%s%s): %s",
                        stanza_number,
                        attempt + 1,
                        max_attempts,
                        info["error_category"],
                        status_part,
                        info["sanitized_message"],
                    )
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue

                logger.error(
                    "Gemini provider failure (stanza=%s, category=%s%s, retryable=%s, type=%s): %s",
                    stanza_number,
                    info["error_category"],
                    status_part,
                    is_transient,
                    info["exception_type"],
                    info["sanitized_message"],
                )
                detail = info["sanitized_message"] or info["exception_type"]
                raise GeminiAnalysisError(
                    f"Gemini analysis failed for stanza {stanza_number} "
                    f"({info['error_category']}{status_part}): {detail}",
                    error_category=info["error_category"],
                    status_code=info["status_code"],
                    retryable=is_transient,
                    sanitized_message=detail,
                ) from exc

        assert last_info is not None
        status_part = (
            f", status={last_info['status_code']}"
            if last_info["status_code"] is not None
            else ""
        )
        detail = last_info["sanitized_message"] or last_info["exception_type"]
        raise GeminiAnalysisError(
            f"Gemini analysis exhausted retries for stanza {stanza_number} "
            f"({last_info['error_category']}{status_part}): {detail}",
            error_category=last_info["error_category"],
            status_code=last_info["status_code"],
            retryable=True,
            sanitized_message=detail,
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
            if isinstance(exc, GeminiAnalysisError):
                error_category = exc.error_category
                status_code = exc.status_code
                retryable = exc.retryable
                safe_msg = sanitize_provider_error_message(str(exc), max_length=350)
            elif error_code == "MALFORMED_LLM_OUTPUT":
                error_category = "malformed_output"
                status_code = None
                retryable = False
                safe_msg = sanitize_provider_error_message(str(exc), max_length=350)
            else:
                info = classify_gemini_exception(exc)
                error_category = info["error_category"]
                status_code = info["status_code"]
                retryable = bool(info["retryable"])
                safe_msg = sanitize_provider_error_message(
                    f"Gemini analysis failed for stanza {stanza_num} "
                    f"({error_category}): {info['sanitized_message'] or info['exception_type']}",
                    max_length=350,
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
                        "error_category": error_category,
                        "status_code": status_code,
                        "retryable": retryable,
                        "error": safe_msg,
                    }
                },
                "errors": [
                    {
                        "code": error_code,
                        "stanza_number": stanza_num,
                        "error_category": error_category,
                        "status_code": status_code,
                        "retryable": retryable,
                        "message": safe_msg,
                    }
                ],
            }
