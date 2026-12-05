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
