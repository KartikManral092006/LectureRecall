# LectureRecall

Search a course's recorded lectures and ask questions in English, Hindi or Hinglish. Every answer
cites the lecture moment it came from, and clicking a citation plays the video from that point.
Transcription, retrieval and answers are each measured with their own evaluation.

**Status:** Phase 7. Imported lectures are transcribed with faster-whisper by a background
worker (or on a free GPU notebook and imported). The lecture page shows the transcript next to
the video: the line being spoken is highlighted, and clicking a line jumps there. Transcripts are
split into chunks of about 45 seconds and indexed for keyword (BM25 on romanized text, so
"ek saath" finds "एक साथ"), vector (multilingual-e5-base), hybrid and reranked search. The course
page has an "Ask a question" box: the question is searched, and if the best match is too weak the
answer is "not covered in these lectures" without calling the LLM; otherwise the top excerpts go
to an LLM (Groq, `openai/gpt-oss-120b`) that may only use them and must cite one for every
sentence. Each citation is a chip like "Lecture 12, 14:32" that plays the lecture from there.
Answers without valid citations, over the daily limits or while the LLM is unavailable fall back
to search results. Teachers can generate study notes and a practice quiz for each lecture; every
note point and question cites the lecture moment it came from, and students see an item only
after a teacher has approved it. Two evaluations are built: transcription models on hand-transcribed clips
(Phase 2B) and search modes and chunk sizes on real student questions (Phase 3B), plus a script
that tunes the refusal threshold on the dev questions, a comparison of the base and a fine-tuned
embedding model (Phase 5), and an answer evaluation with an LLM judge checked against the owner's
own labels, ending in one final test run (Phase 6). Their results will appear here once they have
run on real data.

## Quick start

Needs Docker Desktop, Node.js 22, ffmpeg (for `ffprobe`) and Python 3.11+ with
[uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
cp web/.env.example web/.env.local
openssl rand -hex 32
```

Put the generated value in `INTERNAL_API_TOKEN` in both `.env` and `web/.env.local`. Set
`ASR_MODEL` in `.env` to a faster-whisper model (`tiny`, `base`, `small`, `medium`, `large-v3`,
`turbo`, ...). It is downloaded into `models/` the first time the worker transcribes. The
search models in `.env.example` (`EMBEDDING_MODEL`, 1.1 GB, and `RERANKER_MODEL`, 0.5 GB) are
downloaded into `models/` the first time ai_api or the worker starts. Generate
a second one with `openssl rand -base64 32` for `BETTER_AUTH_SECRET` in `web/.env.local`, and
fill in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from a Google Cloud OAuth client
(type: Web application, redirect URI `http://localhost:3000/api/auth/callback/google`).

```bash
docker compose up --build -d
cd web
npm install
npm run migrate
npm run create-course -- --code CS-OS-2026 --title "Operating Systems"
npm run add-member -- --course CS-OS-2026 --email you@example.com --role teacher
npm run dev
```

Open http://localhost:3000.

Import a lecture (only recordings listed in [docs/permissions.md](docs/permissions.md)):

```bash
npm run import-lecture -- --course CS-OS-2026 --number 1 --title "Processes" --file ~/Videos/os-01.mp4
```

The video is copied into `storage/` (never committed) and appears on the course page. Only
`.mp4` and `.webm` are accepted; convert other formats first, for example
`ffmpeg -i lecture.mkv -c copy lecture.mp4`.

The worker then extracts the audio, transcribes it, and splits and indexes the transcript for
search; follow it with `docker compose logs -f ai_worker`. Progress is saved every 10 minutes of
audio, so stopping or restarting the worker does not start a lecture over. Lectures transcribed
before search existed are indexed with
`docker compose run --rm ai_worker python -m ai_service.index_lectures --course CS-OS-2026`.

Optional: a course glossary in `data/glossary/<COURSE-CODE>.txt`, one technical term per line,
is given to Whisper as a hint (DECISIONS 025).

### Transcribing on a free GPU

If your laptop is too slow, set `WORKER_JOB_KINDS=extract_audio,chunk_and_embed` in `.env` and
restart the worker (`docker compose up -d ai_worker`), so it extracts audio and indexes, but does
not transcribe. Then follow
[notebooks/transcribe_batch.ipynb](notebooks/transcribe_batch.ipynb) on Colab or Kaggle (only if
[docs/permissions.md](docs/permissions.md) allows it) and import the JSON files it writes:

```bash
docker compose run --rm ai_worker python -m ai_service.import_transcript /app/storage/transcripts/CS-OS-2026-lecture-001.json
```

## Generated answers

Answers need an LLM key; without one, "Ask a question" shows search results only. Only set a key
for courses whose teacher agreed in [docs/permissions.md](docs/permissions.md) that transcript
excerpts may be sent to the LLM provider, because every question sends up to six excerpts to it.

Create a key at https://console.groq.com, put it in `LLM_API_KEY` in `.env` (never commit it), and
restart ai_api with `docker compose up -d ai_api`. `.env.example` already names the model and its
prices. `QUESTIONS_PER_USER_PER_DAY` and `QUESTIONS_GLOBAL_PER_DAY` limit generated answers per
student and for everyone over the last 24 hours; keep the global one under your Groq plan's daily
limits. Every answer is saved with its tokens, cost and latency.

To tune the refusal threshold, write `not_covered` questions into `eval/data/questions/dev.csv`
too, then, from the repository root with `.env` loaded as in "Retrieval evaluation" below:

```bash
python -m eval.answers.tune_refusal
```

It searches only the dev questions (no LLM calls) and writes the suggested threshold to
`eval/results/refusal/<UTC time>/summary.md`. Set it in `AnswerConfig` in `ai_service/answers.py`.

## Notes and quizzes

A teacher of the course opens a lecture, clicks "Review notes and quiz", ticks that the lecturer
agreed to sending the transcript to the AI provider ([docs/permissions.md](docs/permissions.md)
must say so), and clicks "Generate notes and quiz". The lecture must be searchable first. The
worker then writes drafts in the background:

- notes: headings and key points, about six minutes of lecture per LLM call; a point is kept only
  if every sentence cites a transcript excerpt it was given;
- a quiz: 5 to 10 multiple-choice questions with exactly one correct option, no duplicate
  options, a one-line explanation and a cited excerpt.

The worker generates only when `LLM_API_KEY` is set in `.env`. After changing `.env` or the
code, rebuild and restart it with `docker compose up --build -d ai_worker`. It pauses 20 seconds
between LLM calls, and a notes job makes one call per eight chunks of the lecture, so check your
Groq plan's daily limits before generating for many lectures.

On the review page the teacher edits, approves or deletes each item. The page counts how many
items were edited by a teacher, a simple measure of generation quality. Students see approved
notes on the lecture page, where each point's timestamp plays the video from there, and approved
questions on the lecture's quiz page, which shows the score at the end and links every question
to the moment in the lecture that explains it.

## Transcription evaluation

Put hand-transcribed clips in `eval/data/asr/` as described in
[eval/data/asr/README.md](eval/data/asr/README.md), then, from the repository root:

```bash
source .venv/bin/activate
HF_HUB_DISABLE_XET=1 python -m eval.asr.run --glossary data/glossary/CS-OS-2026.txt
```

It compares `base`, `small` and `large-v3` (change with `--models`), each with and without the
glossary prompt, and writes `eval/results/asr/<UTC time>/summary.md`. The first run downloads
the models into `models/` before transcribing anything (`large-v3` is about 3 GB, so check free
disk space first) and takes a while on a CPU.

## Retrieval evaluation

Write the questions in `eval/data/questions/dev.csv` and `test.csv` as described in
[eval/data/questions/README.md](eval/data/questions/README.md), then, from the repository root:

```bash
source .venv/bin/activate
set -a; . ./.env; set +a
export HF_HOME=models/huggingface
python -m eval.retrieval.validate --languages
python -m eval.retrieval.build_chunks --course CS-OS-2026 --chunk-configs 30s_overlap5s,60s_overlap5s
python -m eval.retrieval.run
```

`run` compares every search mode with 30, 45 and 60-second chunks on the dev questions and writes
`eval/results/retrieval/<UTC time>/summary.md`. The test questions are used once, by
`python -m eval.retrieval.final --mode <mode> --chunk-config <name>` with the configuration
chosen from the dev results.

## Embedding fine-tuning

This trains the embedding model on synthetic student questions about the course's own lectures,
then measures on the dev questions whether search gets better. Generating the questions sends
every chunk to the LLM provider, and training uploads them to a free GPU notebook, so
[docs/permissions.md](docs/permissions.md) must allow both. From the repository root, with `.env`
loaded as in "Retrieval evaluation":

```bash
python -m ai_service.training.generate_questions --course CS-OS-2026
python -m ai_service.training.build_training_set --course CS-OS-2026
```

`generate_questions` makes at most 20 LLM calls per run (`--max-calls`), five chunks per call,
with 20 seconds between calls; run it again to continue, for example the next day if it stopped
at the daily limit. `build_training_set` removes questions that match or are very similar to any
dev or test question (`--similarity-threshold`, default 0.9), prints how many it removed by each
rule, and writes `train.jsonl`, `validation.jsonl`, `manifest.json` and `leakage.md` to
`data/training/CS-OS-2026/<UTC time>/`. Read `leakage.md` before training.

Train with [notebooks/finetune_embeddings.ipynb](notebooks/finetune_embeddings.ipynb) on Colab
or Kaggle and put the downloaded model folder in `models/finetuned/` (about 1.1 GB). Then embed
the chunks with it, next to the base model's embeddings, and compare the two:

```bash
python -m ai_service.embed_chunks --course CS-OS-2026 --model models/finetuned/<name>
python -m eval.retrieval.compare_embeddings --fine-tuned-model models/finetuned/<name>
```

The comparison uses only the dev questions, in vector and hybrid_rerank modes, and writes
`eval/results/embeddings/<UTC time>/summary.md`. Re-indexing a lecture deletes its fine-tuned
embeddings; run `embed_chunks` again afterwards.

## Answer evaluation and the final test result

These commands send lecture excerpts to the LLM provider, so [docs/permissions.md](docs/permissions.md)
must allow it. Set `LLM_API_KEY`, `LLM_MODEL` and `JUDGE_MODEL` (`openai/gpt-oss-20b` in
`.env.example`) in `.env`, then, from the repository root with `.env` loaded as in "Retrieval
evaluation":

```bash
python -m eval.answers.run
```

It answers the dev questions exactly as the app would (without saving them as student answers)
and writes search, refusal, cost and latency results to `eval/results/answers/<UTC time>/`. The
first time, it also writes `eval/data/labels/dev-answers.csv`: up to 50 answered dev questions for
you to label by hand, as described in [eval/data/labels/README.md](eval/data/labels/README.md).
Label every row before you look at any judge score, then check the judge against your labels:

```bash
python -m eval.answers.validate_judge
```

It writes agreement and Cohen's kappa per criterion, and every disagreement, to
`eval/results/judge/<UTC time>/summary.md`. When the configuration chosen on the dev set is in the
code, run the test set once:

```bash
python -m eval.final --judge-validation eval/results/judge/<UTC time>
```

It writes `eval/results/final/<UTC time>/summary.md`, marked as the final test result: search
metrics, refusal rates, answer quality from the validated judge, average cost per question and
average latency. All three commands pause 20 seconds between LLM calls and make at most 100 calls
per model per run (`--seconds-between-calls`, `--max-llm-calls`). Every reply is kept in
`eval/cache/` (never committed), so when a run stops at a daily limit, the same command continues
where it stopped.

## Checks

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt
docker compose up -d postgres
pytest
ruff check .
ruff format --check .
cd web && npm run lint && npm test && npm run build
```

## More

- [DECISIONS.md](DECISIONS.md): what was decided and why
- [docs/walkthrough.md](docs/walkthrough.md): how data moves through the system
- [docs/permissions.md](docs/permissions.md): which recordings may be used, and how
