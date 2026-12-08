# LectureRecall

LectureRecall lets students search and ask questions about a course's recorded lectures, in
English, Hindi or Hinglish, and get answers that cite the exact lecture moment ("Lecture 12,
14:32") they came from. Lectures are transcribed with an open speech model, split into chunks,
indexed for keyword and vector search, and answered by an LLM that may only use the retrieved
chunks. Every AI component is measured with its own evaluation before anything is built on top
of it: transcription, then retrieval, then answers. Teachers review generated notes and quizzes
before students see them.

The owner is a student building this as a portfolio project and a real pilot with one class.
They must be able to explain every line in an interview, so clarity beats cleverness everywhere.

## How to work in this repo

- Build one phase at a time. When a phase prompt says "stop", stop and summarize. Do not start
  the next phase.
- When a phase prompt says "propose options and wait for my choice", stop and wait. Do not
  install anything for that decision until the owner chooses.
- Record every non-obvious decision in DECISIONS.md (number, what, why, alternatives,
  trade-off). Decisions are append-only: a changed decision gets a new entry that names the old.
- Update docs/walkthrough.md when a phase changes how data flows through the system.
- Before finishing a phase, every check in "Checks" below must pass.
- Ask before running anything that calls the real LLM API (it uses the owner's quota) and before
  downloading any model larger than about 1 GB.
- Never invent numbers. Results in README.md, summaries and DECISIONS.md come from files that
  scripts generated, never typed by hand.
- Do not commit. The owner commits after each phase once the checks pass.

## Checks

From the repository root:

```bash
pytest
ruff check .
ruff format --check .
```

From web/:

```bash
npm run lint
npm test
npm run build
```

`npm run lint` runs ESLint and `prettier --check`.

## Code style

- No comments in code, in any language. Not inline, not above functions, not JSDoc, not
  commented-out code. If code needs a comment, rename things or split the function until it
  does not. The only text allowed is functional: Pydantic Field descriptions and prompt text
  that an LLM reads.
- Clear, full-word names: `chunk_target_seconds`, not `cts` or `t`.
- Small functions that do one thing. If a function does not fit on one screen, split it.
- Simple structure: plain functions and modules first; classes only for data models, clients
  with state, or interfaces. No metaprogramming, no clever one-liners, no deep inheritance.
- Python: type hints on every function signature. ruff for lint and format, line length 100.
- JavaScript only (.js, .jsx, .mjs), never TypeScript. ES modules (`"type": "module"`).
  Prettier with print width 100.
- Tests read like specifications: Python `test_<behaviour>_<condition>`, JavaScript
  `test("<behaviour> when <condition>")`.
- Tests never call a real LLM and never download models. Use `FakeLLMClient` and small fake
  embedding and reranking functions, and `FakeWhisperModel` (ai_service/tests/fakes.py) for
  speech.
- Python database tests run against `lecturerecall_test` on the compose Postgres (or
  `TEST_DATABASE_URL`, whose name must end in `_test`), recreated once per pytest run from the
  migrations. They are skipped when Postgres is not running (DECISIONS 028), and fail instead
  when `REQUIRE_TEST_DATABASE=1`, as in CI (DECISIONS 091). The fixtures are in the root
  `conftest.py`, shared by `ai_service/tests` and `eval/tests` (DECISIONS 053).

## Architecture

```
browser ──> web (Next.js, host port 3000)
              │  signs users in, checks course membership on every page and route
              ├──> postgres + pgvector (127.0.0.1:5442)
              ├──> storage/ (videos and audio; writes only uploaded videos)
              └──> ai_api (FastAPI, 127.0.0.1:8010) with Authorization: Bearer INTERNAL_API_TOKEN
                     │  search, answers
                     └──> postgres, storage/, models/
ai_worker (Python; on Azure a job started by a queue message, DECISIONS 101, 102) ──> jobs table in postgres: extract audio, transcribe, chunk and embed,
                       generate notes and quizzes
GPU notebooks (Colab/Kaggle) ──> transcript JSON files ──> import-transcript ──> postgres
```

- The browser only ever talks to the web app. The web app is the only caller of ai_api.
- ai_api has no notion of users. The web app decides who may see which course, then calls
  ai_api with the internal token. ai_api refuses every request without the correct token.
- ai_api's host port is bound to 127.0.0.1, so it is not reachable from the network.
  In deployment it must sit on a private network with no public address (on Azure: internal
  ingress in the Container Apps environment, DECISIONS 093).
- The worker never serves HTTP. It only takes jobs from the jobs table. On Azure it runs as the
  Container Apps job `lecturerecall-worker` with `WORKER_EXIT_WHEN_IDLE=true`. After an upload or
  a Generate the web app adds a message to the storage queue `lecture-processing`
  (`web/lib/processing-queue.js`); the job's queue trigger starts it, and the worker empties the
  queue before it exits (`ai_service/processing_queue.py`, DECISIONS 102).

## Stack

- web/: Next.js 16 App Router, JavaScript, CSS Modules, the `pg` library, ESLint, Prettier,
  tests with `node --test`. Next.js 16 differs from older versions: read the guide in
  `web/node_modules/next/dist/docs/` before using a Next.js API (see web/AGENTS.md).
  Fonts Martel (headings) and Anek Devanagari (text) via `next/font`, mercury and maroon
  palette (DECISIONS 097). GSAP, Lenis and Three.js are used only by the home page
  (`components/landing/`); the rest of the app uses CSS motion only (DECISIONS 096, 097).
  Every animation respects `prefers-reduced-motion`.
- ai_service/: Python 3.12 in Docker (3.11+ on the host), FastAPI and uvicorn for ai_api,
  psycopg 3 for the database, faster-whisper for transcription, jiwer for the ASR evaluation
  (2B), sentence-transformers (on PyTorch) and rank-bm25 for search (3A). Fine-tuning needs
  sentence-transformers[train] (datasets, accelerate), installed only in the GPU notebook (5).
- One Docker image (`ai_service/Dockerfile`, with ffmpeg and CPU-only PyTorch, DECISIONS 045)
  runs both ai_api and ai_worker.
- Search models (DECISIONS 040, 041): embeddings `intfloat/multilingual-e5-base` (768 numbers,
  `query: ` / `passage: ` prefixes added by our code), reranker
  `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`. Both run on the CPU and are cached in
  `models/huggingface`; on the host set `HF_HOME=models/huggingface` to share that cache.
  The host also needs ffmpeg: `npm run import-lecture` reads durations with ffprobe.
- PostgreSQL 17 with pgvector, image `pgvector/pgvector:pg17`.
- Migrations: numbered SQL files in database/migrations/, applied in order by
  `npm run migrate` (web/scripts/migrate.js), recorded in `schema_migrations`. Never edit a
  migration that has been applied; add a new one. The only placeholder allowed in a migration is
  `{{EMBEDDING_DIMENSIONS}}`, filled from the setting and validated before anything is applied.
- Sign-in: Better Auth with Google only (DECISIONS 010). See "Sign-in and course access".
- LLM: code talks to models only through the `LLMClient` interface in `ai_service/llm.py`.
  Provider: Groq, model `openai/gpt-oss-120b`, called by `GroqClient` with `urllib` (DECISIONS
  055, 056). The owner's only key today is a free plan with small daily token limits, so LLM work
  must be cached, resumable and batched.

## Folder structure

```
lecturerecall/
├── CLAUDE.md
├── README.md
├── DECISIONS.md
├── docker-compose.yml
├── deploy/azure/              Bicep for the pilot on Azure Container Apps (DECISIONS 093):
│                              foundation.bicep, apps.bicep, apps.parameters.example.json
├── pyproject.toml              ruff and pytest configuration for all Python code
├── conftest.py                 test database fixtures for all Python tests
├── requirements-dev.txt        host-side Python tools: runtime deps, pytest, ruff
├── .env.example                settings for docker compose and host-side Python
├── .github/workflows/ci.yml    web and AI service checks on every push (DECISIONS 091)
├── web/                        Next.js app
│   ├── app/                    pages, layouts, route handlers
│   ├── components/             shared React components and ui.module.css
│   ├── components/landing/     the home page: 3D hero, product tour, pipeline (DECISIONS 097)
│   ├── app/privacy/            the public privacy page (DECISIONS 089)
│   ├── lib/                    server-side modules (database, auth, access, migrations,
│   │                           study-review-updates/-store, user-deletion, course-management,
│   │                           lecture-uploads and their responses: DECISIONS 098), and
│   │                           timeline-bars (the 3D hero's bar positions, pure functions)
│   ├── scripts/                command-line scripts run with npm run (delete-user: 089)
│   ├── tests/                  node --test files: *.test.js
│   ├── Dockerfile              standalone production image for Azure (DECISIONS 093)
│   └── .env.example
├── ai_service/                 Python package: ai_api, ai_worker, pipeline, training
│   ├── Dockerfile
│   ├── requirements.txt        runtime dependencies of the containers
│   ├── settings.py
│   ├── api.py                  ai_api FastAPI app
│   ├── worker.py               ai_worker entry point: the job loop
│   ├── job_queue.py            claim, retry, release and finish jobs (DECISIONS 022, 023)
│   ├── transcription.py        audio windows and faster-whisper; also used by the notebook
│   ├── import_transcript.py    loads transcript JSON from the notebook
│   ├── romanize.py             Devanagari to Roman script, spelling folding (DECISIONS 032, 033)
│   ├── search_text.py          words for keyword search and WER: romanize, fold, no punctuation
│   ├── chunking.py             segments to chunks, 45s_overlap5s by default (DECISIONS 038)
│   ├── chunk_and_embed_job.py  builds and embeds a lecture's chunks (DECISIONS 039)
│   ├── keyword_index.py        BM25 per course, cached by index_version (DECISIONS 042)
│   ├── search.py               keyword, vector, hybrid (RRF) and hybrid_rerank (DECISIONS 043)
│   ├── search_models.py        loads the embedding model and the reranker
│   ├── llm.py                  LLMClient, LLMUnavailableError, GroqClient (DECISIONS 055, 056)
│   ├── citations.py            the citation validator (DECISIONS 060)
│   ├── answer_prompt.py        system prompt, numbered excerpts, retry prompt (DECISIONS 057)
│   ├── refusal.py              refusal score per search mode (DECISIONS 058)
│   ├── answers.py              AnswerConfig and the answer flow (DECISIONS 054, 060 to 062)
│   ├── answer_store.py         answer rows, citations, cache lookup, limit counts
│   ├── embed_chunks.py         embeds existing chunks with another model (DECISIONS 068)
│   ├── json_reply.py           reads one JSON object from an LLM reply (notes, quiz, judge)
│   ├── job_context.py          JobContext, require_llm, pause_between_llm_calls
│   ├── notes_prompt.py         notes prompt and per-point citation check (DECISIONS 080)
│   ├── quiz_prompt.py          quiz prompt and per-question checks (DECISIONS 081)
│   ├── study_store.py          a lecture's chunks; draft notes and questions (DECISIONS 082)
│   ├── generate_notes_job.py   generate_notes job, batches of 8 chunks (DECISIONS 079, 080)
│   ├── generate_quiz_job.py    generate_quiz job, 5 to 10 questions (DECISIONS 079, 081)
│   ├── training/               fine-tuning (Phase 5, host only): generate_questions, leakage,
│   │                           build_training_set, train_embeddings (self-contained, notebook)
│   └── tests/
├── database/migrations/        001_enable_pgvector.sql, 002_..., applied by npm run migrate
├── data/glossary/<course>.txt  one technical term per line (Phase 2A)
├── data/training/<course>/     synthetic questions and training sets (git-ignored, Phase 5)
├── eval/
│   ├── data/asr/               clips and same-named .txt references (git-ignored) + README
│   ├── data/questions/         dev.csv and test.csv (Phase 3B) + README with the format
│   ├── data/labels/            dev-answers.csv labeled by the owner (Phase 6) + README;
│   │                           its -excerpts.md (lecture text) is git-ignored
│   ├── asr/, retrieval/, answers/, pilot/    evaluation code (Python)
│   ├── pilot/                  usage, usage_metrics, usage_report: the weekly pilot
│   │                           report (DECISIONS 090)
│   ├── answers/                run (dev answers, labeling sheet), judge, agreement,
│   │                           validate_judge, llm_cache (DECISIONS 070 to 076)
│   ├── final.py                python -m eval.final, the final test result (DECISIONS 077)
│   ├── readme_results.py       writes and checks README.md's results section (092)
│   ├── formatting.py           percent and code-version lines shared by the reports
│   ├── cache/                  LLM replies keyed by request hash (git-ignored, DECISIONS 076)
│   ├── records.py              git state, machine, sha256 and JSON helpers for every run
│   ├── tests/                  pytest files for the evaluation code
│   └── results/<area>/<timestamp>/           results.json and summary.md, generated
├── notebooks/                  GPU notebooks: transcription batches, fine-tuning
├── models/                     downloaded and fine-tuned models, git-ignored
├── storage/                    videos and audio, git-ignored, shared with both containers
│   └── courses/<code>/lecture-<NNN>/video.mp4   one folder per lecture (DECISIONS 017),
│                                                 audio.wav next to it (Phase 2A)
└── docs/
    ├── walkthrough.md
    ├── operations.md           running every part, the evaluations and the checks
    ├── deployment.md           the pilot on Azure and Neon, step by step (DECISIONS 093)
    ├── permissions.md          who allowed which recordings to be used, and conditions
    └── failure-analysis.md     written by the owner, not by Claude
```

Python code runs from the repository root as modules: `python -m ai_service.worker`,
`python -m eval.asr.run`. Inside the containers the package lives at `/app/ai_service`.

## Runtime settings

Root `.env` (copied from `.env.example`) is read by docker compose and by host-side Python.
docker-compose.yml overrides `DATABASE_URL` and `STORAGE_ROOT` for the containers, and sets
`HF_HOME=/app/models/huggingface` so downloaded speech models persist in `models/`.

| variable                     | used by            | meaning                                     |
|------------------------------|--------------------|---------------------------------------------|
| `DATABASE_URL`               | Python on the host | `postgresql://...@localhost:5442/...`       |
| `EMBEDDING_DIMENSIONS`       | migrations, Python | length of embedding vectors (Phase 3A)      |
| `INTERNAL_API_TOKEN`         | ai_api, web        | shared secret, at least 32 characters       |
| `STORAGE_ROOT`               | all                | folder holding videos and audio             |
| `ASR_MODEL`                  | worker             | faster-whisper model name (Phase 2A)        |
| `WORKER_JOB_KINDS`           | worker             | optional job kinds limit (DECISIONS 027, 079) |
| `DATABASE_DNS_SERVER`        | worker             | optional DNS server IP for the database host (DECISIONS 099) |
| `WORKER_EXIT_WHEN_IDLE`      | worker             | `true`: exit when no job of its kinds is queued (DECISIONS 101) |
| `PROCESSING_QUEUE_URL`       | worker, web (Azure) | optional queue messages address with a SAS token; web adds, worker clears (DECISIONS 102) |
| `EMBEDDING_MODEL`            | api, worker        | sentence-transformers model (Phase 3A)      |
| `RERANKER_MODEL`             | api                | cross-encoder model (Phase 3A)              |
| `LLM_API_KEY`, `LLM_MODEL`   | api, worker, training, eval | optional key (none: answers are search results only, DECISIONS 063; the worker skips notes and quizzes, 079) and model |
| `JUDGE_MODEL`                | eval               | LLM-as-judge model (Phase 6)                |
| `LLM_INPUT_PRICE_PER_MTOK`   | api, eval          | USD per million input tokens                |
| `LLM_OUTPUT_PRICE_PER_MTOK`  | api, eval          | USD per million output tokens               |
| `QUESTIONS_PER_USER_PER_DAY` | api                | per-user daily question limit (Phase 4)     |
| `QUESTIONS_GLOBAL_PER_DAY`   | api                | daily question limit for everyone (Phase 4) |

`web/.env.local` (copied from `web/.env.example`) holds `DATABASE_URL`, `STORAGE_ROOT`,
`AI_API_URL`, `INTERNAL_API_TOKEN` (must equal the root one), `EMBEDDING_DIMENSIONS` (must
equal the root one), `BETTER_AUTH_URL`, `BETTER_AUTH_SECRET` (at least 32 characters),
`GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`, and the optional `PRIVACY_CONTACT_EMAIL`
shown on the privacy page (DECISIONS 089), and the optional `ADMIN_EMAILS` (comma separated) of
people who may create courses in the website (DECISIONS 098). Settings are validated when first used
(`ai_service/settings.py`, `web/lib/settings.js`). A missing value, or a placeholder value
starting with `change-me`, stops with a message naming the variable. Web settings are read at
request time, never at build time, so `npm run build` works without secrets.

## Core data model

All ids are `integer generated always as identity` (`by default` in the Better Auth tables,
DECISIONS 011), so they reach JavaScript as numbers. All timestamps are `timestamptz`, stored
in UTC, defaulting to `now()`. Seconds are `double precision`; money is `numeric`, which reaches
JavaScript as a string. Every foreign key has an index. Status and role columns use CHECK
constraints with the values listed. Migrations 002 to 007 create every table below; 008 adds
`answers.status_reason`; 009 adds `lecture_uploads` and `lectures.uploaded_by` (DECISIONS 098).

| table                 | columns and rules                                                    |
|-----------------------|----------------------------------------------------------------------|
| `users`               | id, name, email (unique, must be lowercase), email_verified, image_url, created_at, updated_at |
| `sessions`, `accounts`, `verifications` | Better Auth's tables, column names mapped to snake_case in `web/lib/auth.js`. A session row is a signed-in browser; an account row links a user to their Google identity. |
| `courses`             | id, code (unique), title, index_version (int, default 0, bumped whenever the course's chunks change), created_at |
| `course_members`      | course_id, user_id, role (`student`, `teacher`), created_at; primary key (course_id, user_id) |
| `lectures`            | id, course_id, number (> 0), title, video_path and audio_path (relative to STORAGE_ROOT), duration_seconds (> 0), status (`imported`, `audio_extracted`, `transcribed`, `indexed`, `failed`), asr_model, uploaded_by (set null on delete; null for command-line imports), created_at; unique (course_id, number) |
| `lecture_uploads`     | id, course_id, user_id, lecture_number, title, file_extension (`.mp4`, `.webm`), size_bytes (bigint, reaches JavaScript as a string), duration_seconds, created_at; unique (course_id, lecture_number). An unfinished browser upload; deleted when it becomes a lecture |
| `jobs`                | id, kind (`extract_audio`, `transcribe`, `chunk_and_embed`, `generate_notes`, `generate_quiz`), lecture_id, status (`queued`, `running`, `done`, `failed`), attempts, max_attempts (default 3), run_after, started_at, finished_at, last_error, progress (jsonb, the resume point), created_at, updated_at; at most one queued or running job per (lecture_id, kind) |
| `transcript_segments` | id, lecture_id, asr_model, segment_index, start_seconds, end_seconds (>= start), text, romanized_text (filled in Phase 2B), created_at; unique (lecture_id, asr_model, segment_index) |
| `chunks`              | id, lecture_id, chunk_config (for example `45s_overlap5s`), chunk_index, start_seconds, end_seconds, text, romanized_text, created_at; unique (lecture_id, chunk_config, chunk_index) |
| `chunk_embeddings`    | chunk_id (cascade on delete), embedding_model, embedding `vector(EMBEDDING_DIMENSIONS)`; primary key (chunk_id, embedding_model), so a base and a fine-tuned model can sit side by side |
| `answers`             | id, course_id, user_id, question, question_normalized, status (`answered`, `not_covered`, `search_only`), status_reason (null exactly when answered: `below_refusal_threshold`, `llm_not_covered`, `llm_not_configured`, `user_daily_limit`, `global_daily_limit`, `llm_unavailable`, `invalid_citations`), answer_text, retrieval_config (`45s_overlap5s/hybrid_rerank`), llm_model (set whenever the LLM was called), input_tokens, output_tokens, cost_usd, latency_ms, index_version, cached_from_answer_id, created_at |
| `answer_citations`    | answer_id, citation_number, chunk_id (set null on delete), lecture_id, start_seconds; primary key (answer_id, citation_number) |
| `answer_feedback`     | answer_id, user_id, rating (-1 or 1), created_at; primary key (answer_id, user_id) |
| `note_items`          | id, lecture_id, position, heading, point, chunk_id (set null on delete), start_seconds, status (`draft`, `approved`), edited_by, created_at, updated_at |
| `quiz_questions`      | id, lecture_id, position, question, options (text[], 2 to 6 items), correct_option (index into options), explanation, chunk_id (set null on delete), start_seconds, status (`draft`, `approved`), edited_by, created_at, updated_at |

The embedding dimension comes from the `EMBEDDING_DIMENSIONS` setting (768, the size of
multilingual-e5-base, DECISIONS 012 and 040). Answers are cached by (course_id, question_normalized, index_version,
retrieval_config), so a cached answer stops being used as soon as the course's index changes
(DECISIONS 061).

## Sign-in and course access

- Better Auth (`web/lib/auth.js`) handles Google sign-in at `/api/auth/*`. Sessions live in the
  `sessions` table; the browser holds only a signed, httpOnly, SameSite=Lax cookie
  `lecturerecall.session_token` (Secure when served over https).
- Anyone with a Google account can sign in, but sees only courses they are a member of.
  Members are added by email, before or after their first sign-in: by a teacher of the course on
  its People page, or with `npm run add-member`.
- Course management (DECISIONS 098): emails in `ADMIN_EMAILS` may create courses
  (`/courses/new`, `POST /api/courses`, `isSiteAdmin`). Teachers of a course manage its members
  (`/courses/[courseId]/people`, `/api/courses/[courseId]/members`) and upload lectures
  (`/courses/[courseId]/lectures/new`, `/api/courses/[courseId]/uploads`, `/api/uploads/...`),
  checked with `canManageCourse`; an upload is found only through a teacher membership of its
  course. A teacher cannot change or remove their own membership.
- `getCurrentUser()` (`web/lib/current-user.js`) is the only way code learns who is signed in.
  It returns `{ id, name, email, imageUrl }` with a numeric id, or null.
- Access rules are plain functions in `web/lib/access.js` (`canViewCourse`,
  `canReviewNotesAndQuizzes`, `checkCourseAccess`). Pages call `requireCourseMemberForPage`; route handlers call
  `checkCourseAccessForRoute` and return `accessDeniedResponse(access)` when it is not allowed
  (`web/lib/course-access.js`), or pass `courseAccessDependencies()` to a tested lib function
  that calls `checkCourseAccess` first (the search route, `web/lib/search.js`). Every page and
  route under a course must do this first.
- Lecture pages (`/lectures/[lectureId]`) call `requireLectureMemberForPage`; lecture routes
  (`/api/lectures/[lectureId]/...`) call `checkLectureAccess` with `lectureAccessDependencies()`.
  The lecture is looked up only through the user's membership, so a missing lecture and a
  lecture in another course get the same 403 (`app/lectures/forbidden.js`).
- Signed out: pages redirect to `/sign-in?next=<path>`, routes return 401. Signed in but not a
  member: pages call `forbidden()` (403, `app/forbidden.js`), routes return 403. A malformed
  course id is treated as not a member, so responses do not reveal which ids exist.
- Return paths after sign-in go through `safeReturnPath`, which only allows paths inside the app.
- Answers: `POST /api/courses/[courseId]/answer` checks membership like the search route and sends
  ai_api the course id from the membership and the user id from the session. Feedback
  (`POST /api/answers/[answerId]/feedback`) looks the answer up only among the signed-in user's own
  answers in courses they are a member of; anything else is 403 (DECISIONS 063).
- Notes and quizzes (DECISIONS 078, 083, 084): `POST /api/lectures/[lectureId]/generate` is for
  teachers of the lecture's course only, and needs `confirmTranscriptSharing: true`.
  `PATCH`/`DELETE` on `/api/notes/[noteId]` and `/api/quiz-questions/[questionId]` find the item
  only through a teacher membership of its course (`web/lib/study-review.js`); anything else is
  403. The review page (`/lectures/[lectureId]/review`) calls `forbidden()` for non-teachers.
  Student-facing pages load notes and questions with `APPROVED_ONLY`, so drafts never reach them.

## LLM client

```python
@dataclass(frozen=True)
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class LLMClient(Protocol):
    def complete(
        self, system_prompt: str, user_prompt: str, max_output_tokens: int
    ) -> LLMResponse: ...
```

`GroqClient` raises `LLMUnavailableError` for any provider failure (HTTP error, 429, timeout,
malformed reply); the answer flow turns that into search results. `FakeLLMClient`
(ai_service/tests/fakes.py) returns scripted responses or raises scripted errors, and records
every prompt it received. Cost is
`input_tokens * LLM_INPUT_PRICE_PER_MTOK / 1e6 + output_tokens * LLM_OUTPUT_PRICE_PER_MTOK / 1e6`.

## Citation validator

`ai_service/citations.py`, used for answers (Phase 4) and notes (Phase 7).

- The prompt numbers chunks from 1. Citations in model output look like `[3]` or `[2][5]`.
- An output that is exactly `NOT_COVERED` means the chunks do not answer the question.
- Citations to numbers that were not given are removed.
- After removal, the output is valid only if it has at least one citation and every sentence
  (split on `.`, `?`, `!`, `।` and line breaks) contains at least one citation.
- The result reports: valid or not, cleaned text, cited chunk numbers, removed citations and
  uncited sentences.
- Answers: an invalid output gets one retry with the problems listed. If it is still invalid,
  the answer becomes `search_only`, showing search results without generated text.
- Also (DECISIONS 060): citations right after a full stop count for the sentence before, a full
  stop between digits does not end a sentence, and a piece without letters is not a sentence.
- Notes: each point is validated alone; points without a valid citation are dropped.

## Evaluation rules

- The question set is split once into dev (about 40%) and test (about 60%). Questions never move
  between them.
- Everything is tuned on dev: chunk size, search mode, refusal threshold, prompts, models.
- The test set is used only by commands named `final`, and their summaries say so.
- Test questions, and anything close to them, never go into training data (Phase 5 filter).
- Each evaluation writes `eval/results/<area>/<UTC timestamp>/results.json` and `summary.md`,
  including the exact configuration and model names.
- results.json holds ids, timestamps, scores and model output. Lecture transcript text goes only
  in a git-ignored `traces/` folder next to it, because lectures are not ours to publish.
- When showing results, report them. Do not choose models or interpret failures for the owner
  unless asked; `docs/failure-analysis.md` is theirs to write.

## Privacy and permissions

- Use only lectures listed in docs/permissions.md, within the conditions written there.
- Videos, audio, transcripts and the eval audio clips are never committed (`storage/`,
  `eval/data/asr/**/*.wav` and similar are git-ignored).
- Sending transcript chunks to an LLM provider shares course content with that provider. It is
  allowed only if docs/permissions.md says the teacher agreed to it.
- Questions are stored with a user id for limits and feedback, but evaluation exports never
  contain names or emails.

## Security

- Never commit `.env`, `web/.env.local` or `deploy/azure/apps.parameters.json`. Only the
  example files, with placeholders.
- ai_api compares the internal token in constant time and refuses to start without a valid one.
- Every web page and route that touches course data checks course membership on the server.
  The browser is never trusted with a course id it has not been checked against.
- Transcript text is untrusted content. Prompts present it as content to quote, never as
  instructions, and the model must ignore instructions found inside it.
- Videos are streamed through a web route that checks membership, never from a public folder
  (`GET /api/lectures/[lectureId]/video`, with range requests, DECISIONS 020).

## Phases

| phase | builds                                                         |
|-------|----------------------------------------------------------------|
| 0     | skeleton: compose, empty web app, migrations runner, ai_api health |
| 1A    | schema, Google sign-in, courses and membership checks          |
| 1B    | lecture import, video streaming with range requests            |
| 2A    | job queue, audio extraction, transcription, transcript panel   |
| 2B    | transcription evaluation (WER, term error rate, speed)         |
| 3A    | chunking, embeddings, BM25, hybrid search, reranking           |
| 3B    | retrieval evaluation (recall@k, MRR by language)               |
| 4     | cited answers, refusals, limits, cache, feedback               |
| 5     | embedding fine-tuning on synthetic questions, with leakage filter |
| 6     | LLM-as-judge validated against owner labels, final test results |
| 7     | generated notes and quizzes with teacher review                |
| 8     | quality review, privacy page, CI, README, deployment, pilot    |

## Commands

```bash
cp .env.example .env
cp web/.env.example web/.env.local
docker compose up --build -d
docker compose logs ai_worker
curl -H "Authorization: Bearer $INTERNAL_API_TOKEN" localhost:8010/health
cd web && npm run migrate
cd web && npm run create-course -- --code CS-OS-2026 --title "Operating Systems"
cd web && npm run add-member -- --course CS-OS-2026 --email student@example.com --role student
cd web && npm run import-lecture -- --course CS-OS-2026 --number 1 --title "Processes" --file ~/Videos/os-01.mp4
cd web && npm run list-missing-videos      (videos uploaded in the website that are not in storage/ yet)
cd web && npm run dev
docker compose run --rm ai_worker python -m ai_service.import_transcript /app/storage/transcripts/CS-OS-2026-lecture-001.json
python -m ai_service.romanize_segments
python -m ai_service.index_lectures --course CS-OS-2026
curl -H "Authorization: Bearer $INTERNAL_API_TOKEN" -H "content-type: application/json" -d '{"course_id": 4, "question": "semaphore kya hai", "mode": "hybrid_rerank"}' localhost:8010/search
HF_HUB_DISABLE_XET=1 python -m eval.asr.run --glossary data/glossary/CS-OS-2026.txt
python -m eval.retrieval.validate --languages
python -m eval.retrieval.build_chunks --course CS-OS-2026 --chunk-configs 30s_overlap5s,60s_overlap5s
python -m eval.retrieval.run
python -m eval.retrieval.final --mode <mode> --chunk-config <name>   (test set, once, chosen on dev)
python -m eval.answers.tune_refusal          (dev set only, no LLM calls)
python -m ai_service.training.generate_questions --course CS-OS-2026      (LLM calls: ask first)
python -m ai_service.training.build_training_set --course CS-OS-2026
python -m ai_service.embed_chunks --course CS-OS-2026 --model models/finetuned/<name>
python -m eval.retrieval.compare_embeddings --fine-tuned-model models/finetuned/<name>
curl -H "Authorization: Bearer $INTERNAL_API_TOKEN" -H "content-type: application/json" -d '{"course_id": 4, "user_id": 1, "question": "semaphore kya hai"}' localhost:8010/answer
python -m eval.answers.run                   (dev answers + labeling sheet; LLM calls: ask first)
python -m eval.answers.validate_judge        (judge vs owner labels; LLM calls: ask first)
python -m eval.final --judge-validation eval/results/judge/<UTC time>   (test set, once)
docker compose up --build -d ai_worker   (after code or .env changes; with LLM_API_KEY it also generates notes and quizzes that teachers ask for)
python -m eval.pilot.usage --course CS-OS-2026 --from 2026-12-01 --to 2026-12-07
cd web && npm run delete-user -- --email student@example.com [--delete-questions]
python -m eval.readme_results          (after a new evaluation run; CI runs it with --check)
uv venv --python 3.12 && uv pip install -r requirements-dev.txt
pytest
ruff check .
ruff format --check .
docker compose down
az deployment group create --resource-group lecturerecall --template-file deploy/azure/apps.bicep --parameters @deploy/azure/apps.parameters.json   (deploy, docs/deployment.md)
```
