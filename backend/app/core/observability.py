from contextlib import contextmanager, nullcontext
from typing import Any, Iterator

import langsmith

from app.core.config import Settings

_SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "service_role",
    "db_url",
    "dsn",
    "cookie",
)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in _SENSITIVE_KEY_FRAGMENTS)


def scrub_sensitive_metadata(data: dict[str, Any] | None) -> dict[str, Any]:
    """Return a copy of metadata with any credential-bearing keys redacted."""
    if not data:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        if _is_sensitive_key(str(key)):
            cleaned[key] = "[REDACTED]"
        elif isinstance(value, dict):
            cleaned[key] = scrub_sensitive_metadata(value)
        elif isinstance(value, list):
            cleaned[key] = [
                scrub_sensitive_metadata(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


def build_langsmith_client(settings: Settings) -> langsmith.Client | None:
    """Create a LangSmith Client only when tracing is enabled and configured."""
    if not settings.langsmith_enabled:
        return None
    return langsmith.Client(
        api_key=settings.effective_langsmith_api_key,
        api_url=settings.langsmith_endpoint,
    )


def build_runnable_config(
    *,
    settings: Settings,
    user_id: str,
    poem_id: str,
    analysis_version_id: str,
    thread_id: str,
    workflow_type: str = "poem_analysis",
    run_name: str = "literary_analysis_workflow",
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a LangGraph RunnableConfig with scrubbed metadata and concurrency cap."""
    metadata = scrub_sensitive_metadata(
        {
            "user_id": user_id,
            "poem_id": poem_id,
            "analysis_version_id": analysis_version_id,
            "workflow_type": workflow_type,
            "model_name": settings.gemini_model,
            **(extra_metadata or {}),
        }
    )
    return {
        "configurable": {
            "thread_id": thread_id,
        },
        "max_concurrency": settings.analysis_max_concurrency,
        "run_name": run_name,
        "tags": [workflow_type, settings.app_env, f"model:{settings.gemini_model}"],
        "metadata": metadata,
    }


@contextmanager
def langsmith_tracing_scope(
    *,
    settings: Settings,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> Iterator[None]:
    """Activate scoped LangSmith tracing when enabled, or explicitly disable when off."""
    safe_metadata = scrub_sensitive_metadata(metadata)
    if not settings.langsmith_enabled:
        with langsmith.tracing_context(enabled=False):
            yield
        return

    client = build_langsmith_client(settings)
    with langsmith.tracing_context(
        enabled=True,
        project_name=settings.effective_langsmith_project,
        tags=tags or [],
        metadata=safe_metadata,
        client=client,
    ):
        yield


def trace_span(
    name: str,
    *,
    settings: Settings,
    run_type: str = "chain",
    inputs: dict[str, Any] | None = None,
    metadata: dict[str, Any] | None = None,
    tags: list[str] | None = None,
):
    """Return a LangSmith trace context manager when enabled, else a no-op context."""
    if not settings.langsmith_enabled:
        return nullcontext()
    client = build_langsmith_client(settings)
    return langsmith.trace(
        name,
        run_type=run_type,  # type: ignore[arg-type]
        inputs=scrub_sensitive_metadata(inputs),
        metadata=scrub_sensitive_metadata(metadata),
        tags=tags,
        project_name=settings.effective_langsmith_project,
        client=client,
    )
