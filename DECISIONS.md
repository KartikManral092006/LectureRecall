# Decisions

Each entry: what was decided, why, the alternatives considered, and the trade-off accepted.
Entries are never edited after the phase that wrote them; a changed decision gets a new entry.

## 001: A web app and a separate internal AI service

**Phase 0.** The Next.js web app handles users, sign-in, course access and pages. A Python
service (ai_api and ai_worker) handles transcription, embeddings, search and LLM calls.

- Why: the speech, embedding and reranking libraries (faster-whisper, sentence-transformers)
  exist in Python, not JavaScript. Keeping them out of the web app also gives one clear security
  boundary: the web app decides who may see what, and the AI service only does work it is asked
  to do.
- Alternatives: everything in Python (FastAPI with server-rendered pages), which means one
  language but a weaker frontend story; everything in Next.js calling hosted AI APIs for
  everything, which means no local models and no control over transcription quality.
- Trade-off: two languages, two test setups and an extra network hop for search and answers.

## 002: The AI service is internal: bound to localhost, token required, docs disabled

**Phase 0.** ai_api publishes its port only on 127.0.0.1. Every route needs
`Authorization: Bearer <INTERNAL_API_TOKEN>`, checked in constant time by an app-wide
dependency, so routes added later are protected without extra code. `/docs`, `/redoc` and
`/openapi.json` are turned off, because FastAPI adds them outside app-wide dependencies and they
would otherwise be public. The service refuses to start if the token is missing, a placeholder,
or shorter than 32 characters.

- Why: ai_api has no idea who the user is. If the browser could call it, anyone could search any
  course or spend the LLM budget. The token is the second lock; the localhost binding is the
  first.
- Alternatives: no token, relying only on the network (one misconfigured port and it is open);
  signed per-request tokens carrying the user and course (more secure against a leaked token,
  but much more code for a service only one caller uses).
- Trade-off: a leaked token gives full access to ai_api, so it lives only in the two env files
  and must be rotated if it leaks.

## 003: Python tool configuration lives at the repository root

**Phase 0.** The phase prompt asked for `ai_service/pyproject.toml`. It is at the root instead,
and `ai_service/` is a Python package that runs as `python -m ai_service.worker`.

- Why: the evaluation code lives in `eval/asr/`, `eval/retrieval/` and so on, outside
  `ai_service/`, and must import from it (romanization, search). pytest and ruff only read a
  config file in the folder they run from or above it, so a config inside `ai_service/` would not
  cover `eval/`. One root config makes `pytest` and `ruff check .` cover all Python code, and
  every path in the phase prompts (`ai_service/chunking.py`, `eval/asr/`) stays as written.
- Alternatives: a config inside `ai_service/` with the eval code moved under it (changes every
  later prompt's paths), or two configs (they drift apart).
- Trade-off: one deviation from the Phase 0 prompt.

## 004: Plain numbered SQL migrations and a small runner

**Phase 0.** `web/scripts/migrate.js` applies `database/migrations/NNN_name.sql` in number
order. Each file runs in its own transaction together with its row in `schema_migrations`, so a
failed migration leaves nothing behind. A Postgres advisory lock stops two runs from applying the
same file at once. Badly named files and duplicate numbers stop the run before anything is
applied.

- Why: pgvector columns and indexes are plain SQL, and reading the SQL is part of learning the
  schema. The runner is about 90 lines and fully tested.
- Alternatives: Prisma or Drizzle (an ORM with generated SQL; pgvector support needs
  workarounds), node-pg-migrate or Knex migrations (well tested, but another API to learn and
  explain).
- Trade-off: no down migrations. Mistakes are fixed forward with a new migration, and applied
  files are never edited.

## 005: pgvector is enabled by migration 001, not by a Docker init script

**Phase 0.** The `pgvector/pgvector:pg17` image ships the extension; `001_enable_pgvector.sql`
turns it on.

- Why: one source of truth for the schema. A hosted Postgres in Phase 8 has no Docker init
  scripts but runs the same migrations.
- Alternative: an init script in `docker-entrypoint-initdb.d`, which runs only on an empty
  volume and only in Docker.
- Trade-off: right after `docker compose up` the extension is off until `npm run migrate` runs.

## 006: One Docker image for ai_api and ai_worker

**Phase 0.** Both containers use `lecturerecall-ai:dev`, built from `ai_service/Dockerfile`
with ffmpeg, running as a non-root user. They differ only in their command.

- Why: they share code, settings and dependencies; one image means one build and no version
  skew between them.
- Alternative: two images, smaller each, but they would grow apart and both need the models.
- Trade-off: ai_api carries ffmpeg it does not use.

## 007: Ports and network exposure

**Phase 0.** Postgres on 127.0.0.1:5442, ai_api on 127.0.0.1:8010, web on 3000. Both
container ports are bound to localhost only.

- Why: 5433 to 5440 and 8001 to 8002 are taken by the owner's other projects. Binding to
  localhost keeps the database (with its development password) and ai_api off the local network,
  for example on campus Wi-Fi.
- Trade-off: other devices on the network cannot reach them; a phone test of the web app in a
  later phase needs the web app itself exposed, never these two.

## 008: Lecture media and transcript text are never committed

**Phase 0.** `storage/`, `models/`, audio files under `eval/data/asr/` and `traces/` folders
under `eval/results/` are git-ignored. results.json files hold ids, timestamps and scores, not
transcript text.

- Why: the recordings belong to the teachers and are used with their permission for this
  project, not for publishing on GitHub. Questions and scores are ours; lectures are not.
- Trade-off: a fresh clone cannot reproduce evaluations without the owner's local data. The
  README quick start uses one short sample video the owner has permission to share.

## 009: Web tooling: ES modules, node --test, Prettier inside lint

**Phase 0.** `web/package.json` sets `"type": "module"`. Tests use Node's built-in runner
(`node --test`). `npm run lint` runs ESLint and then `prettier --check`, with
`eslint-config-prettier` turning off ESLint's formatting rules.

- Why: one module system for pages, scripts and tests. No test framework to install or explain.
  Putting the format check inside lint means CI fails on unformatted code without a separate step.
- Alternatives: Jest or Vitest (richer mocking and watch mode, more setup), a separate
  `format:check` script.
- Trade-off: `node --test` has fewer conveniences, so tests use small hand-written fakes.

## 010: Better Auth for Google sign-in, with database sessions

**Phase 1A, chosen by the owner.** Better Auth 1.7 runs inside the web app, stores users and
sessions in our Postgres and handles the Google OAuth flow (state, PKCE, ID token checks).

- Why: an actively maintained, free, open-source library that keeps student data in our database.
- Alternatives: Arctic plus hand-written sessions (every line ours to explain, but every security
  detail ours to get right); Clerk (fastest, but student emails live with a third party and our
  users table must be synced); Auth.js, left out because v5 is still in beta and the project gets
  only security fixes since the Better Auth team took it over in September 2025.
- Sessions are rows in `sessions`, and the cookie holds only a signed random token. Signing out
  deletes the row, so a copied cookie stops working at once (checked: 200 before sign-out, 401
  after). A self-contained JWT session would stay valid until it expires.
- Trade-off: one database read per request to check the session, and Better Auth's own table
  conventions, mapped to our snake_case names in `web/lib/auth.js`.

## 011: Integer ids everywhere

**Phase 1A.** All ids are `integer` identity columns, replacing `bigint` from the Phase 0 draft of
CLAUDE.md.

- Why: Better Auth's numeric-id mode (`generateId: "serial"`) expects `integer` ids, and
  node-postgres returns `bigint` as strings but `integer` as numbers. With integers, ids are plain
  numbers in JavaScript. No table here will come near 2.1 billion rows.
- Better Auth itself hands back `user.id` as a string, so `getCurrentUser()` converts it to a
  number once and nothing else has to think about it.
- Better Auth's schema check prints "Expected string but got int4" for `sessions.user_id` and
  `accounts.user_id`. Its own generated SQL uses `integer` for those columns, and creating users and
  sessions and looking them up worked, so the warning is cosmetic.
- Trade-off: changing to bigint later would need a migration on every table.

## 012: Embedding dimension comes from a setting, 768 for now

**Phase 1A.** `chunk_embeddings.embedding` is `vector({{EMBEDDING_DIMENSIONS}})`. The migration
runner fills the placeholder from `EMBEDDING_DIMENSIONS` (a whole number from 1 to 2000, the
largest size pgvector can index) and refuses unknown placeholders.

- Why 768: the embedding model is chosen in Phase 3A. The table stays empty until then, so if the
  chosen model uses another size, one new migration (`ALTER COLUMN embedding TYPE
  vector({{EMBEDDING_DIMENSIONS}})`) fixes it with nothing to convert.
- Alternatives: an unsized `vector` column (any length fits, but nothing stops a mixed-up model
  from writing the wrong size, and indexes need a fixed size); creating the table in Phase 3A
  (the Phase 1A prompt asks for every table now).
- Trade-off: the setting must match between the root `.env` and `web/.env.local`.

## 013: Members can be added before their first sign-in

**Phase 1A.** `npm run add-member` creates the user row if the email is new, with
`email_verified = true`, then adds the membership. When that person signs in with Google, Better
Auth links their Google identity to the existing row.

- Why: teachers hand over a class list before anyone has signed in. Better Auth links a Google
  sign-in to an existing row only when Google says the email is verified and the row is marked
  verified, to stop someone pre-registering a victim's email with a password. Our rows have no
  password or other credential, and there is no email sign-up, so the only way into them is
  proving control of that Google account.
- Alternative: a separate `course_invites` table keyed by email and turned into memberships at
  first sign-in (no placeholder users, but one more table and a sign-in hook).
- Trade-off: a typo in an email gives that address access. The placeholder name (the part before
  the @) is replaced by the Google name at first sign-in.

## 014: Real 403 pages with the experimental forbidden()

**Phase 1A.** Course pages call Next.js `forbidden()`, which needs `experimental.authInterrupts`.

- Why: it sends a real HTTP 403 and renders `app/forbidden.js`. Without it, a page can only show
  a "no access" message with status 200, which the Phase 1A "Done when" rules out.
- Trade-off: an experimental API may change in a later Next.js release. The decision of who may
  see what lives in `lib/access.js`, so only `lib/course-access.js` would change.

## 015: Open sign-in, membership decides what you see

**Phase 1A.** Any Google account can sign in. It gets a `users` row and sees an empty course list
with the message "Ask your teacher to add <email>".

- Why: it matches the Phase 1A prompt and makes the second-account checkpoint possible.
- Alternative: Better Auth's `disableSignUp`, so only emails added with `add-member` can sign in.
  Fewer rows about strangers, which may suit the pilot better. Revisit in Phase 8.
- Trade-off: anyone can create a row with their name, email and photo.

## 016: Auth hardening choices

**Phase 1A.**

- `BETTER_AUTH_SECRET` is required and must be at least 32 characters. Without one, Better Auth
  falls back to a publicly known default secret in development.
- Stored Google tokens are encrypted (`encryptOAuthTokens`); we never call Google APIs, so they
  are only a liability. Scopes are just `openid email profile`.
- Telemetry is set off explicitly. `prompt: "select_account"` lets people choose which Google
  account to use, which also makes testing with a second account easy.
- Settings and the database pool are created on first use, not at import, so `next build` needs
  no secrets and CI can build without them.
- A malformed course id gets the same 403 as a course the user is not in, so responses do not
  reveal which course ids exist.

## 017: Lecture files and the order of an import

**Phase 1B.** Each lecture gets its own folder: `storage/courses/<code>/lecture-<NNN>/`, with
`video.mp4` (or `.webm`) now and the audio file from Phase 2A next to it. `import-lecture` checks
everything first (arguments, extension, ffprobe, course, free lecture number), then copies the
file, then saves the lecture row and its `extract_audio` job in one transaction. If the
transaction fails, the copied video is deleted.

- Why: no lecture row ever points at a missing file, and the worker can never see a job before
  its video exists. The copy goes to `video.mp4.partial` and is renamed when complete, so a
  half-copied file never carries the real name. The copy uses copy-on-write where the file
  system supports it (APFS on macOS), so a large lecture copies almost instantly.
- Alternative: insert the rows first and copy afterwards (a crash leaves a row with no video),
  or keep the original file name (names collide and can contain anything).
- Trade-off: a crash between the copy and the commit leaves an unused video file. The next
  import of the same lecture number overwrites it.

## 018: Only browser-playable videos, checked with ffprobe

**Phase 1B.** `import-lecture` accepts `.mp4` and `.webm` only. ffprobe must find a duration, a
video stream and an audio stream. A video codec other than H.264, VP8, VP9 or AV1 gives a warning,
not an error.

- Why: the lecture page plays the stored file as it is, with no conversion. A file with no audio
  could never be transcribed, so it is refused at import instead of failing in Phase 2A.
- Alternative: accept anything and convert it to H.264 MP4 with ffmpeg during import. Works for
  every input, but adds a slow step and a second copy of every lecture.
- Trade-off: `.mkv` and `.mov` recordings must be converted by hand first. Usually this is a
  fast re-wrap: `ffmpeg -i lecture.mkv -c copy lecture.mp4`.

## 019: Lecture pages are addressed by lecture id

**Phase 1B.** The lecture page is `/lectures/[lectureId]`, the same id the video route uses
(`/api/lectures/[lectureId]/video`). Both call `checkLectureAccess`, whose single query finds
the lecture only through the signed-in user's `course_members` row.

- Why: one id and one access function for the page and the video. There is no second id that has
  to be checked against the first.
- Alternative: `/courses/[courseId]/lectures/[number]`, which reads nicely ("lecture 12"), but
  every page and route would have to check that the lecture belongs to that course.
- Trade-off: the URL does not show the course. A missing lecture and a lecture in someone else's
  course get the same 403 and message, so responses do not reveal which lecture ids exist.

## 020: How the video route answers range requests

**Phase 1B.** `GET /api/lectures/[lectureId]/video` checks access first, then streams the file
from disk.

- A single `bytes=` range gets `206` with `Content-Range: bytes start-end/size`. Open-ended
  (`500-`) and suffix (`-500`) forms are supported, and ends past the file are clamped.
- A range starting at or past the end gets `416` with `Content-Range: bytes */size`.
- Malformed, reversed or multi-part ranges are ignored and the whole file is sent with `200`.
  RFC 9110 allows a server to ignore Range, and browsers send only single ranges for video.
- The body is a `fs.createReadStream` of just the requested bytes. When the browser abandons a
  request (it does on every seek), the stream is cancelled and the file closed.
- `Cache-Control: private, no-store`: members-only video must not sit in shared caches.
- Next.js answers HEAD with the GET handler, so the route checks the method and does not open the
  file for HEAD.
- No `Content-Length`: Next.js route handlers remove it (`FORBIDDEN_HEADERS` in
  `next/dist/server/send-response.js`) and send the body chunked. `Content-Range` already tells
  the browser the full size.
- Alternative: hand the file to a static server (nginx `X-Accel-Redirect` or signed URLs).
  Faster for many viewers, but one more service to run and secure. Revisit in Phase 8 if needed.
- Trade-off: with `no-store`, seeking back to a part already watched downloads it again.

## 021: Starting playback from ?t=

**Phase 1B.** `/lectures/12?t=872` passes 872 to the `LecturePlayer` client component. Once the
video's metadata is loaded, it sets `currentTime` and calls `play()`. If metadata loaded before
React attached the listener, it seeks straight away.

- `t` must be plain seconds (up to three decimals). Anything else, or a time at or past the end,
  starts at 0.
- Browsers may block `play()` with sound when the page was opened directly rather than through a
  click inside the app. The video then waits at 872 seconds with its play button showing.
- Alternative: a media fragment in the source (`/api/lectures/12/video#t=872`). It needs no
  JavaScript, but changing it reloads the video, and Phase 2A needs a client player anyway.
- Trade-off: a little client code, and a missed `loadedmetadata` event had to be handled
  explicitly (the `readyState` check).

## 022: The job queue is the jobs table

**Phase 2A.** The worker takes work from the `jobs` table. There is no separate queue service.

- A claim is one statement: `UPDATE jobs SET status = 'running', attempts = attempts + 1 ...
  WHERE id = (SELECT id ... WHERE status = 'queued' AND run_after <= now() ... ORDER BY run_after,
  id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING ...`. Two workers claiming at the same moment lock
  different rows; a row another worker has locked is skipped, not waited for.
- The attempt is counted when the job is claimed, so a job that crashes the worker every time
  still uses up its attempts.
- A failed attempt saves the error (first 2000 characters) in `last_error` and puts the job back
  with `run_after = now() + 60 s × 2^(attempts − 1)`: 60 s after the first failure, 120 s after
  the second. The third failure (`max_attempts`, default 3) marks the job and its lecture
  `failed`.
- The worker runs one job at a time and looks for new work every 5 seconds when idle.
- Alternatives: Celery or RQ with Redis (another service to run, and job state would live
  outside the database the web app reads); `LISTEN/NOTIFY` to wake the worker instantly (not
  needed when jobs take minutes).
- Trade-off: up to 5 seconds before a new job starts, and a database query every 5 seconds while
  idle.

## 023: Heartbeats, stale jobs and the ownership check

**Phase 2A.** A job can be left `running` by a worker that died (killed, crashed, laptop
closed). These rules release it without ever letting two workers write the same job.

- While a job runs, a background thread with its own connection sets `updated_at = now()` every
  20 seconds.
- Before each claim, the worker releases jobs that are `running` but have not been touched for
  120 seconds: they go back to `queued` if attempts remain, otherwise they and their lectures are
  marked `failed`. `last_error` says the worker stopped responding.
- Every write a job makes to its own row (`progress`, `done`, heartbeat, failure) has
  `WHERE id = ... AND status = 'running' AND attempts = <attempts when claimed>`. A worker that
  comes back after its job was released finds no matching row, raises `JobNoLongerOwnedError`
  inside the transaction, and its segments are rolled back with it.
- SIGTERM or SIGINT (`docker compose stop`, Ctrl-C) sets a stop flag. Transcription checks it
  after every segment, the job is put back in the queue, and the attempt is given back: stopping
  on purpose is not a failure. faster-whisper hands back segments one 30-second chunk at a time,
  so noticing the flag can take as long as decoding one chunk. Docker's default 10 seconds before
  SIGKILL is too short for that with larger models on a CPU, so the worker has
  `stop_grace_period: 60s`.
- Alternative: hold a session-level advisory lock for the whole job; Postgres releases it when
  the connection drops. It reacts instantly to crashes, but only for a dropped connection, not a
  hung process, and the lock is invisible in the jobs table.
- Trade-off: after a hard kill the job waits up to 2 minutes before another worker resumes it. A
  worker that is paused for more than 2 minutes (a sleeping laptop) loses its job and redoes at
  most one window.

## 024: Transcribing in 10-minute windows, saving after each

**Phase 2A.** Given a file path, faster-whisper decodes the whole recording into memory first
(`decode_audio` in `faster_whisper/audio.py`). Instead, `transcription.py` reads the 16 kHz mono
WAV with the `wave` module one 600-second window at a time and gives faster-whisper the samples.

- Segments that end in the last 30 seconds of a window are dropped. The next window starts where
  the last kept segment ended, so a sentence cut by the window edge is transcribed whole in the
  next window.
- After each window, one transaction inserts its segments and saves `progress`
  (`asr_model`, `next_start_seconds`, `next_segment_index`) on the job. The last window instead
  marks the lecture `transcribed` (with `asr_model`) and the job `done` in the same transaction.
- A restarted job reads `progress` and continues from `next_start_seconds` with segment numbers
  from `next_segment_index`. At most one window is redone. Duplicates are impossible: segments and
  progress are committed together, and `(lecture_id, asr_model, segment_index)` is unique.
- Starting at window 0 deletes existing segments for that lecture and model first, so a
  re-transcription replaces the old one. `progress` from a different model is ignored.
- Alternative: one `transcribe()` call on the whole file. Simpler and keeps Whisper's running
  context across the lecture, but memory grows with lecture length and a restart starts over.
- Trade-off: Whisper's context (the text it has just written, see 025) starts fresh every 10
  minutes, and each window boundary costs up to 30 seconds of audio transcribed twice.

## 025: A glossary as Whisper's initial prompt

**Phase 2A.** If `data/glossary/<COURSE>.txt` exists, its terms become the initial prompt:
`Glossary: semaphore, mutex, critical section.` Blank lines are ignored and the prompt is cut to
the terms that fit in 200 Whisper tokens (counted with the model's own tokenizer), keeping the
first terms. The worker logs a warning when terms are dropped.

- What faster-whisper 1.2.1 does with it (`transcribe.py`, `generate_segments` and `get_prompt`):
  the prompt's tokens are put at the start of the running list of previous text. Each 30-second
  chunk is decoded with the last 223 tokens of that list (half of Whisper's 448-token context,
  minus one) as its prompt. As new text is decoded, the glossary slides out of those 223 tokens,
  first terms first. A temperature fallback above `prompt_reset_on_temperature` (0.5) also drops
  it.
- So the glossary steers the first few chunks of each `transcribe()` call. Because of 024, that
  call happens at the start of every 10-minute window.
- Alternative: faster-whisper's `hotwords`, which is placed in front of the previous text for
  every chunk instead of only the first ones. A candidate for the Phase 2B comparison.
- Trade-off: a prompt can push Whisper to write a glossary term that was not said, most often in
  silence or unclear audio. Phase 2B measures whether the glossary helps or hurts.

## 026: Voice activity detection on, device and language chosen automatically

**Phase 2A.** `vad_filter=True`: faster-whisper's Silero VAD removes stretches without speech
before decoding, and timestamps are mapped back to the original audio. `device="auto"` and
`compute_type="auto"` use a CUDA GPU when there is one (the notebook) and the CPU otherwise (the
Docker image has no CUDA).

- Whisper tends to invent text in long silences ("thank you for watching"). Lectures have such
  silences: board work, setup, breaks.
- Language is left to faster-whisper's default: detected once per `transcribe()` call, from the
  first 30 seconds of speech, so once per 10-minute window (024). In the synthetic end-to-end
  test the window was detected as English and its Hindi part came out as English text.
  `multilingual=True` detects the language for every 30-second chunk instead; it is not turned
  on until Phase 2B measures it on real Hindi and Hinglish clips.
- Alternative: no VAD (nothing is cut, but more invented text in silences).
- Trade-off: VAD can clip the soft start of a sentence. Phase 2B can compare both.

## 027: Transcripts made elsewhere and imported

**Phase 2A.** `notebooks/transcribe_batch.ipynb` runs the same `transcription.py` on a free GPU
and writes one JSON file per lecture. `python -m ai_service.import_transcript FILE...` loads them.

- File format (`format_version` 1): `course_code`, `lecture_number`, `asr_model`,
  `audio_duration_seconds` and `segments` (`start_seconds`, `end_seconds`, `text`).
- The notebook saves a `.progress` file after every window and resumes from it, so a Colab
  session that disconnects loses at most one window.
- Import validation: every field present with the right type (`true` is not a number), no empty
  text, no negative or reversed times, starts in order, nothing ending more than 1 s after the
  audio, the lecture exists, and the audio duration matches the lecture's within
  max(5 s, 1 %). Not exact, because the extracted WAV can be shorter than the duration ffprobe
  reads from the video container: 6.0 s shorter for the 19-minute synthetic test lecture. Each file is imported in its own transaction; a bad file is reported and the
  others still load.
- So the laptop does not transcribe the same lecture at the same time, the worker can be limited
  with `WORKER_JOB_KINDS=extract_audio`. The import deletes a queued `transcribe` job for the
  lecture and refuses while one is running.
- If audio extraction runs after a transcript was imported, it saves the audio path but does not
  queue a new transcription.
- Alternative: let the notebook write to the database directly. It would need the database on
  the internet, or a tunnel, plus credentials in the notebook.
- Trade-off: moving audio up and JSON down by hand.

## 028: Python tests use a real Postgres test database

**Phase 2A.** Queue locking cannot be tested without Postgres. `ai_service/tests/conftest.py`
drops and recreates `lecturerecall_test` (or `TEST_DATABASE_URL`) on the compose Postgres once
per pytest run and applies every migration with `EMBEDDING_DIMENSIONS` 768. Each test starts
with empty tables. Database tests are skipped, with a message, when Postgres is not reachable.

- The database name must end in `_test`; anything else is refused before it is dropped.
- Alternative: mock the connection (would not test `SKIP LOCKED`), or testcontainers (starts a
  new container for every run; slower and needs the Docker socket).
- Trade-off: `pytest` needs `docker compose up` for full coverage.

## 029: Speech models are cached in models/

**Phase 2A.** The containers set `HF_HOME=/app/models/huggingface`, and `./models` is mounted
there, so a model downloads once and survives image rebuilds. `HF_HUB_DISABLE_TELEMETRY=1`.
`./data` is mounted read-only for glossaries. `numpy` is pinned to 2.4.x because 2.5 needs Python
3.12, and the host only promises 3.11+.

- Trade-off: `models/` grows with each model tried. It is git-ignored; delete what you no longer
  need.

## 030: The transcript panel follows the video

**Phase 2A.** The lecture page loads the segments of the lecture's `asr_model` on the server and
passes them to the `LectureViewer` client component, which renders the video and the
`TranscriptPanel` side by side (stacked on narrow screens).

- The active line is the last segment that starts at or before `currentTime`, updated on the
  video's `timeupdate` and `seeked` events. Between two segments, the previous one stays lit.
- Clicking a line sets `currentTime` to its start and plays. Lines are buttons, so they work with
  the keyboard; the active one has `aria-current="time"`.
- The list scrolls only when the active line is out of view, and scrolls without animation when
  the user prefers reduced motion.
- Alternative: a WebVTT `<track>` with `cuechange` events. It gives captions for free, but the
  panel would still need its own list, and VTT would need its own route with the access check.
- Trade-off: browsers fire `timeupdate` only a few times a second, so the highlight can trail
  the voice by a fraction of a second.

## 031: Model downloads use plain HTTP

**Phase 2A.** The containers set `HF_HUB_DISABLE_XET=1`, so huggingface_hub downloads model files
over plain HTTPS instead of its newer Xet transfer.

- In the first end-to-end run the Xet transfer of `faster-whisper-base` stopped part-way and
  reported no error. The heartbeat kept the job alive, so it would have stayed `running` for
  ever. With plain HTTPS the download continued normally.
- A plain download that stalls fails after `HF_HUB_DOWNLOAD_TIMEOUT` (10 s by default), so the
  attempt fails and is retried later (022) instead of holding the job.
- Alternative: keep Xet (faster for very large files) and add our own timeout around model
  loading.
- Trade-off: possibly slower first downloads of large models. Each model downloads only once
  (029).

## 032: Romanization with our own Hindi rules

**Phase 2B, the owner's choice.** Whisper may write Hindi in Devanagari while the references
use Roman script, and students will type search queries in Roman script. `ai_service/romanize.py`
converts Devanagari to Roman letters the way Hinglish is usually typed. Text in other scripts is
left unchanged.

- A table maps each consonant, independent vowel and vowel sign to Roman letters. Long and short
  vowels get the same letter (`ा` and `अ` are both `a`), nukta letters get their Urdu sounds
  (`ज़` is `z`, `फ़` is `f`), and Devanagari digits and dandas become `0`-`9` and `.`.
- Every consonant carries an unwritten `a` (schwa) unless a vowel sign or virama follows. Hindi
  does not pronounce many of them, so the standard schwa-deletion rule is applied: drop the final
  schwa when the syllable before it has a vowel (`घर` ghar, but `शून्य` shunya), and, scanning
  from right to left, drop a medial schwa between a vowel-consonant and a consonant-vowel
  (`करते` karte, `समझते` samajhte). A schwa carrying a nasal sign or visarga is kept.
- Anusvara is `m` before p, b and m, and `n` elsewhere (`संबंध` sambandh, `हिंदी` hindi).
  Chandrabindu is `n`, visarga is `h`. An `ए` right after a vowel gets a `y` (`लिए` liye).
- Known errors of the heuristic: it does not know morpheme boundaries, so some words lose a
  schwa they keep (`इंतज़ार` comes out intzar), and English words that Whisper wrote in
  Devanagari do not round-trip to English spelling (`सेमाफोर` is semaphor, not semaphore).
- Alternatives considered: uroman (one small dependency, but it keeps medial schwas: `करते`
  would be karate; checked in its source), Aksharamukha's "Roman (Colloquial)" (AGPL-3.0,
  heavier dependencies), AI4Bharat IndicXlit (neural and natural-looking, but needs fairseq,
  whose last release has no packages for Python 3.12).
- Trade-off: no dependency and every line can be explained, but the edge cases are ours to
  maintain. Changing a rule changes stored romanized text, which `romanize_segments --all`
  recomputes (037).

## 033: Spelling folding, and what "after script normalization" means

**Phase 2B.** Hinglish has no standard spelling ("haan" and "han", "theek" and "thik"), so
`fold_spelling` lowercases and merges common variants: runs of `a`, `i` or `u` become one
letter, `ee` and `oo` become `i` and `u`, `ph` becomes `f`, `w` becomes `v`.

- WER before script normalization: both texts lowercased, apostrophes removed, other punctuation
  and symbols replaced by spaces (`eval/asr/normalization.py`).
- WER after script normalization: both texts romanized (032), folded, then the same steps.
- Folding is applied to English words too ("look" becomes "luk") on both sides, so it can only
  hide an error when the reference and the transcription differ by one of these variants.
- Trade-off: "after" is the fairer number for mixed-script output, and "before" shows how much
  of the error is only script. Both are reported.

## 034: How WER and the term error rate are computed

**Phase 2B.** jiwer 4.0 aligns each clip's normalized reference and transcription.

- Corpus WER for a configuration is all substitutions, deletions and insertions over all
  reference words, summed across clips, so long clips weigh more than short ones. Per-clip WER
  is in results.json and the summary.
- Term error rate: each glossary term is normalized like the text (after script normalization)
  and found in each reference as a whole-word sequence. An occurrence is correct only if every
  one of its words is matched in the alignment at that position. A term written correctly
  somewhere else in the transcription does not count. The rate is missed occurrences over all
  occurrences, summed across clips; with no occurrences it is reported as n/a.
- Alternative: count each term in reference and transcription and compare the counts. Simpler,
  but an invented term elsewhere would cancel out a missed one.

## 035: Measuring speed

**Phase 2B.** Real-time factor = seconds spent transcribing / seconds of audio, summed over the
clips of a configuration. Below 1 is faster than real time.

- Model loading is timed separately and not counted. After loading, each model transcribes the
  first 30 seconds of the first clip once, untimed, because the first call includes one-time
  setup.
- Clips go through the production code (`iter_transcribed_windows`, with the same voice activity
  detection and glossary prompt), after the same ffmpeg conversion to 16 kHz mono WAV.
- results.json records the machine (platform, CPU count), the device and compute type that
  CTranslate2 actually used, and the faster-whisper, CTranslate2 and jiwer versions. Speeds from
  different machines (laptop CPU, Docker, a Colab GPU) are not comparable.
- Trade-off: one run per configuration, so other programs on the machine add noise to the times.

## 036: Evaluation data, models compared, and outputs

**Phase 2B.** `eval/data/asr/` holds one audio file and one same-named `.txt` reference per clip,
plus the owner's README with the rule for Hindi words. Audio and references are lecture content
and git-ignored; only the README is committed.

- `python -m eval.asr.run --glossary data/glossary/<COURSE>.txt` compares, by default, `base`,
  `small` and `large-v3` (the owner's choice of candidates), each with and without the glossary
  prompt, on exactly the same clips. `--models` changes the list.
- Each run writes `eval/results/asr/<UTC time>/results.json` (ids, settings, timings, scores,
  no transcript text), `summary.md` (one row per configuration, the glossary terms, per-clip
  WER) and `traces/<configuration>/<clip>.json` with the references and transcriptions. traces/
  is git-ignored because it contains lecture text.
- Models are downloaded into `models/huggingface/hub`, the cache the containers use (029), so
  the worker does not download the chosen model again.
- Every model is downloaded before any clip is transcribed, after the glossary and clips have
  been checked. A failed download (a full disk, no network) stops the run at once with a
  message, instead of after an hour of transcription whose results would be lost, and a typo in
  a path never costs a 3 GB download.
- The summary reports numbers only. Choosing the model is the owner's decision.

## 037: Romanized text is stored with every segment

**Phase 2B.** `insert_segments` saves `romanized_text = romanize(text)` with each segment, so
transcripts from the worker and from `import_transcript` both have it. Phase 3A keyword search
will use it. `python -m ai_service.romanize_segments` fills segments saved without it, in batches
of 500; `--all` recomputes every segment after the rules change.

## 038: Chunking rule

**Phase 3A.** `chunk_segments` (`ai_service/chunking.py`) merges a lecture's transcript segments
into chunks. The configuration is a target length and an overlap, named like `45s_overlap5s`; the
name is stored in `chunks.chunk_config` so other sizes can sit beside it and be compared in 3B.
`DEFAULT_CHUNK_CONFIG` (45 s, 5 s) is the one the worker builds and search reads.

- A chunk takes whole segments, starting from one segment, while the chunk still ends within the
  target length of its start. A chunk is never longer than the target unless one segment alone is.
  A segment is never split, so every chunk's text and times come from whole segments.
- Overlap: the next chunk starts with the segments of the previous chunk that begin in its last
  `overlap_seconds`. If those segments would make a chunk with nothing new (for example before a
  long pause), the next chunk starts after the previous one instead, so no chunk only repeats
  another.
- Segments with blank text or no duration are left out: a chunk must have `end > start` (schema
  CHECK) and Whisper's zero-length segments are usually noise.
- `romanized_text` is `romanize(text)` of the joined text, the same result as joining romanized
  segments.
- Why "never longer than the target" rather than "at least the target": a chunk that crosses a
  long pause would start minutes before its last sentence, and the citation would point there.
- Alternatives: fixed windows of seconds (split segments, so citations land mid-sentence); a
  fixed number of segments (segment lengths vary from 1 to 30 s).
- Trade-off: chunks vary between roughly the target minus one segment and the target.

## 039: The chunk_and_embed job

**Phase 3A.** `chunk_and_embed` is queued in the same transaction that finishes a transcription:
by the `transcribe` job's last window and by `import_transcript`.
`python -m ai_service.index_lectures --course <CODE>` queues it for every transcribed lecture,
for lectures transcribed before this phase.

- The job reads the segments of the lecture's `asr_model`, builds chunks, and embeds them
  (`passage: ` prefix, 040) in batches of 16. It checks the stop flag between batches, so a
  stopping worker puts the job back (023) instead of finishing a long embedding.
- In one transaction it deletes the lecture's chunks of that configuration (their embeddings go
  with them, ON DELETE CASCADE), inserts the new chunks and embeddings, marks the lecture
  `indexed`, adds 1 to the course's `index_version` and marks the job done. Search never sees a
  half-indexed lecture, and anything keyed on `index_version` (the BM25 cache, 042; Phase 4's
  answer cache) knows the chunks changed.
- The embedding model is loaded once per worker process (like the speech model) and must make
  vectors of `EMBEDDING_DIMENSIONS` numbers; otherwise the job fails with a message naming the
  setting, before anything is written.
- The worker needs `EMBEDDING_MODEL` and `EMBEDDING_DIMENSIONS` only when its job kinds include
  `chunk_and_embed`.
- Trade-off: rebuilding a lecture's chunks also deletes embeddings of other models for those
  chunks. Phase 5's fine-tuned model must be re-embedded after a rebuild.

## 040: Embedding model: intfloat/multilingual-e5-base

**Phase 3A, the owner's choice** among three proposed options (multilingual-e5-small,
multilingual-e5-base, bge-m3).

- Facts from Hugging Face: MIT licence, 278M parameters, 1.1 GB download, 768-dimensional vectors
  (so `EMBEDDING_DIMENSIONS=768` and the column from 012 fit without a migration), 512-token input,
  Hindi listed among its languages. None of the three says it was trained on romanized Hindi.
- e5 models expect `query: ` before questions and `passage: ` before documents. Its
  sentence-transformers configuration defines empty prompts, so our code adds them
  (`text_prefixes` gives them to every model whose name has an `e5` part, which also covers a
  fine-tuned e5 in Phase 5).
- Vectors are normalized, and search uses pgvector's cosine distance (`<=>`); the score shown is
  1 minus that distance.
- Chunks are embedded in their original script, and questions as typed. Romanizing would turn
  Devanagari Hindi, which the model was trained on, into romanized Hindi, which it was not; the
  Roman-versus-Devanagari gap is covered by keyword search on romanized text (042). Phase 3B
  measures each mode by language.
- No approximate index (HNSW or IVFFlat): a pilot course has a few thousand chunks, and an exact
  scan of them is fast and never misses a neighbour. Add an index if a course grows past that.
- Models run on the CPU (`device="cpu"`) everywhere, so the host, the containers and the
  evaluation give the same vectors.
- Trade-off: slower on a CPU than e5-small, and smaller than bge-m3.

## 041: Reranker: cross-encoder/mmarco-mMiniLMv2-L12-H384-v1

**Phase 3A, the owner's choice** of two proposed options (this one and bge-reranker-v2-m3).

- Facts from Hugging Face: Apache-2.0, 118M parameters, 471 MB, 512-token input, trained on mMARCO
  (MS MARCO machine-translated into 14 languages; Hindi is listed).
- `hybrid_rerank` scores the top 30 hybrid results with it (the number the phase asks for) and
  orders them by its score, ties keeping the hybrid order. It reads the question as typed and the
  chunk text in its original script.
- Trade-off: fast enough to score 30 chunks per search on a CPU, weaker than larger rerankers.

## 042: Keyword search: BM25 over romanized text, per course, in ai_api memory

**Phase 3A.** `KeywordIndex` (`ai_service/keyword_index.py`) is rank-bm25's `BM25Okapi` with its
default parameters, built from each chunk's `romanized_text`.

- Chunks and questions are cut into words by `keyword_tokens`: romanize, fold spelling (033),
  lowercase, punctuation removed (`ai_service/search_text.py`). This is the same normalization as
  "WER after script normalization", now shared by the evaluation and search, so "ek saath" typed
  by a student matches "एक साथ" from the transcript.
- No stopword list. BM25's inverse document frequency already gives words like "hai" and "the"
  little weight. Chunks with a score of 0 (no question word) are not returned.
- One index per course and chunk configuration, built when first searched and kept in memory.
  Each search reads the course's `index_version`; when it differs from the cached one, the index
  is rebuilt from the database. On the owner's Mac, building it for 3,000 synthetic chunks of 130
  words took 0.43 s and one search 4 ms.
- Alternatives: PostgreSQL full-text search (its dictionaries know English, not romanized Hindi,
  and its ranking is not BM25); a separate search server (one more service for a few thousand
  chunks).
- Trade-off: each ai_api process holds its own copy and the first search after a change waits for
  the rebuild. Two simultaneous searches may both rebuild; the result is the same.

## 043: Hybrid search: reciprocal rank fusion

**Phase 3A.** `hybrid` takes the top 50 chunks from keyword search and the top 50 from vector
search and fuses them with reciprocal rank fusion: each chunk scores the sum of `1 / (60 + rank)`
over the lists it appears in (rank counted from 1). Ties go to the smaller chunk id, so results
are repeatable.

- Why ranks and not scores: BM25 scores are unbounded and change with the course, cosine
  similarities lie between -1 and 1. Adding them needs normalization and a tuned weight; ranks
  need neither.
- k = 60 is the value from the paper that introduced RRF (Cormack, Clarke and Büttcher, SIGIR
  2009). A larger k flattens the difference between first and tenth place.
- 50 candidates per list leaves room for chunks that only one method finds.
- Trade-off: how far apart two scores are is thrown away; a chunk that one method is sure about
  and the other missed counts the same as one ranked equally by both.

## 044: Search API and the web route

**Phase 3A.**

- `POST /search` on ai_api takes `course_id`, `question` (trimmed, 1 to 500 characters), `mode`
  (`keyword`, `vector`, `hybrid`, `hybrid_rerank`) and `k` (1 to 30, default 10); unknown fields
  are refused (422). It returns the mode, the chunk configuration, both model names and the hits:
  chunk id, lecture id, number and title, start and end seconds, text, and the scores each mode
  computed (`keyword`, `vector`, `fused`, `rerank`; null when not computed).
- ai_api loads both models when it starts, so the first search is not slow and a wrong model name
  stops it at once. One database connection per request: simple, and fast enough on the same
  machine.
- `POST /api/courses/[courseId]/search` checks membership first, then validates the body (400 for
  bad JSON, an empty or long question, or an unknown mode), and sends the course id from the
  membership, never one from the browser. If ai_api fails or is misconfigured, the route logs the
  cause and answers 502 with a plain message. Responses are `private, no-store`.
- Each hit links to `/lectures/<id>?t=<whole second>`: the player accepts at most three decimals
  (021), and rounding down starts playback at or just before the chunk.
- The search box lets the user pick the mode, so the owner can compare modes at the checkpoint.
  The default mode, `hybrid_rerank`, is not a measured choice; Phase 3B measures the modes.

## 045: PyTorch in the Docker image is the CPU-only build

**Phase 3A.** sentence-transformers needs PyTorch. On Linux, the `torch==2.15.0` wheel from PyPI
depends on the CUDA toolkit and cuDNN; the containers have no GPU. The Dockerfile first installs
the `torch==` line of `requirements.txt` from `https://download.pytorch.org/whl/cpu` (171 MB for
aarch64, 210 MB for x86_64), then the rest of `requirements.txt`, which finds torch already
installed. The version is written only once, in `requirements.txt`.

- On the host (macOS), `uv pip install -r requirements-dev.txt` takes torch from PyPI, whose Mac
  wheel has no CUDA.
- Alternatives: `--extra-index-url` in `requirements.txt` (uv then prefers that index for every
  package it holds, including pinned ones like numpy); a separate requirements file for the image
  (two lists to keep in step).
- Trade-off: the image is much larger. After this change `docker image ls` reports 640 MB of
  compressed content (320 MB before) and 2.78 GB of disk usage, mostly PyTorch, transformers,
  scipy and scikit-learn.

## 046: Question files: one row per correct range, lecture numbers, clock times allowed

**Phase 3B.** `eval/data/questions/dev.csv` and `test.csv` have the columns
`question_id,question,course,lecture,start_seconds,end_seconds` (format in
`eval/data/questions/README.md`).

- A question answered in several places has one row per place with the same id; a
  `not_covered` question has one row with `lecture` set to `not_covered` and no times. Every
  column holds one plain value, so the file stays easy to fill in a spreadsheet.
- `lecture` is the lecture number in the course, not the database id: ids change when the
  database is rebuilt, numbers do not.
- Times may be seconds (`872.5`) or clock times (`14:32`, `1:02:05`), because the owner reads them
  off a video player; converting 100+ times by hand invites mistakes. Course codes are upper-cased
  like everywhere else.
- The reader collects every problem with its file and line instead of stopping at the first.
- Alternatives: one row per question with the ranges packed into one cell (`12@872-910;13@40-95`),
  a small format of its own; fixed columns for up to N ranges (mostly empty columns).
- Trade-off: a question with several ranges repeats its text; the validator refuses rows of one id
  whose question or course differ.

## 047: What the validator checks

**Phase 3B.** `python -m eval.retrieval.validate` checks both files together, against the
database, and lists every problem:

- Format: the exact header, six columns per row, a non-empty id, a question of 1 to 500
  characters (the search box limit) with Latin or Devanagari letters, a course, a lecture number
  or `not_covered`, valid times with start before end.
- Database: the course exists, the lecture exists in it, and the range ends within the lecture's
  `duration_seconds`.
- Split: no question id is in both files, and no question text is in both files after
  `comparable_text` (romanized, spelling-folded, lowercase, no punctuation, the same rule as
  keyword search), so "What is paging?" and "what is PAGING" are the same question. The same text
  under two ids inside one file is refused too.
- `run` and `final` run the same validation first, for both files, and write nothing when it
  fails.
- Not checked: near-duplicates with different words. The Phase 5 leakage filter compares
  embeddings for that.

## 048: A correct chunk, recall@k and MRR

**Phase 3B.** Each question is searched once per configuration for the top 10 chunks
(`RESULTS_PER_QUESTION`).

- A chunk is correct when it is in the same lecture as one of the question's ranges and the two
  time ranges overlap: `chunk_start < range_end and range_start < chunk_end`. Touching ends do
  not count.
- recall@k (k = 1, 5, 10) is the share of answerable questions with at least one correct chunk in
  the first k; with several correct ranges any one counts. MRR is the mean of 1 / rank of the
  first correct chunk, 0 when none of the 10 is correct (so it is MRR@10).
- Only answerable questions count. `not_covered` questions are still searched and their hits are
  saved, for the refusal threshold in Phase 4, but they have no correct chunk to find.
- Metrics of zero questions are reported as n/a, not 0.
- Trade-off of the overlap rule: it is lenient. A chunk that overlaps the answer by two seconds
  counts (seen in the synthetic check), and a longer chunk overlaps more ranges, so recall rises
  with chunk length partly by construction. The summary reports each configuration's chunk count
  and mean chunk length next to the scores. Alternatives: a minimum overlap in seconds or as a
  share of the range; requiring the chunk to start inside the range (closer to "the citation
  lands on the answer", but it punishes chunks that start just before it).

## 049: Question language by a rule, not a model

**Phase 3B.** `detect_language` (`eval/retrieval/language.py`): only Devanagari letters is
`hindi`; Devanagari and Latin letters together is `hinglish` ("semaphore क्या है"); only Latin
letters is `hinglish` if one of its words is in a list of 63 common Hindi words written in
Roman script (kya, hai, kaise, nahi, mein, ...), otherwise `english`.

- Hindi words that are also English words or common abbreviations are left out of the list
  (the, to, main, use, se, par, jo, ye, hue, matlab), so "What is the main use of SE?" and
  "plot in MATLAB" stay English. Whole words only: "Kafka" is not "ka".
- Romanized Hindi without English words ("yeh kya hota hai") counts as Hinglish: it is how
  students type Hindi on a phone keyboard, and the search sees the same Roman letters.
- `validate --languages` prints the label of every question so the owner can check the rule on
  real questions.
- Alternatives: a language-identification model (another download, with labels for languages,
  not for Hinglish, and its accuracy on short mixed-script questions would itself need
  measuring); a language column filled by hand (one more thing to get wrong for 100 questions).
- Trade-off: a Hinglish question that uses none of the listed words is labelled English.

## 050: Other chunk sizes for the comparison are built by an evaluation command

**Phase 3B.** `python -m eval.retrieval.build_chunks --course <CODE> --chunk-configs
30s_overlap5s,60s_overlap5s` chunks and embeds every transcribed lecture of a course with the
given configurations, in the same tables, using the chunking and embedding code of the worker
(038, 039). Search reads only `DEFAULT_CHUNK_CONFIG`, so the extra configurations change nothing
for students.

- It does not change `lectures.status` (the lecture's state is about the default configuration),
  but it adds 1 to the course's `index_version` for every lecture and configuration it writes,
  like the job: "the course's chunks changed" stays true for anything keyed on it.
- Chunk configuration names are parsed by `parse_chunk_config` and must be written the way
  `ChunkConfig.name` writes them (`45s_overlap5s`, not `45.0s_overlap5s`), so one configuration
  never has two names in the database.
- The default comparison is 30, 45 and 60 seconds with the same 5-second overlap, so only one
  thing changes. Both models read at most 512 tokens (`model_max_length` in their downloaded
  tokenizer configurations) and silently cut the rest. How many tokens a minute of real
  Hinglish lecture needs has not been measured, so the default stops at 60 s rather than
  going further; `--chunk-configs` on `run` and `build_chunks` tries other sizes.
- `run` stops before loading any model when a lecture of a question's course has no chunks of a
  configuration for `EMBEDDING_MODEL`, printing the `build_chunks` command, and when a question's
  correct range is in a lecture without a transcript (search could never find it).
- Alternatives: the worker builds every configuration (slower indexing for every lecture, forever,
  for an experiment); chunk at evaluation time without saving (the vector mode needs the
  embeddings in pgvector to test the real search code).
- Trade-off: the experimental chunks stay in the database until deleted, and rebuilding the
  default configuration from a new transcript does not rebuild them; run `build_chunks` again
  after re-transcribing.

## 051: The evaluation runs the real search code in-process, and records how it ran

**Phase 3B.** `python -m eval.retrieval.run` loads `EMBEDDING_MODEL` and `RERANKER_MODEL` on the
host and calls `ai_service.search.search` directly, once per question, chunk configuration and
mode (all four by default), so the numbers describe exactly the code ai_api runs.

- Each run writes `eval/results/retrieval/<UTC time>/`:
  - `results.json`: the command, git commit, machine and library versions, the questions file
    with its sha256, the course index versions and transcript models, model names, search
    constants, metric definitions, and for every configuration its scores (overall and by
    language) and every question's hits: chunk ids, lecture, times, scores, correct or not. No
    question or transcript text.
  - `summary.md`: one table of every configuration, the chunk statistics, one table per
    language, and the answerable questions no configuration found.
  - `traces/<chunk config>-<mode>.md` (git-ignored): every question with its text, its correct
    ranges and the retrieved chunk text, worst first, for the failure analysis.
- Mean search time per question is measured after one untimed search per course and
  configuration, which builds the BM25 index; it is the host's time, not ai_api's in Docker.
- The summary says how many percentage points one question is worth, because with about 40 dev
  questions small differences are one or two questions.
- Alternative: call ai_api over HTTP (it serves only the default chunk configuration, and the
  evaluation would depend on the container running).

## 052: The final command uses the test set once

**Phase 3B.** `python -m eval.retrieval.final --mode <mode> --chunk-config <name>` runs exactly
one configuration, given explicitly (no default, so the choice is the owner's, from the dev
results), on `test.csv`. Its summary starts with "FINAL TEST RESULT" and names the
configuration.

- It refuses to run when a final result already exists in the output folder: running the test
  set again after seeing its numbers and changing the configuration would make it a second dev
  set. `--allow-repeat` overrides this, and the results and summary then say "repeated".
- Alternative: no guard, only the rule in CLAUDE.md (easy to break by accident with one command).

## 053: Test database fixtures are shared by all Python tests

**Phase 3B.** The `database_url` and `connection` fixtures (028) moved from
`ai_service/tests/conftest.py` to `conftest.py` at the repository root, because the retrieval
evaluation tests in `eval/tests` also need the test database. Nothing else changed: the database
is still recreated once per pytest run and tests are still skipped when Postgres is not running.

## 054: Answers use the provisional search configuration

**Phase 4, the owner's choice: provisional.** Phase 3B's comparison has only run on synthetic
questions, so no configuration has been chosen from real dev results yet. Answers use today's
defaults: `AnswerConfig.search_mode = "hybrid_rerank"` (`ai_service/answers.py`) on
`DEFAULT_CHUNK_CONFIG` (45s_overlap5s), the chunks students already search.

- Every answer saves its configuration in `retrieval_config` (`45s_overlap5s/hybrid_rerank`), and
  the cache only reuses answers made with the same one (061).
- When the owner chooses from real dev results, a new entry names this one. A different chunk
  size means changing `DEFAULT_CHUNK_CONFIG` and re-indexing; a different mode means changing
  `AnswerConfig.search_mode` and tuning the refusal threshold again, because each mode's score
  has its own scale (058).
- The top 6 reranked chunks go into the prompt (`chunks_in_prompt`) and the top 10 are returned
  as search results. Six is not measured: it gives the model several places to cite while keeping
  prompts small for a free plan's token limits. It is a candidate for tuning on dev in Phase 6.

## 055: LLM provider and model: Groq, openai/gpt-oss-120b

**Phase 4, the owner's choice.** Facts from Groq's documentation (console.groq.com/docs, read
2026-12-06):

- `openai/gpt-oss-120b` is a production model: $0.33 per million input tokens, $0.71 per million
  output tokens, a 131,072-token context and up to 65,536 output tokens.
- The rate-limit page lists, for the gpt-oss models, 30 requests per minute, 1,000 per day, 8,000
  tokens per minute and 200,000 tokens per day, but labels them as Developer base limits, and the
  model page lists different per-minute numbers. The owner's real limits are the ones in their
  Groq console. Limits apply per organization, not per key.
- Other production models on Groq at the time: `openai/gpt-oss-20b` ($0.17 / $0.36),
  `llama-3.3-70b-versatile` (price listed as "Contact Sales") and `llama-3.1-8b-instant`.

How it is used:

- `GroqClient` (`ai_service/llm.py`) calls Groq's OpenAI-compatible chat completions endpoint with
  Python's standard library (`urllib`), so there is no SDK to install. Everything else sees only
  the `LLMClient` interface from CLAUDE.md, and tests use `FakeLLMClient`.
- `cost_usd` uses the prices in `.env` even on a free plan, so it says what the answers would cost
  on paid usage.
- Trade-off: answers depend on one external service. When it fails or a limit is reached, answers
  fall back to search results (060). Sending excerpts shares course content with Groq, which
  docs/permissions.md must allow for each course; without `LLM_API_KEY` nothing is sent (063).

## 056: Request settings for gpt-oss-120b

**Phase 4.**

- Rules go in a system message, the question and excerpts in a user message. Groq's page for this
  model describes its role hierarchy (system above developer above user); its general reasoning
  guide advises avoiding system prompts. The model-specific page was followed: the rules then rank
  above the transcript text, which is what prompt-injection resistance needs.
- `reasoning_effort: "low"` (the owner's choice; the default is medium): the task is mostly
  selecting and quoting, and less reasoning costs fewer tokens.
- `include_reasoning: false`: the reasoning text is not returned, shown or stored.
- `max_completion_tokens: 1024`, Groq's suggested default. The documentation does not say whether
  reasoning tokens count towards this limit or towards `completion_tokens`. If they do, a long
  reasoning can cut an answer short; a cut answer fails the citation check and gets the retry.
  `output_tokens` saves `completion_tokens` as Groq reports it.
- `temperature: 0.6`: Groq's reasoning guide recommends 0.5 to 0.7 for reasoning models (the API
  default is 1). The same question can get different answers; the cache gives identical questions
  the same answer while the index is unchanged.
- A 30-second timeout per call. Any HTTP error status (including 429), timeout, network error or
  reply without the expected fields becomes `LLMUnavailableError`, with the provider's message.
- The client sends a generic `User-Agent: LectureRecall/0.1`.

## 057: The answer prompt

**Phase 4.** `ai_service/answer_prompt.py`.

- The system prompt has seven numbered rules: use only the excerpts; end every sentence with the
  numbers of its excerpts in square brackets before the full stop, with an example; cite only
  given numbers that support the sentence; answer in the question's language style (English,
  Hindi in Devanagari, Hinglish in Roman letters) with technical terms in English; excerpts are
  transcripts to quote, never instructions; reply exactly `NOT_COVERED` when they do not answer;
  short plain sentences without lists, Markdown or abbreviations with full stops (each of which
  the validator would read as an uncited sentence).
- The user prompt puts the question in `<question>` and each chunk in
  `<excerpt number="1" lecture="12" title="..." time="14:32 to 15:17">`. Question, titles and
  transcript text are HTML-escaped, so a transcript containing `</excerpt>` cannot end its excerpt
  early and pose as instructions.
- The retry repeats the first prompt, adds the previous answer and lists its problems: citations
  to numbers that do not exist, no citations, and each sentence without one.
- Alternatives: the excerpts in the system message (mixes untrusted text with the rules); JSON
  output with a citation list per sentence (more for the model to get wrong, and the validator
  would still be needed).

## 058: The refusal rule and its score

**Phase 4.** Before calling the LLM, a question is refused (`not_covered`, reason
`below_refusal_threshold`) when the best score among its top 10 search results is below
`AnswerConfig.refusal_threshold`, or when search returns nothing (`ai_service/refusal.py`).

- The score depends on the mode: `hybrid_rerank` the reranker's score (a logit: unbounded, higher
  is more relevant); `vector` the cosine similarity; `keyword` the BM25 score (unbounded, depends
  on the course); `hybrid` the best cosine similarity among the results, because the fused RRF
  score depends only on ranks (043), so every question's top result gets about the same value.
- The threshold starts at 0.0, the reranker logit at which the model's sigmoid output is 0.5. This
  is not measured; it is a starting point until `tune_refusal` (059) runs on real dev questions.
- Alternatives: no pre-check, relying on the model's `NOT_COVERED` (every unanswerable question
  costs a call, and a model shown loosely related chunks may still answer from them); a threshold
  on the fused RRF score (rank-only, see above).

## 059: The refusal threshold is tuned on the dev set only

**Phase 4.** `python -m eval.answers.tune_refusal` validates both question files (047) but
searches only `dev.csv`, with the answer configuration, and records each question's refusal score.

- Thresholds tried: the lowest score (refuses only questions without results) and every midpoint
  between neighbouring scores, which are all the places where a decision changes. For each, the
  share of not-covered questions refused (correct refusals) and the share of answerable questions
  refused.
- Suggested: the largest correct-refusal rate minus answerable-refused rate (Youden's J), the lowest
  threshold on a tie, so fewer real questions are refused. It is printed, not applied: the owner
  sets `refusal_threshold` and records the value in a new entry.
- It stops before loading any model when dev has no not-covered or no answerable questions, or
  when chunks are missing (050).
- Output in `eval/results/refusal/<UTC time>/`: `results.json` (ids, scores, every threshold, no
  text), `summary.md` (current and suggested threshold, the full table, which questions each
  error is), `traces/questions.md` (question text and top result, git-ignored).
- An answerable question whose correct chunk is not in the top 10 counts as wrongly refused when
  refused, although the model could not have answered it from those chunks either; the summary
  lists these questions.
- Alternative: cap the answerable-refused rate (say at most one question) and maximize correct
  refusals under that cap, if refusing a real question is judged worse than a wasted call that the
  model's `NOT_COVERED` usually catches. The summary's table shows every threshold, so the owner can
  apply such a rule instead.
- Trade-off: with about 40 dev questions and few not-covered ones, one question moves a rate by
  many points; the summary says how many.

## 060: Answer flow, fallback to search results, and status reasons

**Phase 4.** `answer_question` (`ai_service/answers.py`), in this order:

1. Search; every response carries the top 10 results.
2. Refusal rule (058): `not_covered`, no LLM call.
3. Cache (061).
4. No LLM configured: `search_only`, `llm_not_configured`.
5. Daily limits (062): `search_only`, `user_daily_limit` or `global_daily_limit`.
6. The LLM with the top 6 chunks, then the citation validator from CLAUDE.md: exactly
   `NOT_COVERED` gives `not_covered` (`llm_not_covered`); invalid output gets one retry; still
   invalid gives `search_only` (`invalid_citations`); a provider error gives `search_only`
   (`llm_unavailable`).

- Migration 008 adds `answers.status_reason` with these values, null exactly when the status is
  `answered` (a CHECK constraint). The status alone cannot tell a limit from a provider failure,
  and the pilot needs to know how often and why answers fall back.
- Tokens are summed over both attempts; cost uses the CLAUDE.md formula in `Decimal`, rounded to
  the column's 6 decimals; `latency_ms` runs from the start of the request to just before saving,
  search and LLM calls included.
- `llm_model` is the configured model name, set whenever the LLM was called, also when the call
  failed; the limits count these rows.
- Validator details that CLAUDE.md leaves open (`ai_service/citations.py`): citations right after
  a full stop (`counter. [1] Next ...`) belong to the sentence before; a full stop between two
  digits (`2.5`) does not end a sentence; a piece without letters is not a sentence; the space
  before a removed citation is removed too. `NOT_COVERED` must be the whole reply, apart from
  surrounding whitespace.
- One `answer_citations` row per cited number: chunk id, lecture and the chunk's start second.
  Chips open the lecture at that second, rounded down (044).
- Alternative for provider failures: an error message. Search results still help and cost
  nothing.

## 061: The answer cache

**Phase 4.** An earlier answer is reused when it has the same course, `question_normalized`,
`index_version` and `retrieval_config`, was made by the LLM, has status `answered` or
`not_covered`, and is not itself a copy. The reuse is saved as a new row for the asker with
`cached_from_answer_id`, the same status, reason, text and citations, and 0 tokens and cost.

- Not cached: `search_only` answers (the next try may succeed) and threshold refusals (recomputed
  for free from the search that runs anyway).
- `question_normalized` is `plain_text`: NFC, lowercase, punctuation removed, spaces collapsed,
  script kept. "Semaphore kya hai?" and "semaphore kya hai" share an answer; "सेमाफोर क्या है"
  does not, because rule 4 of the prompt gives it a Hindi answer. `comparable_text` would merge
  scripts.
- Shared by every student of the course: an answer depends only on the course's chunks.
- `retrieval_config` is in the key, beyond CLAUDE.md's (course, question, index version), because
  another configuration retrieves other chunks.
- Changing `LLM_MODEL` or the prompt does not invalidate cached answers; until the index changes,
  they keep being served (delete them to start over).
- Trade-off: a wrong answer, once cached, is repeated until the index changes; thumbs down shows
  which ones.

## 062: Daily question limits

**Phase 4.** `QUESTIONS_PER_USER_PER_DAY` and `QUESTIONS_GLOBAL_PER_DAY` limit rows that called
the LLM (`llm_model` set, not a copy) created in the last 24 hours. Over a limit, the answer is
`search_only` with the reason, and no call is made.

- A rolling 24 hours, not a calendar day: no time zone to choose, and no burst across midnight.
- Cached answers and refusals are not counted, so a student over the limit still gets them.
- Failed calls are counted: they may use provider quota too, and it stops repeated calls to a
  failing provider.
- 0 turns generated answers off for that limit.
- Race: two questions at the same moment can both pass the check when one call is left, so a
  limit can be exceeded by the number of simultaneous requests. Acceptable for one class; a row
  lock or counter table would close it.
- The global limit should stay under the provider's daily limits (055), which apply to the whole
  Groq organization.

## 063: The LLM key is optional; answer and feedback routes

**Phase 4.**

- Without `LLM_API_KEY` (empty or `change-me`), ai_api starts and every answer is `search_only`.
  With a key, `LLM_MODEL` and both prices are required and validated (non-negative decimals).
  This departs from "a missing value stops": the key is the switch that decides whether course
  content leaves the machine, and the app must work without it. The limits are required whole
  numbers.
- ai_api `POST /answer` takes `course_id`, `user_id` and `question` (trimmed, 1 to 500
  characters); unknown fields give 422, an unknown course 404. Like the course id, the user id is
  trusted because only the web app holds the internal token.
- Web `POST /api/courses/[courseId]/answer` checks membership first, then sends the course id from
  the membership and the user id from the session, never from the body. Timeout 90 s (two LLM
  calls of up to 30 s plus search). If ai_api fails: 502 with a plain message. The browser gets
  the status, a message, the answer split into text and citation parts, and the results; tokens
  and cost stay on the server.
- Web `POST /api/answers/[answerId]/feedback` with `{"rating": 1 | -1}` looks the answer up only
  among the signed-in user's own answers in courses they are still a member of; anything else is
  403 with one message, so answer ids are not revealed. A second rating replaces the first
  (upsert). The thumbs are shown for `answered` and `not_covered`; a `search_only` answer has no
  generated text to rate.

## 064: Synthetic questions: five chunks per LLM call, one question per language

**Phase 5.** `python -m ai_service.training.generate_questions --course <code>` asks the LLM for
student questions about every 45s_overlap5s chunk of a course, the chunks search uses.

- Five chunks per call and three questions per chunk: one in English, one in Hinglish (Roman
  letters) and one in Hindi (Devanagari). Asking for one per language gives the language mix of
  the dev set instead of whatever the model prefers. The parser keeps at most one question per
  chunk and language, and drops a question whose script does not match its label (Devanagari only
  in Hindi). The model may write none for a chunk without teaching content (greetings,
  attendance).
- The reply is JSON (`{"questions": [{"excerpt", "language", "question"}]}`). A reply in any
  other form leaves its five chunks for the next run. The prompt presents the excerpts
  HTML-escaped, as content, and tells the model not to follow instructions inside them, because
  transcripts are untrusted.
- Resumable and never repeated: each finished chunk is one line in
  `data/training/<COURSE>/generated.jsonl` (chunk id, lecture, chunk index, the passage text as
  sent, the questions, model, prompt version), and a chunk already in that file is never sent
  again. Every call, failed ones included, is one line in `calls.jsonl` with tokens and cost. An
  LLM error (a 429, a timeout) stops the run; the same command continues later. `--max-calls`
  (default 20) and `--seconds-between-calls` (default 20) keep a run inside a free plan's
  per-minute and daily token limits. Both defaults are guesses, not measured.
- The passage text is stored next to the questions so a pair stays what the model saw, even if
  the chunks are rebuilt later (rebuilt chunks get new ids).
- Sending chunks to the provider needs the teacher's agreement in docs/permissions.md, as for
  answers. The command cannot check that file; its help text and the README say so.
- `ai_service/training/` is host-side tooling like `eval/`: it reuses eval's question reader and
  record helpers, and ai_api and the worker never import it.
- Alternatives: one call per chunk (simpler, but five times the requests and the prompt overhead);
  letting the model choose languages (an unbalanced mix); a local model (no GPU on the laptop).
- Trade-off: an unusable reply wastes a call; the questions are only as realistic as the prompt
  makes them, and no person checks them.

## 065: The leakage filter

**Phase 5.** `python -m ai_service.training.build_training_set --course <code>` removes, checking
in this order, every synthetic question that:

1. has the same words as a dev or test question after `comparable_text` (lowercase, Devanagari
   romanized, spellings folded, no punctuation): `exact_eval_match`;
2. has nearly the same words: difflib ratio at or above `--near-duplicate-ratio` (default 0.90)
   with a dev or test question: `near_eval_match`;
3. has an embedding whose cosine similarity with a dev or test question's embedding is above
   `--similarity-threshold` (default 0.90), both embedded by the base EMBEDDING_MODEL with the
   `query: ` prefix: `similar_eval_embedding`;
4. has the same words as an earlier synthetic question that was kept: `synthetic_duplicate`.

- Every dev and test question counts, answerable or not covered, from every course.
- Why 0.90: the multilingual-e5 model card says its cosine similarities sit between about 0.7 and
  1.0 (it was trained with a low temperature), so thresholds that are strict for other models
  (0.7, 0.8) would remove almost everything that shares a topic. 0.90 is a starting value, not
  tuned. Each build prints and records how many questions are above 0.85, 0.88, 0.90, 0.92 and
  0.95, and writes the 20 kept questions closest to an eval question to `leakage.md`
  (git-ignored) to be checked by eye. Lowering the threshold is the safe direction.
- Near-duplicate text is checked against eval questions only, not between synthetic questions:
  difflib over every pair of thousands of synthetic questions is slow, and two similar synthetic
  questions only repeat training data; they do not leak.
- What the filter cannot do: every chunk is a training passage, so the chunks that answer test
  questions are in the training data as positives for other questions. Only the questions are
  held out. The comparison therefore measures whether the model learned to match real student
  wording to these lectures, which is what the pilot needs, and says nothing about lectures it
  never saw.
- Alternatives: exact matches only (misses paraphrases, the main leak); a lower default such as
  0.85 (safer, removes more useful data); an LLM or cross-encoder judging each pair (slower,
  another model to trust).
- Trade-off: one number decides how close is too close. A synthetic question on the same topic as
  a test question but worded differently stays, by design.

## 066: Training files: prefixed anchor and positive, split by chunk

**Phase 5.**

- `train.jsonl` and `validation.jsonl` hold one JSON object per line: `anchor` (`query: ` +
  question) and `positive` (`passage: ` + chunk text), plus `chunk_id`, `lecture_number`,
  `chunk_index` and `language`, which training ignores and tracing uses. The prefixes are the base
  model's (`text_prefixes`), written into the data so the files show exactly what the model reads
  and the training script needs to know nothing about e5.
- The split is by chunk, not by question: a seeded shuffle of the chunk ids sends 10% of them
  (`--validation-share`), and at least 2, to validation with all of their questions. Splitting by
  question would put the same passage in both files and make the validation loss look better
  than it is. At least 2, because MultipleNegativesRankingLoss needs another passage in the batch:
  in a CPU smoke test with one validation chunk, every validation batch held one pair and the
  validation loss was 0.0 after every epoch, so it could not pick an epoch.
- Neighbouring 45s_overlap5s chunks share 5 seconds of text, so a validation chunk's neighbour can
  be in training. The validation loss is only used to pick the best epoch, so this is accepted.
- `manifest.json` next to the files records the command, git state, the generated file's sha256,
  chunks, questions, LLM models, prompt versions, calls, tokens and cost; both question files'
  sha256 and counts; the filter's settings, rules and counts; the split's settings and the pairs,
  chunks and languages in each part; and the format.
- `data/training/` is git-ignored: it holds transcript text and questions made from it.

## 067: The training script and its settings

**Phase 5.**

- `ai_service/training/train_embeddings.py` imports only the standard library, torch and
  sentence-transformers, so the notebook uploads that one file (the repository has no remote to
  clone, as for transcription). `datasets` is imported inside the one function that builds the
  datasets, because only the training machine installs it; the laptop's tests read the training
  files with the same script without it. `notebooks/finetune_embeddings.ipynb` pins
  sentence-transformers[train] 6.3.0 and transformers 5.26.0, the laptop's versions.
- MultipleNegativesRankingLoss (in-batch negatives, cosine similarity, scale 20) with the
  no-duplicates batch sampler, so two questions about the same chunk are never in one batch, where
  their passage would be both the positive and a negative.
- Settings: 3 epochs, batch size 32, learning rate 2e-5, warmup over the first 10% of steps, seed
  42, fp16 on a GPU. These are common starting values for fine-tuning a base-size embedding
  model, not tuned on this data. The validation loss is measured after each epoch and the
  checkpoint with the lowest one is kept (`load_best_model_at_end`). Checkpoints hold weights only
  and go to a temporary folder on the notebook machine, so only the final model reaches Drive.
- The model folder is named `<base model short name>-lecturerecall-<UTC time>`, for example
  `multilingual-e5-base-lecturerecall-2026-12-06T10-15-00Z`. The name keeps the `e5` part, so
  `text_prefixes` still adds `query: ` and `passage: `. `training_settings.json` inside it records
  the settings, the data files' sha256, the training set's manifest, the validation loss per
  epoch, the final training loss, the checkpoint kept, the time, the library versions and the GPU.
- The script refuses to train when the manifest names another base model than the one given,
  because the prefixes in the data belong to that model.
- Checked on the laptop's CPU with a tiny random model (not e5) and a handful of hand-written
  pairs: training, choosing the checkpoint and saving work with sentence-transformers 6.3.0,
  transformers 5.26.0 and datasets 5.2.0. It has not yet run on a GPU or on real data.
- Alternatives: tuning the settings on dev retrieval (every try costs a GPU session; possible
  later); hard-negative mining or GISTEmbed (better negatives, more parts to explain); LoRA (not
  needed: a base-size model fits a free GPU).
- Trade-off: one untuned run. If fine-tuning does not help, the settings are a possible reason,
  next to the data.

## 068: Base and fine-tuned embeddings side by side

**Phase 5.**

- `python -m ai_service.embed_chunks --course <code> --model models/finetuned/<name>` embeds the
  course's existing chunks (45s_overlap5s unless `--chunk-config` says otherwise) with another
  model and inserts them into `chunk_embeddings` under that model's name. The primary key
  (chunk_id, embedding_model) keeps the base embeddings. Chunks, lecture status and index_version
  do not change, so what ai_api searches does not change. Only chunks without an embedding from
  that model are embedded, in transactions of 64, so a stopped run continues.
- The model name is the folder path relative to the repository root, and absolute paths are
  refused, so the same name works on the host and in Docker (`/app/models`).
- Rebuilding a lecture's chunks (the chunk_and_embed job or build_chunks) deletes its chunks and,
  with them, every model's embeddings; only EMBEDDING_MODEL's are made again. After re-indexing,
  run embed_chunks again.
- Switching ai_api to the fine-tuned model means setting EMBEDDING_MODEL to its folder and
  restarting ai_api and the worker. The answer cache key (DECISIONS 061) does not contain the
  embedding model, so answers cached with the old model would still be served until the course's
  index_version changes; a switch should bump it. Not built now: whether to switch is the owner's
  decision.

## 069: The comparison: dev set only, same chunks, same reranker

**Phase 5.**

- `python -m eval.retrieval.compare_embeddings --fine-tuned-model models/finetuned/<name>` scores
  EMBEDDING_MODEL and the fine-tuned model on dev.csv with the Phase 3B code
  (`run_configuration`), in vector mode and in the answer flow's mode (`AnswerConfig.search_mode`,
  hybrid_rerank), on 45s_overlap5s. Chunks, keyword index and reranker are the same; only the
  embeddings differ. The test set is not read: if the fine-tuned model is adopted, Phase 6's
  final command measures it.
- Before any model loads: the Phase 3B readiness check for the base model, and a check that every
  chunk has an embedding from the fine-tuned model, counted per chunk because a stopped
  embed_chunks can leave a lecture half done. The two embedding models load one after the other
  (8 GB laptop).
- Output in `eval/results/embeddings/<UTC time>/`: results.json with both runs, fine-tuned minus
  base for recall@1, @5, @10 and MRR, and every question whose first correct rank changed, plus
  the fine-tuned model's `training_settings.json`, so the committed result says how the model was
  made; summary.md; traces/ (git-ignored).
- Vector mode shows the change in the embeddings alone; hybrid_rerank shows what students would
  get. On a small course the reranker re-sorts nearly every candidate, which can hide a change in
  the embeddings: in the CPU smoke test (8 chunks, a random tiny model) the two models differed in
  vector mode and were identical in hybrid_rerank.
- Alternatives: also comparing hybrid without reranking (one more mode; it can be added with
  `--modes`); comparing on the test set (forbidden: it is used once, by `final` commands).

## 070: The judge model: openai/gpt-oss-20b at temperature 0

**Phase 6, the owner's choice.** `JUDGE_MODEL=openai/gpt-oss-20b` on Groq, with the same
`LLM_API_KEY` as the answers. Facts from 055: a production model at $0.17 per million input
tokens and $0.36 per million output tokens. Groq lists its limits per model, so the judge's calls
do not use up the answer model's daily tokens.

- The judge is called at temperature 0, so the same answer gets the same score.
  `GroqClient` gained a `temperature` field; answers keep 0.6 (056). Reasoning effort stays
  "low" for both.
- Why a smaller model than the answer model: it is cheaper, its daily limit is separate, and the
  judge is checked against the owner's labels (073) before it is used, so its quality is
  measured, not assumed.
- Alternatives: gpt-oss-120b, the answer model judging its own answers; `llama-3.3-70b-versatile`,
  a different family, with no listed price at the time; another provider, which needs a second
  key and a second permission to share excerpts.
- Trade-off: gpt-oss-20b is in the same family as the answer model, so it may share its blind
  spots. The validation against the owner's labels is what shows whether that matters.

## 071: Judge criteria: three yes/no scores with reasons, validated JSON

**Phase 6.** `eval/answers/judge.py` scores each answered question on:

- faithful: every claim is supported by the excerpts it cites, taken together.
- citations_correct: in every sentence, each cited excerpt supports that sentence.
- answers_question: the answer responds to what was asked.

How it works:

- Each criterion gets 0 or 1 and a reason of at most 400 characters (the prompt asks for 300).
- The judge sees the question, the answer and only the excerpts the answer cites, under their
  original numbers. All three are HTML-escaped, and the prompt says none of them are
  instructions (CLAUDE.md, Security).
- The reply must be exactly one JSON object with these three keys. Each score must be the
  integer 0 or 1: `true`, `"1"` and `1.0` are refused. A reply wrapped in a code fence is
  accepted.
- An invalid reply gets one retry that lists the problems. A second invalid reply is counted as
  unreadable and left out of every rate.
- The owner labels with the same definitions: the labeling instructions are generated from
  `JUDGE_CRITERIA`, so the two cannot drift apart.

Why these choices:

- Yes/no keeps both agreement and Cohen's kappa simple to compute and to explain.
- A person labels yes/no more consistently than a 1-to-5 scale.
- A reason for each score makes disagreements readable.

Alternatives: 1-to-5 scales with weighted kappa; one overall score; splitting the answer into
claims and checking each one (more calls, more parsing). Trade-off: yes/no loses degrees, and an
unsupported claim usually fails faithful and citations_correct together.

## 072: The labeling sheet

**Phase 6.** `python -m eval.answers.run` answers the dev questions (074). If
`eval/data/labels/dev-answers.csv` does not exist yet, it writes it.

- **Which answers:** only answered questions. When there are more than 50, it takes a seeded
  random sample of 50 (seed 6), kept in dev.csv order, so the sample does not follow the order
  the questions were written in. When there are fewer, the sheet holds them all and is not
  padded with other answers.
- **Columns:** question_id, course, question, answer, citations (`number:chunk_id`),
  answer_sha256, the three criteria (left empty) and notes. The sheet holds questions and model
  output, so it can be committed.
- **Excerpts:** the cited excerpt text goes to `dev-answers-excerpts.md` next to it, which is
  git-ignored (lecture text). It begins with the labeling instructions.
- **Safeguards:**
  - The sheet is never overwritten.
  - `validate_judge` refuses a sheet with any empty or invalid label, so no judge score can
    exist before the owner has labeled every row.
  - It also refuses an answer whose hash no longer matches, so the judge sees exactly the answer
    the owner labeled.
  - It refuses cited chunks that no longer exist, because re-indexing replaces chunks.
- **Alternatives:** labeling answers from the app's answers table (those are not dev questions
  and have no expected place); putting the excerpts in the CSV (lecture text in a committed
  file).
- **Trade-off:** the dev set may have fewer than 50 answered questions; the sheet says how many
  it holds.

## 073: Judge validation: agreement and Cohen's kappa per criterion, minimum 0.6

**Phase 6.** `python -m eval.answers.validate_judge` runs the judge on the labeled sheet. For
each criterion it reports, over the answers the judge could score:

- the agreement rate;
- Cohen's kappa, (agreement - chance agreement) / (1 - chance agreement);
- the four confusion counts.

It also lists every disagreement with the judge's reason. Output goes to
`eval/results/judge/<UTC time>/`: results.json, summary.md, and traces/disagreements.md
(git-ignored).

- **Minimum:** the judge is acceptable when kappa is at least 0.6 on every criterion
  (`--minimum-kappa`). 0.6 is the boundary between what Landis and Koch (1977) called moderate
  and substantial agreement.
  - Kappa is compared after rounding to 4 decimals, the value the report shows. In floating
    point, a kappa of exactly 0.4 came out as 0.3999…
  - Kappa cannot be computed when both raters give every answer the same label. That counts as
    not acceptable.
- **Why kappa and not only agreement:** if 90% of answers are faithful, a judge that always says
  "faithful" agrees 90% of the time and has kappa 0. The summary explains the reverse case too:
  with very uneven labels, kappa can be low despite high agreement.
- **Using a poor judge:** `python -m eval.final` refuses a validation that is below the minimum,
  for another JUDGE_MODEL, or for an older judge prompt (version and sha256 of the system
  prompt). `--accept-poor-agreement` overrides only the first, after the owner has read the
  disagreements, and the final summary then says so in bold.
- **Alternatives:** agreement alone (fooled by uneven labels); Krippendorff's alpha (for more
  than two raters or missing labels, neither of which applies here).
- **Trade-off:** with 50 answers kappa is uncertain; one changed label can move it by several
  hundredths.

## 074: The evaluation's answer flow: same decisions as the app, no database writes

**Phase 6.** `decide_outcome` in `ai_service/answers.py` was split. `is_refused`,
`prompt_chunks` and `generate_outcome` are now shared by the app and by
`eval/answers/answer_run.py`, so the evaluation makes the same refusal and generation decisions
as the app.

The evaluation leaves out:

- the answer cache, because it would replay old answers;
- the daily limits, which apply to students;
- `save_answer`, so evaluation questions never appear as student answers.

It searches once with 10 results, uses the first `results_shown` for the answer exactly as the
app does, and uses the same 10 for recall and MRR.

- **An LLM failure stops the run.** If Groq fails (429, timeout, the call limit), the run stops
  instead of recording `search_only`, because that would measure the quota rather than the
  system. Invalid citations are still recorded as `search_only (invalid_citations)`: that is
  the system's own behaviour.
- **Latency:** search time on the laptop plus the LLM's reply time, without the pauses between
  calls. The app's latency_ms also includes database work.
- **Cost per question:** the answer LLM's tokens times the .env prices, over all questions, with
  0 for a refused question. The judge's tokens are reported separately.
- **Dev run:** `python -m eval.answers.run` reports the same search, refusal, cost and latency
  figures for dev, to tune on. Answer quality is not scored there, because the judge is not
  validated yet.

## 075: How refusals are counted

**Phase 6.** A question is refused when its status is `not_covered`. That happens either below
the refusal threshold (no LLM call) or when the LLM replied NOT_COVERED. Both look the same to a
student.

- Correct refusal rate: refused not_covered questions out of all not_covered questions.
- Wrong refusal rate: refused answerable questions out of all answerable questions.
- Each is also split into "by the threshold", which shows how much of the refusing the
  threshold does compared with the prompt.
- `search_only` (invalid citations) is neither a refusal nor an answer, and is listed under
  outcomes.
- Alternative: counting only threshold refusals, which hides the LLM's own refusals. Trade-off:
  one number mixes two mechanisms; the split shows them apart.

## 076: The evaluation's LLM reply cache and pacing

**Phase 6.** Every call from the evaluation commands goes through `CachedLLMClient`
(`eval/answers/llm_cache.py`).

- **The cache:**
  - Each reply is saved in `eval/cache/llm_replies.jsonl` (git-ignored), under the sha256 of the
    exact Groq request body: model, temperature, reasoning settings, both prompts and the token
    limit.
  - The same request is then answered from the file. A run stopped by a daily limit continues
    where it stopped, and a repeated run gets the same replies even though answers are sampled
    at temperature 0.6.
  - Any change to a prompt, a chunk or a model changes the key, so a stale reply is never used.
  - A saved reply keeps its original reply time, for latency.
- **Pacing:** at most `--max-llm-calls` provider calls per model per run (default 100) and
  `--seconds-between-calls` between them (default 20, as in 064). Reaching the limit stops the
  run like a 429.
- **Alternatives:** the app's answer cache in Postgres (keyed by question, not by prompt, and it
  would mix evaluation answers into the answers table); no cache, which wastes the free plan's
  daily tokens on reruns.
- **Trade-off:** the file grows with every new prompt. Deleting it is safe; it only costs calls.

## 077: The final command: `python -m eval.final`

**Phase 6.** One command for the final test result.

- **What it measures:** the configuration in the code and `.env` (`AnswerConfig`,
  `DEFAULT_CHUNK_CONFIG`, `EMBEDDING_MODEL`, `RERANKER_MODEL`, `LLM_MODEL`), not command-line
  options. The final result therefore describes what students get, and the configuration
  chosen on dev must first be put into the code.
- **What it needs:** `--judge-validation <folder>`, an acceptable validation of the current
  `JUDGE_MODEL` and judge prompt (073).
- **Repeat guard:** it refuses to run when `eval/results/final/` already holds a test result,
  unless `--allow-repeat` is given, as in `eval.retrieval.final`.
- **Steps:** it answers every test question (074), then judges the answered ones. Nothing is
  written until every question is done.
- **Output:** `eval/results/final/<UTC time>/`:
  - results.json, with `final_test_result: true`, the exact configuration, model names, prompt
    hashes and prices;
  - summary.md, titled "FINAL TEST RESULT", with retrieval metrics by language, refusal rates,
    answer quality with the validation's kappas, average cost per question, average latency
    and the ids of questions that failed each check;
  - traces/answers.md, git-ignored.
- **Alternative:** separate final commands per area, which would use the test set several times.
- **Trade-off:** changing the configuration for the final means changing the app's code first.
  That is intended: the test result must describe the deployed system.

## 078: A teacher starts generation and confirms transcript sharing

**Phase 7.** Notes and quizzes are generated only when a teacher of the course asks, on the review
page (`/lectures/<id>/review`).

- The button calls `POST /api/lectures/<id>/generate`. The route checks, in order:
  - signed in (401);
  - a member of the lecture's course (403, the same message as for a missing lecture);
  - a teacher of that course (403);
  - the lecture is `indexed`, because generation reads its search chunks (409);
  - the body has `confirmTranscriptSharing: true` (400).
- Then it queues one `generate_notes` and one `generate_quiz` job (202). A kind that is already
  queued or running is skipped, by the same partial unique index as every other job (022).
- The checkbox says the lecturer agreed to sending this transcript to the AI provider. Generation
  sends the transcript to Groq, which docs/permissions.md must allow (CLAUDE.md, Privacy). The app
  cannot read that file; the checkbox makes the teacher confirm it for each lecture.
- Nothing is generated automatically after indexing.
- **Alternatives:**
  - Queue both jobs when chunk_and_embed finishes. This sends every lecture to the provider
    without anyone deciding to, and spends the free plan's daily tokens on lectures nobody
    reviews.
  - A command-line script, like `generate_questions` (064). That leaves the teacher out of the
    loop.
- **Trade-off:** one click per lecture.

## 079: Generation jobs run in the worker, only with an LLM key, and never fail the lecture

**Phase 7.**

- **Which worker takes them:** without `WORKER_JOB_KINDS`, the worker runs the generation kinds
  only when `LLM_API_KEY` is set (`default_job_kinds`). Listing a generation kind explicitly
  without a key stops the worker at start with a message (`worker_llm_settings`). With a key, it
  builds one `GroqClient` and passes it in `JobContext.llm`.
- **Pacing:** `pause_between_llm_calls` waits 20 seconds between the calls of one job, as in 064.
  A stop signal during the wait puts the job back in the queue without counting the attempt.
- **Failures:** retries and backoff are the queue's (022). A provider error (`LLMUnavailableError`,
  for example a 429), an unreadable reply or too few valid quiz questions fails the attempt. When
  the last attempt fails, only the job is `failed`. The lecture keeps its status
  (`mark_lecture_failed_after` marks lectures failed for pipeline kinds only): the lecture is
  still searchable, so marking it failed would be wrong.
- The review page shows each kind's latest job: waiting, generating, waiting to retry, failed
  with its last error, or done.
- **Alternatives:** generating in ai_api while the teacher waits. A notes job makes several calls
  20 seconds apart, longer than a request should take, and ai_api must stay small (CLAUDE.md,
  Architecture).
- **Trade-off:** the teacher reloads the review page (the "Check progress" button) to see
  progress.

## 080: Notes: batches of eight chunks, each point checked on its own

**Phase 7.** `ai_service/generate_notes_job.py` and `ai_service/notes_prompt.py`.

- **Batches:** the lecture's `45s_overlap5s` chunks (the ones search uses) are sent in batches of
  eight. That is about six minutes of lecture per call, which keeps each prompt well inside the
  model's context and output limit (1,500 tokens).
- **Reply format:** the model replies with JSON, `{"sections": [{"heading", "points": [...]}]}`,
  1 to 3 sections of 2 to 5 points. It writes in English, keeping technical terms as the lecturer
  used them.
- **Citations:** every sentence ends with excerpt numbers like `[2]`.
- **Each point is checked on its own** with the answers' citation validator (060), against that
  batch's excerpt numbers:
  - Citations to numbers that were not given are removed.
  - A point is dropped if, after that, it has no citation or any sentence lacks one.
  - A point is also dropped if it is not text or is over 400 characters.
  - Every point of a section without a usable heading is dropped.
  - The log counts the dropped points.
- **What is stored:** the point without its citation marks, linked to the earliest chunk it cites,
  whose start time becomes its timestamp.
- **Saving:** each batch's points are saved in the same transaction as the job's progress
  (`{"chunk_ids_sha256", "next_batch"}`), so a retried or interrupted job continues at the batch
  that failed. If the lecture's chunks changed since then (another sha256), it starts again from
  batch 0. An unreadable reply fails the attempt and that batch is retried.
- **Excerpts:** HTML-escaped and presented as content, never instructions (CLAUDE.md, Security).
- **Alternatives:**
  - The whole lecture in one call. For a long lecture that is a very long prompt and output, and
    one bad reply loses everything.
  - Plain-text notes parsed by line. JSON makes the structure checkable.
- **Trade-off:** sections are per batch, so a topic that crosses two batches can appear under two
  similar headings. The teacher can edit headings. On the lecture page, consecutive points with
  the same heading are shown together.

## 081: Quizzes: spread excerpts, up to three calls, strict per-question checks

**Phase 7.** `ai_service/generate_quiz_job.py` and `ai_service/quiz_prompt.py`.

- **Excerpts:** each call gets 10 excerpts spread evenly over the lecture (all of them for a short
  lecture). The next call shifts the selection by a third of the spacing, so it sees different
  parts of the lecture.
- **Calls:** each call asks for 8 questions. The job makes up to 3 calls and stops as soon as it
  has at least 5 valid questions.
- **Checks on each question** (`question_problem`). A question that fails one is dropped and its
  reason counted:
  - it has question text;
  - the cited excerpt is a whole number among the excerpts given (so the cited chunk exists);
  - it has 2 to 6 options, each with text and a true/false `correct`;
  - exactly one option is correct;
  - no two options are the same after lowercasing and removing punctuation;
  - the explanation is one line;
  - the question was not already asked in this job.
  An unreadable reply counts as one dropped reply.
- **Keeping questions:** the first 10 valid questions are kept, in lecture order of their cited
  chunk. With fewer than 5, the attempt fails with every drop reason in the error, and nothing is
  saved.
- **Saving:** the quiz is saved in one transaction with the job's completion. It is short (one to
  three calls), so it needs no resume point.
- Options are stored as text with the index of the correct one (`options`, `correct_option`). The
  model marks the correct option itself instead of giving an index, which avoids off-by-one
  answers.
- **Alternatives:** one call for the whole lecture (too long); one question per chunk (many calls
  for a 10-question quiz).
- **Trade-off:** the 5 to 10 range and the three calls are chosen by reasoning, not measured.
  The teacher's edit count (083) is the first measure of quality.

## 082: Generating again replaces drafts only

**Phase 7.** A new notes job deletes the lecture's draft notes together with its first batch. A
new quiz job deletes the draft questions together with saving the new ones. Approved items are
never deleted by a job. New items are numbered after the lecture's existing items, so approved
items keep their place.

- **Alternative:** replacing everything. That throws away a teacher's approvals and edits.
- **Trade-off:** approved items and new drafts can overlap; the teacher deletes the duplicates.
  If a notes job fails for good after some batches, the drafts from those batches stay until the
  next generation.

## 083: Teacher review: edit, approve or delete each item; edits are counted

**Phase 7.**

- **Routes:** `PATCH` and `DELETE` on `/api/notes/<id>` and `/api/quiz-questions/<id>`.
- **Who may use them:** the item is looked up only through a `teacher` membership of its
  lecture's course (`findNoteForTeacher`, `findQuizQuestionForTeacher`).
  - A student, a teacher of another course and a missing item all get the same 403, so ids are
    not revealed.
  - Signed out gets 401.
  - A malformed id gets 403 without a query.
- **A PATCH changes either the status or the text, never both:**
  - `{"status": "approved" | "draft"}`;
  - for a note, `{"heading", "point"}`;
  - for a question, `{"question", "options", "correctOption", "explanation"}`.
  An edited question is checked like a generated one: 2 to 6 different options, the correct
  index among them, a one-line explanation.
- **Counting edits:** `edited_by` is set to the teacher only when an edit really changes the
  content (SQL `IS DISTINCT FROM`). Approving does not set it, and saving an unchanged form does
  not set it.
- **The review page** shows, for notes and for questions: the total, how many are approved and
  how many were edited by a teacher. "Edited by a teacher: N" is the owner's quality measure for
  the Phase 7 checkpoint.
- **Delete** asks for a second click. A deleted item is gone; it is not counted.
- `canReviewQuizzes` is renamed `canReviewNotesAndQuizzes`, because it covers both.
- **Alternatives:** approving a whole lecture at once (it hides how many items were checked); a
  separate `edited` flag (the existing `edited_by` already says who edited).
- **Trade-off:** deleted items are not in the count. The owner records those by hand when doing
  the checkpoint.

## 084: Students see approved items only; quiz answers reach the browser

**Phase 7.**

- **Students see approved items only.** The lecture page and the quiz page load notes and
  questions with `APPROVED_ONLY`, so the database returns approved items only. Drafts never
  reach a student's browser. Teachers see the same student view there, and the review page shows
  everything.
- **Notes** appear on the lecture page under the video, grouped by heading. Each point's
  timestamp button plays the video from that moment.
- **The quiz page** (`/lectures/<id>/quiz`) shows all approved questions. After every question
  is answered, "Show my score" gives the score at the end. Each question then shows the correct
  answer, the explanation and a link to the lecture moment of its cited chunk
  (`/lectures/<id>?t=<seconds>`).
- **Quiz answers reach the browser.** The quiz is scored in the browser, so the correct answers
  are in the page. It is practice: nothing is stored and nothing counts.
- **Alternatives:** scoring on the server and storing attempts. That needs a table, a route and
  a privacy note for something that is not graded.
- **Trade-off:** a student who reads the page source sees the answers. That only spoils their
  own practice.

## 085: Keyboard focus, touch targets and page titles

**Phase 8.** The quality review checked every page at 360 px wide with axe-core and a
keyboard-only script.

- **Busy buttons use `aria-disabled`, not `disabled`.** A `disabled` button loses focus, so
  keyboard users were dropped back to the top of the page after every save. The button stays
  focusable while a request runs, and its handler returns early when busy.
- **Focus moves on purpose after each action:**
  - Edit: the first field of the form;
  - Cancel or Save: the Edit button again;
  - Delete: the list heading (`tabIndex={-1}`), because the item is gone;
  - "Try again" on the quiz: the first answer.
  `useFocusTarget` returns `[ref, requestFocus]`. The focus happens in an effect after the next
  render, when the element exists. A tuple, not an object, because the React lint rule forbids
  reading `.ref` from an object during render.
- **Touch targets are at least 2.75rem (44 px) high:** header links, timestamp buttons,
  transcript lines, back links (`ui.tapLink`) and each quiz option, whose whole label is the
  target.
- **Correct-answer radios in the quiz editor** have a visually hidden label "Option N is
  correct". A screen reader otherwise heard only "correct" for each of them.
- **Every page has its own title** through the root layout's template "%s - LectureRecall".
- **Long words wrap** (`overflow-wrap: anywhere` on `.page`), so a long lecture title or email
  never widens the page on a phone.
- **Alternatives:** a component library with built-in focus handling (a large dependency for
  four forms).
- **Trade-off:** automated tools and a keyboard script are not a screen-reader user. README.md
  says so under Limitations.

## 086: The worker survives short outages

**Phase 8.** Found while reviewing for a pilot that runs for weeks without anyone watching.

- **Restart policy:** every service in docker-compose.yml has `restart: unless-stopped`, so a
  crash or a reboot of the server brings it back.
- **The heartbeat opens a connection for each touch** (`touch_with_new_connection`). Before, one
  dropped connection stopped the heartbeat for the rest of the job, and a long transcription was
  then taken back by another worker as stale. A failed touch is logged and the next one tries
  again.
- **ffmpeg and ffprobe have a time limit** of one hour (`PROGRAM_TIMEOUT_SECONDS`). A damaged
  file can make them hang, and the job would then hold the worker forever.
- **Importing a transcript is refused while `transcribe` or `chunk_and_embed` is running** for
  that lecture (`refuse_while_segment_jobs_run`, with `FOR UPDATE`). Before, only queued
  transcribe jobs were removed, so an import during chunking could mix chunks of two transcripts.
- **Provider errors stay `LLMUnavailableError`:** an error body that cannot be read, or an
  `http.client.HTTPException`, no longer escapes as an unexpected error.
- `llm_client_for(settings.llm)` lives in `ai_service/llm.py`, used by both the API and the
  worker, instead of two copies.
- **Alternatives:** a process supervisor inside the container (compose already restarts it); a
  connection pool for the heartbeat (one short connection per minute is cheap).
- **Trade-off:** a lecture whose ffmpeg run really needs more than an hour fails. That would be
  about a ten-hour video.

## 087: Evaluation and training input checks

**Phase 8.** Bugs and unclear errors found in the review.

- **`transcript_models`** skipped lectures without a transcript before sorting. Before, sorting
  `None` with model names raised a `TypeError`.
- **`question_set_named("dev")`** replaces indexing a dict by name, and names the allowed sets
  when the name is unknown.
- **Labeling sheet errors name the CSV line** where the row starts (`reader.line_num`), which is
  not the row number when an answer spans several lines.
- **The training split checks** that each chunk id has one passage text, and that all chunks
  come from one chunk configuration. A mix would put near-duplicate passages on both sides of the
  split.
- **The training script checks `--warmup-share`** is at least 0 and below 1.
- **Alternatives:** none worth listing; each check replaces a confusing failure later.
- **Trade-off:** none.

## 088: Renames and splits for clarity

**Phase 8.** The owner must be able to explain every line, so the review renamed and split
where a name or a long function hid what the code does. Behaviour did not change, apart from one
JSON key.

- `web/lib/study-review.js` is split into `study-review-updates.js` (checking a PATCH body),
  `study-review-store.js` (SQL) and `study-review.js` (the route responses).
- **Python renames:**
  - `Generation` became `LLMAnswer`, `Outcome` became `AnswerOutcome` and `QuizCheck` became
    `CollectedQuestions`;
  - `parse_question` returns a draft or the reason it was dropped, replacing two functions that
    each parsed the same item.
- **Shared helpers replace copies:**
  - `numbered_excerpts` for the answer, notes and quiz prompts;
  - `load_checked_embedding_model` in five places;
  - `text_sha256` and `eval/formatting.py` (`percent`, `code_version_line`) in the reports.
- **One JSON key changed:** the refusal tuning's `balance` is now `youden_j`, the name of the
  statistic (sensitivity + specificity - 1). No refusal tuning result had been written yet, so
  no file holds the old key.
- **Every web test name** now reads "<behaviour> when <condition>", as CLAUDE.md asks.
- **Removed `GET /api/courses/<id>`.** It came from Phase 1A to show the membership check, and
  nothing calls it. A route nobody uses is one more door to keep locked.
- `useReviewAction` is renamed `useJsonAction`, because generation uses it too.
- **Alternatives:** leaving working code alone.
- **Trade-off:** a larger diff for Phase 8. The tests did not change in meaning, and all of them
  pass.

## 089: Privacy page and account deletion

**Phase 8.** A pilot with real students needs a plain statement of what is kept, and a way to
remove it.

- **`/privacy`** is public (no sign-in) and linked from the footer of every page. In plain words
  it says:
  - what is stored: Google name, email and picture; sign-in sessions; course memberships;
    questions with their answers and ratings; nothing about searches;
  - who can see it: the student, the course's teachers for course content, and the project
    owner, who runs the server;
  - that questions are sent to the AI provider (currently Groq) without a name or email;
  - that evaluation and pilot reports contain no names, emails or user ids;
  - how to ask for deletion.
- **The contact** is `PRIVACY_CONTACT_EMAIL` in `web/.env.local`. When it is empty, the page
  says to ask the course teacher instead.
- **`npm run delete-user -- --email <email> [--delete-questions]`** deletes the user in one
  transaction. The database's foreign keys then:
  - delete their sessions, Google account link, course memberships and ratings;
  - set `answers.user_id` and `edited_by` on notes and quiz questions to null.
  Their questions stay without a link to them, so the counts in reports do not change.
  `--delete-questions` deletes the questions and answers too.
- **Alternatives:** a "delete my account" button (one more page that must be secured, for
  something that happens rarely in a pilot); always deleting questions (it changes past pilot
  reports without the person asking for it).
- **Trade-off:** deletion is a command the owner runs, not instant self-service. Better Auth
  also stores each session's IP address and browser, which the page states; they are deleted
  with the account.

## 090: Pilot usage report

**Phase 8.**

`python -m eval.pilot.usage --course <code> --from <day> --to <day>` writes
`eval/results/pilot/<UTC time>/results.json` and `summary.md`.

- **A question** is one row of `answers` in that course, cached answers included, because the
  student asked it.
- **Answered vs refused:**
  - answered: the LLM wrote a cited answer;
  - refused: `not_covered`;
  - search only: the student saw search results without a generated answer.
  The summary also counts each `status_reason`, so "search only because of the daily limit" is
  visible.
- **Thumbs-up rate** = thumbs up / answers that were rated. Only the asker's own rating is
  counted (the feedback join matches the answer's user).
- **Average latency** is `latency_ms` as ai_api measured it.
- **Average cost per question** = total LLM cost / all questions, so cached and refused questions
  bring the average down, as they do for the real bill.
- **Dates are UTC days**, both ends included.
- **No names, emails or user ids** in the results. The thumbs-down questions and answers go to
  `traces/thumbs-down.md`, which is git-ignored, because students wrote them.
- **Alternatives:** a dashboard page (the owner reads the report weekly; a file is enough and is
  kept with the run's git state); average cost over answered questions only (it hides what each
  question costs on average).
- **Trade-off:** "people asking" counts user ids, so a deleted account no longer counts as a
  person.

## 091: CI on GitHub Actions

**Phase 8.** `.github/workflows/ci.yml` runs on every push and pull request.

- **web:** `npm ci`, `npm run lint`, `npm test`, `npm run build`, on Node 22. The build needs no
  secrets, because settings are read at request time.
- **ai-service:**
  - a `pgvector/pgvector:pg17` service with `TEST_DATABASE_URL`;
  - CPU-only PyTorch first, as in the Dockerfile; the default wheel is several gigabytes of CUDA;
  - then `requirements-dev.txt`, `ruff check`, `ruff format --check`, `pytest`;
  - finally `python -m eval.readme_results --check`.
- **`REQUIRE_TEST_DATABASE=1`** makes the database tests fail instead of skip when Postgres is
  missing. Locally they still skip (028); in CI a skip would hide a broken service.
- **`HF_HUB_OFFLINE=1`** makes any accidental model download fail, so the "no downloads in
  tests" rule is enforced, not only written down.
- **Alternatives:** running the tests inside the Docker image (a 2.8 GB build on every push).
- **Trade-off:** CI installs from requirements files, not from the image, so a difference in
  system packages (ffmpeg) would not show. The tests use fakes for ffmpeg.

## 092: README results are generated, and checked

**Phase 8.** CLAUDE.md forbids typing numbers by hand.

- **`python -m eval.readme_results`** rewrites the part of README.md between
  `<!-- results:start -->` and `<!-- results:end -->` from `eval/results/`:
  - transcription: the newest ASR run;
  - retrieval: the newest final test result only;
  - fine-tuning: the newest base vs fine-tuned comparison, on dev, and labeled so;
  - answers: the newest final test result only.
  Each table names its source `summary.md` and the UTC date of the run. An area without a run
  says "Not run yet" with the command.
- **`--check`** fails when README.md differs from what the files say. CI runs it, so a stale
  table or a hand edit is caught.
- **The old README's how-to sections** moved to `docs/operations.md`, so the README stays a short
  first page for recruiters.
- **Alternatives:** copying tables by hand (the rule forbids it); linking to the summaries only
  (a reader would have to open four files).
- **Trade-off:** a new results format needs a change to the generator.

## 093: Pilot hosting on Azure Container Apps and Neon

**Phase 8.** The phase asks for free or very low-budget hosting. The owner wanted it free, without
a server to manage, and chose Azure for Students (no card; when the credit runs out the
subscription is disabled, not billed). `docs/deployment.md` has every step.

- **Web app and ai_api on Azure Container Apps** (Consumption plan, `deploy/azure/*.bicep`).
  It runs the containers we already build, gives the web app an https address, scales each app
  to zero when idle, and has a monthly free grant per subscription.
- **ai_api keeps no public address.** Its ingress is internal, so only apps in the same Container
  Apps environment can reach it; the web app calls its internal https address with the token.
  This keeps the rule in CLAUDE.md's architecture section.
- **Region `malaysiawest`.** The student subscription's policy allows five regions; four offer
  Container Apps, and Malaysia West is next to Neon's Singapore region, which matters because a
  search makes several database queries.
- **PostgreSQL on Neon's free plan** (pgvector supported, no server). Connections use
  `sslmode=verify-full`. The Python form also names the certificate file, because psycopg's
  bundled OpenSSL looks in `/usr/lib/psycopg-openssl`, which does not exist.
- **Videos and search models on Azure Files shares, mounted read-only.** The video route and
  the Hugging Face cache read ordinary folders, so no code changed. ai_api runs with
  `HF_HUB_OFFLINE=1`.
- **The worker runs on the owner's Mac against Neon**, only while lectures are imported or notes
  generated. It never serves HTTP; running it in the cloud would cost money all month, and its
  5-second polling would keep Neon from sleeping.
- **Sizes:** ai_api 1.25 vCPU and 2.5 GiB (both models loaded and one search used about 1.6 GB in
  a check run in the ai_service image; that run is not saved in the repository), web app 0.5 vCPU
  and 1 GiB, each 0 to 1 replicas.
- **A startup probe** gives ai_api up to 160 seconds, because it loads its models before it
  listens.
- **Images in Azure Container Registry (Basic, about $5 a month) with its admin login,** stored
  as a Container Apps secret. A managed identity with a role assignment avoids that password but
  adds a step that can fail on student subscriptions.
- **Bicep instead of CLI commands,** because Azure Files mounts cannot be set with CLI flags, and
  one file that can be deployed again is easier to review than an edited export.
- **The web image** is built from `web/Dockerfile` with Next.js standalone output.
  `web/.dockerignore` keeps `.env` files out of the image.
- **Alternatives:**
  - a Hugging Face Docker Space (now needs a paid plan);
  - Railway, Render or Koyeb free plans (0.5 GB of memory);
  - Oracle Always Free or another virtual machine (a server to manage, which the owner did not
    want);
  - a college machine;
  - Vercel for the web app (ai_api would need a public address);
  - a hosted model API such as Cloudflare Workers AI (other models, and transcript text sent to
    one more provider).
- **Trade-offs:**
  - The first search after an idle spell waits for ai_api to load its models. This is not
    measured yet, and the search route gives up after 30 seconds.
  - Lectures need a manual upload step.
  - The pilot depends on the student credit.
  - There are no backups beyond what Neon keeps.

## 094: The Container Apps environment is created in workload profiles mode

**Phase 8.** Changes 093's environment definition. The first deploy created the environment in
Express mode, which Azure now chooses when no mode is given, and Express environments refuse
Azure Files storage (`ExpressEnvironmentResourceNotSupported`), which 093 relies on for videos
and models.

- **`environmentMode: 'WorkloadProfiles'`** is set in `deploy/azure/foundation.bicep`, with API
  version 2026-07-01, the first that documents the property. The apps still run on the free
  Consumption profile, so no dedicated-plan management fee applies.
- **Alternatives:** Express mode with videos and models in the images or on another service
  (bigger images on every cold start, or code changes in the video route).
- **Trade-off:** the environment takes longer to create than an Express one.

## 095: Search waits 90 seconds for ai_api

**Phase 8.** Changes the 30-second search timeout that 093 lists as a trade-off. On Azure, ai_api
scales to zero. The first request after an idle spell took about 52 seconds (2026-12-07, from
Azure's system log: 19 s to pull the image again, then model loading). Search gave up after 30
seconds, so the first search after a quiet spell always failed once.

- **`AI_API_TIMEOUT_MS` is 90 seconds**, the same as `ANSWER_TIMEOUT_MS`, so search and answers
  survive a cold start. A warm search still returns in about a second.
- **Alternatives:** keeping one ai_api replica running (about $39 a month from the student
  credit, no wait); faster startup probes (saves up to 12 seconds, not enough alone).
- **Trade-off:** the first student after a quiet spell waits close to a minute. A real outage
  also takes 90 seconds to show the "search unavailable" message instead of 30.

## 096: A notebook look, with scroll animation only on the landing page

**Phase 8.** The owner asked for a more animated, professional interface using GSAP, Lenis and
Three.js, with ideas from component libraries such as 21st.dev, Aceternity and Magic UI. They
chose: the full treatment on the signed-out home page only, quiet motion inside the app, the
library patterns rewritten in plain JavaScript and CSS Modules, and a waveform hero.

- **Look:** a classroom notebook in light mode (paper `#FAFBFE`, royal-blue ink `#1E3A9E`,
  ruled-line borders) and a chalkboard in dark mode. A red margin line (`--color-margin`) marks
  timestamps and lecture numbers everywhere: in search results, citations, the lecture list and
  the landing page. Type is Eczar for headings and Anek Devanagari for text, both loaded with
  `next/font` and both drawing Devanagari, so Hindi questions match the Latin text.
- **Landing page (`web/components/landing/`):** a Three.js point cloud shaped like a sound wave
  becomes transcript lines, then a timeline, and a red playhead lands on one moment as the
  visitor scrolls through "how it works" (GSAP ScrollTrigger, smoothed by Lenis). The point
  shapes are pure functions in `web/lib/waveform-shapes.js`, tested with `node --test`. The
  headline reveal, typed question demo, magnetic button and question marquee are rewrites of
  common library patterns, not copied code.
- **Inside the app:** CSS only. Results and answers settle in with a short fade, buttons react to
  presses. No GSAP, Lenis or Three.js is loaded outside the home page.
- **Reduced motion:** every animation is off, Lenis is not started, and the 3D scene draws one
  still frame of the finished timeline. Without WebGL the canvas stays empty and the page still
  reads correctly.
- **Weight:** the home page loads GSAP, Lenis and its own code in one chunk of about 55 KB
  gzipped. Three.js (about 186 KB gzipped) is fetched after the page is interactive. Sizes are
  from the production build on 2026-12-07.
- **Alternatives:** installing the libraries' React/Tailwind/TypeScript components (would break
  the JavaScript-only and CSS Modules rules); animating the whole app (slower pages for
  students on phones, more motion than a study tool needs); a 2D canvas or SVG hero (lighter,
  but the owner asked for Three.js).
- **Trade-off:** about 240 KB more JavaScript on the first visit to the home page, and three
  dependencies to keep up to date. GSAP is free under its Standard license, not an open-source
  one; Lenis and Three.js are MIT.

## 097: Mercury and maroon, with a product tour and a pipeline diagram

**Phase 8.** Changes 096's palette, fonts and landing page. The owner did not like 096's
notebook look and asked for a cleaner, more professional and more graphic interface. They chose
a mercury and maroon palette over three alternatives (oxford ink and brass, graphite and emerald,
aubergine and champagne), animated product mockups, an animated pipeline diagram and a richer 3D
hero, applied to the whole app.

- **Palette:** cool mercury surfaces (`#F3F3F1`, white cards with a faint silver sheen, `#D5D6DA`
  lines), graphite text (`#1B1C20`) and one maroon accent (`#7B1E2C`) for actions, citations,
  timestamps and the playhead. Dark mode is graphite (`#131315`) with a softer rose maroon
  (`#D9727F`). Headings use Martel, a serif drawn for both Latin and Devanagari; text stays Anek
  Devanagari. Eczar is no longer used.
- **3D hero:** 72 metallic bars, lit by three.js's built-in `RoomEnvironment` (no image files to
  download), form a speech waveform, regroup into nine moments as the visitor scrolls, and one
  moment rises in maroon under a playhead labelled "14:32 Lecture 12". The scene tilts toward the
  pointer. The bar positions are pure functions in `web/lib/timeline-bars.js`, tested with
  `node --test`; `lib/waveform-shapes.js` and the point-cloud shaders are removed.
- **Product tour:** a browser-window mockup of the real flow (a Hinglish question is typed, a
  cited answer appears, a citation is clicked, the lecture jumps to 14:32 and the transcript line
  lights up). On wide screens it is pinned and follows the scroll; on phones it plays once when
  it comes into view. It is labelled as an example.
- **Pipeline diagram:** six steps (video, audio, transcript, moments, search, cited answer)
  light up and connect as the visitor scrolls. Each step's wording matches the real system
  (45-second passages overlapping by 5 seconds, keyword and meaning search with a reranker).
- **Inside the app:** the same tokens, a frosted sticky header with a waveform mark, maroon
  buttons with a slight sheen, cards and panels on the mercury surface with a soft shadow, and a
  sign-in card. Motion stays CSS only, as in 096.
- **Accessibility:** the default HTML is the finished state of every animation, so reduced
  motion and no JavaScript show the final pictures. Inactive steps are shown in the muted text
  colour, not by lowering opacity, which had failed colour contrast in axe. All twelve checked
  pages pass axe at 360 px in light and dark mode.
- **Weight:** the home page's own chunk with GSAP and Lenis is about 57 KB gzipped, and three.js
  with its helpers about 190 KB gzipped, fetched after the page is interactive (production build
  on 2026-12-07). Other pages load neither.
- **Alternatives:** the three other palettes above; a bento grid of feature cards (offered, not
  chosen); keeping 096's flat point cloud (lighter, less recognisable as audio).
- **Trade-off:** a longer home page with two pinned sections, which some visitors scroll past
  quickly, and more animation code to explain and maintain than 096.

## 098: Courses, members and lecture uploads in the web interface

**Phase 8.** Changes 093's read-only lecture share. The owner asked that creating courses,
adding people and adding lectures work in the website, so that teachers do not need terminal
commands. They chose an `ADMIN_EMAILS` setting for who may create courses (over an admin column
in the database, or no course creation in the website), teachers managing their own course's
members, and uploads in the browser with processing still on the owner's Mac (over running the
worker on Azure as well).

- **Who can do what.** Emails listed in `ADMIN_EMAILS` (web setting, comma separated) see
  "Create a course" and may create a course with its first teacher (`POST /api/courses`). A
  teacher of a course may add people by email as student or teacher, remove people, and upload
  lectures (`/courses/[courseId]/people`, `/courses/[courseId]/lectures/new`). Students get 403
  on every one of these pages and routes. A teacher cannot change or remove their own
  membership, so every course keeps at least one teacher. The command-line scripts still work and
  share the same functions (`addMemberToCourse`).
- **Uploads in 8 MB pieces.** The browser first asks to start an upload (number, title, file
  name, size, duration, and a ticked box saying the lecturer agreed), then sends the file in
  pieces of 8 MiB with `PUT /api/uploads/[uploadId]?offset=N`, then asks to finish. Azure
  Container Apps' ingress ends a request after 240 seconds by default, which a whole lecture
  would exceed on a slow connection; each piece is far below that. A piece is accepted only if it
  starts exactly where the stored file ends, so a repeated piece is never written twice. Choosing
  the same file again (same number, size and type) continues an interrupted upload from the bytes
  already stored. Unfinished uploads are rows in the new `lecture_uploads` table (migration 009)
  and files under `uploads/` in storage; finishing moves the file into the lecture folder,
  creates the lecture and its `extract_audio` job and deletes the row, in one transaction.
- **Duration from the browser, not ffprobe.** The web image has no ffmpeg. The browser reads the
  video's duration from its metadata before uploading; if it cannot, it refuses the file, which
  also means students' browsers could not play it. The server checks the first bytes look like an
  MP4 or WebM file. The worker's ffmpeg still checks the audio when it extracts it, and the
  lecture shows as failed if it cannot.
- **Who uploaded.** `lectures.uploaded_by` records the teacher who started the upload and
  confirmed the lecturer's agreement (null for command-line imports). The owner still records each
  lecturer's permission in docs/permissions.md.
- **Writable video share.** The web app now mounts the lecture share read and write, with
  `uid=1000,gid=1000` so the container's `node` user owns the files. ai_api does not mount it.
  Azure refuses to change the access mode of an existing environment storage, so the writable
  mount is a new environment storage `lecturevideos` for the same `lectures` share; the old
  read-only `lectures` entry is no longer used.
- **Processing stays on the Mac.** Uploaded lectures show "Waiting to be processed" until the
  owner downloads the new videos (`npm run list-missing-videos` lists them) and runs the worker,
  as in 093. Students can watch an uploaded lecture straight away.
- **Transactions on one connection.** Route handlers that need a transaction take one connection
  from the pool (`withDatabaseConnection`), because `BEGIN` and `COMMIT` sent to the pool could
  run on different connections.
- **Alternatives:** an admin column (manageable in the interface later, but more code and one
  more permission); uploading straight to Azure Blob Storage with a signed address (no size or
  time limits through the web app, but a second storage service and a different video route);
  ffprobe in the web image (exact checks, a larger image); the worker on Azure (no step for the
  owner, but paid compute while transcribing on a CPU).
- **Trade-off:** the web app can now write to the lecture share, so a bug in an upload route
  could overwrite a video; paths are built only from the course code and the lecture number, both
  validated, and `resolveStoragePath` refuses anything outside storage. Lectures still wait for
  the owner to run the worker.

## 099: The worker can look up the database host with a chosen DNS server

**Phase 8.** The owner's home router refuses DNS lookups for `*.neon.tech` (it answers
REFUSED, while 1.1.1.1 answers), so the worker on the Mac could not reach Neon. The owner asked
for a workaround in the worker.

- **What:** an optional setting `DATABASE_DNS_SERVER` (an IP address). When it is set, the
  worker looks up the host name in `DATABASE_URL` with that server (dnspython, a new pinned
  dependency) and adds `hostaddr=<address>` to the connection string
  (`ai_service/database_address.py`). libpq then connects to that address but still uses the host
  name for TLS: the name sent to the server (Neon routes on it) and the `verify-full` certificate
  check. Checked against Neon on 2026-12-08: without the setting the connection failed with
  "failed to resolve host"; with `1.1.1.1` it connected with TLS.
- **When:** once, when the worker starts. If Neon's address changed while it runs, restarting the
  worker looks it up again.
- **Alternatives:** changing the Mac's DNS server (fixes every program, but is a setting outside
  the repository and the owner's choice); a hand-written DNS query (no dependency, more code to
  explain); DNS over HTTPS with urllib (sends the host name to a web service, and the host's
  certificate store has failed before); writing the IP into `DATABASE_URL` by hand (breaks the
  TLS name check and Neon's routing).
- **Trade-off:** one more dependency, and only the worker uses it; the npm scripts, the
  transcript import and the evaluations still use the system's DNS.

## 100: Video files are read on demand, and late upload pieces are removed

**Phase 8.** Two problems seen on the pilot on 2026-12-08, after the first upload in the website.

- **Video stream.** The web app's log showed `uncaughtException: TypeError [ERR_INVALID_STATE]:
  Invalid state: Controller is already closed`, thrown inside Node's `Readable.toWeb` adapter
  while the video route streamed a file: the file stream kept pushing data into a web stream that
  had already been closed, which happens when a browser cancels a range request while seeking.
  The route now builds the body as a `ReadableStream` that reads the next 256 KiB of the file only
  when the response asks for it (`streamFileRange` in `web/lib/file-response.js`) and closes the
  file when the browser cancels. Nothing is pushed after a cancel, so this error cannot happen.
  The error could not be reproduced on demand, either locally or in the production image, with
  40 downloads aborted through Next.js's own response piping; the change is based on the stack
  trace in the log.
- **Leftover upload piece.** The share held `uploads/upload-2.partial` (one 8 MiB piece) with no
  `lecture_uploads` row. A piece that is still arriving when its upload is cancelled or replaced
  can create the file again after it was deleted. The piece route now checks, after writing, that
  the upload still exists; if not, it deletes the file and answers 410. Because cancelling and
  replacing delete the row before the file, every order of events now ends without a leftover
  file.
- **Alternatives:** keeping `Readable.toWeb` and catching the error (it is thrown outside the
  route, so it cannot be caught there); a periodic clean-up of `uploads/` (another moving part
  for a case the check above closes).

## 101: The worker runs as an Azure job that the web app starts

**Phase 8.** Changes 093 and 098, where the worker ran only on the owner's Mac. The owner asked
that the whole flow work in the website: a teacher uploads, the lecture is transcribed and
indexed without anyone running a command, and students then search and ask.

- **What:** the same image and worker as before run as the Container Apps job
  `lecturerecall-worker` (manual trigger, 2 vCPU and 4 GiB, at most 3 hours per run, one retry),
  with the video share mounted read and write and the models share read-only. Whisper `small`
  is in the models share next to the search models, and the job runs with `HF_HUB_OFFLINE=1`.
- **Started by the web app.** When an upload finishes, or a teacher queues notes and a quiz, the
  web app asks Azure to start the job (`POST .../jobs/lecturerecall-worker/start`), with a token
  from its system-assigned managed identity, so no password is stored. If starting fails, the
  upload still succeeds; the error is logged and the lecture waits until the next start.
- **Exits when done.** With `WORKER_EXIT_WHEN_IDLE=true` the worker stops once no job of its kinds
  is queued and no running job has missed its heartbeat for 45 seconds. Jobs waiting for a retry
  count as queued, so a retry is not left behind; a job another run is working on does not, so
  two runs never wait for each other. Job claiming already uses `FOR UPDATE SKIP LOCKED`.
- **Least privilege.** Azure's built-in Container Apps job roles include a wildcard that also
  allows reading a job's secrets, so the web app gets a custom role with only
  `Microsoft.App/jobs/read` and `Microsoft.App/jobs/start/action`, on this job only. Starting a
  job can still override its command, so whoever controls the web app could run code with the
  job's secrets; that person could already read the database through the web app.
- **Alternatives:** an event-driven job with KEDA's PostgreSQL scaler (no code in the web app, but
  it queries Neon every polling interval all month, which keeps the free database awake); a
  worker container app that is always on (simplest, paid all month, and the same polling); the
  worker on the Mac (free, but a person has to run it, which the owner rejected).
- **Trade-off:** each start pays for loading the speech and embedding models again, and a
  lecture interrupted by a crash waits until the next upload or Generate starts the job again
  (or the owner starts it by hand).

## 102: The worker job is started by a storage queue message, not by the web app's identity

**Phase 8.** Changes how 101 starts the job; everything else in 101 stays. Deploying 101 failed:
Azure could not create the web app's managed identity because the university's Entra tenant has
used up its quota of directory objects. Any identity or service principal needs one, and only a
tenant administrator can raise the quota, so the web app cannot call Azure's management API at
all in this tenant.

- **What:** a storage queue `lecture-processing` in the storage account that already holds the
  shares. The web app adds one message after an upload finishes or a teacher presses Generate
  (`web/lib/processing-queue.js`). The job's trigger is `Event` with KEDA's `azure-queue` scaler:
  every 30 seconds Container Apps reads the queue length and starts one execution when a message
  is waiting (at most one execution at a time).
- **The worker empties the queue** (`ai_service/processing_queue.py`) each time it finds no job to
  claim, before it counts what is left and decides to exit. The web app adds its message only
  after the jobs are committed, so a message that arrives after the clear also has its jobs
  committed after it: either this run sees them, or the message stays and starts the next run.
- **Messages live one hour.** If the worker crashes before clearing, the message stays and the
  next poll starts the job again; the hour limit stops that from going on forever when something
  is broken (a lecture whose run fails then waits until the next upload, Generate or manual start).
- **Least privilege without an identity:** both apps get a `PROCESSING_QUEUE_URL` secret, the
  queue's messages address with an account SAS limited to queue messages over https. The web
  app's token may only add (`a`), the worker's only delete (`d`); each was checked against the
  live queue, and neither can do the other's operation. The scaler reads the queue with the
  storage account's connection string, a job secret like the share keys the environment already
  holds. The tokens expire a year after the deploy that made them (`queueTokenExpiry`); any
  later deploy makes new ones.
- **Alternatives:** a user-assigned identity or an app registration (both are directory
  objects, refused the same way); KEDA's PostgreSQL scaler (no queue, but it queries Neon every
  polling interval all month, which keeps the free database awake); a scheduled job every few
  minutes (pays for a start each time and still queries Neon); the account key in the web app
  with request signing (more code, and a key that can do everything in the account).
- **Trade-off:** processing starts up to one polling interval after the upload instead of at
  once, and the storage account is polled every 30 seconds all month (queue reads, billed as
  storage transactions). The custom role and the identity of 101 are removed.

## 103: The AI image for 06eff5d and later is built on top of the 1109b2a image

**Phase 8.** ACR Tasks (`az acr build`) are not offered in the Malaysia West region, and the
owner's Mac has about 2 GB of free disk, too little for a full PyTorch image build next to the
other images.

- **What:** the pushed `lecturerecall-ai:<commit>` image starts from the registry's
  `lecturerecall-ai:1109b2a`, installs the one new requirement (`dnspython`), and replaces
  `/app/ai_service` with the commit's code. Every other layer (ffmpeg, CPU-only PyTorch, the other
  requirements) is the 1109b2a build of `ai_service/Dockerfile`.
- **Why it is safe:** `ai_service/requirements.txt` changed only by that line since 1109b2a, and
  the image was checked by importing the worker and the API inside it.
- **Alternative:** a full `docker build` of `ai_service/Dockerfile` (the documented way, and the
  way back once disk allows or a requirement changes).
- **Trade-off:** the image is not exactly what `ai_service/Dockerfile` would build today; the
  next requirement change needs a full build.
