CREATE TABLE note_items (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  position integer NOT NULL CHECK (position >= 0),
  heading text NOT NULL CHECK (length(trim(heading)) > 0),
  point text NOT NULL CHECK (length(trim(point)) > 0),
  chunk_id integer REFERENCES chunks (id) ON DELETE SET NULL,
  start_seconds double precision NOT NULL CHECK (start_seconds >= 0),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
  edited_by integer REFERENCES users (id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX note_items_lecture_id_position_idx ON note_items (lecture_id, position);

CREATE INDEX note_items_chunk_id_idx ON note_items (chunk_id);

CREATE INDEX note_items_edited_by_idx ON note_items (edited_by);

CREATE TABLE quiz_questions (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  position integer NOT NULL CHECK (position >= 0),
  question text NOT NULL CHECK (length(trim(question)) > 0),
  options text[] NOT NULL CHECK (cardinality(options) BETWEEN 2 AND 6),
  correct_option integer NOT NULL CHECK (correct_option >= 0),
  explanation text NOT NULL CHECK (length(trim(explanation)) > 0),
  chunk_id integer REFERENCES chunks (id) ON DELETE SET NULL,
  start_seconds double precision NOT NULL CHECK (start_seconds >= 0),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved')),
  edited_by integer REFERENCES users (id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (correct_option < cardinality(options))
);

CREATE INDEX quiz_questions_lecture_id_position_idx ON quiz_questions (lecture_id, position);

CREATE INDEX quiz_questions_chunk_id_idx ON quiz_questions (chunk_id);

CREATE INDEX quiz_questions_edited_by_idx ON quiz_questions (edited_by);
