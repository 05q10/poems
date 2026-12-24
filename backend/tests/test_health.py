from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app


def test_health_endpoint_returns_ok() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        cors_origins=["http://localhost:3000"],
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == settings.app_name
    assert payload["version"] == settings.app_version
    assert payload["environment"] == "test"
    assert "timestamp" in payload
    assert payload["integrations"] == {
        "gemini_configured": False,
        "supabase_configured": False,
        "langsmith_enabled": False,
    }


def test_cors_allows_configured_origin_and_blocks_unknown_origin() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        cors_origins=["http://localhost:3000"],
    )
    app = create_app(settings)

    with TestClient(app) as client:
        allowed_preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        blocked_preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert allowed_preflight.status_code == 200
    assert allowed_preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert blocked_preflight.headers.get("access-control-allow-origin") is None


def test_settings_loads_env_file_and_parses_cors_origins(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=staging",
                "DEBUG=true",
                "API_V1_PREFIX=api/v1/",
                "CORS_ORIGINS=http://localhost:3000, https://poems.example.com",
                "GEMINI_API_KEY=test-gemini-key",
                "SUPABASE_URL=https://example.supabase.co",
                "SUPABASE_ANON_KEY=test-anon-key",
                "LANGSMITH_TRACING=true",
                "LANGSMITH_API_KEY=test-ls-key",
            ]
        ),
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.app_env == "staging"
    assert settings.debug is True
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.cors_origins == ["http://localhost:3000", "https://poems.example.com"]
    assert settings.gemini_configured is True
    assert settings.supabase_configured is True
    assert settings.langsmith_enabled is True


def test_environment_variables_override_env_file(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env.override"
    env_file.write_text("APP_ENV=development\nGEMINI_API_KEY=\n", encoding="utf-8")

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GEMINI_API_KEY", "env-override-key")

    settings = Settings(_env_file=env_file)

    assert settings.app_env == "production"
    assert settings.gemini_configured is True
    assert settings.gemini_api_key == "env-override-key"


def test_default_server_port_is_8001_and_supports_env_local_override(
    tmp_path: Path, monkeypatch
) -> None:
    default_settings = Settings(_env_file=None)
    assert default_settings.api_host == "127.0.0.1"
    assert default_settings.api_port == 8001

    fake_backend = tmp_path / "backend"
    fake_backend.mkdir()
    (fake_backend / ".env").write_text("APP_ENV=development\nAPI_PORT=8001\n", encoding="utf-8")
    (fake_backend / ".env.local").write_text("APP_ENV=staging\n", encoding="utf-8")

    monkeypatch.setattr("app.core.config.DEFAULT_ENV_FILE", fake_backend / ".env")
    monkeypatch.setattr("app.core.config.DEFAULT_LOCAL_ENV_FILE", fake_backend / ".env.local")

    loaded = Settings()
    assert loaded.api_host == "127.0.0.1"
    assert loaded.api_port == 8001
    assert loaded.app_env == "staging"


def test_gemini_model_validation_and_env_resolution(tmp_path: Path, monkeypatch) -> None:
    import pytest
    from pydantic import ValidationError

    default_settings = Settings(_env_file=None)
    assert default_settings.gemini_model == "gemini-3.5-flash-lite"

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    live_settings = Settings()
    assert live_settings.gemini_model == "gemini-3.5-flash-lite"
    assert "=" not in live_settings.gemini_model

    bad_env = tmp_path / ".env.bad_model"
    bad_env.write_text("GEMINI_MODEL=GEMINI_MODEL=gemini-4-neon\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="GEMINI_MODEL must contain only the model identifier"):
        Settings(_env_file=bad_env)

    empty_env = tmp_path / ".env.empty_model"
    empty_env.write_text("GEMINI_MODEL=   \n", encoding="utf-8")
    with pytest.raises(ValidationError, match="GEMINI_MODEL must not be empty"):
        Settings(_env_file=empty_env)



