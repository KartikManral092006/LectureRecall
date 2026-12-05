CREATE TABLE answers (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  course_id integer NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  user_id integer REFERENCES users (id) ON DELETE SET NULL,
  question text NOT NULL CHECK (length(trim(question)) > 0),
  question_normalized text NOT NULL,
  status text NOT NULL CHECK (status IN ('answered', 'not_covered', 'search_only')),
  answer_text text,
  retrieval_config text NOT NULL,
  llm_model text,
  input_tokens integer NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
  output_tokens integer NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
  cost_usd numeric(12, 6) NOT NULL DEFAULT 0 CHECK (cost_usd >= 0),
  latency_ms integer NOT NULL CHECK (latency_ms >= 0),
  index_version integer NOT NULL CHECK (index_version >= 0),
  cached_from_answer_id integer REFERENCES answers (id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> 'answered' OR answer_text IS NOT NULL)
);

CREATE INDEX answers_cache_lookup_idx ON answers (course_id, question_normalized, index_version);

CREATE INDEX answers_user_id_created_at_idx ON answers (user_id, created_at);

CREATE INDEX answers_created_at_idx ON answers (created_at);

CREATE INDEX answers_cached_from_answer_id_idx ON answers (cached_from_answer_id);

CREATE TABLE answer_citations (
  answer_id integer NOT NULL REFERENCES answers (id) ON DELETE CASCADE,
  citation_number integer NOT NULL CHECK (citation_number > 0),
  chunk_id integer REFERENCES chunks (id) ON DELETE SET NULL,
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  start_seconds double precision NOT NULL CHECK (start_seconds >= 0),
  PRIMARY KEY (answer_id, citation_number)
);

CREATE INDEX answer_citations_chunk_id_idx ON answer_citations (chunk_id);

CREATE INDEX answer_citations_lecture_id_idx ON answer_citations (lecture_id);

CREATE TABLE answer_feedback (
  answer_id integer NOT NULL REFERENCES answers (id) ON DELETE CASCADE,
  user_id integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  rating smallint NOT NULL CHECK (rating IN (-1, 1)),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (answer_id, user_id)
);

CREATE INDEX answer_feedback_user_id_idx ON answer_feedback (user_id);
