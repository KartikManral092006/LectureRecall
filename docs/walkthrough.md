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
