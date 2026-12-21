from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
import httpx
import pytest

from app.api.deps import (
    get_admin_supabase_client,
    get_current_user,
    get_user_supabase_client,
)
from app.core.config import Settings, get_settings
from app.main import create_app
from app.schemas.auth import AuthenticatedUser
from app.services.supabase_client import (
    SupabaseAdminClient,
    SupabaseUserClient,
    build_admin_supabase_client,
    build_user_supabase_client,
)


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "test-anon-key",
        "supabase_service_role_key": "super-secret-service-role-key",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _create_test_app(settings: Settings):
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings

    protected_router = APIRouter(prefix="/api/v1/test-protected")

    @protected_router.post("/me")
    async def protected_me(
        payload: dict[str, str] | None = None,
        user_id: str | None = None,
        current_user: AuthenticatedUser = Depends(get_current_user),
        user_client: SupabaseUserClient = Depends(get_user_supabase_client),
    ) -> dict[str, object]:
        return {
            "verified_user_id": current_user.id,
            "email": current_user.email,
            "ignored_query_user_id": user_id,
            "ignored_body_user_id": (payload or {}).get("user_id"),
            "client_is_user_scoped": isinstance(user_client, SupabaseUserClient),
        }

    app.include_router(protected_router)
    return app


def _patch_user_http_client(
    monkeypatch: pytest.MonkeyPatch,
    handler,
) -> None:
    transport = httpx.MockTransport(handler)

    def _mock_create_http_client(self: SupabaseUserClient) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.supabase_url,
            headers={
                "apikey": self.anon_key,
                "Authorization": f"Bearer {self.access_token}",
            },
            timeout=self.timeout_seconds,
            transport=transport,
        )

    monkeypatch.setattr(SupabaseUserClient, "create_http_client", _mock_create_http_client)


def test_missing_authorization_header_returns_401() -> None:
    app = _create_test_app(_make_settings())
    with TestClient(app) as client:
        response = client.post("/api/v1/test-protected/me")

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"
    assert "Missing Authorization header" in response.json()["detail"]


@pytest.mark.parametrize(
    "header_value",
    [
        "Basic dXNlcjpwYXNz",
        "Bearer",
        "Bearer   ",
        "just-a-raw-token",
        "Bearer token-one token-two",
        "Token abc123",
    ],
)
def test_malformed_bearer_token_returns_401(header_value: str) -> None:
    app = _create_test_app(_make_settings())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test-protected/me",
            headers={"Authorization": header_value},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


@pytest.mark.parametrize("upstream_status", [401, 403, 422])
def test_invalid_or_expired_token_rejected_by_supabase_returns_401(
    monkeypatch: pytest.MonkeyPatch,
    upstream_status: int,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/auth/v1/user"
        return httpx.Response(upstream_status, json={"msg": "Invalid JWT"})

    _patch_user_http_client(monkeypatch, handler)
    app = _create_test_app(_make_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test-protected/me",
            headers={"Authorization": "Bearer expired.jwt.token"},
        )

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


def test_supabase_response_missing_user_id_returns_401(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"email": "reader@example.com"})

    _patch_user_http_client(monkeypatch, handler)
    app = _create_test_app(_make_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test-protected/me",
            headers={"Authorization": "Bearer valid.jwt.token"},
        )

    assert response.status_code == 401


def test_successful_authentication_extracts_verified_user_id_and_ignores_client_user_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        assert request.url.path == "/auth/v1/user"
        return httpx.Response(
            200,
            json={
                "id": "user-uuid-verified-123",
                "email": "reader@example.com",
                "role": "authenticated",
                "aud": "authenticated",
            },
        )

    _patch_user_http_client(monkeypatch, handler)
    app = _create_test_app(_make_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test-protected/me?user_id=spoofed-query-id",
            headers={"Authorization": "Bearer valid-user-jwt"},
            json={"user_id": "spoofed-body-id"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["verified_user_id"] == "user-uuid-verified-123"
    assert body["email"] == "reader@example.com"
    assert body["client_is_user_scoped"] is True
    assert captured_headers["apikey"] == "test-anon-key"
    assert captured_headers["authorization"] == "Bearer valid-user-jwt"
    assert "super-secret-service-role-key" not in captured_headers.values()


def test_missing_supabase_configuration_fails_auth_cleanly_while_health_stays_ok() -> None:
    unconfigured_settings = _make_settings(
        supabase_url=None,
        supabase_anon_key=None,
        supabase_service_role_key=None,
    )
    app = _create_test_app(unconfigured_settings)

    with TestClient(app) as client:
        health_response = client.get("/api/v1/health")
        protected_response = client.post(
            "/api/v1/test-protected/me",
            headers={"Authorization": "Bearer some-token"},
        )

    assert health_response.status_code == 200
    assert health_response.json()["integrations"]["supabase_configured"] is False
    assert protected_response.status_code == 503
    assert "not configured" in protected_response.json()["detail"].lower()


def test_user_and_admin_clients_are_strictly_separated_and_secrets_redacted() -> None:
    settings = _make_settings()

    user_client = build_user_supabase_client(settings=settings, access_token="user-jwt-abc")
    admin_client = build_admin_supabase_client(settings=settings)

    assert isinstance(user_client, SupabaseUserClient)
    assert isinstance(admin_client, SupabaseAdminClient)
    assert not hasattr(user_client, "service_role_key")

    user_http = user_client.create_http_client()
    admin_http = admin_client.create_http_client()

    assert user_http.headers["apikey"] == "test-anon-key"
    assert user_http.headers["authorization"] == "Bearer user-jwt-abc"
    assert admin_http.headers["apikey"] == "super-secret-service-role-key"
    assert admin_http.headers["authorization"] == "Bearer super-secret-service-role-key"

    assert "super-secret-service-role-key" not in repr(settings)
    assert "super-secret-service-role-key" not in repr(admin_client)
    assert "super-secret-service-role-key" not in str(admin_client)
    assert "user-jwt-abc" not in repr(user_client)
    assert "test-anon-key" not in repr(user_client)


def test_admin_dependency_rejects_missing_service_role_key_without_leaking_details() -> None:
    settings = _make_settings(supabase_service_role_key=None)
    assert settings.supabase_configured is True
    assert settings.supabase_admin_configured is False

    with pytest.raises(Exception) as exc_info:
        get_admin_supabase_client(settings=settings)

    assert getattr(exc_info.value, "status_code", None) == 503
    assert "not configured" in str(getattr(exc_info.value, "detail", "")).lower()


def test_supabase_upstream_failure_returns_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    _patch_user_http_client(monkeypatch, handler)
    app = _create_test_app(_make_settings(supabase_url="https://example.supabase.co/"))

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/test-protected/me",
            headers={"Authorization": "Bearer valid-user-jwt"},
        )

    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"].lower()

