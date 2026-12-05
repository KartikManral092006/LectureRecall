CREATE TABLE transcript_segments (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  asr_model text NOT NULL,
  segment_index integer NOT NULL CHECK (segment_index >= 0),
  start_seconds double precision NOT NULL CHECK (start_seconds >= 0),
  end_seconds double precision NOT NULL,
  text text NOT NULL,
  romanized_text text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (end_seconds >= start_seconds),
  UNIQUE (lecture_id, asr_model, segment_index)
);

CREATE TABLE chunks (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  chunk_config text NOT NULL,
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  start_seconds double precision NOT NULL CHECK (start_seconds >= 0),
  end_seconds double precision NOT NULL,
  text text NOT NULL,
  romanized_text text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (end_seconds > start_seconds),
  UNIQUE (lecture_id, chunk_config, chunk_index)
);

CREATE TABLE chunk_embeddings (
  chunk_id integer NOT NULL REFERENCES chunks (id) ON DELETE CASCADE,
  embedding_model text NOT NULL,
  embedding vector({{EMBEDDING_DIMENSIONS}}) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, embedding_model)
);

CREATE INDEX chunk_embeddings_embedding_model_idx ON chunk_embeddings (embedding_model);
