# LectureRecall

Search a course's recorded lectures and ask questions in English, Hindi or Hinglish. Every answer
cites the lecture moment it came from, and clicking a citation plays the video from that point.
Transcription, retrieval and answers are each measured with their own evaluation.

**Status:** Phase 1B. Teachers' recordings can be imported and played by course members, with
jumps to any moment (`/lectures/12?t=872`). No transcription or AI yet.

## Quick start

Needs Docker Desktop, Node.js 22, ffmpeg (for `ffprobe`) and Python 3.11+ with
[uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
cp web/.env.example web/.env.local
openssl rand -hex 32
```

Put the generated value in `INTERNAL_API_TOKEN` in both `.env` and `web/.env.local`. Generate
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
