CREATE TABLE lecture_uploads (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  course_id integer NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  user_id integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  lecture_number integer NOT NULL CHECK (lecture_number > 0),
  title text NOT NULL CHECK (length(trim(title)) > 0),
  file_extension text NOT NULL CHECK (file_extension IN ('.mp4', '.webm')),
  size_bytes bigint NOT NULL CHECK (size_bytes > 0),
  duration_seconds double precision NOT NULL CHECK (duration_seconds > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (course_id, lecture_number)
);

CREATE INDEX lecture_uploads_user_id_idx ON lecture_uploads (user_id);

ALTER TABLE lectures ADD COLUMN uploaded_by integer REFERENCES users (id) ON DELETE SET NULL;

CREATE INDEX lectures_uploaded_by_idx ON lectures (uploaded_by);
