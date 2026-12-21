"""Development-only helper to create or fetch a test poem for manual API testing.

Usage (from repository root):
    python backend/scripts/create_dev_poem.py --token <SUPABASE_ACCESS_TOKEN>

Safety rules:
- Refuses to execute when APP_ENV == "production".
- Authenticates strictly via the caller's Supabase access token (RLS-enforced).
- Never uses service-role credentials or modifies unrelated data.
"""

import argparse
import asyncio
import os
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, get_settings
from app.db.repositories import RepositoryNotFoundError, UserPoemRepository
from app.schemas.poem import PoemCreate, PoemRecord
from app.services.supabase_client import build_user_supabase_client


async def create_or_get_dev_poem(
    *,
    access_token: str,
    slug: str = "dev-test-poem",
    title: str = "Stopping by Woods on a Snowy Evening (Dev Test)",
    author: str = "Robert Frost",
    settings: Settings | None = None,
) -> PoemRecord:
    resolved_settings = settings or get_settings()
    if resolved_settings.app_env == "production":
        raise RuntimeError(
            "create_dev_poem.py is strictly for development/staging/test and is disabled in production."
        )

    token = access_token.strip()
    if not token:
        raise ValueError("A non-empty Supabase user access token is required.")

    user_client = build_user_supabase_client(
        settings=resolved_settings,
        access_token=token,
    )
    current_user = await user_client.get_authenticated_user()
    poem_repo = UserPoemRepository(current_user=current_user, client=user_client)

    try:
        return await poem_repo.get_poem_by_slug(slug)
    except RepositoryNotFoundError:
        return await poem_repo.create_poem(
            PoemCreate(
                slug=slug,
                title=title,
                author=author,
                summary="Development test poem workspace for manual document ingestion testing.",
            )
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create or retrieve a development test poem under your authenticated Supabase user."
    )
    parser.add_argument(
        "--token",
        default=os.environ.get("DEV_SUPABASE_ACCESS_TOKEN", ""),
        help="Supabase user access token (or set DEV_SUPABASE_ACCESS_TOKEN).",
    )
    parser.add_argument("--slug", default="dev-test-poem")
    parser.add_argument("--title", default="Stopping by Woods on a Snowy Evening (Dev Test)")
    parser.add_argument("--author", default="Robert Frost")
    args = parser.parse_args()

    poem = asyncio.run(
        create_or_get_dev_poem(
            access_token=args.token,
            slug=args.slug,
            title=args.title,
            author=args.author,
        )
    )
    print(f"poem_id={poem.id}")
    print(f"slug={poem.slug}")
    print(f"user_id={poem.user_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
