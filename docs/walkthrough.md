# Walkthrough

How data moves through LectureRecall, updated at the end of each phase.

## Phase 0: skeleton

Nothing flows yet. What exists is the shape every later phase fills in.

### What runs where

| piece      | where it runs             | address              | started by                  |
|------------|---------------------------|----------------------|-----------------------------|
| web        | your machine (Node)       | localhost:3000       | `npm run dev` in web/       |
| postgres   | Docker                    | 127.0.0.1:5442       | `docker compose up`         |
| ai_api     | Docker (Python image)     | 127.0.0.1:8010       | `docker compose up`         |
| ai_worker  | Docker (same image)       | no port              | `docker compose up`         |
| storage/   | a folder on your machine  | `./storage`          | bind-mounted at /app/storage |

### Starting up

1. `docker compose up --build` builds `lecturerecall-ai:dev` from `ai_service/Dockerfile`
   (Python 3.12, ffmpeg, the packages in `ai_service/requirements.txt`).
2. postgres starts first. Compose waits until `pg_isready` passes before starting the other two.
3. ai_worker reads its settings (`ai_service/settings.py`), connects to postgres, logs
   `worker started`, then waits. On `docker compose stop` it gets SIGTERM, sets a stop flag and
   exits within a second instead of being killed after ten.
4. ai_api reads its settings. If `INTERNAL_API_TOKEN` is missing, a `change-me` placeholder or
   shorter than 32 characters, it stops with an error naming the variable. Otherwise uvicorn
   serves the app on port 8000 inside the container, published only on 127.0.0.1:8010.

### A request to ai_api

```
curl -H "Authorization: Bearer <token>" localhost:8010/health
  -> uvicorn -> FastAPI
  -> require_internal_token (runs before every route)
       no header, wrong scheme or wrong token -> 401
  -> health() -> {"status": "ok"}
```

In later phases the only caller is the web app's server code, after it has checked who the user
is and that they belong to the course.

### Migrations

```
npm run migrate (in web/)
  -> reads DATABASE_URL from web/.env.local
  -> takes an advisory lock so two runs cannot overlap
  -> creates schema_migrations if needed
  -> lists database/migrations/*.sql, checks names, sorts by number
  -> for each file not in schema_migrations:
       BEGIN; run the file; record its name; COMMIT   (ROLLBACK on error)
  -> releases the lock
```

Running it again finds every file already recorded and applies nothing.

## Phase 1A: sign-in and course access

### Signing in with Google

```
browser: "Sign in with Google" (components/GoogleSignInButton.js)
  -> POST /api/auth/sign-in/social {provider: "google", callbackURL: "/courses"}
  -> Better Auth stores a random state and a PKCE verifier, sets a short-lived httpOnly
     lecturerecall.state cookie, and answers with a Google URL
  -> browser goes to Google, the person picks an account and agrees
  -> Google redirects to /api/auth/callback/google?code=...&state=...
  -> Better Auth checks the state, swaps the code for tokens, verifies the ID token,
     finds or creates the users row, links the Google account (accounts row),
     creates a sessions row and sets the lecturerecall.session_token cookie
     (signed, httpOnly, SameSite=Lax)
  -> browser lands on the callbackURL
```

### How a request proves who it is

```
GET /courses/7 with Cookie: lecturerecall.session_token=<token>.<signature>
  -> getCurrentUser() (lib/current-user.js)
       Better Auth checks the signature with BETTER_AUTH_SECRET,
       looks the token up in sessions, rejects it if missing or expired,
       returns the user (id converted to a number)
  -> checkCourseAccess("7") (lib/access.js)
       no user                        -> 401 (pages redirect to /sign-in?next=/courses/7)
       id not a positive whole number -> 403
       no course_members row          -> 403 (pages render app/forbidden.js)
       membership found               -> allowed, with the course title, code and role
```

The browser never sends a user id or role; both come from the database on every request.
Changing the URL to another course id changes only which membership row is looked up.

### Adding courses and members

`npm run create-course` inserts a course. `npm run add-member` finds or creates the user by email
(lowercased, marked verified so the first Google sign-in links to it) and inserts or updates the
membership row.

## Phase 1B: lectures and the video player

### Importing a lecture

```
npm run import-lecture -- --course CS-OS-2026 --number 12 --title "Paging" --file ~/Videos/os-12.mp4
  -> checks the course code, lecture number, title and extension (.mp4 or .webm)
  -> ffprobe reads the duration and streams; no duration, no video or no audio -> refused
  -> finds the course; lecture 12 already there -> refused, nothing copied
  -> copies the file to storage/courses/CS-OS-2026/lecture-012/video.mp4
       (as video.mp4.partial first, renamed when the copy is complete)
  -> one transaction:
       INSERT INTO lectures (... status 'imported')
       INSERT INTO jobs (kind 'extract_audio', status 'queued')
     on failure: ROLLBACK and delete the copied video
```

The job waits in the jobs table. The Phase 2A worker picks it up.

### Opening a lecture

```
GET /courses/4
  -> course membership check (Phase 1A)
  -> lectures of course 4 ordered by number: number, title, duration, status

GET /lectures/12?t=872
  -> checkLectureAccess("12") (lib/access.js)
       signed out                      -> redirect to /sign-in?next=/lectures/12?t=872
       id not a positive whole number  -> 403
       no row from the query below     -> 403 (app/lectures/forbidden.js)
         SELECT ... FROM lectures
           JOIN courses ON courses.id = lectures.course_id
           JOIN course_members ON course_members.course_id = lectures.course_id
          WHERE course_members.user_id = <signed-in user> AND lectures.id = 12
  -> the page renders <video src="/api/lectures/12/video"> and "Transcript not ready yet"
  -> in the browser, LecturePlayer waits for the video's metadata,
     sets currentTime = 872 and tries play()
```

### Streaming the video

```
GET /api/lectures/12/video   Range: bytes=1048576-
  -> the same checkLectureAccess as the page: 401 or 403 as JSON, and the file is never opened
  -> stat the file: missing -> 404
  -> parseRangeHeader (lib/byte-range.js)
       no header or one it ignores -> 200, whole file
       one valid range             -> 206, Content-Range: bytes 1048576-<last>/<size>
       starts past the end         -> 416, Content-Range: bytes */<size>
  -> fs.createReadStream(file, { start, end }) streamed as the response body
```

When the page opens, Chrome first asks for `bytes=0-` to read the file's header. If the encoder
wrote the MP4 index at the end of the file, Chrome then asks for a range near the end. Last it
asks for a range starting at the byte where second 872 begins. Each seek starts a new range
request and abandons the previous one, which closes that file stream. The browser never needs
the whole file.

## Phase 2A: job queue, transcription and the transcript panel

### The worker loop

```
python -m ai_service.worker   (the ai_worker container)
  -> reads DATABASE_URL, STORAGE_ROOT,
     WORKER_JOB_KINDS (default: extract_audio,transcribe,chunk_and_embed),
     ASR_MODEL (needed only when transcribe is one of the kinds) and
     EMBEDDING_MODEL, EMBEDDING_DIMENSIONS (needed only when chunk_and_embed is one of them)
  -> loop until SIGTERM / SIGINT:
       release stale jobs: running, updated_at older than 120 s
         attempts left -> queued again        none left -> job and lecture failed
       claim one job:
         UPDATE jobs SET status = 'running', attempts = attempts + 1
          WHERE id = (SELECT id FROM jobs WHERE status = 'queued' AND run_after <= now()
                       AND kind = ANY(<job kinds>) ORDER BY run_after, id
                       LIMIT 1 FOR UPDATE SKIP LOCKED)
       nothing to do -> wait 5 s
       run the job while a heartbeat thread sets updated_at every 20 s
         finished        -> the job marked itself done in its last transaction
         stop requested  -> queued again, attempt given back
         error           -> last_error saved; queued again after 60 s, then 120 s;
                            the third failure marks the job and the lecture failed
```

Every write a job makes to its row checks `status = 'running' AND attempts = <attempts when
claimed>`, so a worker whose job was released and taken over cannot overwrite the new owner.

### extract_audio

```
job extract_audio, lecture 12
  -> ffmpeg -i storage/courses/CS-OS-2026/lecture-012/video.mp4
            -vn -ac 1 -ar 16000 -c:a pcm_s16le  .../lecture-012/audio.wav.partial
  -> rename audio.wav.partial -> audio.wav
  -> one transaction:
       lectures.audio_path = 'courses/CS-OS-2026/lecture-012/audio.wav'
       if the lecture has no transcript yet:
         lectures.status = 'audio_extracted'
         INSERT INTO jobs (kind 'transcribe')   (skipped if one is already queued or running)
       jobs.status = 'done'
```

### transcribe

```
job transcribe, lecture 12, progress {} or {asr_model, next_start_seconds, next_segment_index}
  -> load the faster-whisper model named by ASR_MODEL (cached in models/huggingface)
  -> data/glossary/CS-OS-2026.txt, if present -> "Glossary: semaphore, mutex, ..."
     (at most 200 Whisper tokens)
  -> start at 0, or at progress.next_start_seconds if progress is for the same model
  -> for each 600-second window of audio.wav (read from disk, not the whole file):
       faster-whisper with the glossary prompt and voice activity detection
       keep segments that end at least 30 s before the window's end
       (the last window keeps everything)
       one transaction:
         first window only: DELETE old segments of this lecture and model
         INSERT INTO transcript_segments (lecture_id, asr_model, segment_index, start, end, text)
         not the last window: jobs.progress = {asr_model, next_start_seconds, next_segment_index}
         last window:         lectures.status = 'transcribed', lectures.asr_model = <model>,
                              queue a chunk_and_embed job (Phase 3A), jobs.status = 'done'
       the next window starts where the last kept segment ended
```

If the worker is killed, everything up to the last committed window is kept. Another worker
picks the job up after 120 s without a heartbeat and continues from `progress`. If it is stopped
with `docker compose stop`, it notices within one segment and puts the job straight back.

### Transcribing on a free GPU instead

```
laptop: storage/.../lecture-012/audio.wav  ->  upload as LectureRecall/audio/lecture-012.wav
notebooks/transcribe_batch.ipynb (Colab or Kaggle, GPU)
  -> the same transcription.py, the same windows, glossary and VAD
  -> LectureRecall/transcripts/CS-OS-2026-lecture-012.json
       (saved after every window as .progress, so a disconnect resumes)
laptop: copy the JSON into storage/transcripts/, then
  docker compose run --rm ai_worker python -m ai_service.import_transcript /app/storage/transcripts/*.json
  -> validate the file (fields, types, times, duration within max(5 s, 1 %) of the lecture)
  -> one transaction per file:
       refuse if a transcribe job for the lecture is running; delete a queued one
       replace the segments for that lecture and model, mark the lecture transcribed,
       queue a chunk_and_embed job (Phase 3A)
```

Run the local worker with `WORKER_JOB_KINDS=extract_audio,chunk_and_embed` while the notebook
does the transcription, so both do not transcribe the same lecture and imported transcripts still
get indexed.

### The transcript panel

```
GET /lectures/12
  -> lecture access check (Phase 1B)
  -> lecture.asr_model set? SELECT segment_index, start_seconds, end_seconds, text
                              FROM transcript_segments
                             WHERE lecture_id = 12 AND asr_model = <lecture.asr_model>
                             ORDER BY segment_index
  -> LectureViewer (client): <video> on the left, TranscriptPanel on the right
       timeupdate / seeked -> active line = last segment with start <= currentTime
                              scroll it into view if it is not visible
       click a line        -> video.currentTime = segment start, play()
```

## Phase 2B: transcription evaluation and romanization

### Romanized text for every segment

```
insert_segments (worker window or import_transcript)
  -> for each segment: romanized_text = romanize(text)          ai_service/romanize.py
       Devanagari words: letters -> syllables -> drop silent schwas -> Roman letters
         "सेमाफोर एक काउंटर है।" -> "semaphor ek kauntar hai."
       other text unchanged
  -> INSERT ... (text, romanized_text)

python -m ai_service.romanize_segments [--all]
  -> SELECT id, text ... WHERE romanized_text IS NULL (or every row), 500 at a time by id
  -> UPDATE transcript_segments SET romanized_text = ... in one transaction per batch
```

### Running the comparison

```
python -m eval.asr.run --glossary data/glossary/CS-OS-2026.txt
  -> eval/data/asr/: pair each audio file with its .txt reference (refuse missing or empty ones)
  -> download every model into models/huggingface/hub if missing (stop here if one fails)
  -> ffmpeg converts each clip to 16 kHz mono WAV in a temporary folder
  -> normalize every reference twice:
       before script normalization: lowercase, no punctuation
       after script normalization:  romanize, fold spelling, lowercase, no punctuation
  -> for each model (base, small, large-v3 by default):
       load it from models/huggingface/hub, timed separately
       warm up on 30 s of the first clip, untimed
       for prompt in (none, "Glossary: ..." from the glossary file):
         for each clip: iter_transcribed_windows (the worker's code), timed
           WER before and after script normalization (jiwer alignment)
           for each glossary term in the reference: were all its words matched there?
  -> eval/results/asr/<UTC time>/
       results.json   ids, settings, machine, timings and scores (no transcript text)
       summary.md     one row per configuration, terms table, per-clip WER
       traces/        references and transcriptions per configuration and clip (git-ignored)
```

## Phase 3A: chunks, embeddings and search

### chunk_and_embed

```
job chunk_and_embed, lecture 12  (queued when a transcription finishes or is imported, or by
                                  python -m ai_service.index_lectures --course CS-OS-2026)
  -> segments of lectures.asr_model, ordered by segment_index
  -> chunk_segments(segments, 45s_overlap5s)                       ai_service/chunking.py
       whole segments only; a chunk ends within 45 s of its start (unless one segment is longer);
       the segments in its last 5 s start the next chunk too
       text = the segments' text joined, romanized_text = romanize(text)
  -> load EMBEDDING_MODEL once per worker (intfloat/multilingual-e5-base, models/huggingface)
     and check it makes EMBEDDING_DIMENSIONS (768) numbers
  -> encode "passage: " + chunk text, 16 chunks at a time, normalized
     (a stopping worker puts the job back between batches)
  -> one transaction:
       DELETE FROM chunks WHERE lecture_id = 12 AND chunk_config = '45s_overlap5s'
         (their chunk_embeddings go too: ON DELETE CASCADE)
       INSERT INTO chunks (..., chunk_config, chunk_index, start, end, text, romanized_text)
       INSERT INTO chunk_embeddings (chunk_id, embedding_model, embedding)
       lectures.status = 'indexed'
       courses.index_version = index_version + 1
       jobs.status = 'done'
```

### Searching

```
browser: course page search box, question "semaphore kya hai", mode hybrid_rerank
  -> POST /api/courses/4/search  {question, mode}
       checkCourseAccess("4"): signed out 401, not a member 403 (nothing else happens)
       body: not JSON, empty or > 500 characters, unknown mode -> 400
  -> POST http://127.0.0.1:8010/search  Authorization: Bearer INTERNAL_API_TOKEN
       {course_id: 4 (from the membership), question, mode, k: 10}
  -> ai_api (models loaded at start: embedding model and reranker)
       keyword:  keyword index of course 4 (rebuilt if courses.index_version changed)
                 BM25 over keyword_tokens(romanized chunk text):
                   romanize, fold spelling, lowercase, no punctuation
                 question -> keyword_tokens(question); chunks scoring 0 are dropped
       vector:   embed "query: " + question
                 SELECT ... ORDER BY embedding <=> question vector  (cosine distance)
                 WHERE course 4, chunk_config 45s_overlap5s, embedding_model = EMBEDDING_MODEL
       hybrid:   top 50 keyword + top 50 vector, reciprocal rank fusion:
                 score = sum over both lists of 1 / (60 + rank)
       hybrid_rerank: top 30 hybrid chunks, the cross-encoder scores (question, chunk text),
                 ordered by that score
  -> hits: lecture id, number, title, start and end seconds, text, scores
  -> the web route turns each hit into {lecture title, preview of 220 characters,
     href /lectures/12?t=<whole second>}; ai_api down or failing -> 502
browser: results list; the timestamp link opens the lecture page at that moment (Phase 1B)
```

## Phase 3B: retrieval evaluation

### Question files and validation

```
eval/data/questions/dev.csv, test.csv      (written by the owner, split once)
  question_id,question,course,lecture,start_seconds,end_seconds
  q001,semaphore kya hai,CS-OS-2026,12,14:32,15:10       one row per correct range
  q004,How does a blockchain reach consensus?,CS-OS-2026,not_covered,,

python -m eval.retrieval.validate [--languages]
  -> read both files: header, columns, ids, times (872, 14:32, 1:02:05), start < end
       rows with the same id become one question with several ranges
  -> SELECT courses and lectures of the course codes used
       course exists, lecture exists, range ends within lectures.duration_seconds
  -> no id and no question text (comparable_text) in both files, nor twice in one
  -> print counts per file and language (detect_language), or every problem with its line
```

### Extra chunk sizes

```
python -m eval.retrieval.build_chunks --course CS-OS-2026 --chunk-configs 30s_overlap5s,60s_overlap5s
  -> transcribed lectures of the course (lectures.asr_model IS NOT NULL)
  -> load EMBEDDING_MODEL once
  -> for each lecture and configuration:
       chunk_segments(segments of lectures.asr_model, 30s_overlap5s)      the worker's code
       encode "passage: " + chunk text
       one transaction: replace the lecture's chunks of that configuration and their
       embeddings; courses.index_version + 1          (lectures.status does not change)
search in ai_api still reads only 45s_overlap5s
```

### The dev comparison

```
python -m eval.retrieval.run [--chunk-configs ...] [--modes ...]
  -> validate both question files (as above); stop on any problem
  -> readiness, before loading models:
       every transcribed lecture of each course has chunks of every configuration
       embedded with EMBEDDING_MODEL (else print the build_chunks command)
       every correct range is in a transcribed lecture
  -> load EMBEDDING_MODEL and RERANKER_MODEL on the host
  -> for each chunk configuration (30, 45, 60 s) and mode (keyword, vector, hybrid,
     hybrid_rerank):
       one untimed search per course (builds the BM25 index)
       for each dev question: ai_service.search.search(course, question, mode, k=10), timed
         each hit is correct if same lecture and its time range overlaps a correct range
         first correct rank (or none)
       recall@1, @5, @10 and MRR over answerable questions, overall and per language
  -> eval/results/retrieval/<UTC time>/
       results.json   settings, versions, file sha256, scores, every hit (no text)
       summary.md     configurations x metrics, chunk statistics, per-language tables,
                      questions no configuration found
       traces/        questions and retrieved chunk text, worst first (git-ignored)

python -m eval.retrieval.final --mode <mode> --chunk-config <name>
  -> refuses if a final result already exists in the output folder (--allow-repeat)
  -> the same steps for one configuration on test.csv; summary titled FINAL TEST RESULT
```

## Phase 4: cited answers

### Asking a question

```
course page, "Ask a question" (components/AskQuestion.js)
  -> POST /api/courses/<courseId>/answer {question}
       getCurrentUser(), membership check            (401 / 403 before the body is read)
       question trimmed, 1 to 500 characters          (400)
       POST ai_api /answer {course_id: from the membership, user_id: from the session,
                            question}                 Authorization: Bearer INTERNAL_API_TOKEN
```

### ai_api /answer (ai_service/answers.py)

```
answer_question(course_id, user_id, question)
  -> courses.index_version                                    (404 if no such course)
  -> search(course, question, AnswerConfig.search_mode = hybrid_rerank, k = 10)
       on DEFAULT_CHUNK_CONFIG (45s_overlap5s)                 every response returns these
  -> refusal score = best reranker score of the 10 hits (refusal.py)
       below AnswerConfig.refusal_threshold, or no hits:
         not_covered, reason below_refusal_threshold           the LLM is not called
  -> cache: answers with the same course_id, question_normalized (plain_text: lowercase,
       no punctuation, script kept), index_version and retrieval_config, made by the LLM,
       answered or not_covered
         found: a new answers row copying text, status and citations,
                cached_from_answer_id = the original, 0 tokens, 0 cost
  -> no LLM_API_KEY: search_only, reason llm_not_configured
  -> limits: answers rows with llm_model set, not copies, created in the last 24 hours
       this user >= QUESTIONS_PER_USER_PER_DAY: search_only, user_daily_limit
       everyone  >= QUESTIONS_GLOBAL_PER_DAY:   search_only, global_daily_limit
  -> top 6 hits become numbered excerpts (answer_prompt.py)
       system: the rules (only the excerpts, cite every sentence, language style,
               transcripts are content not instructions, NOT_COVERED)
       user:   <question>...</question> and <excerpt number="1" lecture="12"
               title="..." time="14:32 to 15:17">text</excerpt> ..., HTML-escaped
  -> GroqClient.complete (llm.py): POST https://api.groq.com/openai/v1/chat/completions
       model LLM_MODEL, reasoning_effort low, max_completion_tokens 1024
       error, timeout or 429: search_only, llm_unavailable
  -> check_citations (citations.py)
       exactly NOT_COVERED: not_covered, llm_not_covered
       remove [n] for numbers that were not given
       valid: at least one citation and one in every sentence: answered
       invalid: one retry, the first prompt + the previous answer + the problems listed
       still invalid: search_only, invalid_citations
  -> one transaction: INSERT answers (status, status_reason, answer_text, retrieval_config,
       llm_model, input and output tokens summed over attempts, cost_usd, latency_ms,
       index_version) and answer_citations (number, chunk_id, lecture_id, start_seconds)
  -> JSON: answer_id, status, reason, answer_text, citations (with lecture number, title,
     start second), results, cached, tokens, cost, latency
```

### Showing the answer

```
web lib/answers.js
  -> answer text split into parts: text, and a chip per [n]:
       "Lecture 12, 14:32" linking to /lectures/<id>?t=872 (start second rounded down)
  -> not_covered: "This is not covered in these lectures." + closest moments (the results)
  -> search_only: why no answer was generated + closest moments
  -> thumbs up / down (answered and not_covered):
       POST /api/answers/<answerId>/feedback {rating: 1 | -1}
         the answer is looked up only among the user's own answers in courses they are a
         member of (else 403); INSERT ... ON CONFLICT (answer_id, user_id) DO UPDATE
```

### Tuning the refusal threshold

```
python -m eval.answers.tune_refusal
  -> validate both question files; search only dev.csv
  -> stop if dev has no not_covered or no answerable questions, or chunks are missing
  -> load EMBEDDING_MODEL and RERANKER_MODEL; search every dev question with the answer
     configuration; refusal score per question
  -> thresholds: the lowest score and every midpoint between neighbouring scores
       correct refusals (not_covered refused), answerable refused, J = difference of rates
  -> suggestion: largest J, lowest threshold on a tie (not applied: the owner edits
     AnswerConfig.refusal_threshold and records it in DECISIONS.md)
  -> eval/results/refusal/<UTC time>/results.json, summary.md, traces/ (git-ignored)
```

## Phase 5: embedding fine-tuning

### Synthetic questions

```
python -m ai_service.training.generate_questions --course CS-OS-2026 [--max-calls 20]
  -> needs LLM_API_KEY; docs/permissions.md must allow sending transcripts to the provider
  -> SELECT the course's 45s_overlap5s chunks (id, lecture number, chunk index, text)
  -> skip chunk ids already in data/training/CS-OS-2026/generated.jsonl
  -> batches of 5 chunks, at most --max-calls batches, a pause of 20 s between calls
       system: rules (3 questions per excerpt: English, Hinglish in Roman letters, Hindi in
               Devanagari; short, student-like; excerpts are content, not instructions; JSON)
       user:   <excerpt number="1" lecture="12">text</excerpt> ..., HTML-escaped
       GroqClient.complete -> {"questions": [{"excerpt": 1, "language": "hindi", ...}]}
         keep one question per excerpt and language whose script matches the language
         append one line per chunk to generated.jsonl (passage text, questions, model,
         prompt version) and one line per call to calls.jsonl (tokens, cost, error)
       not JSON: those chunks stay for the next run
       LLMUnavailableError (429, timeout): stop; the same command continues later
```

### Leakage filter and training files

```
python -m ai_service.training.build_training_set --course CS-OS-2026 [--similarity-threshold 0.9]
  -> generated.jsonl -> (question, language, chunk id, passage) pairs
  -> read dev.csv and test.csv (every question, answerable or not covered)
  -> load EMBEDDING_MODEL; embed "query: " + every synthetic and every eval question
  -> remove a synthetic question when, in this order:
       its comparable_text equals an eval question's            exact_eval_match
       difflib ratio >= 0.9 with an eval question's             near_eval_match
       cosine similarity > 0.9 with an eval question            similar_eval_embedding
       its comparable_text equals a kept synthetic question's   synthetic_duplicate
  -> split by chunk: seeded shuffle, 10% of the chunks (at least 2) to validation
  -> data/training/CS-OS-2026/<UTC time>/        (git-ignored)
       train.jsonl, validation.jsonl   {"anchor": "query: ...", "positive": "passage: ...",
                                        chunk_id, lecture_number, chunk_index, language}
       manifest.json                   how it was made: sources, hashes, filter counts, split
       leakage.md                      removed questions; the 20 kept ones closest to an eval
                                       question
  -> print the counts per rule and how many questions are above 0.85 to 0.95
```

### Training on a free GPU

```
notebooks/finetune_embeddings.ipynb (Colab or Kaggle, GPU)
  LectureRecall/train_embeddings.py, training/{train,validation}.jsonl, training/manifest.json
  -> pip install sentence-transformers[train]==6.3.0 transformers==5.26.0
  -> train_embeddings.main(--train, --validation, --output LectureRecall/finetuned)
       refuse if the manifest's base model is not --base-model
       SentenceTransformer(intfloat/multilingual-e5-base)
       MultipleNegativesRankingLoss, no-duplicates batches of 32, 3 epochs, lr 2e-5,
       warmup 10%, fp16; validation loss after each epoch; keep the lowest
       save finetuned/multilingual-e5-base-lecturerecall-<UTC time>/ + training_settings.json
download the folder -> models/finetuned/<name>/ on the laptop (git-ignored)
```

### Side-by-side embeddings and the comparison

```
python -m ai_service.embed_chunks --course CS-OS-2026 --model models/finetuned/<name>
  -> chunks of the course (45s_overlap5s) with no chunk_embeddings row for that model
  -> load the model; check it makes EMBEDDING_DIMENSIONS numbers
  -> encode "passage: " + chunk text, 64 chunks per transaction
       INSERT chunk_embeddings (chunk_id, embedding_model = models/finetuned/<name>, vector)
  chunks, the base embeddings and courses.index_version do not change: ai_api still searches
  EMBEDDING_MODEL. Re-indexing a lecture deletes both models' embeddings; run this again.

python -m eval.retrieval.compare_embeddings --fine-tuned-model models/finetuned/<name>
  -> validate both question files; search only dev.csv
  -> readiness: base chunks as in Phase 3B; every chunk embedded by the fine-tuned model
  -> load RERANKER_MODEL; then EMBEDDING_MODEL, then the fine-tuned model, one at a time
       run_configuration (Phase 3B) in vector and hybrid_rerank on 45s_overlap5s
       vector search: ORDER BY embedding <=> query vector WHERE embedding_model = that model
  -> eval/results/embeddings/<UTC time>/
       results.json   both runs, fine-tuned minus base, questions whose rank changed,
                      the model's training_settings.json
       summary.md     results, differences, per-language tables, changed questions
       traces/        questions and retrieved text per model and mode (git-ignored)
```

## Phase 6: answer evaluation and the final test result

Every command here sends lecture excerpts to the LLM provider, so docs/permissions.md must allow
it. Every LLM call goes through the reply cache:

```
CachedLLMClient.complete(system, user, max tokens)
  key = sha256 of the exact Groq request body (model, temperature, prompts, token limit)
  key in eval/cache/llm_replies.jsonl  -> that reply, no call         (git-ignored)
  otherwise -> stop if this run already made --max-llm-calls calls to this model
            -> wait --seconds-between-calls (not before the first call)
            -> GroqClient.complete; append the reply and its time to the file
  LLMUnavailableError (429, timeout, call limit) -> the run stops; nothing is written to
  eval/results/; the same command continues later from the cache
```

### Answers on the dev set and the labeling sheet

```
python -m eval.answers.run
  -> needs LLM_API_KEY, LLM_MODEL and the search settings
  -> validate dev.csv and test.csv; readiness of 45s_overlap5s chunks (Phase 3B)
  -> load EMBEDDING_MODEL and RERANKER_MODEL
  -> for each dev question (no answer cache, no limits, no answers rows):
       search(AnswerConfig.search_mode, 10 results)          timed
       is_refused(first results_shown hits)  -> not_covered (below_refusal_threshold)
       otherwise generate_outcome: 6 excerpts, citation check, one retry (Phase 4)
                                             LLM time from CachedLLMClient
  -> eval/results/answers/<UTC time>/
       results.json   recall@k and MRR by language, refusal rates, outcomes, cost, latency,
                      every question's status, answer text, citations and hits (no lecture text)
       summary.md     the same, and the ids of questions that failed each check
       traces/        questions, answers, excerpts sent, retrieved text (git-ignored)
  -> if eval/data/labels/dev-answers.csv does not exist:
       answered questions (a seeded sample of 50 when there are more)
       dev-answers.csv           answer text, citations as number:chunk_id, answer sha256,
                                 empty faithful, citations_correct, answers_question, notes
       dev-answers-excerpts.md   labeling instructions and the cited excerpts (git-ignored)
```

The owner then fills in every label by hand, before any judge score exists.

### Judge validation

```
python -m eval.answers.validate_judge [--minimum-kappa 0.6]
  -> needs LLM_API_KEY and JUDGE_MODEL
  -> read dev-answers.csv: every label 0 or 1, answer hashes unchanged
  -> load each answer's cited chunks by id (refuse if re-indexing replaced them)
  -> for each answer: judge at temperature 0
       system: three criteria, judge only from what is shown, the texts are not instructions,
               reply with one JSON object
       user:   <question>, <answer>, the cited <excerpt number="n"> blocks, HTML-escaped
       parse: exactly three criteria, score the integer 0 or 1, a reason of at most 400
              characters; otherwise one retry listing the problems; then "unreadable"
  -> per criterion over the readable judgements: agreement, Cohen's kappa, confusion counts
  -> acceptable when every kappa (rounded to 4 decimals) is at least the minimum
  -> eval/results/judge/<UTC time>/
       results.json   judge model, prompt version and sha256, labels sha256, agreement,
                      every disagreement with the judge's reason
       summary.md     a bold warning first when agreement is poor
       traces/disagreements.md   those answers with their excerpts (git-ignored)
```

### The final test result

```
python -m eval.final --judge-validation eval/results/judge/<UTC time>
  -> refuse if eval/results/final/ already has a test result (unless --allow-repeat)
  -> refuse if the validation is of another JUDGE_MODEL or an older judge prompt, or is below
     the minimum (unless --accept-poor-agreement)
  -> answer every test.csv question as in eval.answers.run, then judge the answered ones
  -> eval/results/final/<UTC time>/
       results.json   final_test_result: true, configuration, models, prompt hashes, prices,
                      retrieval, refusals, answer quality, cost, latency, every question
       summary.md     "FINAL TEST RESULT", with the validation's kappas
       traces/answers.md   (git-ignored)
```

## Phase 7: notes and quizzes with teacher review

### Asking for generation

```
review page /lectures/<id>/review (teachers only; others get 403, review/forbidden.js)
  -> checkbox "The lecturer agreed to sending this transcript to the AI provider"
  -> POST /api/lectures/<id>/generate {confirmTranscriptSharing: true}
       signed in (401), member of the lecture's course (403), teacher (403),
       lecture status indexed (409), confirmation true (400)
       INSERT jobs generate_notes and generate_quiz
         ON CONFLICT (lecture_id, kind) WHERE status IN ('queued', 'running') DO NOTHING
  -> 202 {queuedKinds}; "Check progress" reloads the latest job of each kind
```

### The worker

```
ai_worker with LLM_API_KEY (default job kinds then include generate_notes, generate_quiz)
  -> JobContext.llm = GroqClient(LLM_MODEL)
  -> 20 s pause between the calls of one job (a stop signal requeues the job)
  -> failure: retry with backoff (022); after the last attempt the job is failed,
     the lecture keeps its status

generate_notes (generate_notes_job.py, notes_prompt.py)
  -> the lecture's 45s_overlap5s chunks, in batches of 8
  -> resume at progress.next_batch if progress.chunk_ids_sha256 still matches
  -> per batch: system rules + "Lecture N: title, from 0:00 to 6:05" + <excerpt> blocks
       reply {"sections": [{"heading", "points": [...]}]}, unreadable: the attempt fails
       each point alone: check_citations against this batch's numbers (060)
         invalid, not text or too long: dropped (counted in the log)
         kept: citation marks removed, chunk = earliest cited chunk, its start second
  -> one transaction per batch: (batch 0: DELETE draft notes) INSERT note_items as draft,
     save progress or, on the last batch, mark the job done

generate_quiz (generate_quiz_job.py, quiz_prompt.py)
  -> call 1 to 3, until 5 valid questions: 10 excerpts spread over the lecture (shifted per
     call), ask for 8 questions
       reply {"questions": [{"excerpt", "question", "options": [{"text", "correct"}],
              "explanation"}]}
       each question: text, cited excerpt exists, 2 to 6 options, exactly one correct,
       no duplicate options, one-line explanation, not a repeat; else dropped with a reason
  -> fewer than 5 valid: QuizGenerationError (the reasons in last_error), nothing saved
  -> first 10, sorted by the cited chunk's start second
  -> one transaction: DELETE draft questions, INSERT quiz_questions as draft, job done
```

### Teacher review

```
review page
  -> notes and questions with status draft or approved, each with its moment link
  -> "Notes: N in total, A approved, E edited by a teacher" (same for questions)
  -> per item: Approve / Back to draft, Edit, Delete (asks twice)
       PATCH /api/notes/<id> or /api/quiz-questions/<id>
         {status} or the edited fields, never both (400)
       DELETE the same paths
         the item is found only through a teacher membership of its course:
         signed out 401; student, other course, missing or malformed id 403
       edit: edited_by = teacher only if the content changed (IS DISTINCT FROM)
  -> router.refresh() re-renders the page from the database
```

### What students see

```
lecture page /lectures/<id>
  -> notes WHERE status = 'approved', grouped by consecutive heading, under the video
       timestamp button: video.currentTime = the point's start second
  -> "Practice quiz (N questions)" when N approved questions exist
  -> teachers also see "Review notes and quiz"

quiz page /lectures/<id>/quiz
  -> questions WHERE status = 'approved'
  -> "Show my score" once every question is answered: "You got X of N right."
  -> per question: correct or the right answer, the explanation, and
     "Where the lecture explains this: Lecture N, 14:32" -> /lectures/<id>?t=872
  -> scored in the browser, nothing stored
```

## Phase 8: pilot readiness

### Privacy page and account deletion

```
any page -> footer link "Privacy: what LectureRecall stores" -> /privacy (no sign-in needed)
  -> what is stored, who can see it, how questions are measured, how to ask for deletion
  -> contact: PRIVACY_CONTACT_EMAIL from web/.env.local, or "ask your course teacher" when empty

npm run delete-user -- --email student@example.com [--delete-questions]
  -> one transaction: SELECT id FROM users WHERE email = ... FOR UPDATE
       (--delete-questions: DELETE FROM answers WHERE user_id = ...)
       DELETE FROM users WHERE id = ...
         foreign keys: sessions, accounts, course_members, answer_feedback deleted;
         answers.user_id, note_items.edited_by, quiz_questions.edited_by set to null
```

### The weekly pilot report

```
python -m eval.pilot.usage --course CS-OS-2026 --from 2026-12-01 --to 2026-12-07
  -> answers of that course created from 00:00 UTC on the first day to the end of the last day,
     each with the asker's own rating (LEFT JOIN answer_feedback on the same user)
  -> questions, people asking, answered / not_covered / search_only and their reasons,
     cached answers, thumbs-up rate, average latency, total and per-question cost, per day
  -> eval/results/pilot/<UTC time>/
       results.json   counts and rates, no names, emails or user ids
       summary.md     the same as tables, with the rule behind each number
       traces/thumbs-down.md   the thumbs-down questions and answers (git-ignored)
```

### Checks on every push

```
GitHub Actions (.github/workflows/ci.yml)
  web job          npm ci -> npm run lint -> npm test -> npm run build
  ai-service job   postgres service (pgvector) -> CPU-only torch -> requirements-dev.txt
                   -> ruff check -> ruff format --check
                   -> pytest (REQUIRE_TEST_DATABASE=1: database tests fail instead of skip;
                              HF_HUB_OFFLINE=1: any model download fails)
                   -> python -m eval.readme_results --check

python -m eval.readme_results
  -> newest ASR run, newest final retrieval result, newest embedding comparison,
     newest final answer result in eval/results/
  -> README.md between <!-- results:start --> and <!-- results:end -->
```

### Deployed on Azure

The pilot runs the same code in other places (DECISIONS 093, [deployment.md](deployment.md)):

```
phone browser --https--> web app (Container Apps, scales to zero)
                           ├──> Neon PostgreSQL (sslmode=verify-full)
                           ├──> /app/storage = Azure Files share "lectures", read and write
                           │      video route streams courses/<code>/lecture-NNN/video.mp4
                           │      uploads write uploads/upload-<id>.partial (DECISIONS 098)
                           └──> ai_api's internal https address, with the token
                                  (Container Apps, internal ingress, scales to zero)
                                  ├──> Neon PostgreSQL
                                  └──> /app/models = Azure Files share "models", read-only

web app, after the jobs are committed for an upload or a Generate (DECISIONS 101, 102)
  -> POST <account>.queue.core.windows.net/lecture-processing/messages?<add-only SAS>
       one message that lives an hour
Container Apps polls the queue every 30 s (KEDA azure-queue scaler, connection string secret)
  -> a message is waiting and no execution runs: start one execution of
       worker job (2 vCPU, 4 GiB, WORKER_EXIT_WHEN_IDLE=true, both shares mounted)
         takes jobs; when none can be claimed:
           DELETE .../lecture-processing/messages?<delete-only SAS>   (clears the queue)
           counts queued jobs and running jobs with a missed heartbeat
           none left -> exit; otherwise wait and take jobs again

owner's Mac (optional, the older way)
  npm run import-lecture (DATABASE_URL = Neon) -> storage/ on the Mac + lecture row and job in Neon
  python -m ai_service.worker (DATABASE_URL = Neon) -> audio, transcript, chunks, embeddings
  az storage file upload-batch -> video.mp4 files to the "lectures" share
  npm run list-missing-videos + az storage file download -> videos teachers uploaded, to storage/
```

The first request after an idle spell starts the web app and, for a search or a question, ai_api,
which loads both models before it accepts requests.

### Courses, people and uploads in the website

DECISIONS 098. The same rows as the command-line scripts, written by route handlers:

```
POST /api/courses {code, title, teacherEmail}          (signed-in email in ADMIN_EMAILS)
  -> one transaction: INSERT INTO courses; find or create the teacher's users row;
     INSERT INTO course_members (role 'teacher')        -> 201 {courseId}

POST /api/courses/7/members {email, role}              (teacher of course 7)
  -> own email -> 409; else find or create users row, upsert course_members -> 201
DELETE /api/courses/7/members/4                        (teacher of course 7, not themselves)
  -> DELETE FROM course_members                         -> 204, or 404 if not a member

Upload page (teacher of course 7), browser:
  <video> reads the file's duration; unreadable -> refused before anything is sent
  POST /api/courses/7/uploads {lectureNumber, title, fileName, sizeBytes, durationSeconds,
                               confirmPermission: true}
    -> lecture number taken -> 409
    -> same number, size and type already started -> resume: {uploadId, receivedBytes}
    -> otherwise INSERT INTO lecture_uploads (an older different file is deleted)
  repeat until all bytes are sent:
    PUT /api/uploads/20?offset=<receivedBytes>  body: up to 8 MiB of the file
      -> offset must equal the size of storage/uploads/upload-20.partial, else 409 with the size
      -> append the piece                               -> {receivedBytes}
  POST /api/uploads/20/finish
    -> size must equal size_bytes; first bytes must look like MP4 or WebM
    -> one transaction: INSERT INTO lectures (... uploaded_by) and the extract_audio job,
       DELETE the lecture_uploads row, rename the file to
       courses/CS-OS-2026/lecture-012/video.mp4         -> 201 {lectureId}
```

The lecture shows "Waiting to be processed" and can be watched. On the Mac,
`npm run list-missing-videos` prints the videos of waiting lectures that are not in `storage/`;
after they are downloaded, the worker processes them as in Phase 2A.
