from pathlib import Path
import re

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def test_migration_files_exist_in_expected_order() -> None:
    files = sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))
    assert files == [
        "0001_initial_core_tables.sql",
        "0002_analysis_versions_and_literary_tables.sql",
        "0003_visual_assets_and_chat.sql",
        "0004_rls_policies.sql",
        "0005_storage_poem_sources_policies.sql",
        "0006_atomic_analysis_commit_rpc.sql",
    ]


def test_migrations_keep_pgvector_optional_and_isolate_langgraph_schema() -> None:
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(MIGRATIONS_DIR.glob("*.sql"))
    )

    assert "CREATE SCHEMA IF NOT EXISTS langgraph;" in combined
    assert "CREATE EXTENSION IF NOT EXISTS vector" not in combined
    assert not re.search(r"\bvector\(\d+\)", combined)
    assert "search_tsv tsvector GENERATED ALWAYS AS" in combined


def test_all_public_tables_have_rls_enabled_and_user_policies() -> None:
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(MIGRATIONS_DIR.glob("*.sql"))
    )
    created_tables = re.findall(
        r"CREATE TABLE IF NOT EXISTS public\.([a-z_]+)\s*\(",
        combined,
    )
    rls_sql = (MIGRATIONS_DIR / "0004_rls_policies.sql").read_text(encoding="utf-8")

    expected_tables = [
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

    assert created_tables == expected_tables
    for tbl in expected_tables:
        assert f"'{tbl}'" in rls_sql
    assert "ENABLE ROW LEVEL SECURITY" in rls_sql
    assert "auth.uid() = user_id" in rls_sql


def test_citations_and_evidence_status_constraints_present() -> None:
    sql_0001 = (MIGRATIONS_DIR / "0001_initial_core_tables.sql").read_text(encoding="utf-8")
    sql_0002 = (
        MIGRATIONS_DIR / "0002_analysis_versions_and_literary_tables.sql"
    ).read_text(encoding="utf-8")
    sql_0003 = (MIGRATIONS_DIR / "0003_visual_assets_and_chat.sql").read_text(encoding="utf-8")
    sql_0004 = (MIGRATIONS_DIR / "0004_rls_policies.sql").read_text(encoding="utf-8")

    for status in ("directly_supported", "inferred_from_sources", "not_covered"):
        assert status in sql_0002
    assert "chk_literary_citations_traceability" in sql_0002
    assert "fk_literary_citations_line_owner" in sql_0002
    assert "fk_literary_citations_passage_owner" in sql_0002
    assert "fk_literary_citations_chat_message_owner" in sql_0003
    assert "chk_literary_citations_exactly_one_target" in sql_0003
    assert "num_nonnulls(" in sql_0003
    assert "REVOKE ALL ON SCHEMA langgraph FROM PUBLIC;" in sql_0001
    assert "REVOKE ALL ON public.%I FROM anon;" in sql_0004


def test_triggers_are_idempotent_and_nullable_owner_fks_have_validation_triggers() -> None:
    combined = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(MIGRATIONS_DIR.glob("*.sql"))
    )

    trigger_creates = re.findall(r"CREATE TRIGGER ([a-z_]+)", combined)
    trigger_drops = re.findall(r"DROP TRIGGER IF EXISTS ([a-z_]+)", combined)
    assert trigger_creates == trigger_drops

    for fn in (
        "validate_poem_active_version",
        "validate_analysis_version_owner",
        "validate_scene_plan_stanza_owner",
    ):
        assert f"FUNCTION public.{fn}()" in combined

    for json_check in (
        "chk_workflow_runs_input_object",
        "chk_workflow_runs_output_object",
        "chk_visual_bibles_palette_array",
        "chk_visual_bibles_motifs_array",
        "chk_stanza_scene_plans_composition_object",
        "chk_generated_image_assets_metadata_object",
    ):
        assert json_check in combined


def test_storage_bucket_migration_enforces_private_bucket_and_no_update_policy() -> None:
    sql_0005 = (
        MIGRATIONS_DIR / "0005_storage_poem_sources_policies.sql"
    ).read_text(encoding="utf-8")

    assert "'poem-sources'" in sql_0005
    assert "false" in sql_0005
    assert "poem_sources_select_own" in sql_0005
    assert "poem_sources_insert_own" in sql_0005
    assert "poem_sources_delete_own" in sql_0005
    assert "CREATE POLICY \"poem_sources_update_own\"" not in sql_0005
    assert "(storage.foldername(name))[1] = auth.uid()::text" in sql_0005


