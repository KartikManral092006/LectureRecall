CREATE TABLE courses (
  id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  code text NOT NULL UNIQUE CHECK (code ~ '^[A-Z0-9][A-Z0-9-]{1,39}$'),
  title text NOT NULL CHECK (length(trim(title)) > 0),
  index_version integer NOT NULL DEFAULT 0 CHECK (index_version >= 0),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE course_members (
  course_id integer NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
  user_id integer NOT NULL REFERENCES users (id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('student', 'teacher')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (course_id, user_id)
);

CREATE INDEX course_members_user_id_idx ON course_members (user_id);
