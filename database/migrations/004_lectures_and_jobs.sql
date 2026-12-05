CREATE TABLE lectures (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  course_id integer NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  number integer NOT NULL CHECK (number > 0),
  title text NOT NULL CHECK (length(trim(title)) > 0),
  video_path text NOT NULL CHECK (video_path NOT LIKE '/%' AND video_path NOT LIKE '%..%'),
  audio_path text CHECK (audio_path NOT LIKE '/%' AND audio_path NOT LIKE '%..%'),
  duration_seconds double precision NOT NULL CHECK (duration_seconds > 0),
  status text NOT NULL DEFAULT 'imported'
    CHECK (status IN ('imported', 'audio_extracted', 'transcribed', 'indexed', 'failed')),
  asr_model text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (course_id, number)
);

CREATE TABLE jobs (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind text NOT NULL CHECK (
    kind IN ('extract_audio', 'transcribe', 'chunk_and_embed', 'generate_notes', 'generate_quiz')
  ),
  lecture_id integer NOT NULL REFERENCES lectures (id) ON DELETE CASCADE,
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts > 0),
  run_after timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz,
  last_error text,
  progress jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (attempts <= max_attempts)
);

CREATE INDEX jobs_lecture_id_idx ON jobs (lecture_id);

CREATE INDEX jobs_queued_run_after_idx ON jobs (run_after) WHERE status = 'queued';

CREATE UNIQUE INDEX jobs_one_active_per_lecture_and_kind_idx
  ON jobs (lecture_id, kind)
  WHERE status IN ('queued', 'running');
