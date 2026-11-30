CREATE EXTENSION IF NOT EXISTS vector;

-- RAG chunks (narrative PoP / advisory text). Doses never live here.
CREATE TABLE IF NOT EXISTS chunks (
    id            TEXT PRIMARY KEY,          -- "<source_id>:p<page>:<n>"
    source_id     TEXT NOT NULL,
    publisher     TEXT,
    doc_date      DATE,
    crop          TEXT,
    pest_or_disease TEXT,
    state         TEXT,
    district      TEXT,
    season        TEXT,
    language      TEXT,
    page          INT,
    url           TEXT,
    valid_until   DATE,
    text          TEXT NOT NULL,
    gloss_en      TEXT,
    embedding     vector(1024),              -- BGE-M3
    tsv           tsvector GENERATED ALWAYS AS (
                    to_tsvector('simple', coalesce(text,'') || ' ' || coalesce(gloss_en,''))
                  ) STORED
);
CREATE INDEX IF NOT EXISTS chunks_tsv_idx ON chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS chunks_emb_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_crop_idx ON chunks (crop, state);

CREATE TABLE IF NOT EXISTS audit (
    id           BIGSERIAL PRIMARY KEY,
    created_at   TIMESTAMPTZ DEFAULT now(),
    farmer_hash  TEXT NOT NULL,
    language     TEXT,
    transcript   TEXT,
    slots        JSONB,
    diagnosis    JSONB,
    verdict      JSONB,
    source_ids   TEXT[],
    models       JSONB
);
CREATE INDEX IF NOT EXISTS audit_farmer_idx ON audit (farmer_hash);

CREATE TABLE IF NOT EXISTS escalations (
    id           BIGSERIAL PRIMARY KEY,
    created_at   TIMESTAMPTZ DEFAULT now(),
    farmer_hash  TEXT NOT NULL,
    language     TEXT,
    reason       TEXT,
    case_data    JSONB,
    status       TEXT DEFAULT 'open'
);
