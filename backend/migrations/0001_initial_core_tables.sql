-- Migration 0001: Extensions, isolated LangGraph schema, core poem projects,
-- retained source documents, and deterministic extracted passages.
-- Note: Do NOT make pgvector mandatory here; deterministic tsvector full-text
-- search is used first, while pgvector remains an optional future enhancement.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Dedicated schema for LangGraph Postgres checkpoints, isolated from final
-- verified poem analysis tables in public.
CREATE SCHEMA IF NOT EXISTS langgraph;

DO $$
BEGIN
    REVOKE ALL ON SCHEMA langgraph FROM PUBLIC;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON SCHEMA langgraph FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON SCHEMA langgraph FROM authenticated;
    END IF;
END
$$;

-- Shared updated_at trigger helper
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$;

-- 1. User-owned poem projects (aligned with PoemEntry & PoemMetadata)
CREATE TABLE IF NOT EXISTS public.poems (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    slug text NOT NULL,
    title text NOT NULL,
    author text NOT NULL,
    written_year integer NULL,
    written_location text NULL,
    published_first text NULL,
    collection text NULL,
    form text NULL,
    meter text NULL,
    rhyme_pattern text NULL,
    canonical_source text NULL,
    opening_lines jsonb NOT NULL DEFAULT '[]'::jsonb,
    summary text NOT NULL DEFAULT '',
    textual_variants jsonb NOT NULL DEFAULT '[]'::jsonb,
    artistic_continuity_note text NOT NULL DEFAULT '',
    manifest_url text NULL,
    active_analysis_version_id uuid NULL,
    status text NOT NULL DEFAULT 'draft',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_poems_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_poems_user_slug UNIQUE (user_id, slug),
    CONSTRAINT chk_poems_status CHECK (status IN ('draft', 'ingesting', 'analyzing', 'ready', 'failed')),
    CONSTRAINT chk_poems_opening_lines_array CHECK (jsonb_typeof(opening_lines) = 'array'),
    CONSTRAINT chk_poems_textual_variants_array CHECK (jsonb_typeof(textual_variants) = 'array')
);

CREATE INDEX IF NOT EXISTS idx_poems_user_updated
    ON public.poems (user_id, updated_at DESC);

CREATE INDEX IF NOT EXISTS idx_poems_user_status
    ON public.poems (user_id, status);

DROP TRIGGER IF EXISTS trg_poems_updated_at ON public.poems;
CREATE TRIGGER trg_poems_updated_at
    BEFORE UPDATE ON public.poems
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- 2. Uploaded source documents retained in private Supabase Storage (PDF, DOCX, TXT)
CREATE TABLE IF NOT EXISTS public.source_documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    filename text NOT NULL,
    file_type text NOT NULL,
    mime_type text NOT NULL,
    size_bytes bigint NOT NULL,
    sha256_checksum text NOT NULL,
    storage_bucket text NOT NULL DEFAULT 'poem-sources',
    storage_path text NOT NULL,
    parse_status text NOT NULL DEFAULT 'pending',
    page_count integer NULL,
    paragraph_count integer NULL,
    parse_error text NULL,
    parsed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_source_documents_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_source_documents_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_source_documents_storage_path UNIQUE (storage_path),
    CONSTRAINT fk_source_documents_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_source_documents_file_type CHECK (file_type IN ('pdf', 'docx', 'txt')),
    CONSTRAINT chk_source_documents_size_bytes CHECK (size_bytes >= 0),
    CONSTRAINT chk_source_documents_parse_status CHECK (parse_status IN ('pending', 'parsing', 'parsed', 'failed')),
    CONSTRAINT chk_source_documents_counts CHECK (
        (page_count IS NULL OR page_count >= 0)
        AND (paragraph_count IS NULL OR paragraph_count >= 0)
    )
);

CREATE INDEX IF NOT EXISTS idx_source_documents_poem_user
    ON public.source_documents (poem_id, user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_source_documents_checksum
    ON public.source_documents (poem_id, sha256_checksum);

DROP TRIGGER IF EXISTS trg_source_documents_updated_at ON public.source_documents;
CREATE TRIGGER trg_source_documents_updated_at
    BEFORE UPDATE ON public.source_documents
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- 3. Deterministic extracted passages with page & paragraph references
CREATE TABLE IF NOT EXISTS public.document_passages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    document_id uuid NOT NULL,
    filename text NOT NULL,
    page_number integer NULL,
    paragraph_index integer NOT NULL,
    line_start integer NULL,
    line_end integer NULL,
    char_start integer NOT NULL,
    char_end integer NOT NULL,
    section_heading text NULL,
    passage_text text NOT NULL,
    search_tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', passage_text)) STORED,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_document_passages_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_document_passages_id_doc_poem_user UNIQUE (id, document_id, poem_id, user_id),
    CONSTRAINT fk_document_passages_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_document_passages_document_owner
        FOREIGN KEY (document_id, poem_id, user_id)
        REFERENCES public.source_documents(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_document_passages_refs CHECK (
        (page_number IS NULL OR page_number >= 1)
        AND paragraph_index >= 1
        AND (line_start IS NULL OR line_start >= 1)
        AND (line_end IS NULL OR line_start IS NULL OR line_end >= line_start)
        AND char_start >= 0
        AND char_end >= char_start
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_passages_location
    ON public.document_passages (document_id, COALESCE(page_number, 0), paragraph_index);

CREATE INDEX IF NOT EXISTS idx_document_passages_poem_doc
    ON public.document_passages (poem_id, document_id);

CREATE INDEX IF NOT EXISTS idx_document_passages_poem_user_order
    ON public.document_passages (poem_id, user_id, created_at ASC, page_number ASC, paragraph_index ASC);

CREATE INDEX IF NOT EXISTS idx_document_passages_search_tsv
    ON public.document_passages USING GIN (search_tsv);
