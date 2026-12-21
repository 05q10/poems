-- Migration 0004: Enable Row Level Security (RLS) and enforce user-owned access
-- across all public tables.

DO $$
DECLARE
    tbl text;
    tables text[] := ARRAY[
        'poems',
        'source_documents',
        'document_passages',
        'analysis_versions',
        'workflow_runs',
        'poem_stanzas',
        'poem_lines',
        'stanza_vocabulary',
        'stanza_literary_devices',
        'stanza_sensory_details',
        'stanza_themes',
        'stanza_interpretations',
        'literary_citations',
        'visual_bibles',
        'stanza_scene_plans',
        'generated_image_assets',
        'chat_threads',
        'chat_messages'
    ];
BEGIN
    FOREACH tbl IN ARRAY tables LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            EXECUTE format('REVOKE ALL ON public.%I FROM anon;', tbl);
        END IF;

        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.%I TO authenticated;', tbl);
        END IF;

        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);

        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I;', tbl || '_select_own', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR SELECT TO authenticated USING (auth.uid() = user_id);',
            tbl || '_select_own',
            tbl
        );

        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I;', tbl || '_insert_own', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);',
            tbl || '_insert_own',
            tbl
        );

        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I;', tbl || '_update_own', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);',
            tbl || '_update_own',
            tbl
        );

        EXECUTE format('DROP POLICY IF EXISTS %I ON public.%I;', tbl || '_delete_own', tbl);
        EXECUTE format(
            'CREATE POLICY %I ON public.%I FOR DELETE TO authenticated USING (auth.uid() = user_id);',
            tbl || '_delete_own',
            tbl
        );
    END LOOP;
END
$$;

-- Note on Supabase Storage private bucket (`poem-sources`):
-- Storage bucket creation and storage.objects RLS policies will be provisioned in the
-- storage/upload module or Supabase setup step using path prefix:
--   (storage.foldername(name))[1] = auth.uid()::text
