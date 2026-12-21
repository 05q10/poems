-- Migration 0006: Atomic transactional RPC for committing verified poem literary analysis.
-- Executes as SECURITY INVOKER so Supabase RLS (`auth.uid() = user_id`) and
-- composite ownership constraints remain enforced inside a single PostgreSQL transaction.

CREATE OR REPLACE FUNCTION public.commit_poem_analysis(
    p_poem_id uuid,
    p_analysis_version_id uuid,
    p_metadata jsonb,
    p_stanzas jsonb
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
    v_user_id uuid;
    v_version_status text;
    v_stanza jsonb;
    v_stanza_id uuid;
    v_line jsonb;
    v_line_id uuid;
    v_vocab jsonb;
    v_vocab_id uuid;
    v_device jsonb;
    v_device_id uuid;
    v_sensory jsonb;
    v_sensory_id uuid;
    v_theme jsonb;
    v_theme_id uuid;
    v_interp jsonb;
    v_interp_id uuid;
    v_citation jsonb;
    v_idx integer;
    v_stanza_count integer := 0;
BEGIN
    v_user_id := auth.uid();
    IF v_user_id IS NULL THEN
        RAISE EXCEPTION 'Authentication required to commit poem analysis';
    END IF;

    -- Lock target poem and version rows to serialize concurrent commits
    PERFORM 1
    FROM public.poems
    WHERE id = p_poem_id AND user_id = v_user_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Poem not found or access denied';
    END IF;

    SELECT status INTO v_version_status
    FROM public.analysis_versions
    WHERE id = p_analysis_version_id
      AND poem_id = p_poem_id
      AND user_id = v_user_id
    FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Analysis version not found or access denied';
    END IF;

    -- Idempotent exit if this analysis version is already finalized
    IF v_version_status = 'completed' THEN
        SELECT COUNT(*) INTO v_stanza_count
        FROM public.poem_stanzas
        WHERE analysis_version_id = p_analysis_version_id AND user_id = v_user_id;

        RETURN jsonb_build_object(
            'already_completed', true,
            'analysis_version_id', p_analysis_version_id,
            'stanza_count', v_stanza_count
        );
    END IF;

    IF p_stanzas IS NULL OR jsonb_typeof(p_stanzas) <> 'array' OR jsonb_array_length(p_stanzas) = 0 THEN
        RAISE EXCEPTION 'p_stanzas must be a non-empty JSON array';
    END IF;

    -- Clean any partial rows on retry for this uncommitted version
    DELETE FROM public.poem_stanzas
    WHERE analysis_version_id = p_analysis_version_id
      AND poem_id = p_poem_id
      AND user_id = v_user_id;

    -- Mark older completed versions for this poem as superseded
    UPDATE public.analysis_versions
    SET status = 'superseded'
    WHERE poem_id = p_poem_id
      AND user_id = v_user_id
      AND id <> p_analysis_version_id
      AND status = 'completed';

    FOR v_stanza IN SELECT value FROM jsonb_array_elements(p_stanzas) LOOP
        v_stanza_count := v_stanza_count + 1;

        INSERT INTO public.poem_stanzas (
            user_id,
            poem_id,
            analysis_version_id,
            stanza_number,
            stanza_slug,
            heading,
            rhyme_scheme,
            line_range,
            introduction,
            paraphrase,
            atmosphere,
            connections,
            takeaways,
            suggested_questions
        )
        VALUES (
            v_user_id,
            p_poem_id,
            p_analysis_version_id,
            (v_stanza->>'number')::integer,
            v_stanza->>'id',
            COALESCE(v_stanza->>'heading', ''),
            COALESCE(v_stanza->>'rhymeScheme', ''),
            COALESCE(v_stanza->>'lineRange', ''),
            COALESCE(v_stanza->>'introduction', ''),
            COALESCE(v_stanza->>'paraphrase', ''),
            COALESCE(v_stanza->>'atmosphere', ''),
            COALESCE(v_stanza->>'connections', ''),
            COALESCE(v_stanza->'takeaways', '[]'::jsonb),
            COALESCE(v_stanza->'suggestedQuestions', '[]'::jsonb)
        )
        RETURNING id INTO v_stanza_id;

        -- 1. Lines + line citations
        FOR v_line IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'lines', '[]'::jsonb)) LOOP
            INSERT INTO public.poem_lines (
                user_id, poem_id, analysis_version_id, stanza_id,
                line_number, line_text, explanation, evidence_status, source_summary
            )
            VALUES (
                v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id,
                (v_line->>'lineNumber')::integer,
                v_line->>'text',
                v_line->>'explanation',
                v_line->>'evidenceStatus',
                COALESCE(v_line->>'source', '')
            )
            RETURNING id INTO v_line_id;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_line->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, line_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_line_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;

        -- 2. Vocabulary + citations
        v_idx := 0;
        FOR v_vocab IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'vocabulary', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_vocabulary (
                user_id, poem_id, stanza_id, term, definition, evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                v_vocab->>'term', v_vocab->>'definition',
                v_vocab->>'evidenceStatus', COALESCE(v_vocab->>'source', ''), v_idx
            )
            RETURNING id INTO v_vocab_id;
            v_idx := v_idx + 1;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_vocab->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, vocabulary_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_vocab_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;

        -- 3. Literary devices + citations
        v_idx := 0;
        FOR v_device IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'literaryDevices', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_literary_devices (
                user_id, poem_id, stanza_id, device_name, evidence_quote, effect,
                evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                v_device->>'name', v_device->>'evidence', v_device->>'effect',
                v_device->>'evidenceStatus', COALESCE(v_device->>'source', ''), v_idx
            )
            RETURNING id INTO v_device_id;
            v_idx := v_idx + 1;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_device->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, literary_device_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_device_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;

        -- 4. Sensory imagery + citations
        v_idx := 0;
        FOR v_sensory IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'imagery', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_sensory_details (
                user_id, poem_id, stanza_id, sense, quote, note,
                evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                v_sensory->>'sense', v_sensory->>'quote', v_sensory->>'note',
                v_sensory->>'evidenceStatus', COALESCE(v_sensory->>'source', ''), v_idx
            )
            RETURNING id INTO v_sensory_id;
            v_idx := v_idx + 1;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_sensory->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, sensory_detail_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_sensory_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;

        -- 5. Traceable themes + citations
        v_idx := 0;
        FOR v_theme IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'themeDetails', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_themes (
                user_id, poem_id, stanza_id, theme_name, rationale,
                evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                v_theme->>'theme', COALESCE(v_theme->>'rationale', ''),
                v_theme->>'evidenceStatus', COALESCE(v_theme->>'source', ''), v_idx
            )
            RETURNING id INTO v_theme_id;
            v_idx := v_idx + 1;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_theme->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, theme_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_theme_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;

        -- 6. Literal facts
        v_idx := 0;
        FOR v_interp IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'literalVsInterpretation'->'literalFacts', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_interpretations (
                user_id, poem_id, stanza_id, kind, claim, note, evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                'literal_fact', v_interp #>> '{}', '', 'directly_supported', '', v_idx
            );
            v_idx := v_idx + 1;
        END LOOP;

        -- 7. Symbolic / interpretive claims + citations
        v_idx := 0;
        FOR v_interp IN SELECT value FROM jsonb_array_elements(COALESCE(v_stanza->'literalVsInterpretation'->'interpretations', '[]'::jsonb)) LOOP
            INSERT INTO public.stanza_interpretations (
                user_id, poem_id, stanza_id, kind, claim, note, evidence_status, source_summary, sort_order
            )
            VALUES (
                v_user_id, p_poem_id, v_stanza_id,
                'interpretation', v_interp->>'claim', COALESCE(v_interp->>'note', ''),
                v_interp->>'evidenceStatus', COALESCE(v_interp->>'source', ''), v_idx
            )
            RETURNING id INTO v_interp_id;
            v_idx := v_idx + 1;

            FOR v_citation IN SELECT value FROM jsonb_array_elements(COALESCE(v_interp->'citations', '[]'::jsonb)) LOOP
                INSERT INTO public.literary_citations (
                    user_id, poem_id, analysis_version_id, stanza_id, interpretation_id,
                    evidence_status, document_id, passage_id, source_filename,
                    page_number, paragraph_index, quoted_excerpt, confidence
                )
                VALUES (
                    v_user_id, p_poem_id, p_analysis_version_id, v_stanza_id, v_interp_id,
                    v_citation->>'evidenceStatus',
                    NULLIF(v_citation->>'documentId', '')::uuid,
                    NULLIF(v_citation->>'passageId', '')::uuid,
                    v_citation->>'filename',
                    NULLIF(v_citation->>'pageNumber', '')::integer,
                    NULLIF(v_citation->>'paragraphIndex', '')::integer,
                    v_citation->>'quotedExcerpt',
                    NULLIF(v_citation->>'confidence', '')::real
                );
            END LOOP;
        END LOOP;
    END LOOP;

    -- Finalize version and promote active version on poems atomically
    UPDATE public.analysis_versions
    SET status = 'completed',
        error_message = NULL,
        completed_at = now()
    WHERE id = p_analysis_version_id
      AND poem_id = p_poem_id
      AND user_id = v_user_id;

    UPDATE public.poems
    SET active_analysis_version_id = p_analysis_version_id,
        status = 'ready',
        form = COALESCE(NULLIF(p_metadata->>'form', ''), form),
        meter = COALESCE(NULLIF(p_metadata->>'meter', ''), meter),
        rhyme_pattern = COALESCE(NULLIF(p_metadata->>'rhymePattern', ''), rhyme_pattern),
        canonical_source = COALESCE(NULLIF(p_metadata->>'canonicalSource', ''), canonical_source),
        opening_lines = COALESCE(p_metadata->'openingLines', opening_lines),
        summary = COALESCE(NULLIF(p_metadata->>'summary', ''), summary),
        textual_variants = COALESCE(p_metadata->'textualVariants', textual_variants)
    WHERE id = p_poem_id
      AND user_id = v_user_id;

    RETURN jsonb_build_object(
        'already_completed', false,
        'analysis_version_id', p_analysis_version_id,
        'stanza_count', v_stanza_count
    );
END;
$$;

DO $$
BEGIN
    REVOKE ALL ON FUNCTION public.commit_poem_analysis(uuid, uuid, jsonb, jsonb) FROM PUBLIC;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION public.commit_poem_analysis(uuid, uuid, jsonb, jsonb) FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        GRANT EXECUTE ON FUNCTION public.commit_poem_analysis(uuid, uuid, jsonb, jsonb) TO authenticated;
    END IF;
END
$$;
