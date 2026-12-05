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
