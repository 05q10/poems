from fastapi import HTTPException, status
import httpx

from app.core.config import Settings
from app.schemas.auth import AuthenticatedUser
from app.services.supabase_client import (
    SupabaseAuthError,
    SupabaseConfigurationError,
    SupabaseServiceUnavailableError,
    build_user_supabase_client,
)

_BEARER_HEADERS = {"WWW-Authenticate": "Bearer"}


def extract_bearer_token(authorization_header: str | None) -> str:
    """Parse and validate a Bearer token from an Authorization header."""
    if authorization_header is None or not authorization_header.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header.",
            headers=_BEARER_HEADERS,
        )

    parts = authorization_header.strip().split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format. Expected 'Bearer <token>'.",
            headers=_BEARER_HEADERS,
        )

    token = parts[1].strip()
    if not token or any(ch.isspace() or ord(ch) < 32 for ch in token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed bearer token.",
            headers=_BEARER_HEADERS,
        )

    return token


async def verify_supabase_bearer_token(
    token: str,
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
) -> AuthenticatedUser:
    """Verify a bearer token against Supabase Auth and return the verified user."""
    try:
        user_client = build_user_supabase_client(
            settings=settings,
            access_token=token,
            transport=transport,
        )
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is not configured.",
        ) from exc

    try:
        return await user_client.get_authenticated_user()
    except SupabaseAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers=_BEARER_HEADERS,
        ) from exc
    except SupabaseServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable.",
        ) from exc
