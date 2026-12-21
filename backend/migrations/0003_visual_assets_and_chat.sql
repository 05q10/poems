-- Migration 0003: Visual bibles, stanza scene plans, versioned generated image assets,
-- document-grounded tutor chat threads/messages, and completion of typed citation FKs.

-- 1. Poem-level visual continuity bible
CREATE TABLE IF NOT EXISTS public.visual_bibles (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NULL,
    version_number integer NOT NULL,
    style_direction text NOT NULL DEFAULT '',
    color_palette jsonb NOT NULL DEFAULT '[]'::jsonb,
    lighting_notes text NOT NULL DEFAULT '',
    recurring_motifs jsonb NOT NULL DEFAULT '[]'::jsonb,
    continuity_notes text NOT NULL DEFAULT '',
    is_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_visual_bibles_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_visual_bibles_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_visual_bibles_poem_version UNIQUE (poem_id, version_number),
    CONSTRAINT fk_visual_bibles_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_visual_bibles_analysis_version
        FOREIGN KEY (analysis_version_id) REFERENCES public.analysis_versions(id) ON DELETE SET NULL,
    CONSTRAINT chk_visual_bibles_version CHECK (version_number >= 1),
    CONSTRAINT chk_visual_bibles_palette_array CHECK (jsonb_typeof(color_palette) = 'array'),
    CONSTRAINT chk_visual_bibles_motifs_array CHECK (jsonb_typeof(recurring_motifs) = 'array')
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_visual_bibles_one_active_per_poem
    ON public.visual_bibles (poem_id)
    WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_visual_bibles_poem_user_version
    ON public.visual_bibles (poem_id, user_id, version_number DESC);

DROP TRIGGER IF EXISTS trg_visual_bibles_updated_at ON public.visual_bibles;
CREATE TRIGGER trg_visual_bibles_updated_at
    BEFORE UPDATE ON public.visual_bibles
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_visual_bibles_validate_version ON public.visual_bibles;
CREATE TRIGGER trg_visual_bibles_validate_version
    BEFORE INSERT OR UPDATE OF analysis_version_id, poem_id, user_id ON public.visual_bibles
    FOR EACH ROW
    EXECUTE FUNCTION public.validate_analysis_version_owner();

-- Validation helper ensuring stanza_scene_plans.stanza_id belongs to (poem_id, user_id)
CREATE OR REPLACE FUNCTION public.validate_scene_plan_stanza_owner()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.stanza_id IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1
            FROM public.poem_stanzas ps
            WHERE ps.id = NEW.stanza_id
              AND ps.poem_id = NEW.poem_id
              AND ps.user_id = NEW.user_id
        ) THEN
            RAISE EXCEPTION 'stanza_id must belong to the same poem and user';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

-- 2. Per-stanza visual scene plans
CREATE TABLE IF NOT EXISTS public.stanza_scene_plans (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    visual_bible_id uuid NOT NULL,
    stanza_id uuid NULL,
    stanza_number integer NOT NULL,
    placeholder_caption text NOT NULL DEFAULT '',
    visual_brief_summary text NOT NULL DEFAULT '',
    image_prompt text NOT NULL DEFAULT '',
    negative_prompt text NOT NULL DEFAULT '',
    composition_notes jsonb NOT NULL DEFAULT '{}'::jsonb,
    status text NOT NULL DEFAULT 'planned',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_stanza_scene_plans_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_stanza_scene_plans_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_stanza_scene_plans_bible_stanza UNIQUE (visual_bible_id, stanza_number),
    CONSTRAINT fk_stanza_scene_plans_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_scene_plans_bible_owner
        FOREIGN KEY (visual_bible_id, poem_id, user_id)
        REFERENCES public.visual_bibles(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_stanza_scene_plans_stanza
        FOREIGN KEY (stanza_id) REFERENCES public.poem_stanzas(id) ON DELETE SET NULL,
    CONSTRAINT chk_stanza_scene_plans_stanza_number CHECK (stanza_number >= 1),
    CONSTRAINT chk_stanza_scene_plans_status CHECK (status IN ('planned', 'generating', 'ready', 'failed')),
    CONSTRAINT chk_stanza_scene_plans_composition_object CHECK (jsonb_typeof(composition_notes) = 'object')
);

CREATE INDEX IF NOT EXISTS idx_stanza_scene_plans_poem_stanza
    ON public.stanza_scene_plans (poem_id, stanza_number);

DROP TRIGGER IF EXISTS trg_stanza_scene_plans_updated_at ON public.stanza_scene_plans;
CREATE TRIGGER trg_stanza_scene_plans_updated_at
    BEFORE UPDATE ON public.stanza_scene_plans
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_stanza_scene_plans_validate_stanza ON public.stanza_scene_plans;
CREATE TRIGGER trg_stanza_scene_plans_validate_stanza
    BEFORE INSERT OR UPDATE OF stanza_id, poem_id, user_id ON public.stanza_scene_plans
    FOR EACH ROW
    EXECUTE FUNCTION public.validate_scene_plan_stanza_owner();

-- 3. Versioned generated image / depth / 3D assets per stanza scene plan
CREATE TABLE IF NOT EXISTS public.generated_image_assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    scene_plan_id uuid NOT NULL,
    asset_version integer NOT NULL DEFAULT 1,
    asset_kind text NOT NULL DEFAULT 'scene_2d',
    generation_status text NOT NULL DEFAULT 'queued',
    storage_bucket text NULL,
    storage_path text NULL,
    public_or_relative_path text NULL,
    mime_type text NULL,
    width integer NULL,
    height integer NULL,
    model_name text NULL,
    generation_metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_message text NULL,
    is_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_generated_image_assets_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_generated_image_assets_plan_kind_version
        UNIQUE (scene_plan_id, asset_kind, asset_version),
    CONSTRAINT fk_generated_image_assets_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_generated_image_assets_plan_owner
        FOREIGN KEY (scene_plan_id, poem_id, user_id)
        REFERENCES public.stanza_scene_plans(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_generated_image_assets_version CHECK (asset_version >= 1),
    CONSTRAINT chk_generated_image_assets_kind CHECK (asset_kind IN ('scene_2d', 'depth_map', 'splat_3d')),
    CONSTRAINT chk_generated_image_assets_status CHECK (
        generation_status IN ('queued', 'generating', 'ready', 'failed')
    ),
    CONSTRAINT chk_generated_image_assets_metadata_object CHECK (jsonb_typeof(generation_metadata) = 'object')
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_generated_assets_one_active
    ON public.generated_image_assets (scene_plan_id, asset_kind)
    WHERE is_active = true;

CREATE INDEX IF NOT EXISTS idx_generated_image_assets_plan_user_version
    ON public.generated_image_assets (scene_plan_id, user_id, asset_version DESC);

DROP TRIGGER IF EXISTS trg_generated_image_assets_updated_at ON public.generated_image_assets;
CREATE TRIGGER trg_generated_image_assets_updated_at
    BEFORE UPDATE ON public.generated_image_assets
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- 4. Tutor conversation threads (mapped to LangGraph thread_id)
CREATE TABLE IF NOT EXISTS public.chat_threads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    analysis_version_id uuid NULL,
    langgraph_thread_id text NOT NULL,
    active_stanza_number integer NOT NULL DEFAULT 1,
    title text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_chat_threads_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_chat_threads_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT uq_chat_threads_langgraph_thread_id UNIQUE (langgraph_thread_id),
    CONSTRAINT fk_chat_threads_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_chat_threads_analysis_version
        FOREIGN KEY (analysis_version_id) REFERENCES public.analysis_versions(id) ON DELETE SET NULL,
    CONSTRAINT chk_chat_threads_stanza_number CHECK (active_stanza_number >= 1)
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_poem_user
    ON public.chat_threads (poem_id, user_id, updated_at DESC);

DROP TRIGGER IF EXISTS trg_chat_threads_updated_at ON public.chat_threads;
CREATE TRIGGER trg_chat_threads_updated_at
    BEFORE UPDATE ON public.chat_threads
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_chat_threads_validate_version ON public.chat_threads;
CREATE TRIGGER trg_chat_threads_validate_version
    BEFORE INSERT OR UPDATE OF analysis_version_id, poem_id, user_id ON public.chat_threads
    FOR EACH ROW
    EXECUTE FUNCTION public.validate_analysis_version_owner();

-- 5. Persisted UI-facing tutor messages (citations linked via literary_citations.chat_message_id)
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    poem_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    role text NOT NULL,
    content text NOT NULL,
    stanza_number integer NOT NULL DEFAULT 1,
    model_name text NULL,
    evidence_status text NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_chat_messages_id_user UNIQUE (id, user_id),
    CONSTRAINT uq_chat_messages_id_poem_user UNIQUE (id, poem_id, user_id),
    CONSTRAINT fk_chat_messages_poem_owner
        FOREIGN KEY (poem_id, user_id) REFERENCES public.poems(id, user_id) ON DELETE CASCADE,
    CONSTRAINT fk_chat_messages_thread_owner
        FOREIGN KEY (thread_id, poem_id, user_id)
        REFERENCES public.chat_threads(id, poem_id, user_id) ON DELETE CASCADE,
    CONSTRAINT chk_chat_messages_role CHECK (role IN ('user', 'assistant')),
    CONSTRAINT chk_chat_messages_stanza CHECK (stanza_number >= 1),
    CONSTRAINT chk_chat_messages_evidence_status CHECK (
        evidence_status IS NULL
        OR evidence_status IN ('directly_supported', 'inferred_from_sources', 'not_covered')
    )
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_thread_created
    ON public.chat_messages (thread_id, created_at ASC);

-- Complete typed citation FK for chat_messages and enforce exactly-one target row
ALTER TABLE public.literary_citations
    DROP CONSTRAINT IF EXISTS fk_literary_citations_chat_message_owner;

ALTER TABLE public.literary_citations
    ADD CONSTRAINT fk_literary_citations_chat_message_owner
    FOREIGN KEY (chat_message_id, poem_id, user_id)
    REFERENCES public.chat_messages(id, poem_id, user_id)
    ON DELETE CASCADE;

ALTER TABLE public.literary_citations
    DROP CONSTRAINT IF EXISTS chk_literary_citations_exactly_one_target;

ALTER TABLE public.literary_citations
    ADD CONSTRAINT chk_literary_citations_exactly_one_target CHECK (
        num_nonnulls(
            line_id,
            vocabulary_id,
            literary_device_id,
            sensory_detail_id,
            theme_id,
            interpretation_id,
            chat_message_id
        ) = 1
    );

CREATE INDEX IF NOT EXISTS idx_literary_citations_chat_message
    ON public.literary_citations (chat_message_id) WHERE chat_message_id IS NOT NULL;
