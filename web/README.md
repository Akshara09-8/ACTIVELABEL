# web/

The four pages in scheme B (Midnight Focus, dark): **Sign in**, **Label**, **Dashboard** and
**Settings**. React 19 + Vite + Tailwind 4. The learning curve is a small hand-drawn SVG chart
(no chart library), which keeps the dashboard fast on phones.

| page        | who            | what                                                              |
|-------------|----------------|-------------------------------------------------------------------|
| `/login`    | everyone       | magic link or GitHub (Supabase), or a local dev sign-in           |
| `/label`    | annotators     | one clip at a time: keys 1–3 pick, Enter submits, S skips, flag   |
| `/dashboard`| everyone       | stat tiles, learning curve with a table view, labels per class    |
| `/settings` | admins edit    | strategy, budget, batch size, start a round, export CSV, invite   |

Finishing a batch retrains the model and queues the next one automatically, up to the budget.

## Run locally

Needs Node.js 20+ and the API (see `../api/README.md`).

```bash
npm install
```

```bash
# terminal 1, repo root: seed a demo database and start the API with dev sign-in
DATABASE_URL=sqlite:///data/demo.db python -m api.seed_demo --fresh
DATABASE_URL=sqlite:///data/demo.db AUTH_JWT_SECRET=any-long-random-string AUTH_DEV_LOGIN=1 ADMIN_EMAILS=admin@example.com uvicorn api.main:app --port 8000
```

```bash
# terminal 2, web/: VITE_API_URL points at the API
VITE_API_URL=http://127.0.0.1:8000 npm run dev
```

Sign in as `admin@example.com`, `annotator@example.com` or `guest@example.com` (any email works;
those three are set up by the seed). With `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` set
(see `.env.example`), the page uses Supabase magic links instead.

## Tests

```bash
npx playwright install chromium
npm run test:e2e          # starts a fresh seeded API on :8020 and the app on :5190
node e2e/lighthouse.mjs   # Lighthouse performance on the signed-in dashboard (production build)
```

The 10 end-to-end tests cover:

- **Main flow:** sign in → label 5 clips → finish the batch → a new dashboard point.
- **Keyboard:** 1–3, Enter and S.
- **Chart accuracy:** the chart and table match `/metrics`.
- **Accessibility:** axe WCAG 2 AA on every page.
- **Phone width:** no page scrolls sideways at 375 px.
- **Waiting states:** loading and empty states.
- **Guests:** they can't label.
- **Sign-out:** signing out in one tab signs out every tab.
- **Cold start:** a sleeping API shows a "waking up" message until it answers.
- **404:** unknown paths get a custom page.

Run them against a deployed staging copy with `E2E_BASE_URL` and `E2E_API_URL` (see `../DEPLOY.md`).
`node e2e/walkthrough.mjs` re-records `../docs/media/walkthrough.webm` and the README screenshots.

Lighthouse (20 Nov 2026): dashboard **85** on mobile (throttled), **100** on desktop.
