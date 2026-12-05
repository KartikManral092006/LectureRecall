# LectureRecall

Search a course's recorded lectures and ask questions in English, Hindi or Hinglish. Every answer
cites the lecture moment it came from, and clicking a citation plays the video from that point.
Transcription, retrieval and answers are each measured with their own evaluation.

**Status:** Phase 0, project skeleton. Nothing is searchable yet.

## Quick start

Needs Docker Desktop, Node.js 22 and Python 3.11+ with [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
cp web/.env.example web/.env.local
openssl rand -hex 32
```

Put the generated value in `INTERNAL_API_TOKEN` in both `.env` and `web/.env.local`.

```bash
docker compose up --build -d
cd web
npm install
npm run migrate
npm run dev
```

Open http://localhost:3000.

## Checks

```bash
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt
pytest
ruff check .
ruff format --check .
cd web && npm run lint && npm test && npm run build
```

## More

- [DECISIONS.md](DECISIONS.md): what was decided and why
- [docs/walkthrough.md](docs/walkthrough.md): how data moves through the system
- [docs/permissions.md](docs/permissions.md): which recordings may be used, and how
