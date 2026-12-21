from dataclasses import dataclass, field

import httpx

from app.core.config import Settings
from app.schemas.auth import AuthenticatedUser


class SupabaseConfigurationError(RuntimeError):
    """Raised when required Supabase credentials are missing."""


class SupabaseAuthError(Exception):
    """Raised when Supabase Auth rejects a bearer token or returns an invalid user payload."""


class SupabaseServiceUnavailableError(Exception):
    """Raised when Supabase Auth cannot be reached or returns an unexpected server error."""


@dataclass(frozen=True, slots=True)
class SupabaseUserClient:
    """Supabase REST/Auth client scoped strictly to a verified user's bearer token.

    This client holds only the public anon key and the caller's verified JWT,
    ensuring Supabase Row Level Security (RLS) policies apply to all operations.
    """

    supabase_url: str
    anon_key: str = field(repr=False)
    access_token: str = field(repr=False)
    timeout_seconds: float = 10.0
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.supabase_url or not self.anon_key or not self.access_token:
            raise SupabaseConfigurationError(
                "Supabase user client requires URL, anon key, and access token."
            )

    def create_http_client(self) -> httpx.AsyncClient:
        """Create an AsyncClient configured with user-level RLS authorization headers."""
        return httpx.AsyncClient(
            base_url=self.supabase_url,
            headers={
                "apikey": self.anon_key,
                "Authorization": f"Bearer {self.access_token}",
            },
            timeout=self.timeout_seconds,
            transport=self.transport,
        )

    async def get_authenticated_user(self) -> AuthenticatedUser:
        """Verify the bearer token with Supabase Auth (/auth/v1/user) and return user identity."""
        try:
            async with self.create_http_client() as client:
                response = await client.get("/auth/v1/user")
        except httpx.HTTPError as exc:
            raise SupabaseServiceUnavailableError(
                "Unable to reach Supabase Auth service."
            ) from exc

        if response.status_code in (401, 403, 422):
            raise SupabaseAuthError("Invalid or expired authentication token.")

        if response.status_code >= 500:
            raise SupabaseServiceUnavailableError(
                "Supabase Auth service returned an upstream error."
            )

        if response.status_code != 200:
            raise SupabaseAuthError("Authentication token could not be verified.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise SupabaseAuthError("Supabase Auth returned an invalid JSON payload.") from exc

        if not isinstance(payload, dict):
            raise SupabaseAuthError("Supabase Auth returned an unexpected user payload.")

        user_id = payload.get("id")
        if not isinstance(user_id, str) or not user_id.strip():
            raise SupabaseAuthError("Supabase Auth response did not contain a verified user ID.")

        email = payload.get("email")
        role = payload.get("role")
        aud = payload.get("aud")

        return AuthenticatedUser(
            id=user_id.strip(),
            email=email if isinstance(email, str) else None,
            role=role if isinstance(role, str) else None,
            aud=aud if isinstance(aud, str) else None,
        )


@dataclass(frozen=True, slots=True)
class SupabaseAdminClient:
    """Strictly server-side Supabase client authenticated with the service-role key.

    Never expose this client's credentials in API responses, logs, or error messages.
    """

    supabase_url: str
    service_role_key: str = field(repr=False)
    timeout_seconds: float = 10.0
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not self.supabase_url or not self.service_role_key:
            raise SupabaseConfigurationError(
                "Supabase administrative client is not configured."
            )

    def __str__(self) -> str:
        return f"SupabaseAdminClient(supabase_url={self.supabase_url!r}, service_role_key=[REDACTED])"

    def create_http_client(self) -> httpx.AsyncClient:
        """Create an AsyncClient configured with server-side service-role credentials."""
        return httpx.AsyncClient(
            base_url=self.supabase_url,
            headers={
                "apikey": self.service_role_key,
                "Authorization": f"Bearer {self.service_role_key}",
            },
            timeout=self.timeout_seconds,
            transport=self.transport,
        )


def build_user_supabase_client(
    settings: Settings,
    access_token: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SupabaseUserClient:
    """Build a user-scoped Supabase client from application settings and a verified token."""
    if not settings.supabase_configured:
        raise SupabaseConfigurationError("Supabase authentication is not configured.")
    assert settings.supabase_url is not None
    assert settings.supabase_anon_key is not None
    return SupabaseUserClient(
        supabase_url=settings.supabase_url,
        anon_key=settings.supabase_anon_key,
        access_token=access_token,
        timeout_seconds=settings.supabase_timeout_seconds,
        transport=transport,
    )


def build_admin_supabase_client(
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SupabaseAdminClient:
    """Build a server-side administrative Supabase client using the service-role key."""
    if not settings.supabase_admin_configured:
        raise SupabaseConfigurationError(
            "Supabase administrative credentials are not configured."
        )
    assert settings.supabase_url is not None
    assert settings.supabase_service_role_key is not None
    return SupabaseAdminClient(
        supabase_url=settings.supabase_url,
        service_role_key=settings.supabase_service_role_key,
        timeout_seconds=settings.supabase_timeout_seconds,
        transport=transport,
    )
