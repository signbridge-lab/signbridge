\set ON_ERROR_STOP on

BEGIN;
SELECT :'embedding_dimensions'::integer AS rag_dimensions \gset
SELECT pg_advisory_xact_lock(hashtext('signbridge:001_rag_storage'));
SELECT set_config('signbridge.rag_dimensions', :'rag_dimensions', true) AS rag_config \gset

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

CREATE TABLE IF NOT EXISTS public.gloss_kb (
    embedding_model text NOT NULL CHECK (btrim(embedding_model) <> ''),
    entry_id text NOT NULL CHECK (btrim(entry_id) <> ''),
    kind text NOT NULL CHECK (kind IN ('dictionary', 'rule', 'example')),
    content text NOT NULL CHECK (btrim(content) <> ''),
    source_ref text NOT NULL CHECK (btrim(source_ref) <> ''),
    metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(metadata) = 'object'),
    embedding public.vector(:rag_dimensions) NOT NULL CHECK (public.vector_norm(embedding) > 0),
    PRIMARY KEY (embedding_model, entry_id)
);

DO $verify$
DECLARE
    required_dimensions constant integer := current_setting('signbridge.rag_dimensions')::integer;
BEGIN
    IF (
        SELECT count(*)
        FROM pg_attribute
        WHERE attrelid = 'public.gloss_kb'::regclass
            AND attname = 'embedding'
            AND NOT attisdropped
            AND atttypid = 'public.vector'::regtype
            AND atttypmod = required_dimensions
    ) <> 1 THEN
        RAISE EXCEPTION 'gloss_kb.embedding must have type vector(%)', required_dimensions;
    END IF;
END
$verify$;

COMMIT;
