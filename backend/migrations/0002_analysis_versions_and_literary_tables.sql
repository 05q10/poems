-- Migration 0002: Analysis versioning, workflow run tracking, explicit stanza & line
-- tables, normalized literary explanation tables, and typed source citations.

-- 1. Versioned snapshots of verified poem literary analyses
CREATE TABLE IF NOT EXISTS public.analysis_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    version_number integer NOT NULL,
    status text NOT NULL DEFAULT 'pending',
    source_snapshot_hash text NULL,
    model_name text NULL,
    langgraph_thread_id text NULL,
    error_message text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz NULL,
    CONSTRAINT uq_analysis_versions_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_analysis_versions_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_analysis_versions_poem_version UNIQUE (poem_id, version_number),
    CONSTRAINT fk_analysis_versions_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_analysis_versions_number CHECK (version_number >= 1),
    CONSTRAINT chk_analysis_versions_status CHECK (
        status IN ('pending', 'running', 'completed', 'failed', 'superseded')
    )
);

CREATE INDEX IF NOT EXISTS idx_analysis_versions_poem_user
    ON public.analysis_versions (poem_id, user_id, version_number DESC);

-- Link poems.active_analysis_version_id now that analysis_versions exists,
-- and enforce same-poem + same-user ownership on active_analysis_version_id.
ALTER TABLE public.poems
    DROP CONSTRAINT IF EXISTS fk_poems_active_analysis_version;

ALTER TABLE public.poems
    ADD CONSTRAINT fk_poems_active_analysis_version
    FOREIGN KEY (active_analysis_version_id)
    REFERENCES public.analysis_versions(id)
    ON DELETE SET NULL;

CREATE OR REPLACE FUNCTION public.validate_poem_active_version()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.active_analysis_version_id IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1
            FROM public.analysis_versions av
            WHERE av.id = NEW.active_analysis_version_id
              AND av.poem_id = NEW.id
              AND av.user_id = NEW.user_id
        ) THEN
            RAISE EXCEPTION 'active_analysis_version_id must belong to the same poem and user';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_poems_validate_active_version ON public.poems;
CREATE TRIGGER trg_poems_validate_active_version
    BEFORE INSERT OR UPDATE OF active_analysis_version_id, user_id ON public.poems
    FOR EACH ROW
    EXECUTE FUNCTION public.validate_poem_active_version();

-- Shared trigger helper validating nullable analysis_version_id belongs to (poem_id, user_id)
CREATE OR REPLACE FUNCTION public.validate_analysis_version_owner()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.analysis_version_id IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1
            FROM public.analysis_versions av
            WHERE av.id = NEW.analysis_version_id
              AND av.poem_id = NEW.poem_id
              AND av.user_id = NEW.user_id
        ) THEN
            RAISE EXCEPTION 'analysis_version_id must belong to the same poem and user';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

-- 2. Workflow execution history across parse, analysis, visual planning, and image generation
CREATE TABLE IF NOT EXISTS public.workflow_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NULL,
    workflow_type text NOT NULL,
    status text NOT NULL DEFAULT 'queued',
    langgraph_thread_id text NULL,
    langsmith_run_id text NULL,
    current_step text NULL,
    input_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    output_summary jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_message text NULL,
    started_at timestamptz NULL,
    completed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_workflow_runs_id_user UNIQUE (id, user_id),
    CONSTRAINT fk_workflow_runs_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_workflow_runs_analysis_version
        FOREIGN KEY (analysis_version_id) REFERENCES public.analysis_versions(id) ON DELETE SET NULL,
    CONSTRAINT chk_workflow_runs_type CHECK (
        workflow_type IN ('document_parse', 'poem_analysis', 'visual_planning', 'image_generation')
    ),
    CONSTRAINT chk_workflow_runs_status CHECK (
        status IN ('queued', 'running', 'completed', 'failed', 'cancelled')
    ),
    CONSTRAINT chk_workflow_runs_input_object CHECK (jsonb_typeof(input_summary) = 'object'),
    CONSTRAINT chk_workflow_runs_output_object CHECK (jsonb_typeof(output_summary) = 'object')
);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_poem_user
    ON public.workflow_runs (poem_id, user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_status
    ON public.workflow_runs (status, workflow_type);

DROP TRIGGER IF EXISTS trg_workflow_runs_updated_at ON public.workflow_runs;
CREATE TRIGGER trg_workflow_runs_updated_at
    BEFORE UPDATE ON public.workflow_runs
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_workflow_runs_validate_version ON public.workflow_runs;
CREATE TRIGGER trg_workflow_runs_validate_version
    BEFORE INSERT OR UPDATE OF analysis_version_id, poem_id, user_id ON public.workflow_runs
    FOR EACH ROW
    EXECUTE FUNCTION public.validate_analysis_version_owner();

-- 3. Poem stanzas (aligned with StanzaData in content/types.ts)
CREATE TABLE IF NOT EXISTS public.poem_stanzas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NOT NULL,
    stanza_number integer NOT NULL,
    stanza_slug text NOT NULL,
    heading text NOT NULL,
    rhyme_scheme text NOT NULL DEFAULT '',
    line_range text NOT NULL DEFAULT '',
    introduction text NOT NULL DEFAULT '',
    paraphrase text NOT NULL DEFAULT '',
    atmosphere text NOT NULL DEFAULT '',
    connections text NOT NULL DEFAULT '',
    takeaways jsonb NOT NULL DEFAULT '[]'::jsonb,
    suggested_questions jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_poem_stanzas_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_poem_stanzas_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_poem_stanzas_version_number UNIQUE (analysis_version_id, stanza_number),
    CONSTRAINT uq_poem_stanzas_version_slug UNIQUE (analysis_version_id, stanza_slug),
    CONSTRAINT fk_poem_stanzas_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_poem_stanzas_version_owner
        FOREIGN KEY (analysis_version_id, poem_id, user_id)
        REFERENCES public.analysis_versions(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_poem_stanzas_number CHECK (stanza_number >= 1),
    CONSTRAINT chk_poem_stanzas_takeaways_array CHECK (jsonb_typeof(takeaways) = 'array'),
    CONSTRAINT chk_poem_stanzas_questions_array CHECK (jsonb_typeof(suggested_questions) = 'array')
);

CREATE INDEX IF NOT EXISTS idx_poem_stanzas_poem_version
    ON public.poem_stanzas (poem_id, analysis_version_id, stanza_number);

DROP TRIGGER IF EXISTS trg_poem_stanzas_updated_at ON public.poem_stanzas;
CREATE TRIGGER trg_poem_stanzas_updated_at
    BEFORE UPDATE ON public.poem_stanzas
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- 4. Individual poem lines & line-level explanations (LineExplanation)
CREATE TABLE IF NOT EXISTS public.poem_lines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    line_number integer NOT NULL,
    line_text text NOT NULL,
    explanation text NOT NULL,
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_poem_lines_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_poem_lines_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_poem_lines_stanza_number UNIQUE (stanza_id, line_number),
    CONSTRAINT fk_poem_lines_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_poem_lines_version_owner
        FOREIGN KEY (analysis_version_id, poem_id, user_id)
        REFERENCES public.analysis_versions(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_poem_lines_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_poem_lines_number CHECK (line_number >= 1),
    CONSTRAINT chk_poem_lines_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_poem_lines_stanza_order
    ON public.poem_lines (stanza_id, line_number);

-- 5. Vocabulary items per stanza (VocabularyItem)
CREATE TABLE IF NOT EXISTS public.stanza_vocabulary (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    term text NOT NULL,
    definition text NOT NULL,
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_vocabulary_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_vocabulary_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_stanza_vocabulary_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_vocabulary_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_stanza_vocabulary_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_stanza_vocabulary_stanza_order
    ON public.stanza_vocabulary (stanza_id, sort_order);

-- 6. Literary devices per stanza (LiteraryDevice)
CREATE TABLE IF NOT EXISTS public.stanza_literary_devices (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    device_name text NOT NULL,
    evidence_quote text NOT NULL,
    effect text NOT NULL,
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_devices_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_devices_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_stanza_devices_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_devices_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_stanza_devices_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_stanza_devices_stanza_order
    ON public.stanza_literary_devices (stanza_id, sort_order);

-- 7. Sensory details per stanza (SensoryDetail)
CREATE TABLE IF NOT EXISTS public.stanza_sensory_details (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    sense text NOT NULL,
    quote text NOT NULL,
    note text NOT NULL,
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_sensory_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_sensory_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_stanza_sensory_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_sensory_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_stanza_sensory_sense CHECK (
        sense IN ('Visual', 'Auditory', 'Tactile / Atmospheric')
    ),
    CONSTRAINT chk_stanza_sensory_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_stanza_sensory_stanza_order
    ON public.stanza_sensory_details (stanza_id, sort_order);

-- 8. Themes per stanza (aligned with StanzaData.themes + traceable rationale)
CREATE TABLE IF NOT EXISTS public.stanza_themes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    theme_name text NOT NULL,
    rationale text NOT NULL DEFAULT '',
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_themes_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_themes_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_stanza_themes_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_themes_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_stanza_themes_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_stanza_themes_stanza_order
    ON public.stanza_themes (stanza_id, sort_order);

-- 9. Literal facts vs. symbolic interpretations per stanza (LiteralVsInterpretation)
CREATE TABLE IF NOT EXISTS public.stanza_interpretations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    stanza_id uuid NOT NULL,
    kind text NOT NULL,
    claim text NOT NULL,
    note text NOT NULL DEFAULT '',
    evidence_status text NOT NULL,
    source_summary text NOT NULL DEFAULT '',
    sort_order integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_interpretations_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_interpretations_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_stanza_interpretations_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_interpretations_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_stanza_interpretations_kind CHECK (kind IN ('literal_fact', 'interpretation')),
    CONSTRAINT chk_stanza_interpretations_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_stanza_interpretations_stanza_kind
    ON public.stanza_interpretations (stanza_id, kind, sort_order);

-- 10. Structured source citations using explicit typed composite foreign keys
-- (chat_message_id FK & single-target CHECK finalized in 0003 after chat_messages exists).
CREATE TABLE IF NOT EXISTS public.literary_citations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NULL,
    stanza_id uuid NULL,
    line_id uuid NULL,
    vocabulary_id uuid NULL,
    literary_device_id uuid NULL,
    sensory_detail_id uuid NULL,
    theme_id uuid NULL,
    interpretation_id uuid NULL,
    chat_message_id uuid NULL,
    evidence_status text NOT NULL,
    document_id uuid NULL,
    passage_id uuid NULL,
    source_filename text NULL,
    page_number integer NULL,
    paragraph_index integer NULL,
    quoted_excerpt text NULL,
    confidence real NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_literary_citations_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_version_owner
        FOREIGN KEY (analysis_version_id, poem_id, user_id)
        REFERENCES public.analysis_versions(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_stanza_owner
        FOREIGN KEY (stanza_id, poem_id, user_id)
        REFERENCES public.poem_stanzas(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_line_owner
        FOREIGN KEY (line_id, poem_id, user_id)
        REFERENCES public.poem_lines(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_vocab_owner
        FOREIGN KEY (vocabulary_id, poem_id, user_id)
        REFERENCES public.stanza_vocabulary(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_device_owner
        FOREIGN KEY (literary_device_id, poem_id, user_id)
        REFERENCES public.stanza_literary_devices(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_sensory_owner
        FOREIGN KEY (sensory_detail_id, poem_id, user_id)
        REFERENCES public.stanza_sensory_details(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_theme_owner
        FOREIGN KEY (theme_id, poem_id, user_id)
        REFERENCES public.stanza_themes(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_interpretation_owner
        FOREIGN KEY (interpretation_id, poem_id, user_id)
        REFERENCES public.stanza_interpretations(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_document_owner
        FOREIGN KEY (document_id, poem_id, user_id)
        REFERENCES public.source_documents(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_literary_citations_passage_owner
        FOREIGN KEY (passage_id, document_id, poem_id, user_id)
        REFERENCES public.document_passages(id, document_id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_literary_citations_evidence_status CHECK (
        evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    ),
    CONSTRAINT chk_literary_citations_traceability CHECK (
        evidence_status = 'not_covered'
        OR (
            document_id IS NOT NULL
            AND passage_id IS NOT NULL
            AND source_filename IS NOT NULL
            AND paragraph_index IS NOT NULL
            AND quoted_excerpt IS NOT NULL
        )
    )
);

CREATE INDEX IF NOT EXISTS idx_literary_citations_line
    ON public.literary_citations (line_id) WHERE line_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_vocab
    ON public.literary_citations (vocabulary_id) WHERE vocabulary_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_device
    ON public.literary_citations (literary_device_id) WHERE literary_device_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_sensory
    ON public.literary_citations (sensory_detail_id) WHERE sensory_detail_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_theme
    ON public.literary_citations (theme_id) WHERE theme_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_interpretation
    ON public.literary_citations (interpretation_id) WHERE interpretation_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_literary_citations_poem_passage
    ON public.literary_citations (poem_id, passage_id);
