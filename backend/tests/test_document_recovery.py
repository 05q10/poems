from datetime import datetime, timedelta, timezone
import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.core.config import Settings
from app.db.repositories import (
    OwnershipViolationError,
    RepositoryNotFoundError,
    UserDocumentRepository,
)
from app.schemas.auth import AuthenticatedUser
from app.services.document_parser import extract_document_passages
from app.services.document_recovery import DocumentRecoveryService
from app.services.storage import SupabaseStorageService
from app.services.supabase_client import SupabaseUserClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.create_dev_poem import create_or_get_dev_poem  # noqa: E402


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "test-anon-key",
        "supabase_storage_bucket": "poem-sources",
        "document_recovery_stale_seconds": 300,
    }
    defaults.update(overrides)
    return Settings(**defaults)


class RecoveryMockSupabase:
    def __init__(self, *, user_id: str) -> None:
        self.user_id = user_id
        self.documents: dict[str, dict] = {}
        self.passages: dict[str, dict] = {}
        self.storage_objects: dict[str, bytes] = {}
        self.insert_calls: list[list[dict]] = []

    def seed_document(
        self,
        *,
        owner_id: str | None = None,
        parse_status: str = "pending",
        updated_at: datetime | None = None,
        content: bytes = b"Stanza 1 line 1.\n\nStanza 2 line 1.",
        store_file: bool = True,
        filename: str = "notes.txt",
        parse_error: str | None = None,
    ) -> dict:
        uid = owner_id or self.user_id
        poem_id = str(uuid4())
        doc_id = str(uuid4())
        storage_path = f"{uid}/{poem_id}/{doc_id}/{filename}"
        ts = (updated_at or datetime.now(timezone.utc)).isoformat()
        row = {
            "id": doc_id,
            "user_id": uid,
            "poem_id": poem_id,
            "filename": filename,
            "file_type": "txt",
            "mime_type": "text/plain",
            "size_bytes": len(content),
            "sha256_checksum": hashlib.sha256(content).hexdigest(),
            "storage_bucket": "poem-sources",
            "storage_path": storage_path,
            "parse_status": parse_status,
            "page_count": None,
            "paragraph_count": None,
            "parse_error": parse_error,
            "parsed_at": None,
            "created_at": ts,
            "updated_at": ts,
        }
        self.documents[doc_id] = row
        if store_file:
            self.storage_objects[storage_path] = content
        return row

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        params = request.url.params

        if path.startswith("/storage/v1/object/poem-sources/"):
            obj_path = path[len("/storage/v1/object/poem-sources/") :]
            if request.method == "GET":
                if not obj_path.startswith(f"{self.user_id}/"):
                    return httpx.Response(403, json={"message": "Forbidden"})
                if obj_path not in self.storage_objects:
                    return httpx.Response(404, json={"message": "Object not found"})
                return httpx.Response(200, content=self.storage_objects[obj_path])

        if path == "/rest/v1/source_documents":
            eq_user = params.get("user_id", "").removeprefix("eq.")
            if request.method == "GET":
                eq_id = params.get("id", "").removeprefix("eq.")
                or_param = params.get("or", "")
                rows = [
                    r
                    for r in self.documents.values()
                    if r["user_id"] == eq_user
                    and (not eq_id or r["id"] == eq_id)
                ]
                if or_param:
                    # Filter stale pending/parsing OR failed
                    filtered = []
                    for r in rows:
                        if r["parse_status"] == "failed" and "parse_status.eq.failed" in or_param:
                            filtered.append(r)
                        elif r["parse_status"] in ("pending", "parsing"):
                            # Extract cutoff timestamp from updated_at.lt.<iso>
                            marker = "updated_at.lt."
                            if marker in or_param:
                                cutoff_str = or_param.split(marker, 1)[1].split(")", 1)[0]
                                if datetime.fromisoformat(r["updated_at"]) < datetime.fromisoformat(cutoff_str):
                                    filtered.append(r)
                    rows = filtered
                return httpx.Response(200, json=rows)

            if request.method == "PATCH":
                eq_id = params.get("id", "").removeprefix("eq.")
                updates = json.loads(request.content.decode("utf-8"))
                row = self.documents.get(eq_id)
                if not row or row["user_id"] != eq_user:
                    return httpx.Response(200, json=[])
                row.update(updates)
                row["updated_at"] = datetime.now(timezone.utc).isoformat()
                return httpx.Response(200, json=[row])

        if path == "/rest/v1/document_passages":
            eq_user = params.get("user_id", "").removeprefix("eq.")
            if request.method == "GET":
                eq_doc = params.get("document_id", "").removeprefix("eq.")
                rows = [
                    r
                    for r in self.passages.values()
                    if r["user_id"] == eq_user and r["document_id"] == eq_doc
                ]
                rows.sort(key=lambda r: (r["page_number"] or 0, r["paragraph_index"]))
                return httpx.Response(200, json=rows)

            if request.method == "POST":
                items = json.loads(request.content.decode("utf-8"))
                self.insert_calls.append(items)
                prefer = request.headers.get("prefer", "")
                created = []
                now = datetime.now(timezone.utc).isoformat()
                for item in items:
                    pid = item["id"]
                    if pid in self.passages and "ignore-duplicates" in prefer:
                        continue
                    row = {"created_at": now, **item}
                    self.passages[pid] = row
                    created.append(row)
                return httpx.Response(201, json=created)

        return httpx.Response(404, json={"message": "Not found"})


def _build_recovery(user_id: str, mock: RecoveryMockSupabase) -> DocumentRecoveryService:
    user = AuthenticatedUser(id=user_id, email="user@example.com", role="authenticated")
    client = SupabaseUserClient(
        supabase_url="https://example.supabase.co",
        anon_key="test-anon-key",
        access_token="user-jwt",
        transport=httpx.MockTransport(mock.handler),
    )
    settings = _make_settings()
    return DocumentRecoveryService(
        current_user=user,
        settings=settings,
        doc_repo=UserDocumentRepository(current_user=user, client=client),
        storage_service=SupabaseStorageService(client=client, bucket="poem-sources"),
    )


@pytest.mark.asyncio
async def test_recover_stale_pending_document_extracts_passages_and_marks_parsed() -> None:
    user_id = str(uuid4())
    mock = RecoveryMockSupabase(user_id=user_id)
    now = datetime.now(timezone.utc)
    doc = mock.seed_document(
        parse_status="pending",
        updated_at=now - timedelta(minutes=15),
        content=b"First passage.\n\nSecond passage.",
    )
    recovery = _build_recovery(user_id, mock)

    batch = await recovery.recover_incomplete_documents(now=now)
    assert batch.scanned_count == 1
    assert batch.recovered_count == 1
    assert batch.items[0].status == "recovered"
    assert batch.items[0].passages_inserted == 2
    assert mock.documents[doc["id"]]["parse_status"] == "parsed"
    assert mock.documents[doc["id"]]["paragraph_count"] == 2
    assert len(mock.passages) == 2


@pytest.mark.asyncio
async def test_recovery_skips_fresh_pending_and_already_parsed_documents() -> None:
    user_id = str(uuid4())
    mock = RecoveryMockSupabase(user_id=user_id)
    now = datetime.now(timezone.utc)
    fresh_doc = mock.seed_document(parse_status="pending", updated_at=now - timedelta(seconds=30))
    parsed_doc = mock.seed_document(parse_status="parsed", updated_at=now - timedelta(hours=1))
    recovery = _build_recovery(user_id, mock)

    fresh_res = await recovery.recover_document(fresh_doc["id"])
    parsed_res = await recovery.recover_document(parsed_doc["id"])

    assert fresh_res.status == "skipped_not_stale"
    assert parsed_res.status == "skipped_already_parsed"
    assert mock.insert_calls == []


@pytest.mark.asyncio
async def test_retry_failed_document_prevents_duplicate_passages_and_preserves_deterministic_ids() -> None:
    user_id = str(uuid4())
    mock = RecoveryMockSupabase(user_id=user_id)
    content = b"First passage.\n\nSecond passage."
    doc = mock.seed_document(
        parse_status="failed",
        content=content,
        parse_error="Simulated status update failure",
    )

    # Seed passage 1 already in DB using deterministic uuid5
    extraction = extract_document_passages(
        filename=doc["filename"],
        mime_type=doc["mime_type"],
        data=content,
        max_upload_size_bytes=1024 * 1024,
    )
    first_passage = extraction.passages[0]
    first_id = str(first_passage.deterministic_uuid(uuid4() if False else __import__("uuid").UUID(doc["id"])))
    mock.passages[first_id] = {
        "id": first_id,
        "user_id": user_id,
        "poem_id": doc["poem_id"],
        "document_id": doc["id"],
        "filename": doc["filename"],
        "page_number": first_passage.page_number,
        "paragraph_index": first_passage.paragraph_index,
        "line_start": first_passage.line_start,
        "line_end": first_passage.line_end,
        "char_start": first_passage.char_start,
        "char_end": first_passage.char_end,
        "section_heading": first_passage.section_heading,
        "passage_text": first_passage.passage_text,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    recovery = _build_recovery(user_id, mock)
    res = await recovery.recover_document(doc["id"])

    assert res.status == "recovered"
    assert res.passages_inserted == 1  # Only missing passage 2 inserted
    assert res.total_passages == 2
    assert len(mock.passages) == 2
    assert mock.documents[doc["id"]]["parse_status"] == "parsed"
    assert mock.documents[doc["id"]]["parse_error"] is None

    # Running again when already parsed performs zero writes
    res2 = await recovery.recover_document(doc["id"])
    assert res2.status == "skipped_already_parsed"
    assert len(mock.passages) == 2


@pytest.mark.asyncio
async def test_recovery_records_meaningful_failure_and_enforces_user_ownership() -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())
    mock = RecoveryMockSupabase(user_id=user_a)

    # 1. Missing storage object records failure message
    missing_file_doc = mock.seed_document(parse_status="failed", store_file=False)
    # 2. Checksum mismatch records failure message
    tampered_doc = mock.seed_document(parse_status="failed", content=b"Original bytes.")
    mock.storage_objects[tampered_doc["storage_path"]] = b"Tampered bytes!"
    # 3. Document owned by user_b is inaccessible to user_a
    other_user_doc = mock.seed_document(owner_id=user_b, parse_status="failed")

    recovery_a = _build_recovery(user_a, mock)

    r1 = await recovery_a.recover_document(missing_file_doc["id"])
    assert r1.status == "failed"
    assert "not found" in (r1.error or "").lower()
    assert mock.documents[missing_file_doc["id"]]["parse_error"] == r1.error

    r2 = await recovery_a.recover_document(tampered_doc["id"])
    assert r2.status == "failed"
    assert "checksum mismatch" in (r2.error or "").lower()

    with pytest.raises(RepositoryNotFoundError):
        await recovery_a.recover_document(other_user_doc["id"])


@pytest.mark.asyncio
async def test_dev_poem_helper_refuses_production_and_creates_in_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prod_settings = _make_settings(app_env="production")
    with pytest.raises(RuntimeError, match="disabled in production"):
        await create_or_get_dev_poem(access_token="tok", settings=prod_settings)

    user_id = str(uuid4())
    poem_id = str(uuid4())
    now = datetime.now(timezone.utc).isoformat()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/auth/v1/user":
            return httpx.Response(200, json={"id": user_id, "role": "authenticated"})
        if request.url.path == "/rest/v1/poems" and request.method == "GET":
            return httpx.Response(200, json=[])
        if request.url.path == "/rest/v1/poems" and request.method == "POST":
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                201,
                json=[
                    {
                        "id": poem_id,
                        "created_at": now,
                        "updated_at": now,
                        "status": "draft",
                        **body,
                    }
                ],
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        SupabaseUserClient,
        "create_http_client",
        lambda self: httpx.AsyncClient(
            base_url=self.supabase_url,
            headers={"apikey": self.anon_key, "Authorization": f"Bearer {self.access_token}"},
            timeout=self.timeout_seconds,
            transport=transport,
        ),
    )

    dev_settings = _make_settings(app_env="development")
    poem = await create_or_get_dev_poem(access_token="dev-tok", settings=dev_settings)
    assert str(poem.id) == poem_id
    assert str(poem.user_id) == user_id
