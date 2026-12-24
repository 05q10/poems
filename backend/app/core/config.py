import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, field_validator

BACKEND_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = BACKEND_DIR / ".env"
DEFAULT_LOCAL_ENV_FILE = BACKEND_DIR / ".env.local"

_UNSET = object()


class Settings(BaseModel):
    """Application configuration loaded from backend/.env, backend/.env.local, and env vars."""

    model_config = ConfigDict(extra="ignore")

    # Application
    app_name: str = "Poems Literary Backend"
    app_version: str = "0.1.0"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8001, ge=1, le=65535)
    api_v1_prefix: str = "/api/v1"

    # CORS
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    cors_allow_credentials: bool = True
    cors_allow_methods: list[str] = Field(
        default_factory=lambda: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    )
    cors_allow_headers: list[str] = Field(
        default_factory=lambda: ["Authorization", "Content-Type"]
    )

    # Gemini (used in LangChain/LangGraph modules)
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"

    # Literary Analysis LangGraph configuration
    analysis_max_revisions: int = Field(default=2, ge=0, le=5)
    analysis_max_concurrency: int = Field(default=4, ge=1, le=16)
    analysis_passages_per_stanza: int = Field(default=8, ge=1, le=30)
    analysis_llm_timeout_seconds: float = Field(default=60.0, gt=0.0)
    analysis_llm_max_retries: int = Field(default=2, ge=0, le=5)

    # Supabase (used in auth, storage, and repository modules)
    supabase_url: str | None = None
    supabase_anon_key: str | None = Field(default=None, repr=False)
    supabase_service_role_key: str | None = Field(default=None, repr=False)
    supabase_jwt_secret: str | None = Field(default=None, repr=False)
    supabase_db_url: str | None = Field(default=None, repr=False)
    supabase_storage_bucket: str = "poem-sources"
    supabase_timeout_seconds: float = Field(default=10.0, gt=0.0)
    max_upload_size_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_docx_uncompressed_bytes: int = Field(default=50 * 1024 * 1024, gt=0)
    document_recovery_stale_seconds: int = Field(default=300, gt=0)
    document_recovery_batch_limit: int = Field(default=50, ge=1, le=200)

    # LangSmith (supports both LANGSMITH_* and LANGCHAIN_* conventions)
    langsmith_tracing: bool = False
    langsmith_api_key: str | None = Field(default=None, repr=False)
    langsmith_project: str = "poems-literary-backend"
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langchain_tracing_v2: bool = False
    langchain_api_key: str | None = Field(default=None, repr=False)
    langchain_project: str | None = None

    def __init__(
        self,
        _env_file: Path | str | None | object = _UNSET,
        **data: Any,
    ) -> None:
        merged: dict[str, Any] = {}

        if _env_file is _UNSET:
            env_files: list[Path] = [DEFAULT_ENV_FILE, DEFAULT_LOCAL_ENV_FILE]
        elif _env_file is None:
            env_files = []
        else:
            env_files = [Path(_env_file)]

        for resolved in env_files:
            if resolved.is_file():
                raw_env = dotenv_values(resolved)
                for key, val in raw_env.items():
                    if val is not None:
                        merged[key.lower()] = val

        for field_name in type(self).model_fields:
            env_key = field_name.upper()
            if env_key in os.environ:
                merged[field_name] = os.environ[env_key]

        merged.update(data)
        super().__init__(**merged)

    @field_validator(
        "gemini_api_key",
        "supabase_url",
        "supabase_anon_key",
        "supabase_service_role_key",
        "supabase_jwt_secret",
        "supabase_db_url",
        "langsmith_api_key",
        "langchain_api_key",
        "langchain_project",
        mode="before",
    )
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("cors_origins", "cors_allow_methods", "cors_allow_headers", mode="before")
    @classmethod
    def _parse_str_list(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("Expected a comma-separated string or list of strings.")

    @field_validator("gemini_model")
    @classmethod
    def _validate_gemini_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("GEMINI_MODEL must not be empty.")
        if "=" in cleaned:
            raise ValueError(
                "GEMINI_MODEL must contain only the model identifier, not a 'KEY=VALUE' assignment."
            )
        return cleaned

    @field_validator("supabase_url")
    @classmethod
    def _normalize_supabase_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().rstrip("/")
        if not cleaned:
            return None
        if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
            raise ValueError("SUPABASE_URL must start with http:// or https://.")
        return cleaned

    @field_validator("api_v1_prefix")
    @classmethod
    def _normalize_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            return "/api/v1"
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned.rstrip("/") or "/api/v1"

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and self.gemini_api_key.strip())

    @property
    def supabase_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_url.strip()
            and self.supabase_anon_key
            and self.supabase_anon_key.strip()
        )

    @property
    def supabase_admin_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_url.strip()
            and self.supabase_service_role_key
            and self.supabase_service_role_key.strip()
        )

    @property
    def effective_langsmith_api_key(self) -> str | None:
        return self.langsmith_api_key or self.langchain_api_key

    @property
    def effective_langsmith_project(self) -> str:
        return self.langchain_project or self.langsmith_project

    @property
    def langsmith_enabled(self) -> bool:
        return bool(
            (self.langsmith_tracing or self.langchain_tracing_v2)
            and self.effective_langsmith_api_key
            and self.effective_langsmith_api_key.strip()
        )

    @property
    def postgres_checkpoint_configured(self) -> bool:
        return bool(self.supabase_db_url and self.supabase_db_url.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
