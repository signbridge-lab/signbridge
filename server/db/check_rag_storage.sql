\set ON_ERROR_STOP on

BEGIN;

DO $check$
DECLARE
    dimensions integer;
    probe_model text := 'rag-smoke-' || gen_random_uuid()::text;
    query_embedding public.vector;
    near_embedding public.vector;
    far_embedding public.vector;
    wrong_embedding public.vector;
    found_entry text;
    found_source text;
    found_section text;
BEGIN
    SELECT atttypmod INTO STRICT dimensions
    FROM pg_attribute
    WHERE attrelid = 'public.gloss_kb'::regclass
        AND attname = 'embedding'
        AND NOT attisdropped;

    IF dimensions < 2 THEN
        RAISE EXCEPTION 'The smoke test needs at least two dimensions';
    END IF;

    query_embedding := (ARRAY[1.0::real, 0.0::real] || array_fill(0.0::real, ARRAY[dimensions - 2]))::public.vector;
    near_embedding := (ARRAY[0.9::real, 0.1::real] || array_fill(0.0::real, ARRAY[dimensions - 2]))::public.vector;
    far_embedding := (ARRAY[0.0::real, 1.0::real] || array_fill(0.0::real, ARRAY[dimensions - 2]))::public.vector;
    wrong_embedding := (ARRAY[1.0::real] || array_fill(0.0::real, ARRAY[dimensions - 2]))::public.vector;

    INSERT INTO public.gloss_kb (embedding_model, entry_id, kind, content, source_ref, embedding)
    VALUES
        (probe_model, 'near', 'example', 'Probe', 'fixture/near', near_embedding),
        (probe_model, 'rule', 'rule', 'Different kind', 'fixture/rule', query_embedding),
        (probe_model, 'far', 'example', 'Other example', 'fixture/far', far_embedding),
        (probe_model || '-other', 'other', 'example', 'Different model', 'fixture/other', query_embedding);

    INSERT INTO public.gloss_kb (embedding_model, entry_id, kind, content, source_ref, embedding)
    VALUES (probe_model, 'near', 'example', 'Updated probe', 'fixture/near', near_embedding)
    ON CONFLICT (embedding_model, entry_id) DO UPDATE SET content = EXCLUDED.content;

    SELECT entry_id INTO found_entry
    FROM public.gloss_kb
    WHERE embedding_model = probe_model AND kind = 'example'
    ORDER BY embedding <=> query_embedding
    LIMIT 1;
    IF found_entry IS DISTINCT FROM 'near' THEN
        RAISE EXCEPTION 'Gloss retrieval returned %', found_entry;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM public.gloss_kb
        WHERE embedding_model = probe_model AND entry_id = 'near' AND content = 'Updated probe'
    ) THEN
        RAISE EXCEPTION 'Gloss upsert did not update the existing row';
    END IF;

    INSERT INTO public.doc_chunks (embedding_model, source_path, chunk_no, section_title, content, embedding)
    VALUES
        (probe_model, 'docs/near.md', 0, 'Target section', 'Probe', near_embedding),
        (probe_model, 'docs/far.md', 0, 'Other section', 'Another probe', far_embedding),
        (probe_model || '-other', 'docs/other.md', 0, 'Other model', 'Different model', query_embedding);

    SELECT source_path, section_title INTO found_source, found_section
    FROM public.doc_chunks
    WHERE embedding_model = probe_model
    ORDER BY embedding <=> query_embedding
    LIMIT 1;
    IF found_source IS DISTINCT FROM 'docs/near.md' OR found_section IS DISTINCT FROM 'Target section' THEN
        RAISE EXCEPTION 'Document retrieval yielded an unexpected citation';
    END IF;

    BEGIN
        INSERT INTO public.doc_chunks (embedding_model, source_path, chunk_no, section_title, content, embedding)
        VALUES (probe_model, 'docs/wrong.md', 0, '', 'Wrong dimension', wrong_embedding);
        RAISE EXCEPTION 'Invalid embedding dimensions were accepted';
    EXCEPTION WHEN data_exception THEN
        NULL;
    END;

    RAISE NOTICE 'Both RAG tables passed retrieval, model filtering, citation, upsert and dimension checks';
END
$check$;

ROLLBACK;
