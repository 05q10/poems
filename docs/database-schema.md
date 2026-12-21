# Database, Storage & Checkpoint Schema Design

> **Status**: Version-controlled SQL migrations `0001`–`0006` prepared under `backend/migrations/` (validated locally against PostgreSQL 18; not yet applied to live Supabase).

---

## 1. Entity Relationship Overview

```text
auth.users (Supabase Auth)
  │
  ├──< poems (user_id, slug)
  │      │
  │      ├──< source_documents (retained PDF/DOCX/TXT in private Storage)
  │      │      └──< document_passages (deterministic page/paragraph units + tsvector)
  │      │
  │      ├──< analysis_versions (versioned literary snapshots; active_analysis_version_id)
  │      │      ├──< workflow_runs (status/history for parse, analysis, visual, image jobs)
  │      │      ├──< poem_stanzas
  │      │      │      ├──< poem_lines
  │      │      │      ├──< stanza_vocabulary
  │      │      │      ├──< stanza_literary_devices
  │      │      │      ├──< stanza_sensory_details
  │      │      │      ├──< stanza_themes
  │      │      │      └──< stanza_interpretations
  │      │      └──< literary_citations ──> document_passages (exact passage & evidence status)
  │      │
  │      ├──< visual_bibles (poem-wide visual continuity guide)
  │      │      └──< stanza_scene_plans (per-stanza visual brief & prompt)
  │      │             └──< generated_image_assets (versioned 2D/depth/3D assets)
  │      │
  │      └──< chat_threads (user-owned tutor sessions)
  │             └──< chat_messages (persisted UI turns & citation targets)
  │
  └── [Separate Schema] langgraph.* (LangGraph Postgres checkpoints — isolated from final analysis)
```

---

## 2. Supabase Storage (Private Bucket)

- **Bucket Name**: `poem-sources` (and future private/signed bucket for generated visual assets)
- **Public Access**: `false` (private; downloads require authenticated signed URLs or authorized backend fetch)
- **Allowed MIME Types (`poem-sources`)**:
  - `application/pdf` (`.pdf`)
  - `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (`.docx`)
  - `text/plain` (`.txt`)
- **Object Key Convention**:
  ```text
  {user_id}/{poem_id}/{document_id}/{original_filename}
  ```
- **Retention**: Original uploaded files are never deleted after parsing; they remain retained in Supabase Storage and linked to `source_documents.storage_bucket` and `source_documents.storage_path`.

### Storage RLS Policy Intent
- Users may `INSERT`, `SELECT`, `UPDATE`, and `DELETE` objects only where `(storage.foldername(name))[1] = auth.uid()::text`.

---

## 3. Relational Tables (`public` schema)

Baseline migrations enable `pgcrypto` (UUID generation) and use PostgreSQL native `tsvector` (`search_tsv`) for deterministic full-text passage retrieval. `pgvector` remains an optional future retrieval enhancement and is **not** required for initial ingestion or migrations.

### 3.1 `poems`
Top-level user-owned poem project corresponding to `PoemEntry` + `PoemMetadata` in `content/types.ts`.
- Unique constraints: `(user_id, slug)` and `(id, user_id)` (composite target for cross-tenant FK enforcement).
- Tracks `active_analysis_version_id` (`FK -> analysis_versions(id) ON DELETE SET NULL`) and `status` (`draft | ingesting | analyzing | ready | failed`).
- Uses `JSONB` only for small, flexible metadata lists (`opening_lines`, `textual_variants`).

### 3.2 `source_documents`
Metadata registry for every uploaded PDF, DOCX, or TXT retained in private Supabase Storage (`poem-sources`).
- Composite FK `(poem_id, user_id) -> poems(id, user_id) ON DELETE CASCADE`.
- Tracks `filename`, `file_type` (`pdf | docx | txt`), `mime_type`, `size_bytes`, `sha256_checksum`, `storage_bucket`, `storage_path` (`UNIQUE`), `parse_status` (`pending | parsing | parsed | failed`), `page_count`, `paragraph_count`, `parse_error`, and `parsed_at`.

### 3.3 `document_passages`
Deterministic, immutable extracted text units with exact page and paragraph references.
- Composite FK `(document_id, user_id) -> source_documents(id, user_id) ON DELETE CASCADE`.
- Tracks `filename`, `page_number` (`NULL` for DOCX/TXT, `>= 1` for PDF), `paragraph_index` (`>= 1`), `line_start`, `line_end`, `char_start`, `char_end`, `section_heading`, `passage_text`, and generated `search_tsv` (`tsvector` + GIN index).
- Unique index on `(document_id, COALESCE(page_number, 0), paragraph_index)`.

### 3.4 `analysis_versions` & `workflow_runs`
- **`analysis_versions`**: Immutable/versioned snapshots of poem literary analysis (`version_number >= 1`, `status`: `pending | running | completed | failed | superseded`, `source_snapshot_hash`, `model_name`, `langgraph_thread_id`). Unique `(poem_id, version_number)` and `(id, user_id)`.
- **`workflow_runs`**: Operational execution history across `document_parse`, `poem_analysis`, `visual_planning`, and `image_generation` jobs (`status`: `queued | running | completed | failed | cancelled`, `langgraph_thread_id`, `langsmith_run_id`, `current_step`, `input_summary` JSONB, `output_summary` JSONB, `error_message`).

### 3.5 `poem_stanzas` & `poem_lines`
- **`poem_stanzas`**: Explicit stanza records scoped to `(poem_id, analysis_version_id)` (`stanza_number`, `stanza_slug`, `heading`, `rhyme_scheme`, `line_range`, `introduction`, `paraphrase`, `atmosphere`, `connections`, plus `takeaways` & `suggested_questions` JSONB string arrays).
- **`poem_lines`**: Explicit individual lines belonging to a stanza (`line_number`, `line_text`, `explanation`, `evidence_status`, `source_summary`). Unique `(stanza_id, line_number)`.

### 3.6 Normalized Literary Explanation Tables
All explicit relational tables linked via `(stanza_id, user_id) -> poem_stanzas(id, user_id) ON DELETE CASCADE`, each carrying `evidence_status` (`directly_supported | inferred_from_sources | not_covered`) and backward-compatible `source_summary`:
- **`stanza_vocabulary`**: `term`, `definition`
- **`stanza_literary_devices`**: `device_name`, `evidence_quote`, `effect`
- **`stanza_sensory_details`**: `sense` (`Visual | Auditory | Tactile / Atmospheric`), `quote`, `note`
- **`stanza_themes`**: `theme_name`, `rationale`
- **`stanza_interpretations`**: `kind` (`literal_fact | interpretation`), `claim`, `note`

### 3.7 `literary_citations`
Structured traceability linking any literary explanation or chat message to `document_passages` and `source_documents` via **explicit typed composite foreign keys** (avoiding untyped polymorphic `target_id` orphans):
- Seven nullable typed FK columns (`line_id`, `vocabulary_id`, `literary_device_id`, `sensory_detail_id`, `theme_id`, `interpretation_id`, `chat_message_id`), each referencing `(id, poem_id, user_id) ON DELETE CASCADE` on its target table, with `CHECK (num_nonnulls(...) = 1)`.
- Composite passage FK `(passage_id, document_id, poem_id, user_id) -> document_passages(id, document_id, poem_id, user_id) ON DELETE CASCADE`, guaranteeing the cited passage belongs to the cited document, poem, and user.
- Enforces `evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')`.
- Enforces via `CHECK` constraint that `directly_supported` and `inferred_from_sources` rows must have non-null `document_id`, `passage_id`, `source_filename`, `paragraph_index`, and `quoted_excerpt`; only `not_covered` may leave `passage_id` `NULL`.

### 3.8 `visual_bibles`, `stanza_scene_plans`, & `generated_image_assets`
- **`visual_bibles`**: Versioned poem-wide visual direction (`style_direction`, `color_palette` JSONB, `lighting_notes`, `recurring_motifs` JSONB, `continuity_notes`, `is_active`).
- **`stanza_scene_plans`**: Per-stanza visual plan (`stanza_number`, `placeholder_caption`, `visual_brief_summary`, `image_prompt`, `negative_prompt`, `composition_notes` JSONB, `status`).
- **`generated_image_assets`**: Versioned generated assets (`asset_version`, `asset_kind`: `scene_2d | depth_map | splat_3d`, `generation_status`, `storage_bucket`, `storage_path`, `public_or_relative_path`, `mime_type`, `width`, `height`, `model_name`, `generation_metadata` JSONB, `is_active`).

### 3.9 `chat_threads` & `chat_messages`
- **`chat_threads`**: User-owned tutor sessions mapped to unique `langgraph_thread_id` (`chat:{user_id}:{poem_id}:{thread_uuid}`), tracking `active_stanza_number` and optional `analysis_version_id`.
- **`chat_messages`**: Persisted user/assistant conversation turns (`role`, `content`, `stanza_number`, `model_name`, `evidence_status`), decoupled from internal LangGraph checkpoint blobs.

---

## 4. Ownership, Cross-Tenant FK Integrity & RLS Strategy

1. **Composite Ownership Foreign Keys & Triggers**: Parent tables declare `UNIQUE (id, user_id)` / `UNIQUE (id, poem_id, user_id)` and child tables reference `(parent_id, user_id)` / `(parent_id, poem_id, user_id) ON DELETE CASCADE`. Nullable `ON DELETE SET NULL` references (`poems.active_analysis_version_id`, `workflow_runs.analysis_version_id`, `visual_bibles.analysis_version_id`, `chat_threads.analysis_version_id`, `stanza_scene_plans.stanza_id`) are additionally guarded by `BEFORE INSERT OR UPDATE` validation triggers verifying same-poem and same-user ownership.
2. **Row Level Security (RLS)**: Enabled on all 18 `public` tables with explicit `SELECT`, `INSERT`, `UPDATE`, and `DELETE` policies for `authenticated` enforcing `auth.uid() = user_id` (`anon` privileges revoked). `langgraph` schema access is revoked from `PUBLIC`, `anon`, and `authenticated`.
3. **User-Scoped Repositories (`backend/app/db/repositories.py`)**: Normal application operations instantiate repositories bound to the verified `AuthenticatedUser` and `SupabaseUserClient` (never trusting client-supplied `user_id`). Administrative operations are isolated in a separate `AdminMaintenanceRepository` requiring `SupabaseAdminClient`.

---

## 5. LangGraph Checkpoint Schema (`langgraph` schema — Separate from Final Saved Analysis) & Atomic Commit RPC (`0006`)

`0001_initial_core_tables.sql` creates the isolated `langgraph` schema (`CREATE SCHEMA IF NOT EXISTS langgraph;`). `AsyncSafePostgresSaver` (`backend/app/graph/checkpointer.py`) connects with `options=-c%20search_path%3Dlanggraph,public` and initializes LangGraph checkpoint tables strictly inside `langgraph`, isolated from `public` analysis tables.

For publishing finalized literary analyses, `0006_atomic_analysis_commit_rpc.sql` provides `public.commit_poem_analysis(uuid, uuid, jsonb, jsonb)` (`SECURITY INVOKER`, granted to `authenticated`), writing stanzas, lines, annotation rows, typed `literary_citations`, `analysis_versions.status='completed'`, and `poems.active_analysis_version_id` in one atomic PostgreSQL transaction with idempotent re-entry if the target version is already completed.
