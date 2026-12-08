# Deploying to Azure

How LectureRecall runs for the pilot (DECISIONS 093). Nothing here is needed for local use.

| part | where it runs | why there |
|------|---------------|-----------|
| web app | Azure Container Apps, public https address | the only part students reach |
| ai_api | Azure Container Apps, internal address only | needs 2.5 GiB for the search models; only the web app can call it |
| PostgreSQL with pgvector | Neon free plan, Singapore | free, and next to Azure's Malaysia West region |
| lecture videos, search models | Azure Files shares; videos read and write by the web app (uploads, DECISIONS 098), models read-only by ai_api | the apps use them as ordinary folders |
| worker | Azure Container Apps job `lecturerecall-worker`, started by the web app after an upload or a Generate (DECISIONS 101); it exits when nothing is left to do | it never serves HTTP and is paid only while it runs |

Both apps scale to zero when nobody uses them, so the subscription pays only while they run.

## What you need

- An Azure for Students subscription, and the Azure CLI signed in to it (`az login`). The
  subscription allows only some regions; this guide uses `malaysiawest`.
- A Neon project with PostgreSQL 17 in the AWS Asia Pacific (Singapore) region.
- Docker Desktop and about 8 GB of free disk for building the two images.
- The Google OAuth client from the [quick start](../README.md#quick-start).
- The search models in `models/huggingface`. They are downloaded the first time ai_api starts
  locally.

Commands run from the repository root unless they start with `cd web`.

## 1. Choose names

Registry and storage account names must be unique across Azure, so they get a random suffix.
The names are saved in `deploy/azure/names.env` (git-ignored), so later sessions reuse them:

```bash
suffix=$(openssl rand -hex 3)
cat > deploy/azure/names.env <<EOF
RESOURCE_GROUP=lecturerecall
LOCATION=malaysiawest
REGISTRY_NAME=lecturerecall$suffix
STORAGE_ACCOUNT=lecturerecall$suffix
EOF
set -a; . deploy/azure/names.env; set +a
```

In every later terminal, load them again with `set -a; . deploy/azure/names.env; set +a`.

## 2. Create the registry, storage and environment

Once per subscription, allow the three services:

```bash
az provider register -n Microsoft.App --wait
az provider register -n Microsoft.ContainerRegistry --wait
az provider register -n Microsoft.Storage --wait
```

Then create the resource group and everything in `deploy/azure/foundation.bicep`:

```bash
az group create --name "$RESOURCE_GROUP" --location "$LOCATION"
az deployment group create --resource-group "$RESOURCE_GROUP" \
  --template-file deploy/azure/foundation.bicep \
  --parameters registryName="$REGISTRY_NAME" storageAccountName="$STORAGE_ACCOUNT" \
  --query properties.outputs
```

The output shows `webAddress` and `googleRedirectUri`. In the Google Cloud console, add
`googleRedirectUri` to your OAuth client's authorized redirect URIs. To let students sign in,
publish the OAuth consent screen (set it to "In production"). While it is in testing, only the
test users you list can sign in.

## 3. Prepare the database

In the Neon dashboard, copy the connection string for a direct connection (not the pooled one).
You need it in three forms. Keep everything up to `?` and replace the rest:

| used by | ends with |
|---------|-----------|
| web app and `npm run` scripts | `?sslmode=verify-full` |
| ai_api on Azure | `?sslmode=verify-full&sslrootcert=/etc/ssl/certs/ca-certificates.crt` |
| worker on your Mac | `?sslmode=verify-full&sslrootcert=/etc/ssl/cert.pem` |

`verify-full` checks that the server really is Neon. The Python forms name the certificate file
because psycopg's own OpenSSL looks for certificates in a folder that does not exist.

Create the tables, the course and its members. `read -rs` waits for you to paste the connection
string and press Enter; it keeps the string out of your shell history and off the screen:

```bash
cd web
read -rs NEON_WEB_URL && export NEON_WEB_URL
DATABASE_URL="$NEON_WEB_URL" npm run migrate
DATABASE_URL="$NEON_WEB_URL" npm run create-course -- --code CS-OS-2026 --title "Operating Systems"
DATABASE_URL="$NEON_WEB_URL" npm run add-member -- --course CS-OS-2026 --email you@example.com --role teacher
```

A `DATABASE_URL` set in the shell wins over the one in `web/.env.local`.

## 4. Upload the search models

```bash
for model in models--intfloat--multilingual-e5-base models--cross-encoder--mmarco-mMiniLMv2-L12-H384-v1; do
  for part in refs snapshots; do
    az storage file upload-batch --account-name "$STORAGE_ACCOUNT" --destination models \
      --source models --pattern "huggingface/hub/$model/$part/*"
  done
done
```

If the upload stops with `ImportError: No module named expat`, the Python that Homebrew's Azure
CLI uses expects a newer `/usr/lib/libexpat` than your macOS has. Run the same command through
that Python with Homebrew's own expat (adjust the version folders to what is installed):

```bash
DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib \
PYTHONPATH=/opt/homebrew/Caskroom/azure-cli/2.94.0/libexec/lib/python3.14/site-packages \
/opt/homebrew/opt/python@3.14/bin/python3.14 -sm azure.cli storage file upload-batch ...
```

This uploads about 1.6 GB. The local cache stores each file once in `blobs/` and links to it from
`snapshots/`; the upload follows those links, so the share holds real files and `blobs/` is not
needed. ai_api runs with `HF_HUB_OFFLINE=1`, so it never downloads anything.

## 5. Build and push the images

Azure runs `linux/amd64`, so the images are built for it even on an Apple silicon Mac. They are
built locally because building in the registry (`az acr build`) is not offered in `malaysiawest`. The tag is
the commit, so each deploy names exactly what it runs. Commit first, or the tag will not match
the code.

```bash
az acr login --name "$REGISTRY_NAME"
tag=$(git rev-parse --short HEAD)
docker buildx build --platform linux/amd64 --push \
  -t "$REGISTRY_NAME.azurecr.io/lecturerecall-ai:$tag" ai_service
docker buildx build --platform linux/amd64 --push \
  -t "$REGISTRY_NAME.azurecr.io/lecturerecall-web:$tag" web
echo "$tag"
```

The first build takes a while: the AI image is about 2.8 GB. Afterwards, free the space with
`docker image rm "$REGISTRY_NAME.azurecr.io/lecturerecall-ai:$tag"`.

## 6. Deploy the apps

```bash
cp deploy/azure/apps.parameters.example.json deploy/azure/apps.parameters.json
```

Fill in `deploy/azure/apps.parameters.json` (git-ignored; never commit it):

- `registryName`: `$REGISTRY_NAME`; `imageTag`: the tag printed in step 5.
- `webDatabaseUrl` and `aiDatabaseUrl`: the first two forms from step 3.
- `internalApiToken` and `betterAuthSecret`: new values from `openssl rand -hex 32`, not the
  local ones.
- `googleClientId`, `googleClientSecret`: from the Google Cloud console.
- `llmApiKey`: the Groq key, or `""` for search results only (DECISIONS 063).
- `privacyContactEmail`: optional, shown on the privacy page.
- `adminEmails`: comma-separated emails that may create courses in the website (yours).
- `asrModel`: the faster-whisper model the worker job uses (`small` unless the transcription
  evaluation chose another); it must be in the models share (step 7).
- The model names, prices and limits are the same as in `.env.example`.

Then:

```bash
az deployment group create --resource-group "$RESOURCE_GROUP" \
  --template-file deploy/azure/apps.bicep \
  --parameters @deploy/azure/apps.parameters.json \
  --query properties.outputs.webAddress.value
```

Open the printed address on your phone and sign in. Run the same command after every change: a
new image tag or a new setting makes a new revision; unchanged settings change nothing.

## 7. Add lectures

Teachers upload lectures on the course page. When an upload finishes, the web app adds a message
to the storage queue `lecture-processing`. The queue is checked every 30 seconds and then starts
the worker job, which extracts the audio, transcribes and indexes the lecture, empties the queue and exits;
the lecture then shows as "Searchable". Pressing Generate on a review page starts it the same
way. Nothing needs to run on your Mac. The deploy creates the queue and the two queue tokens; it
needs no identity or role (DECISIONS 102).

The job needs the speech model in the models share, next to the search models of step 4:

```bash
for part in refs snapshots; do
  az storage file upload-batch --account-name "$STORAGE_ACCOUNT" --destination models \
    --source models --pattern "huggingface/hub/models--Systran--faster-whisper-small/$part/*"
done
```

To start the job by hand (for example for lectures imported from your Mac, or after a failed
run), and to follow it:

```bash
az containerapp job start --resource-group "$RESOURCE_GROUP" --name lecturerecall-worker
az containerapp job execution list --resource-group "$RESOURCE_GROUP" --name lecturerecall-worker -o table
az containerapp job logs show --resource-group "$RESOURCE_GROUP" --name lecturerecall-worker --container worker
```

### Importing from your Mac instead

Lectures can still be imported on your Mac into the Neon database and processed by the worker on
your Mac; their videos are then uploaded to the share:

```bash
cd web
read -rs NEON_WEB_URL && export NEON_WEB_URL
DATABASE_URL="$NEON_WEB_URL" npm run import-lecture -- --course CS-OS-2026 --number 1 --title "Processes" --file ~/Videos/os-01.mp4
```

In another terminal, from the repository root, run the worker against Neon until the lecture
shows as searchable, then stop it with Ctrl+C:

```bash
source .venv/bin/activate
set -a; . ./.env; set +a
export HF_HOME=models/huggingface
read -rs NEON_WORKER_URL
DATABASE_URL="$NEON_WORKER_URL" python -m ai_service.worker
```

If the worker stops with `failed to resolve host '...neon.tech'`, your network's DNS server
refuses Neon's names (some home routers do). Start it like this instead:

```bash
DATABASE_DNS_SERVER=1.1.1.1 DATABASE_URL="$NEON_WORKER_URL" python -m ai_service.worker
```

The worker then looks up the database host with that server and connects to the address it
returns, still checking Neon's certificate against the host name (DECISIONS 099). Keep the
setting on this command line, not in `.env`: a public DNS server cannot look up `localhost` for
the local database. Other commands are not affected; changing the Mac's DNS server in System
Settings fixes them all.

Stop the worker when it has nothing to do: while it runs it checks for jobs every 5 seconds,
which keeps the Neon database awake and uses its monthly compute hours. Long lectures can still be
transcribed in a GPU notebook and imported with `python -m ai_service.import_transcript`, with the
same `DATABASE_URL`.

Upload the videos (audio and transcripts stay on your Mac; the web app only streams videos):

```bash
set -a; . deploy/azure/names.env; set +a
az storage file upload-batch --account-name "$STORAGE_ACCOUNT" --destination lectures \
  --source storage --pattern "courses/*/lecture-*/video.mp4"
```

Notes and quizzes: when a teacher presses Generate on the review page, the jobs wait in Neon
until you run the worker with `LLM_API_KEY` set in `.env`.

### Lectures uploaded in the website

Teachers can upload lectures on the course page instead (DECISIONS 098). Their videos land in the
share, not on your Mac, so download them before running the worker. From `web/`, with
`NEON_WEB_URL` read as above and the names loaded:

```bash
DATABASE_URL="$NEON_WEB_URL" npm run --silent list-missing-videos | while read -r video_path; do
  mkdir -p "../storage/$(dirname "$video_path")"
  az storage file download --account-name "$STORAGE_ACCOUNT" --share-name lectures \
    --path "$video_path" --dest "../storage/$video_path" --only-show-errors
done
```

Then run the worker as above. It needs only the video; the audio and transcripts stay on your
Mac.

### Updating from read-only video storage

Deployments made before DECISIONS 098 mounted the video share read-only, and Azure cannot change
that in place. Run step 2's `foundation.bicep` command again: it adds a writable environment
storage `lecturevideos` for the same share, and the videos stay where they are. Add `adminEmails`
to `apps.parameters.json`, then run step 6 again with the new image. The old read-only entry is
unused afterwards; remove it with
`az containerapp env storage remove --resource-group "$RESOURCE_GROUP" --name lecturerecall --storage-name lectures`.

## Checking it

```bash
az containerapp logs show --resource-group "$RESOURCE_GROUP" --name lecturerecall-ai --follow
az containerapp logs show --resource-group "$RESOURCE_GROUP" --name lecturerecall --follow
az containerapp revision list --resource-group "$RESOURCE_GROUP" --name lecturerecall-ai -o table
```

The first search or question after an idle spell waits for ai_api to start: Azure pulls the
image again and ai_api loads its models before it accepts requests. On 2026-12-07 this took about
52 seconds from scheduling to the answer, so the web app waits up to 90 seconds for both search
(`AI_API_TIMEOUT_MS` in `web/lib/search.js`) and answers (`ANSWER_TIMEOUT_MS` in
`web/lib/answers.js`), DECISIONS 095. Keeping one ai_api replica running removes the wait but
costs about $39 a month at the idle rate, before the free grant.

## Cost

Prices from Azure's retail price list for `malaysiawest`, read on 2026-12-07:

| item | price | for the pilot |
|------|-------|---------------|
| Container Apps, beyond the free grant | $0.000028 per vCPU-second, $0.000004 per GiB-second | free for about 28 hours a month with both apps running; then about $0.16 an hour for ai_api and $0.06 an hour for the web app |
| Container Registry, Basic | $0.1666 a day | about $5 a month |
| Azure Files | $0.06 per GB a month | under $1 for the models and 10 GB of video |

The free grant is 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests a month per
subscription. Everything is paid from the student credit; when the credit runs out the
subscription is disabled, not billed. Set a budget alert in Cost Management.

## Removing everything

```bash
az group delete --name "$RESOURCE_GROUP"
```

This deletes the apps, the registry and the shares (with the uploaded videos). The Neon project is
deleted from the Neon dashboard.
