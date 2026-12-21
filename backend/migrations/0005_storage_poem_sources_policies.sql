-- Migration 0005: Private Supabase Storage bucket (`poem-sources`) and strict
-- per-user RLS policies on storage.objects.
--
-- Security guarantees:
-- 1. Bucket `poem-sources` is strictly private (`public = false`).
-- 2. Authenticated users can INSERT, SELECT, and DELETE only objects whose first
--    folder segment equals their own `auth.uid()::text`
--    (path layout: `{user_id}/{poem_id}/{document_id}/{filename}`).
-- 3. No UPDATE policy is granted for `poem-sources`, explicitly blocking
--    object overwrites (`x-upsert: true`) and metadata mutation.
-- 4. No `anon` policies are granted; anonymous access is denied by RLS.

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'poem-sources',
    'poem-sources',
    false,
    10485760,
    ARRAY[
        'application/pdf',
        'application/x-pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'text/plain'
    ]
)
ON CONFLICT (id) DO UPDATE
SET
    name = EXCLUDED.name,
    public = false,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;

-- Remove any legacy or permissive policies for this bucket before creating strict ones
DROP POLICY IF EXISTS "poem_sources_select_own" ON storage.objects;
DROP POLICY IF EXISTS "poem_sources_insert_own" ON storage.objects;
DROP POLICY IF EXISTS "poem_sources_update_own" ON storage.objects;
DROP POLICY IF EXISTS "poem_sources_delete_own" ON storage.objects;

-- SELECT: authenticated users can inspect/read only objects in their own `{user_id}/...` folder
CREATE POLICY "poem_sources_select_own"
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'poem-sources'
        AND (storage.foldername(name))[1] = auth.uid()::text
        AND array_length(storage.foldername(name), 1) >= 3
    );

-- INSERT: authenticated users can upload only into their own `{user_id}/{poem_id}/{document_id}/{filename}` path
CREATE POLICY "poem_sources_insert_own"
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'poem-sources'
        AND (storage.foldername(name))[1] = auth.uid()::text
        AND array_length(storage.foldername(name), 1) >= 3
    );

-- UPDATE: intentionally NOT granted to prevent object overwrites / upsert tampering.

-- DELETE: authenticated users can delete only their own objects
CREATE POLICY "poem_sources_delete_own"
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'poem-sources'
        AND (storage.foldername(name))[1] = auth.uid()::text
        AND array_length(storage.foldername(name), 1) >= 3
    );
