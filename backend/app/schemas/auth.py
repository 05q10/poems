from pydantic import BaseModel, ConfigDict


class AuthenticatedUser(BaseModel):
    """Verified Supabase user identity extracted from Supabase Auth."""

    model_config = ConfigDict(frozen=True)

    id: str
    email: str | None = None
    role: str | None = None
    aud: str | None = None
