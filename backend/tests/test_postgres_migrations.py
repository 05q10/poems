import glob
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import psycopg2
from psycopg2 import errors as pg_errors
import pytest

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def _find_pg_bin_dir() -> Path | None:
    candidates = sorted(glob.glob(r"C:\Program Files\PostgreSQL\*\bin"), reverse=True)
    for path_str in candidates:
        candidate = Path(path_str)
        if (candidate / "initdb.exe").is_file() and (candidate / "pg_ctl.exe").is_file():
            return candidate
    return None


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def pg_cluster():
    pg_bin = _find_pg_bin_dir()
    if pg_bin is None:
        pytest.skip("Local PostgreSQL binaries not available")

    tmp_dir = tempfile.TemporaryDirectory(prefix="poems_pg_test_")
    data_dir = Path(tmp_dir.name) / "pgdata"
    log_file = Path(tmp_dir.name) / "postgres.log"
    port = _get_free_port()

    creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    subprocess.run(
        [
            str(pg_bin / "initdb.exe"),
            "-D",
            str(data_dir),
            "-U",
            "postgres",
            "-A",
            "trust",
            "--encoding=UTF8",
            "--no-sync",
        ],
        check=True,
        capture_output=True,
        text=True,
        creationflags=creation_flags,
        timeout=30,
    )

    log_handle = open(log_file, "w", encoding="utf-8")
    pg_proc = subprocess.Popen(
        [
            str(pg_bin / "postgres.exe"),
            "-D",
            str(data_dir),
            "-p",
            str(port),
            "-h",
            "127.0.0.1",
            "-F",
        ],
        stdout=log_handle,
        stderr=log_handle,
        creationflags=creation_flags,
    )

    conn = None
    try:
        deadline = time.monotonic() + 20.0
        while True:
            if pg_proc.poll() is not None:
                log_handle.flush()
                raise RuntimeError(
                    f"postgres.exe exited early ({pg_proc.returncode}): "
                    + log_file.read_text(encoding="utf-8", errors="ignore")
                )
            try:
                conn = psycopg2.connect(
                    host="127.0.0.1",
                    port=port,
                    dbname="postgres",
                    user="postgres",
                    connect_timeout=2,
                )
                break
            except psycopg2.OperationalError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)
        conn.autocommit = True
        with conn.cursor() as cur:
            # Simulate Supabase auth schema, auth.uid(), and roles in disposable DB
            cur.execute(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                        CREATE ROLE anon NOLOGIN;
                    END IF;
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                        CREATE ROLE authenticated NOLOGIN;
                    END IF;
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                        CREATE ROLE service_role NOLOGIN BYPASSRLS;
                    END IF;
                END
                $$;
                GRANT USAGE ON SCHEMA public TO anon, authenticated;
                CREATE SCHEMA IF NOT EXISTS auth;
                CREATE TABLE IF NOT EXISTS auth.users (id uuid PRIMARY KEY);
                CREATE OR REPLACE FUNCTION auth.uid()
                RETURNS uuid
                LANGUAGE sql
                STABLE
                AS $$
                    SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid;
                $$;
                GRANT USAGE ON SCHEMA auth TO authenticated;
                GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated;

                -- Simulate Supabase storage schema for 0005_storage_poem_sources_policies.sql
                CREATE SCHEMA IF NOT EXISTS storage;
                CREATE TABLE IF NOT EXISTS storage.buckets (
                    id text PRIMARY KEY,
                    name text NOT NULL,
                    public boolean NOT NULL DEFAULT false,
                    file_size_limit bigint NULL,
                    allowed_mime_types text[] NULL
                );
                CREATE TABLE IF NOT EXISTS storage.objects (
                    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                    bucket_id text NOT NULL REFERENCES storage.buckets(id),
                    name text NOT NULL,
                    owner uuid NULL,
                    metadata jsonb NULL DEFAULT '{}'::jsonb,
                    UNIQUE (bucket_id, name)
                );
                CREATE OR REPLACE FUNCTION storage.foldername(object_name text)
                RETURNS text[]
                LANGUAGE sql
                IMMUTABLE
                AS $$
                    SELECT CASE
                        WHEN position('/' IN object_name) = 0 THEN ARRAY[]::text[]
                        ELSE (string_to_array(object_name, '/'))[1 : array_length(string_to_array(object_name, '/'), 1) - 1]
                    END;
                $$;
                GRANT USAGE ON SCHEMA storage TO authenticated, anon;
                GRANT SELECT, INSERT, UPDATE, DELETE ON storage.objects TO authenticated;
                GRANT SELECT, INSERT, UPDATE, DELETE ON storage.objects TO anon;
                GRANT EXECUTE ON FUNCTION storage.foldername(text) TO authenticated, anon;
                """
            )

            # Execute migrations 0001 through 0005 in exact order
            for sql_path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                cur.execute(sql_path.read_text(encoding="utf-8"))

        conn.autocommit = False
        yield conn
    finally:
        if conn is not None:
            conn.close()
        pg_proc.terminate()
        try:
            pg_proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pg_proc.kill()
            pg_proc.wait(timeout=5)
        log_handle.close()
        tmp_dir.cleanup()


def _seed_user(cur, user_id: str) -> None:
    cur.execute(
        "INSERT INTO auth.users (id) VALUES (%s) ON CONFLICT (id) DO NOTHING;",
        (user_id,),
    )


def _seed_poem(cur, user_id: str, slug: str | None = None) -> str:
    poem_id = str(uuid4())
    cur.execute(
        """
        INSERT INTO public.poems (id, user_id, slug, title, author)
        VALUES (%s, %s, %s, %s, %s);
        """,
        (poem_id, user_id, slug or f"poem-{poem_id[:8]}", "Test Poem", "Test Author"),
    )
    return poem_id


def _seed_document(cur, user_id: str, poem_id: str, filename: str = "notes.pdf") -> str:
    doc_id = str(uuid4())
    cur.execute(
        """
        INSERT INTO public.source_documents
            (id, user_id, poem_id, filename, file_type, mime_type, size_bytes, sha256_checksum, storage_path)
        VALUES (%s, %s, %s, %s, 'pdf', 'application/pdf', 100, %s, %s);
        """,
        (doc_id, user_id, poem_id, filename, "a" * 64, f"{user_id}/{poem_id}/{doc_id}/{filename}"),
    )
    return doc_id


def _seed_passage(
    cur,
    user_id: str,
    poem_id: str,
    doc_id: str,
    page_number: int = 1,
    paragraph_index: int = 1,
) -> str:
    passage_id = str(uuid4())
    cur.execute(
        """
        INSERT INTO public.document_passages
            (id, user_id, poem_id, document_id, filename, page_number, paragraph_index, char_start, char_end, passage_text)
        VALUES (%s, %s, %s, %s, 'notes.pdf', %s, %s, 0, 42, 'The woods are lovely, dark and deep.');
        """,
        (passage_id, user_id, poem_id, doc_id, page_number, paragraph_index),
    )
    return passage_id


def test_postgres_migrations_created_all_tables_indexes_and_triggers(pg_cluster) -> None:
    with pg_cluster.cursor() as cur:
        cur.execute("SHOW server_version;")
        version_str = cur.fetchone()[0]
        assert int(version_str.split(".")[0]) >= 14

        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            ORDER BY table_name;
            """
        )
        tables = [row[0] for row in cur.fetchall()]
        expected = sorted(
            [
                "poems",
                "source_documents",
                "document_passages",
                "analysis_versions",
                "workflow_runs",
                "poem_stanzas",
                "poem_lines",
                "stanza_vocabulary",
                "stanza_literary_devices",
                "stanza_sensory_details",
                "stanza_themes",
                "stanza_interpretations",
                "literary_citations",
                "visual_bibles",
                "stanza_scene_plans",
                "generated_image_assets",
                "chat_threads",
                "chat_messages",
            ]
        )
        assert tables == expected

        cur.execute(
            "SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'langgraph';"
        )
        assert cur.fetchone()[0] == "langgraph"

        cur.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'document_passages';"
        )
        passage_indexes = {row[0] for row in cur.fetchall()}
        assert "idx_document_passages_search_tsv" in passage_indexes
        assert "uq_document_passages_location" in passage_indexes

        cur.execute(
            """
            SELECT COUNT(*)
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity = true;
            """
        )
        assert cur.fetchone()[0] == 18
    pg_cluster.rollback()


def test_postgres_composite_foreign_keys_block_cross_owner_and_cross_poem_refs(pg_cluster) -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())

    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_a)
        _seed_user(cur, user_b)
        poem_a1 = _seed_poem(cur, user_a, "poem-a1")
        poem_a2 = _seed_poem(cur, user_a, "poem-a2")
        doc_a1 = _seed_document(cur, user_a, poem_a1)
        pg_cluster.commit()

        # Cross-user FK must fail
        with pytest.raises(pg_errors.ForeignKeyViolation):
            cur.execute(
                """
                INSERT INTO public.source_documents
                    (user_id, poem_id, filename, file_type, mime_type, size_bytes, sha256_checksum, storage_path)
                VALUES (%s, %s, 'bad.txt', 'txt', 'text/plain', 10, %s, %s);
                """,
                (user_b, poem_a1, "b" * 64, f"{user_b}/{poem_a1}/bad.txt"),
            )
        pg_cluster.rollback()

        # Cross-poem document_passage FK (same user, wrong poem) must fail
        with pytest.raises(pg_errors.ForeignKeyViolation):
            cur.execute(
                """
                INSERT INTO public.document_passages
                    (user_id, poem_id, document_id, filename, paragraph_index, char_start, char_end, passage_text)
                VALUES (%s, %s, %s, 'notes.pdf', 1, 0, 10, 'Mismatch');
                """,
                (user_a, poem_a2, doc_a1),
            )
        pg_cluster.rollback()


def test_postgres_citation_target_and_passage_document_consistency(pg_cluster) -> None:
    user_id = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_id)
        poem_id = _seed_poem(cur, user_id)
        doc1 = _seed_document(cur, user_id, poem_id, "doc1.pdf")
        doc2 = _seed_document(cur, user_id, poem_id, "doc2.pdf")
        passage1 = _seed_passage(cur, user_id, poem_id, doc1, 1, 1)

        version_id = str(uuid4())
        cur.execute(
            "INSERT INTO public.analysis_versions (id, user_id, poem_id, version_number) VALUES (%s, %s, %s, 1);",
            (version_id, user_id, poem_id),
        )
        stanza_id = str(uuid4())
        cur.execute(
            """
            INSERT INTO public.poem_stanzas (id, user_id, poem_id, analysis_version_id, stanza_number, stanza_slug, heading)
            VALUES (%s, %s, %s, %s, 1, 'stanza-1', 'Heading');
            """,
            (stanza_id, user_id, poem_id, version_id),
        )
        line_id = str(uuid4())
        cur.execute(
            """
            INSERT INTO public.poem_lines (id, user_id, poem_id, analysis_version_id, stanza_id, line_number, line_text, explanation, evidence_status)
            VALUES (%s, %s, %s, %s, %s, 1, 'Line text', 'Exp', 'directly_supported');
            """,
            (line_id, user_id, poem_id, version_id, stanza_id),
        )
        theme_id = str(uuid4())
        cur.execute(
            """
            INSERT INTO public.stanza_themes (id, user_id, poem_id, stanza_id, theme_name, evidence_status)
            VALUES (%s, %s, %s, %s, 'Solitude', 'inferred_from_sources');
            """,
            (theme_id, user_id, poem_id, stanza_id),
        )
        pg_cluster.commit()

        # 0 target FKs -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.literary_citations (user_id, poem_id, evidence_status)
                VALUES (%s, %s, 'not_covered');
                """,
                (user_id, poem_id),
            )
        pg_cluster.rollback()

        # 2 target FKs -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.literary_citations (user_id, poem_id, line_id, theme_id, evidence_status)
                VALUES (%s, %s, %s, %s, 'not_covered');
                """,
                (user_id, poem_id, line_id, theme_id),
            )
        pg_cluster.rollback()

        # directly_supported without passage_id/quoted_excerpt -> CheckViolation
        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.literary_citations (user_id, poem_id, line_id, evidence_status)
                VALUES (%s, %s, %s, 'directly_supported');
                """,
                (user_id, poem_id, line_id),
            )
        pg_cluster.rollback()

        # passage_id from doc1 paired with document_id=doc2 -> ForeignKeyViolation
        with pytest.raises(pg_errors.ForeignKeyViolation):
            cur.execute(
                """
                INSERT INTO public.literary_citations
                    (user_id, poem_id, analysis_version_id, stanza_id, line_id, evidence_status,
                     document_id, passage_id, source_filename, page_number, paragraph_index, quoted_excerpt)
                VALUES (%s, %s, %s, %s, %s, 'directly_supported', %s, %s, 'doc2.pdf', 1, 1, 'lovely');
                """,
                (user_id, poem_id, version_id, stanza_id, line_id, doc2, passage1),
            )
        pg_cluster.rollback()

        # Valid citation succeeds
        cur.execute(
            """
            INSERT INTO public.literary_citations
                (user_id, poem_id, analysis_version_id, stanza_id, line_id, evidence_status,
                 document_id, passage_id, source_filename, page_number, paragraph_index, quoted_excerpt)
            VALUES (%s, %s, %s, %s, %s, 'directly_supported', %s, %s, 'doc1.pdf', 1, 1, 'lovely, dark and deep');
            """,
            (user_id, poem_id, version_id, stanza_id, line_id, doc1, passage1),
        )
        pg_cluster.commit()


def test_postgres_jsonb_type_constraints(pg_cluster) -> None:
    user_id = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_id)
        poem_id = _seed_poem(cur, user_id)
        pg_cluster.commit()

        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.poems (user_id, slug, title, author, opening_lines)
                VALUES (%s, 'bad-json', 'T', 'A', '{}'::jsonb);
                """,
                (user_id,),
            )
        pg_cluster.rollback()

        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.workflow_runs (user_id, poem_id, workflow_type, input_summary)
                VALUES (%s, %s, 'poem_analysis', '[]'::jsonb);
                """,
                (user_id, poem_id),
            )
        pg_cluster.rollback()

        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO public.visual_bibles (user_id, poem_id, version_number, color_palette)
                VALUES (%s, %s, 1, '{}'::jsonb);
                """,
                (user_id, poem_id),
            )
        pg_cluster.rollback()


def test_postgres_update_and_ownership_validation_triggers(pg_cluster) -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_a)
        _seed_user(cur, user_b)
        poem_a = _seed_poem(cur, user_a)
        poem_b = _seed_poem(cur, user_b)
        ver_b = str(uuid4())
        cur.execute(
            "INSERT INTO public.analysis_versions (id, user_id, poem_id, version_number) VALUES (%s, %s, %s, 1);",
            (ver_b, user_b, poem_b),
        )
        ver_a = str(uuid4())
        cur.execute(
            "INSERT INTO public.analysis_versions (id, user_id, poem_id, version_number) VALUES (%s, %s, %s, 1);",
            (ver_a, user_a, poem_a),
        )
        cur.execute("SELECT updated_at FROM public.poems WHERE id = %s;", (poem_a,))
        ts_before = cur.fetchone()[0]
        pg_cluster.commit()

        time.sleep(0.02)
        cur.execute(
            "UPDATE public.poems SET title = 'Updated Title', active_analysis_version_id = %s WHERE id = %s;",
            (ver_a, poem_a),
        )
        cur.execute("SELECT updated_at FROM public.poems WHERE id = %s;", (poem_a,))
        ts_after = cur.fetchone()[0]
        assert ts_after > ts_before
        pg_cluster.commit()

        # Cross-user active_analysis_version_id rejected by validate_poem_active_version trigger
        with pytest.raises(pg_errors.RaiseException):
            cur.execute(
                "UPDATE public.poems SET active_analysis_version_id = %s WHERE id = %s;",
                (ver_b, poem_a),
            )
        pg_cluster.rollback()

        # Cross-user analysis_version_id on chat_threads rejected by validate_analysis_version_owner
        with pytest.raises(pg_errors.RaiseException):
            cur.execute(
                """
                INSERT INTO public.chat_threads (user_id, poem_id, analysis_version_id, langgraph_thread_id)
                VALUES (%s, %s, %s, 'chat:bad:1');
                """,
                (user_a, poem_a, ver_b),
            )
        pg_cluster.rollback()


def test_postgres_cascading_deletes_and_set_null(pg_cluster) -> None:
    user_id = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_id)
        poem_id = _seed_poem(cur, user_id)
        doc_id = _seed_document(cur, user_id, poem_id)
        passage_id = _seed_passage(cur, user_id, poem_id, doc_id)
        ver_id = str(uuid4())
        cur.execute(
            "INSERT INTO public.analysis_versions (id, user_id, poem_id, version_number) VALUES (%s, %s, %s, 1);",
            (ver_id, user_id, poem_id),
        )
        cur.execute(
            "UPDATE public.poems SET active_analysis_version_id = %s WHERE id = %s;",
            (ver_id, poem_id),
        )
        stanza_id = str(uuid4())
        cur.execute(
            "INSERT INTO public.poem_stanzas (id, user_id, poem_id, analysis_version_id, stanza_number, stanza_slug, heading) VALUES (%s, %s, %s, %s, 1, 's1', 'H');",
            (stanza_id, user_id, poem_id, ver_id),
        )
        line_id = str(uuid4())
        cur.execute(
            "INSERT INTO public.poem_lines (id, user_id, poem_id, analysis_version_id, stanza_id, line_number, line_text, explanation, evidence_status) VALUES (%s, %s, %s, %s, %s, 1, 'L1', 'E1', 'directly_supported');",
            (line_id, user_id, poem_id, ver_id, stanza_id),
        )
        cur.execute(
            """
            INSERT INTO public.literary_citations
                (user_id, poem_id, analysis_version_id, stanza_id, line_id, evidence_status,
                 document_id, passage_id, source_filename, page_number, paragraph_index, quoted_excerpt)
            VALUES (%s, %s, %s, %s, %s, 'directly_supported', %s, %s, 'notes.pdf', 1, 1, 'lovely');
            """,
            (user_id, poem_id, ver_id, stanza_id, line_id, doc_id, passage_id),
        )
        pg_cluster.commit()

        # Deleting line cascades to citation
        cur.execute("DELETE FROM public.poem_lines WHERE id = %s;", (line_id,))
        cur.execute("SELECT COUNT(*) FROM public.literary_citations WHERE poem_id = %s;", (poem_id,))
        assert cur.fetchone()[0] == 0

        # Deleting analysis_version sets poems.active_analysis_version_id to NULL and cascades stanzas
        cur.execute("DELETE FROM public.analysis_versions WHERE id = %s;", (ver_id,))
        cur.execute("SELECT active_analysis_version_id FROM public.poems WHERE id = %s;", (poem_id,))
        assert cur.fetchone()[0] is None
        cur.execute("SELECT COUNT(*) FROM public.poem_stanzas WHERE poem_id = %s;", (poem_id,))
        assert cur.fetchone()[0] == 0

        # Deleting poem cascades to documents & passages
        cur.execute("DELETE FROM public.poems WHERE id = %s;", (poem_id,))
        cur.execute("SELECT COUNT(*) FROM public.document_passages WHERE poem_id = %s;", (poem_id,))
        assert cur.fetchone()[0] == 0
        pg_cluster.commit()


def test_postgres_rls_isolates_two_authenticated_users(pg_cluster) -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_a)
        _seed_user(cur, user_b)
        poem_a = _seed_poem(cur, user_a, "user-a-poem")
        doc_a = _seed_document(cur, user_a, poem_a)
        _seed_passage(cur, user_a, poem_a, doc_a)
        bible_a = str(uuid4())
        cur.execute(
            "INSERT INTO public.visual_bibles (id, user_id, poem_id, version_number) VALUES (%s, %s, %s, 1);",
            (bible_a, user_a, poem_a),
        )
        thread_a = str(uuid4())
        cur.execute(
            "INSERT INTO public.chat_threads (id, user_id, poem_id, langgraph_thread_id) VALUES (%s, %s, %s, %s);",
            (thread_a, user_a, poem_a, f"chat:{user_a}:{poem_a}:1"),
        )
        pg_cluster.commit()

        # User A sees own records
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute("SELECT COUNT(*) FROM public.poems WHERE id = %s;", (poem_a,))
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT COUNT(*) FROM public.document_passages WHERE poem_id = %s;", (poem_a,))
        assert cur.fetchone()[0] == 1
        pg_cluster.rollback()

        # User B cannot see, update, delete, or spoof-insert User A's records
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_b,))
        for tbl in (
            "poems",
            "source_documents",
            "document_passages",
            "visual_bibles",
            "chat_threads",
        ):
            cur.execute(f"SELECT COUNT(*) FROM public.{tbl};")
            assert cur.fetchone()[0] == 0

        cur.execute("UPDATE public.poems SET title = 'Hacked' WHERE id = %s;", (poem_a,))
        assert cur.rowcount == 0

        cur.execute("DELETE FROM public.poems WHERE id = %s;", (poem_a,))
        assert cur.rowcount == 0

        with pytest.raises(pg_errors.InsufficientPrivilege):
            cur.execute(
                """
                INSERT INTO public.poems (user_id, slug, title, author)
                VALUES (%s, 'spoof', 'Spoof', 'Attacker');
                """,
                (user_a,),
            )
        pg_cluster.rollback()


def test_postgres_anon_role_blocked_from_protected_tables(pg_cluster) -> None:
    with pg_cluster.cursor() as cur:
        cur.execute("SET LOCAL ROLE anon;")
        for tbl in (
            "poems",
            "source_documents",
            "document_passages",
            "poem_stanzas",
            "literary_citations",
            "chat_messages",
        ):
            with pytest.raises(pg_errors.InsufficientPrivilege):
                cur.execute(f"SELECT COUNT(*) FROM public.{tbl};")
            pg_cluster.rollback()
            cur.execute("SET LOCAL ROLE anon;")
        pg_cluster.rollback()


def test_postgres_langgraph_schema_inaccessible_to_app_roles(pg_cluster) -> None:
    with pg_cluster.cursor() as cur:
        cur.execute(
            "CREATE TABLE IF NOT EXISTS langgraph._rls_probe (thread_id text PRIMARY KEY);"
        )
        pg_cluster.commit()

        for role in ("authenticated", "anon"):
            cur.execute(f"SET LOCAL ROLE {role};")
            with pytest.raises(pg_errors.InsufficientPrivilege):
                cur.execute("SELECT * FROM langgraph._rls_probe;")
            pg_cluster.rollback()

        cur.execute("DROP TABLE IF EXISTS langgraph._rls_probe;")
        pg_cluster.commit()


def test_postgres_migrations_are_idempotent_on_rerun(pg_cluster) -> None:
    pg_cluster.rollback()
    prev_autocommit = pg_cluster.autocommit
    pg_cluster.autocommit = True
    try:
        with pg_cluster.cursor() as cur:
            for sql_path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                cur.execute(sql_path.read_text(encoding="utf-8"))
    finally:
        pg_cluster.autocommit = prev_autocommit


def test_postgres_storage_bucket_is_private_and_rls_enforced(pg_cluster) -> None:
    user_a = str(uuid4())
    user_b = str(uuid4())
    poem_id = str(uuid4())
    doc_id = str(uuid4())
    obj_a = f"{user_a}/{poem_id}/{doc_id}/notes.pdf"
    obj_b = f"{user_b}/{poem_id}/{doc_id}/other.pdf"

    with pg_cluster.cursor() as cur:
        cur.execute("SELECT id, public, file_size_limit FROM storage.buckets WHERE id = 'poem-sources';")
        bucket_row = cur.fetchone()
        assert bucket_row == ("poem-sources", False, 10485760)
        pg_cluster.commit()

        # 1. User A can INSERT into their own `{user_a}/{poem_id}/{doc_id}/...` path
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute(
            "INSERT INTO storage.objects (bucket_id, name, owner) VALUES ('poem-sources', %s, %s);",
            (obj_a, user_a),
        )
        # User A can SELECT their own object
        cur.execute("SELECT name FROM storage.objects WHERE bucket_id = 'poem-sources';")
        assert [r[0] for r in cur.fetchall()] == [obj_a]

        # User A cannot INSERT into shallow path missing `{poem_id}/{document_id}` folders
        with pytest.raises(pg_errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO storage.objects (bucket_id, name, owner) VALUES ('poem-sources', %s, %s);",
                (f"{user_a}/notes.pdf", user_a),
            )
        pg_cluster.rollback()

        # Re-insert obj_a in committed state so cross-user & update tests can target it
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute(
            "INSERT INTO storage.objects (bucket_id, name, owner) VALUES ('poem-sources', %s, %s);",
            (obj_a, user_a),
        )
        pg_cluster.commit()

        # 2. UPDATE (overwrite / metadata mutation) is blocked even for the owner (no UPDATE policy)
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute(
            "UPDATE storage.objects SET metadata = '{\"tampered\": true}'::jsonb WHERE name = %s;",
            (obj_a,),
        )
        assert cur.rowcount == 0
        pg_cluster.rollback()

        # 3. User B cannot SELECT, INSERT into User A's prefix, UPDATE, or DELETE User A's object
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_b,))
        cur.execute("SELECT COUNT(*) FROM storage.objects WHERE bucket_id = 'poem-sources';")
        assert cur.fetchone()[0] == 0

        with pytest.raises(pg_errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO storage.objects (bucket_id, name, owner) VALUES ('poem-sources', %s, %s);",
                (f"{user_a}/{poem_id}/{uuid4()}/intrude.pdf", user_b),
            )
        pg_cluster.rollback()

        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_b,))
        cur.execute(
            "UPDATE storage.objects SET name = %s WHERE name = %s;",
            (obj_b, obj_a),
        )
        assert cur.rowcount == 0
        cur.execute("DELETE FROM storage.objects WHERE name = %s;", (obj_a,))
        assert cur.rowcount == 0
        pg_cluster.rollback()

        # 4. Anonymous user (`anon`) cannot SELECT, INSERT, UPDATE, or DELETE protected objects
        cur.execute("SET LOCAL ROLE anon;")
        cur.execute("SELECT COUNT(*) FROM storage.objects WHERE bucket_id = 'poem-sources';")
        assert cur.fetchone()[0] == 0
        with pytest.raises(pg_errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO storage.objects (bucket_id, name) VALUES ('poem-sources', %s);",
                (obj_b,),
            )
        pg_cluster.rollback()

        cur.execute("SET LOCAL ROLE anon;")
        cur.execute("UPDATE storage.objects SET metadata = '{}'::jsonb WHERE name = %s;", (obj_a,))
        assert cur.rowcount == 0
        cur.execute("DELETE FROM storage.objects WHERE name = %s;", (obj_a,))
        assert cur.rowcount == 0
        pg_cluster.rollback()

        # 5. Owner User A can DELETE their own object
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute("DELETE FROM storage.objects WHERE name = %s;", (obj_a,))
        assert cur.rowcount == 1
        pg_cluster.commit()


def test_postgres_atomic_commit_rpc_rollback_and_idempotency(pg_cluster) -> None:
    """Verify migration 0006 commits atomically, rolls back on constraint errors, and is idempotent."""
    import json

    user_a = str(uuid4())
    user_b = str(uuid4())
    with pg_cluster.cursor() as cur:
        _seed_user(cur, user_a)
        _seed_user(cur, user_b)
        poem_id = _seed_poem(cur, user_a)
        doc_id = _seed_document(cur, user_a, poem_id, "doc1.pdf")
        passage_id = str(uuid4())
        cur.execute(
            """
            INSERT INTO public.document_passages
                (id, user_id, document_id, poem_id, filename, page_number, paragraph_index, char_start, char_end, passage_text)
            VALUES (%s, %s, %s, %s, 'doc1.pdf', 1, 1, 0, 21, 'lovely, dark and deep');
            """,
            (passage_id, user_a, doc_id, poem_id),
        )

        ver_id = str(uuid4())
        cur.execute(
            """
            INSERT INTO public.analysis_versions (id, user_id, poem_id, version_number, status)
            VALUES (%s, %s, %s, 1, 'running');
            """,
            (ver_id, user_a, poem_id),
        )
        pg_cluster.commit()

        metadata_json = json.dumps(
            {
                "form": "Quatrain",
                "meter": "Iambic",
                "rhymePattern": "AABA",
                "canonicalSource": "doc1.pdf",
                "openingLines": ["Whose woods these are I think I know."],
                "summary": "Atomic test summary.",
                "textualVariants": [],
            }
        )
        bad_stanzas_json = json.dumps(
            [
                {
                    "number": 1,
                    "id": "stanza-1",
                    "heading": "Stanza 1",
                    "rhymeScheme": "AABA",
                    "lineRange": "Lines 1-1",
                    "introduction": "Intro",
                    "paraphrase": "Para",
                    "atmosphere": "Quiet",
                    "connections": "Conn",
                    "takeaways": ["Takeaway 1"],
                    "suggestedQuestions": ["Question 1?"],
                    "lines": [
                        {
                            "lineNumber": 1,
                            "text": "Whose woods these are I think I know.",
                            "explanation": "Speaker pauses.",
                            "evidenceStatus": "directly_supported",
                            "citations": [
                                {
                                    "documentId": doc_id,
                                    "passageId": passage_id,
                                    "filename": "doc1.pdf",
                                    "pageNumber": 1,
                                    "paragraphIndex": 1,
                                    "quotedExcerpt": "lovely, dark and deep",
                                    "evidenceStatus": "directly_supported",
                                    "confidence": 0.95,
                                },
                                {
                                    # Missing passage_id / filename while directly_supported -> CheckViolation!
                                    "evidenceStatus": "directly_supported",
                                    "quotedExcerpt": "",
                                },
                            ],
                        }
                    ],
                    "vocabulary": [],
                    "literaryDevices": [],
                    "imagery": [],
                    "themeDetails": [],
                    "literalVsInterpretation": {
                        "literalFacts": ["Fact"],
                        "interpretations": [],
                    },
                }
            ]
        )

        # Bad citation inside RPC rolls back the entire transaction (zero stanzas/lines inserted)
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        with pytest.raises(pg_errors.CheckViolation):
            cur.execute(
                "SELECT public.commit_poem_analysis(%s::uuid, %s::uuid, %s::jsonb, %s::jsonb);",
                (poem_id, ver_id, metadata_json, bad_stanzas_json),
            )
        pg_cluster.rollback()

        cur.execute(
            "SELECT COUNT(*) FROM public.poem_stanzas WHERE analysis_version_id = %s;",
            (ver_id,),
        )
        assert cur.fetchone()[0] == 0

        # Valid RPC payload commits everything in one transaction
        valid_stanzas_json = json.dumps(
            [
                {
                    "number": 1,
                    "id": "stanza-1",
                    "heading": "Stanza 1",
                    "rhymeScheme": "AABA",
                    "lineRange": "Lines 1-1",
                    "introduction": "Intro",
                    "paraphrase": "Para",
                    "atmosphere": "Quiet",
                    "connections": "Conn",
                    "takeaways": ["Takeaway 1"],
                    "suggestedQuestions": ["Question 1?"],
                    "lines": [
                        {
                            "lineNumber": 1,
                            "text": "Whose woods these are I think I know.",
                            "explanation": "Speaker pauses.",
                            "evidenceStatus": "directly_supported",
                            "citations": [
                                {
                                    "documentId": doc_id,
                                    "passageId": passage_id,
                                    "filename": "doc1.pdf",
                                    "pageNumber": 1,
                                    "paragraphIndex": 1,
                                    "quotedExcerpt": "lovely, dark and deep",
                                    "evidenceStatus": "directly_supported",
                                    "confidence": 0.95,
                                }
                            ],
                        }
                    ],
                    "vocabulary": [],
                    "literaryDevices": [],
                    "imagery": [],
                    "themeDetails": [],
                    "literalVsInterpretation": {
                        "literalFacts": ["Fact"],
                        "interpretations": [],
                    },
                }
            ]
        )
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute(
            "SELECT public.commit_poem_analysis(%s::uuid, %s::uuid, %s::jsonb, %s::jsonb);",
            (poem_id, ver_id, metadata_json, valid_stanzas_json),
        )
        res = cur.fetchone()[0]
        assert res["already_completed"] is False
        assert res["stanza_count"] == 1
        pg_cluster.commit()

        cur.execute(
            "SELECT status, active_analysis_version_id FROM public.poems WHERE id = %s;",
            (poem_id,),
        )
        poem_state = cur.fetchone()
        assert poem_state == ("ready", ver_id)

        # Calling commit_poem_analysis again for the completed version is idempotent
        cur.execute("SET LOCAL ROLE authenticated;")
        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true);", (user_a,))
        cur.execute(
            "SELECT public.commit_poem_analysis(%s::uuid, %s::uuid, %s::jsonb, %s::jsonb);",
            (poem_id, ver_id, metadata_json, valid_stanzas_json),
        )
        idem = cur.fetchone()[0]
        assert idem["already_completed"] is True
        assert idem["stanza_count"] == 1
        pg_cluster.commit()


@pytest.mark.asyncio
async def test_postgres_langgraph_checkpointer_isolated_from_public(pg_cluster) -> None:
    """Verify AsyncSafePostgresSaver persists checkpoints in `langgraph` schema cleanly."""
    from app.core.config import Settings
    from app.graph.checkpointer import make_analysis_thread_id, open_analysis_checkpointer

    db_url = f"postgresql://postgres@127.0.0.1:{pg_cluster.info.port}/postgres"
    settings = Settings(supabase_db_url=db_url)
    thread_id = make_analysis_thread_id(
        user_id="user-pg-check",
        poem_id=uuid4(),
        analysis_version_id=uuid4(),
    )

    async with open_analysis_checkpointer(settings) as saver:
        cfg = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
        await saver.aput(
            cfg,
            {
                "v": 1,
                "id": "ckpt-1",
                "ts": "2026-12-21T00:00:00+00:00",
                "channel_values": {"workflow_status": "verifying", "revision_count": 1},
                "channel_versions": {},
                "versions_seen": {},
                "pending_sends": [],
            },
            {"source": "input", "step": 1, "parents": {}},
            {},
        )
        loaded = await saver.aget_tuple(cfg)
        assert loaded is not None
        assert loaded.checkpoint["channel_values"]["workflow_status"] == "verifying"

    with pg_cluster.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'langgraph' AND table_name = 'checkpoints';"
        )
        assert cur.fetchone()[0] == 1
        cur.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'checkpoints';"
        )
        assert cur.fetchone()[0] == 0
        pg_cluster.rollback()



