# api/

FastAPI backend for the labelling loop: **seed → retrain → queue → label → retrain**.
It reuses `al_core` (same model and strategies as the offline experiment).

| file             | what                                                             |
|------------------|------------------------------------------------------------------|
| `models.py`      | 8 tables: users, projects, project_members, clips, labels, rounds, metrics, queue_items |
| `migrations/`    | Alembic: `0001` schema, `0002` sign-in id, members, row-level security |
| `db.py`          | engine, sessions, `upgrade()`; reads `DATABASE_URL`              |
| `service.py`     | import, retrain + requery, claim, label, metrics                 |
| `main.py`        | HTTP endpoints, role checks, Postgres row-level security context |
| `auth.py`        | verifies Supabase access tokens; mints local dev tokens          |
| `storage.py`     | private clips: local folder or S3/Cloudflare R2, signed URLs     |
| `upload_clips.py`| uploads a folder of clips and links them to a project's clips    |

## Database

`DATABASE_URL` picks the database. Unset, it uses SQLite at `data/activelabel.db` (nothing to
install). For Postgres (Supabase, Neon), set it to the connection string the provider gives you;
`postgres://` URLs are switched to the psycopg 3 driver automatically. Tables are created by the
migrations when the server starts, or by hand:

```bash
python -c "from api.db import upgrade; upgrade()"
```

## Sign-in and roles

The browser signs in with Supabase Auth (email magic link or GitHub) and sends the access token
as `Authorization: Bearer <token>`. The API verifies it and maps it to a user row.

| role      | can                                                                 |
|-----------|---------------------------------------------------------------------|
| admin     | everything: create projects, run rounds, invite members, set roles  |
| annotator | in their projects: take clips from the queue, label, play clips     |
| guest     | in their projects: view settings and results                        |

New sign-ups are guests. Emails in `ADMIN_EMAILS` become admin on first sign-in. An admin invites
someone to a project by email (`POST /projects/{id}/members`), optionally setting their role; the
invite links to their account when they first sign in. A project you are not a member of answers
404, the same as one that does not exist.

**Row-level security (Postgres).** Migration `0002` creates a restricted `activelabel_api` role
and policies on every project table. The API switches to that role and sets the signed-in user's
id for each transaction, so the database itself hides other projects' rows even if an API check
were missed. On SQLite the API checks apply on their own. Tested on PostgreSQL 17.7 (the version
Supabase runs): run the Postgres tests against a throwaway database (they wipe it first):

```bash
TEST_DATABASE_URL=postgresql://postgres@127.0.0.1:55432/postgres pytest -k postgres
```

## Clips

`python -m api.upload_clips --project 1 --dir clips/` uploads files named after clip keys
(`15Wu4U2VPLw[1].mp4`). `GET /projects/{id}/clips/{clip_id}/media` returns a URL that works for
`CLIP_URL_TTL` seconds (10 minutes by default), or `placeholder: true` with a reason when there is
no file. Locally the API serves the files itself with HMAC-signed links; with
`STORAGE_BACKEND=s3` the links are presigned Cloudflare R2 / S3 URLs.

## Run locally

```bash
export AUTH_JWT_SECRET=any-long-random-string ADMIN_EMAILS=you@example.com
uvicorn api.main:app --port 8000
```

```bash
TOKEN=$(python -m api.auth you@example.com)   # a dev token shaped like Supabase's
curl http://127.0.0.1:8000/me -H "Authorization: Bearer $TOKEN"
```

Interactive docs: http://127.0.0.1:8000/docs (use the Authorize button with a token).

## Connect the free services (you create these accounts)

1. **Supabase** (free): create a project. From Project settings, copy the database connection
   string into `DATABASE_URL`, the project URL into `SUPABASE_URL`, and the JWT secret into
   `AUTH_JWT_SECRET`. In Authentication, enable Email (magic link) and, if wanted, GitHub.
2. **Cloudflare R2** (free tier): create a bucket and an API token with read/write on it; set
   `STORAGE_BACKEND=s3`, `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`.
3. Start the API once; the migrations create the tables, the role and the policies.

## Endpoints

| method | path                              | what                                            |
|--------|-----------------------------------|-------------------------------------------------|
| POST   | `/projects`                       | import a features table; labels a 1% seed set   |
| GET    | `/projects`, `/projects/{id}`     | project settings and clip/label counts          |
| POST   | `/projects/{id}/rounds`           | retrain, score on the test set, queue next batch |
| GET    | `/projects/{id}/queue?n=`         | claim the next n clips (yours come back first)  |
| POST   | `/projects/{id}/labels`           | record a label (422 with valid values if wrong) |
| GET    | `/projects/{id}/metrics`          | one row per round: macro-F1, accuracy, recall   |
| POST   | `/projects/{id}/members`          | admin: give someone access (and a role)         |
| GET    | `/projects/{id}/clips/{cid}/media`| short-lived clip URL, or a placeholder          |
| GET    | `/me`; `/users`; PATCH `/users/{id}` | who am I; admin: list users, change a role   |
| GET    | `/strategies`, `/health`          | strategy names; liveness                        |

**No double handouts.** A claim is a conditional `UPDATE … WHERE status = 'queued'`, so two
annotators asking at the same moment never get the same clip (tested with 8 threads).
**No repeats.** A labelled clip is excluded when the queue is built and again when it is handed out.
