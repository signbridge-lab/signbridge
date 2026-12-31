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

    BEGIN
        INSERT INTO public.gloss_kb (embedding_model, entry_id, kind, content, source_ref, embedding)
        VALUES (probe_model, 'wrong', 'example', 'Wrong dimension', 'fixture/wrong', wrong_embedding);
        RAISE EXCEPTION 'Invalid embedding dimensions were accepted';
    EXCEPTION WHEN data_exception THEN
        NULL;
    END;

    RAISE NOTICE 'gloss_kb passed retrieval, model filtering, upsert and dimension checks';
END
$check$;

ROLLBACK;
