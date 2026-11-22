# ActiveLabel

If an expert can only label 5% of the clips, which 5% should they label?
This project compares random, uncertainty-based and diversity-based sampling for
behaviour annotation and plots accuracy against the number of labelled clips.

No dataset requires an access form: development runs on a built-in synthetic pool,
and the real experiment uses CMU-MOSEI's public precomputed features (see `data/README.md`).

## Layout

| folder         | what                                           | phase |
|----------------|------------------------------------------------|-------|
| `al_core/`     | shared package: data loading, strategies, loop | 0–2   |
| `experiments/` | scripts that run the simulation and make plots | 1–2   |
| `api/`         | FastAPI backend, database, sign-in, clip storage (see `api/README.md`) | 3–4 |
| `web/`         | React frontend: 4 pages, Playwright tests (see `web/README.md`) | 5 |

## Results so far

### Headline: which 5% should the expert label?

**With facial + text features, label the clips the model is least sure about.** At a 5% budget
(928 of 18,556 clips), uncertainty sampling (least confidence) reaches macro-F1 0.504; random
picking needs 10% of the pool (1,856 labels) to reach 0.505. Uncertainty sampling halves the
labelling for the same quality, and beats random in all 5 seeds. Diversity sampling (k-means,
core-set) does not help: it is slightly worse than random.

**The answer depends on how informative the features are.** With facial features alone, no
strategy beats random. Text features carry most of the sentiment signal; once the model is
good enough for its uncertainty to mean something, uncertainty sampling pays off.

![Learning curves on CMU-MOSEI, facial + text](docs/figures/learning_curve_mosei_facial_text.png)

Macro-F1 at 5% of the pool, mean of 5 seeds; difference vs random is paired by seed, with the
number of seeds (of 5) where the strategy beat random:

| strategy                      | facial + text  | vs random        | text only | vs random        | facial only | vs random     | synthetic | vs random        |
|-------------------------------|----------------|------------------|-----------|------------------|-------------|---------------|-----------|------------------|
| Random                        | 0.471          | —                | 0.468     | —                | 0.380       | —             | 0.518     | —                |
| Uncertainty: least confidence | 0.504          | **+0.033 (5/5)** | 0.502     | **+0.034 (5/5)** | 0.375       | −0.006 (2/5)  | 0.508     | −0.010 (3/5)     |
| Uncertainty: margin           | 0.495          | +0.023 (5/5)     | 0.491     | +0.024 (5/5)     | 0.372       | −0.008 (2/5)  | 0.527     | +0.010 (3/5)     |
| Uncertainty: entropy          | 0.511          | +0.040 (5/5)     | 0.506     | +0.038 (5/5)     | 0.374       | −0.006 (2/5)  | 0.515     | −0.002 (3/5)     |
| Diversity: k-means            | 0.465          | −0.007 (1/5)     | 0.466     | −0.002 (1/5)     | 0.364       | −0.016 (1/5)  | 0.504     | −0.013 (2/5)     |
| Diversity: core-set           | 0.465          | −0.006 (2/5)     | 0.465     | −0.003 (2/5)     | 0.369       | −0.011 (1/5)  | **0.573** | **+0.055 (5/5)** |
| *All labels (ceiling)*        | *0.572*        |                  | *0.558*   |                  | *0.406*     |               | *0.654*   |                  |

Least confidence and k-means were fixed as the headline variants before any run; the others are
shown for completeness, not picked after seeing results. Uncertainty sampling also lifts
accuracy at 5% on facial + text (0.557 vs 0.505 for random). On the synthetic data, where
classes form clean clusters, core-set diversity is the only clear winner.

All plots (every variant): [facial + text](docs/figures/learning_curve_mosei_facial_text_all.png),
[text](docs/figures/learning_curve_mosei_text_all.png),
[facial](docs/figures/learning_curve_mosei_facial_all.png),
[synthetic](docs/figures/learning_curve_synthetic_all.png).

### Ceilings (Phase 1)

Logistic regression trained on every labelled clip in the pool, scored on the held-out test set
(3 classes for MOSEI: negative / neutral / positive).

| data                     | features | clips (pool / test) | macro-F1 | accuracy | majority-class macro-F1 |
|--------------------------|----------|---------------------|----------|----------|-------------------------|
| Synthetic (4 classes)    | 32       | 1,600 / 400         | 0.654    | 0.730    | 0.152                   |
| MOSEI facial (FACET 4.2) | 35       | 18,556 / 4,527      | 0.406    | 0.423    | 0.222                   |
| MOSEI text (GloVe)       | 300      | 18,691 / 4,568      | 0.558    | 0.583    | 0.222                   |
| MOSEI facial + text      | 335      | 18,556 / 4,527      | 0.572    | 0.594    | 0.222                   |

Export: 23,259 labelled clips; 176 have no usable facial frames and are left out of the facial
tables. Export takes 0.2–0.3 s per 100 clips. Sweep time on a laptop: 2.3 min (facial),
12.8 min (text), 15.3 min (facial + text), 0.5 min (synthetic).

Reproduce everything (after downloading the three `.csd` files, see `data/README.md`):

```bash
bash experiments/run_mosei_all.sh
```

**Limits.** One linear model, 5 seeds, budgets up to 10%. Splits are by video but are not the
official CMU-MOSEI folds. Word vectors are averaged per clip, which ignores word order.

### Web app (Phase 5)

Four pages in the dark Midnight Focus scheme: sign in, label (keys 1–3, Enter, S), dashboard
(learning curve + table, labels per class) and settings. Finishing a batch retrains and queues the
next one automatically. 8 Playwright tests pass, including the full flow, keyboard labelling,
the curve matching `/metrics`, WCAG 2 AA (axe), a 375 px layout and sign-out across tabs.
Lighthouse on the dashboard: 85 mobile, 100 desktop.

### Sign-in, roles and clips (Phase 4)

The API verifies Supabase sign-in tokens and checks roles on every call: admins run projects,
annotators label in their projects, guests only view results, and other projects are invisible
(404). On Postgres, row-level security enforces the same rule inside the database (tested on
PostgreSQL 17.7, including the full labelling loop with the policies switched on). Clips are
served through links that expire after 10 minutes (local folder or Cloudflare R2). Checked live:
a second account signs in as a guest, is invited as annotator, takes a clip and labels it.

### Backend (Phase 3)

The loop runs over HTTP: `POST /projects/{id}/rounds` retrains and queues the next batch,
`GET …/queue` hands clips to annotators, `POST …/labels` records answers, `GET …/metrics`
returns the learning curve. Tested end to end with curl on a 3,000-clip MOSEI pool: a round
(retrain + requery) takes 0.2–0.3 s; retraining on 1,000 labelled 335-dim vectors takes about
1 s in the test suite. SQLite locally; Postgres via `DATABASE_URL`. Details: `api/README.md`.

## Setup (Windows, PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install
pytest
python -m experiments.check_data
uvicorn api.main:app --port 8000   # backend, docs at /docs
```
