from contextlib import asynccontextmanager
import threading
from typing import Any, AsyncIterator, Sequence
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse
from uuid import UUID

import anyio
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
import psycopg
from psycopg.rows import dict_row

from app.core.config import Settings
from app.db.repositories import OwnershipViolationError


class CheckpointConfigurationError(RuntimeError):
    """Raised when persistent PostgreSQL checkpointing is required but unconfigured."""


def make_analysis_thread_id(
    *,
    user_id: str,
    poem_id: UUID | str,
    analysis_version_id: UUID | str,
) -> str:
    """Build a deterministic, user-scoped LangGraph thread_id isolated per analysis version."""
    cleaned_user = user_id.strip()
    if not cleaned_user:
        raise OwnershipViolationError("A verified user_id is required to create a thread_id.")
    return f"analysis:{cleaned_user}:{poem_id}:{analysis_version_id}"


def assert_thread_belongs_to_user(thread_id: str, user_id: str) -> None:
    """Verify that a checkpoint thread_id belongs strictly to the authenticated user."""
    cleaned_user = user_id.strip()
    expected_prefix = f"analysis:{cleaned_user}:"
    if not cleaned_user or not thread_id.startswith(expected_prefix):
        raise OwnershipViolationError(
            "Checkpoint thread does not belong to the authenticated user."
        )


def with_langgraph_search_path(conn_string: str) -> str:
    """Ensure psycopg connection targets the isolated `langgraph` schema first."""
    parsed = urlparse(conn_string)
    query_items = dict(parse_qsl(parsed.query, keep_blank_values=True))
    existing_options = query_items.get("options", "").strip()
    search_opt = "-c search_path=langgraph,public"
    if "search_path" not in existing_options:
        query_items["options"] = (
            f"{existing_options} {search_opt}".strip()
            if existing_options
            else search_opt
        )
    new_query = urlencode(query_items, quote_via=quote)
    return urlunparse(parsed._replace(query=new_query))


class AsyncSafePostgresSaver(PostgresSaver):
    """Thread-safe PostgresSaver exposing async methods compatible with Windows & Linux event loops.

    Executes synchronous psycopg3 queries inside worker threads guarded by a lock so
    it works identically under uvicorn/pytest ProactorEventLoop on Windows and epoll on Linux.
    """

    def __init__(self, conn: psycopg.Connection[dict[str, Any]], **kwargs: Any) -> None:
        super().__init__(conn, **kwargs)
        self._sync_lock = threading.Lock()

    def _locked_setup(self) -> None:
        with self._sync_lock:
            super().setup()

    def _locked_get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        with self._sync_lock:
            return super().get_tuple(config)

    def _locked_list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> list[CheckpointTuple]:
        with self._sync_lock:
            return list(super().list(config, filter=filter, before=before, limit=limit))

    def _locked_put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        with self._sync_lock:
            return super().put(config, checkpoint, metadata, new_versions)

    def _locked_put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        with self._sync_lock:
            super().put_writes(config, writes, task_id, task_path=task_path)

    def _locked_delete_thread(self, thread_id: str) -> None:
        with self._sync_lock:
            super().delete_thread(thread_id)

    async def asetup(self) -> None:
        await anyio.to_thread.run_sync(self._locked_setup)

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await anyio.to_thread.run_sync(self._locked_get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await anyio.to_thread.run_sync(
            lambda: self._locked_list(config, filter=filter, before=before, limit=limit)
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await anyio.to_thread.run_sync(
            self._locked_put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await anyio.to_thread.run_sync(
            lambda: self._locked_put_writes(
                config, writes, task_id, task_path=task_path
            )
        )

    async def adelete_thread(self, thread_id: str) -> None:
        await anyio.to_thread.run_sync(self._locked_delete_thread, thread_id)


@asynccontextmanager
async def open_analysis_checkpointer(
    settings: Settings,
    *,
    allow_in_memory_fallback: bool = False,
    in_memory_saver: MemorySaver | None = None,
) -> AsyncIterator[Any]:
    """Open a LangGraph checkpointer scoped to the `langgraph` PostgreSQL schema.

    When `SUPABASE_DB_URL` is configured, opens an `AsyncSafePostgresSaver` and ensures
    the checkpoint tables are initialized inside the `langgraph` schema (separate from
    final verified literary analysis tables in `public`).
    """
    if settings.postgres_checkpoint_configured:
        assert settings.supabase_db_url is not None
        conn_str = with_langgraph_search_path(settings.supabase_db_url)
        conn = await anyio.to_thread.run_sync(
            lambda: psycopg.Connection.connect(
                conn_str,
                autocommit=True,
                prepare_threshold=0,
                row_factory=dict_row,
            )
        )
        saver = AsyncSafePostgresSaver(conn)
        try:
            await saver.asetup()
            yield saver
        finally:
            await anyio.to_thread.run_sync(conn.close)
        return

    if allow_in_memory_fallback:
        yield in_memory_saver or MemorySaver()
        return

    raise CheckpointConfigurationError(
        "SUPABASE_DB_URL must be configured for persistent LangGraph checkpointing."
    )
