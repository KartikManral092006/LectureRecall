# LectureRecall

Search a course's recorded lectures and ask questions in English, Hindi or Hinglish. Every answer
cites the lecture moment it came from, and clicking a citation plays the video from that point.
Transcription, retrieval and answers are each measured with their own evaluation.

**Status:** Phase 3B. Imported lectures are transcribed with faster-whisper by a background
worker (or on a free GPU notebook and imported). The lecture page shows the transcript next to
the video: the line being spoken is highlighted, and clicking a line jumps there. Transcripts are
then split into chunks of about 45 seconds and indexed, and the course page has a search box with
four modes: keyword (BM25 on romanized text, so "ek saath" finds "एक साथ"), vector
(multilingual-e5-base), hybrid (both, fused with reciprocal rank fusion) and hybrid with a
cross-encoder reranker. Each result links to the lecture at that moment. Two evaluations are
built: one compares transcription models on hand-transcribed clips (Phase 2B), the other
compares the four search modes and three chunk sizes on real student questions (recall@1, @5,
@10 and MRR, by language, Phase 3B). Their results will appear here once they have run on real
data.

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
