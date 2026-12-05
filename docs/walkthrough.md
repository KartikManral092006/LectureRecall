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
