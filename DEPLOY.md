# Deploying the demo for $0

Everything is ready in the repo; these steps need your own accounts, so only you can do them.
About 30 minutes. Never paste a key into a file in this repo: each one goes into the host's
settings page.

| part      | host                       | free plan limits that matter                         |
|-----------|----------------------------|------------------------------------------------------|
| web app   | Cloudflare Pages           | unlimited static requests                            |
| API       | Render web service (free)  | sleeps after 15 min idle; ~1 min cold start          |
| database  | Supabase (free)            | 500 MB; pauses after 1 week idle                     |
| sign-in   | Supabase Auth              | magic-link emails are rate-limited on the free plan  |
| clips     | Cloudflare R2              | 10 GB; no egress fees                                |

## 1. Supabase (database + sign-in)

1. Create a project at supabase.com (pick a region near you; note the database password).
2. **Authentication → Providers**: Email is on by default (magic link). Optionally enable GitHub.
3. **Authentication → URL configuration**: set the Site URL to your Pages URL (step 4) and add
   `<pages-url>/label` to the redirect URLs.
4. Copy, for later: the **connection string** (Project settings → Database; use the session
   pooler URI), the **project URL** and **anon key** (Project settings → API) and the
   **JWT secret** (Project settings → API → JWT settings).

## 2. Cloudflare R2 (clips, optional)

Create a bucket `activelabel-clips` and an API token with Object Read & Write on it. Copy the
account's S3 endpoint, the access key id and the secret.

## 3. Render (API)

1. Push this repo to GitHub.
2. In Render: **New → Blueprint** and pick the repo. `render.yaml` creates `activelabel-api`.
3. Fill in the values Render asks for: `DATABASE_URL`, `SUPABASE_URL`, `AUTH_JWT_SECRET`,
   `ADMIN_EMAILS` (your email), `CORS_ORIGINS` (your Pages URL) and the `S3_*` values.
   No R2 yet? Set `STORAGE_BACKEND=local` and `MEDIA_SECRET` to a long random string.
4. Deploy. The first start runs the database migrations (tables, the restricted role and the
   row-level security policies). Check `https://<api>.onrender.com/health`.

## 4. Cloudflare Pages (web app)

1. **Workers & Pages → Create → Pages → Connect to Git**, pick the repo.
2. Root directory `web`, build command `npm run build`, output directory `dist`.
3. Environment variables: `VITE_API_URL` (the Render URL), `VITE_SUPABASE_URL`,
   `VITE_SUPABASE_ANON_KEY`. The anon key is public by design; never use the service-role key.
4. Deploy. `public/_redirects` sends every path to the app, and unknown paths get the 404 page.

## 5. Put a project in the database

From your laptop, with the MOSEI table exported (see `data/README.md`):

```bash
DATABASE_URL="<supabase connection string>" python -m api.seed_demo --admin you@example.com --no-demo-users --features data/mosei_facial_text_features.parquet --batch-size 20
```

This creates "MOSEI sentiment pilot" (3,000-clip pool) with you as admin, runs the first round,
and also a small "Fresh project". Sign in at the Pages URL with that email, then invite
annotators from **Settings**.

## 6. Keep it awake, and warm it up before a demo

* In GitHub: **Settings → Secrets and variables → Actions → Variables**, add `API_URL` with the
  Render URL. `.github/workflows/keepalive.yml` then pings `/health/db` every 14 minutes during
  the day, which keeps Render awake and stops Supabase pausing.
* **Before a demo**, open the Pages URL 2 minutes early (or run
  `curl https://<api>.onrender.com/health`). If the API is asleep, the app shows
  "Waking up the server…" until it answers.

## 7. Check the deployed site

The Phase 5 browser tests can run against a deployed **staging** copy that uses the dev
sign-in (the tests sign in without email):

1. Create a second Render service from the same blueprint with `AUTH_DEV_LOGIN=1`, no
   `AUTH_JWT_SECRET` and a separate throwaway database, then seed it with
   `python -m api.seed_demo`.
2. Create a Pages preview without the `VITE_SUPABASE_*` variables, pointing at that API.
3. Run, from `web/`:

```bash
E2E_BASE_URL=https://<staging>.pages.dev E2E_API_URL=https://<staging-api>.onrender.com npx playwright test
```

4. Delete the staging service afterwards. Never set `AUTH_DEV_LOGIN=1` on the real API: it
   lets anyone sign in as anyone.

## If something is wrong

| symptom                                  | likely cause                                            |
|------------------------------------------|---------------------------------------------------------|
| "Failed to fetch" in the browser          | `CORS_ORIGINS` on Render does not match the Pages URL   |
| 401 "invalid sign-in token"               | `AUTH_JWT_SECRET` is not the Supabase JWT secret        |
| magic link opens the wrong site           | Supabase Site URL / redirect URLs (step 1.3)            |
| first request takes a minute             | Render was asleep; set up step 6                        |
