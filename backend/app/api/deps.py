from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings
from app.core.security import extract_bearer_token, verify_supabase_bearer_token
from app.schemas.auth import AuthenticatedUser
from app.services.supabase_client import (
    SupabaseAdminClient,
    SupabaseConfigurationError,
    SupabaseUserClient,
    build_admin_supabase_client,
    build_user_supabase_client,
)


def get_bearer_token(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """FastAPI dependency extracting a validated Bearer token from the Authorization header."""
    return extract_bearer_token(authorization)


async def get_current_user(
    token: str = Depends(get_bearer_token),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Verify the Bearer token with Supabase Auth and return the authenticated user."""
    return await verify_supabase_bearer_token(token=token, settings=settings)


def get_user_supabase_client(
    _current_user: AuthenticatedUser = Depends(get_current_user),
    token: str = Depends(get_bearer_token),
    settings: Settings = Depends(get_settings),
) -> SupabaseUserClient:
    """Return a Supabase client scoped to the verified caller's bearer token (RLS-enforced)."""
    try:
        return build_user_supabase_client(settings=settings, access_token=token)
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase authentication is not configured.",
        ) from exc


def get_admin_supabase_client(
    settings: Settings = Depends(get_settings),
) -> SupabaseAdminClient:
    """Return a strictly server-side Supabase client using the service-role key."""
    try:
        return build_admin_supabase_client(settings=settings)
    except SupabaseConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase administrative client is not configured.",
        ) from exc
