-- Keep the regular workspace usable on installations without pgvector.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') THEN
        CREATE TABLE IF NOT EXISTS forge.rag_vectors (
            chunk_id bigint PRIMARY KEY REFERENCES forge.rag_chunks(id) ON DELETE CASCADE,
            encoder text NOT NULL,
            embedding vector(384) NOT NULL
        );
    END IF;
END $$;
