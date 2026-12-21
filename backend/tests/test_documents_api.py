from datetime import datetime, timezone
import json
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import fitz
import httpx
import pytest

from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.supabase_client import SupabaseUserClient


def _make_pdf_bytes(text: str = "Page 1 Line 1.\n\nPage 1 Paragraph 2.") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=11)
    return doc.tobytes()


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_env": "test",
        "supabase_url": "https://example.supabase.co",
        "supabase_anon_key": "test-anon-key",
        "supabase_service_role_key": "secret-service-role-key",
        "supabase_storage_bucket": "poem-sources",
        "max_upload_size_bytes": 1024 * 1024,
    }
    defaults.update(overrides)
    return Settings(**defaults)


class InMemorySupabaseBackend:
    """Stateful mock of Supabase Auth, PostgREST, and private Storage enforcing user_id."""

    def __init__(self) -> None:
        self.tokens: dict[str, str] = {}
        self.poems: dict[str, dict] = {}
        self.documents: dict[str, dict] = {}
        self.passages: dict[str, dict] = {}
        self.storage_objects: dict[tuple[str, str], bytes] = {}
        self.bucket_exists: bool = True

        # Optional fault injection hooks
        self.fail_storage_upload: tuple[int, dict] | None = None
        self.fail_storage_delete: tuple[int, dict] | None = None
        self.fail_create_document: bool = False
        self.fail_insert_passages: bool = False
        self.fail_update_status: bool = False

    def register_user(self, token: str, user_id: str) -> None:
        self.tokens[token] = user_id

    def seed_poem(self, user_id: str, poem_id: str | None = None) -> str:
        pid = poem_id or str(uuid4())
        now = datetime.now(timezone.utc).isoformat()
        self.poems[pid] = {
            "id": pid,
            "user_id": user_id,
            "slug": f"poem-{pid[:8]}",
            "title": "Stopping by Woods",
            "author": "Robert Frost",
            "opening_lines": [],
            "summary": "",
            "textual_variants": [],
            "artistic_continuity_note": "",
            "status": "draft",
            "created_at": now,
            "updated_at": now,
        }
        return pid

    def handler(self, request: httpx.Request) -> httpx.Response:
        # Never permit service-role key through user-scoped endpoints
        assert "secret-service-role-key" not in request.headers.values()

        auth_header = request.headers.get("authorization", "")
        token = auth_header.removeprefix("Bearer ").strip()
        user_id = self.tokens.get(token)
        if not user_id:
            return httpx.Response(401, json={"msg": "Invalid token"})

        path = request.url.path

        # 1. Auth endpoint
        if path == "/auth/v1/user":
            return httpx.Response(
                200,
                json={"id": user_id, "email": f"{user_id}@example.com", "role": "authenticated"},
            )

        # 2. Storage endpoint
        if path.startswith("/storage/v1/object/"):
            rest = path[len("/storage/v1/object/") :]
            bucket, _, obj_path = rest.partition("/")
            if not self.bucket_exists:
                return httpx.Response(404, json={"statusCode": "404", "error": "Bucket not found", "message": "Bucket not found"})

            if request.method == "POST":
                if self.fail_storage_upload is not None:
                    code, payload = self.fail_storage_upload
                    return httpx.Response(code, json=payload)
                if not obj_path.startswith(f"{user_id}/"):
                    return httpx.Response(403, json={"message": "RLS denied"})
                if (bucket, obj_path) in self.storage_objects:
                    return httpx.Response(409, json={"message": "Resource already exists"})
                self.storage_objects[(bucket, obj_path)] = request.content
                return httpx.Response(200, json={"Key": f"{bucket}/{obj_path}"})

            if request.method == "DELETE":
                if self.fail_storage_delete is not None:
                    code, payload = self.fail_storage_delete
                    return httpx.Response(code, json=payload)
                if not obj_path.startswith(f"{user_id}/"):
                    return httpx.Response(403, json={"message": "RLS denied"})
                if (bucket, obj_path) not in self.storage_objects:
                    return httpx.Response(404, json={"message": "Object not found"})
                del self.storage_objects[(bucket, obj_path)]
                return httpx.Response(200, json={"message": "Deleted"})

        # 3. PostgREST endpoints
        if path.startswith("/rest/v1/"):
            table = path[len("/rest/v1/") :]
            params = request.url.params

            if table == "poems" and request.method == "GET":
                eq_user = params.get("user_id", "").removeprefix("eq.")
                eq_id = params.get("id", "").removeprefix("eq.")
                rows = [
                    r
                    for r in self.poems.values()
                    if r["user_id"] == user_id
                    and (not eq_user or r["user_id"] == eq_user)
                    and (not eq_id or r["id"] == eq_id)
                ]
                return httpx.Response(200, json=rows)

            if table == "source_documents":
                if request.method == "POST":
                    if self.fail_create_document:
                        return httpx.Response(500, json={"message": "Simulated DB write failure"})
                    body = json.loads(request.content.decode("utf-8"))
                    if body["user_id"] != user_id or body["poem_id"] not in self.poems or self.poems[body["poem_id"]]["user_id"] != user_id:
                        return httpx.Response(403, json={"message": "RLS violation"})
                    now = datetime.now(timezone.utc).isoformat()
                    doc_id = body.get("id") or str(uuid4())
                    row = {
                        "id": doc_id,
                        "user_id": body["user_id"],
                        "poem_id": body["poem_id"],
                        "filename": body["filename"],
                        "file_type": body["file_type"],
                        "mime_type": body["mime_type"],
                        "size_bytes": body["size_bytes"],
                        "sha256_checksum": body["sha256_checksum"],
                        "storage_bucket": body["storage_bucket"],
                        "storage_path": body["storage_path"],
                        "parse_status": "pending",
                        "page_count": None,
                        "paragraph_count": None,
                        "parse_error": None,
                        "parsed_at": None,
                        "created_at": now,
                        "updated_at": now,
                    }
                    self.documents[doc_id] = row
                    return httpx.Response(201, json=[row])

                if request.method == "PATCH":
                    eq_id = params.get("id", "").removeprefix("eq.")
                    eq_user = params.get("user_id", "").removeprefix("eq.")
                    updates = json.loads(request.content.decode("utf-8"))
                    if self.fail_update_status and updates.get("parse_status") == "parsed":
                        return httpx.Response(500, json={"message": "Simulated status update failure"})
                    row = self.documents.get(eq_id)
                    if not row or row["user_id"] != user_id or row["user_id"] != eq_user:
                        return httpx.Response(200, json=[])
                    row.update(updates)
                    row["updated_at"] = datetime.now(timezone.utc).isoformat()
                    return httpx.Response(200, json=[row])

                if request.method == "GET":
                    eq_id = params.get("id", "").removeprefix("eq.")
                    eq_poem = params.get("poem_id", "").removeprefix("eq.")
                    eq_user = params.get("user_id", "").removeprefix("eq.")
                    rows = [
                        r
                        for r in self.documents.values()
                        if r["user_id"] == user_id
                        and (not eq_user or r["user_id"] == eq_user)
                        and (not eq_id or r["id"] == eq_id)
                        and (not eq_poem or r["poem_id"] == eq_poem)
                    ]
                    rows.sort(key=lambda r: r["created_at"], reverse=True)
                    total = len(rows)
                    offset = int(params.get("offset", "0"))
                    limit = int(params.get("limit", str(max(total, 1))))
                    sliced = rows[offset : offset + limit]
                    return httpx.Response(
                        200,
                        headers={"Content-Range": f"0-{len(sliced)}/{total}"},
                        json=sliced,
                    )

                if request.method == "DELETE":
                    eq_id = params.get("id", "").removeprefix("eq.")
                    eq_user = params.get("user_id", "").removeprefix("eq.")
                    row = self.documents.get(eq_id)
                    if not row or row["user_id"] != user_id or row["user_id"] != eq_user:
                        return httpx.Response(200, json=[])
                    del self.documents[eq_id]
                    # Cascade delete passages
                    for pid in [k for k, v in self.passages.items() if v["document_id"] == eq_id]:
                        del self.passages[pid]
                    return httpx.Response(200, json=[row])

            if table == "document_passages":
                if request.method == "POST":
                    if self.fail_insert_passages:
                        return httpx.Response(500, json={"message": "Simulated passage insert failure"})
                    items = json.loads(request.content.decode("utf-8"))
                    now = datetime.now(timezone.utc).isoformat()
                    created = []
                    for item in items:
                        pid = item.get("id") or str(uuid4())
                        row = {"id": pid, "created_at": now, **item}
                        self.passages[pid] = row
                        created.append(row)
                    return httpx.Response(201, json=created)

                if request.method == "GET":
                    eq_doc = params.get("document_id", "").removeprefix("eq.")
                    eq_user = params.get("user_id", "").removeprefix("eq.")
                    rows = [
                        r
                        for r in self.passages.values()
                        if r["user_id"] == user_id
                        and (not eq_user or r["user_id"] == eq_user)
                        and (not eq_doc or r["document_id"] == eq_doc)
                    ]
                    rows.sort(key=lambda r: (r["page_number"] or 0, r["paragraph_index"]))
                    total = len(rows)
                    offset = int(params.get("offset", "0"))
                    limit = int(params.get("limit", str(max(total, 1))))
                    sliced = rows[offset : offset + limit]
                    return httpx.Response(
                        200,
                        headers={"Content-Range": f"0-{len(sliced)}/{total}"},
                        json=sliced,
                    )

        return httpx.Response(404, json={"message": "Unhandled mock route"})


def _build_client_and_mock(monkeypatch: pytest.MonkeyPatch, **setting_overrides: object):
    mock = InMemorySupabaseBackend()
    transport = httpx.MockTransport(mock.handler)

    def _mock_http_client(self: SupabaseUserClient) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.supabase_url,
            headers={"apikey": self.anon_key, "Authorization": f"Bearer {self.access_token}"},
            timeout=self.timeout_seconds,
            transport=transport,
        )

    monkeypatch.setattr(SupabaseUserClient, "create_http_client", _mock_http_client)
    settings = _make_settings(**setting_overrides)
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app), mock


def test_upload_list_get_paginate_and_delete_document_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch)
    user_a = str(uuid4())
    mock.register_user("tok-a", user_a)
    poem_id = mock.seed_poem(user_a)

    txt_content = b"Para 1 line 1.\n\nPara 2 line 1.\n\nPara 3 line 1."
    with client:
        upload_res = client.post(
            f"/api/v1/poems/{poem_id}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("../../Study Notes.txt", txt_content, "text/plain")},
        )
        assert upload_res.status_code == 201
        uploaded = upload_res.json()
        doc = uploaded["document"]
        assert uploaded["passage_count"] == 3
        assert doc["parse_status"] == "parsed"
        assert doc["paragraph_count"] == 3
        assert doc["user_id"] == user_a
        assert doc["storage_bucket"] == "poem-sources"
        assert doc["storage_path"].startswith(f"{user_a}/{poem_id}/{doc['id']}/")
        assert ".." not in doc["storage_path"]
        assert ("poem-sources", doc["storage_path"]) in mock.storage_objects

        # List all documents for authenticated user & per poem
        list_all = client.get("/api/v1/documents", headers={"Authorization": "Bearer tok-a"})
        assert list_all.status_code == 200
        assert list_all.json()["total"] == 1

        list_poem = client.get(
            f"/api/v1/poems/{poem_id}/documents",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert list_poem.status_code == 200
        assert list_poem.json()["total"] == 1

        # Retrieve metadata & extraction status
        meta_res = client.get(
            f"/api/v1/documents/{doc['id']}",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert meta_res.status_code == 200
        assert meta_res.json()["id"] == doc["id"]

        # Retrieve passages with deterministic ordering and pagination
        page1 = client.get(
            f"/api/v1/documents/{doc['id']}/passages?limit=2&offset=1",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert page1.status_code == 200
        p_body = page1.json()
        assert p_body["total"] == 3
        assert p_body["limit"] == 2
        assert p_body["offset"] == 1
        assert [item["paragraph_index"] for item in p_body["items"]] == [2, 3]

        # Ensure no download URL route exists
        dl_res = client.get(
            f"/api/v1/documents/{doc['id']}/download",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert dl_res.status_code == 404

        # Safe deletion removes Storage file + DB row + cascaded passages
        del_res = client.delete(
            f"/api/v1/documents/{doc['id']}",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
        assert mock.storage_objects == {}
        assert mock.documents == {}
        assert mock.passages == {}


def test_cross_user_access_blocked_across_all_document_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch)
    user_a = str(uuid4())
    user_b = str(uuid4())
    mock.register_user("tok-a", user_a)
    mock.register_user("tok-b", user_b)
    poem_a = mock.seed_poem(user_a)

    with client:
        up = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("poem.pdf", _make_pdf_bytes(), "application/pdf")},
        )
        assert up.status_code == 201
        doc_a = up.json()["document"]["id"]

        # Unauthenticated upload rejected
        no_auth = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            files={"file": ("poem.txt", b"hello", "text/plain")},
        )
        assert no_auth.status_code == 401

        # User B cannot upload to, list, read, paginate passages, or delete User A's document
        assert (
            client.post(
                f"/api/v1/poems/{poem_a}/documents",
                headers={"Authorization": "Bearer tok-b"},
                files={"file": ("intrude.txt", b"hello", "text/plain")},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/poems/{poem_a}/documents",
                headers={"Authorization": "Bearer tok-b"},
            ).status_code
            == 404
        )
        assert (
            client.get("/api/v1/documents", headers={"Authorization": "Bearer tok-b"}).json()[
                "total"
            ]
            == 0
        )
        assert (
            client.get(
                f"/api/v1/documents/{doc_a}",
                headers={"Authorization": "Bearer tok-b"},
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/documents/{doc_a}/passages",
                headers={"Authorization": "Bearer tok-b"},
            ).status_code
            == 404
        )
        assert (
            client.delete(
                f"/api/v1/documents/{doc_a}",
                headers={"Authorization": "Bearer tok-b"},
            ).status_code
            == 404
        )
        # User A's file and DB rows remain untouched
        assert len(mock.storage_objects) == 1
        assert len(mock.documents) == 1


def test_upload_rejects_oversized_unsupported_empty_and_missing_bucket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch, max_upload_size_bytes=50)
    user_a = str(uuid4())
    mock.register_user("tok-a", user_a)
    poem_a = mock.seed_poem(user_a)

    with client:
        oversized = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("big.txt", b"x" * 51, "text/plain")},
        )
        assert oversized.status_code == 413

        unsupported = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("image.png", b"\x89PNG", "image/png")},
        )
        assert unsupported.status_code == 415

        empty = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        assert empty.status_code == 422

        # Missing private bucket returns 503 configuration error without DB writes
        mock.bucket_exists = False
        missing_bucket = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("ok.txt", b"Hello woods", "text/plain")},
        )
        assert missing_bucket.status_code == 503
        assert "poem-sources" in missing_bucket.json()["detail"]
        assert mock.documents == {}
        assert mock.passages == {}


def test_storage_upload_and_database_persistence_failure_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch)
    user_a = str(uuid4())
    mock.register_user("tok-a", user_a)
    poem_a = mock.seed_poem(user_a)

    with client:
        # 1. Storage upload failure -> 502, zero DB rows
        mock.fail_storage_upload = (500, {"message": "Storage down"})
        res1 = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("notes.txt", b"Valid text.", "text/plain")},
        )
        assert res1.status_code == 502
        assert mock.documents == {}
        assert mock.storage_objects == {}
        mock.fail_storage_upload = None

        # 2. create_document DB failure -> compensating delete removes Storage file!
        mock.fail_create_document = True
        res2 = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("notes.txt", b"Valid text.", "text/plain")},
        )
        assert res2.status_code == 502
        assert mock.documents == {}
        assert mock.storage_objects == {}
        mock.fail_create_document = False

        # 3. insert_passages failure -> source_documents marked 'failed' with parse_error, 0 passages
        mock.fail_insert_passages = True
        res3 = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("notes.txt", b"Valid text.", "text/plain")},
        )
        assert res3.status_code == 502
        assert len(mock.documents) == 1
        failed_doc = next(iter(mock.documents.values()))
        assert failed_doc["parse_status"] == "failed"
        assert failed_doc["parse_error"] is not None
        assert mock.passages == {}


def test_delete_aborts_before_removing_db_row_when_storage_delete_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch)
    user_a = str(uuid4())
    mock.register_user("tok-a", user_a)
    poem_a = mock.seed_poem(user_a)

    with client:
        up = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("notes.txt", b"Paragraph one.", "text/plain")},
        )
        assert up.status_code == 201
        doc_id = up.json()["document"]["id"]

        # Inject Storage delete failure -> DB row must NOT be deleted
        mock.fail_storage_delete = (500, {"message": "Storage unavailable"})
        del_fail = client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert del_fail.status_code == 502
        assert doc_id in mock.documents
        assert len(mock.storage_objects) == 1

        # Missing bucket on delete -> 503, DB row preserved
        mock.fail_storage_delete = None
        mock.bucket_exists = False
        del_bucket = client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert del_bucket.status_code == 503
        assert doc_id in mock.documents

        # If storage object was already removed externally, delete succeeds cleanly
        mock.bucket_exists = True
        mock.storage_objects.clear()
        del_ok = client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": "Bearer tok-a"},
        )
        assert del_ok.status_code == 200
        assert mock.documents == {}


def test_storage_overwrite_conflict_status_update_failure_and_cleanup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, mock = _build_client_and_mock(monkeypatch)
    user_a = str(uuid4())
    mock.register_user("tok-a", user_a)
    poem_a = mock.seed_poem(user_a)

    with client:
        # 1. Storage returns 409 conflict on duplicate/overwrite attempt -> 409 Conflict
        mock.fail_storage_upload = (409, {"message": "The resource already exists"})
        conflict_res = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("dup.txt", b"Hello", "text/plain")},
        )
        assert conflict_res.status_code == 409
        mock.fail_storage_upload = None

        # 2. Final status update ('parsed') fails -> marks document 'failed' with parse_error & returns 502
        mock.fail_update_status = True
        status_fail_res = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("statusfail.txt", b"Para one.", "text/plain")},
        )
        assert status_fail_res.status_code == 502
        failed_doc = next(iter(mock.documents.values()))
        assert failed_doc["parse_status"] == "failed"
        assert "finalize" in (failed_doc["parse_error"] or "").lower()
        mock.fail_update_status = False

        # 3. create_document fails AND compensating storage delete also fails -> reports cleanup failure
        mock.fail_create_document = True
        mock.fail_storage_delete = (500, {"message": "Storage delete failed"})
        cleanup_fail_res = client.post(
            f"/api/v1/poems/{poem_a}/documents",
            headers={"Authorization": "Bearer tok-a"},
            files={"file": ("cleanupfail.txt", b"Para one.", "text/plain")},
        )
        assert cleanup_fail_res.status_code == 502
        assert "storage cleanup also failed" in cleanup_fail_res.json()["detail"]

