# ActiveLabel

**If an expert can only label 5% of the clips, which 5% should they label?**

ActiveLabel compares ways of choosing which clips to send to a human labeller: at random, the
clips the model is least sure about (uncertainty), clips that cover the data (diversity), or a
mix of both. It measures model quality against the number of labels, then turns the winning
idea into a working labelling app.

## The finding

<!-- results:headline -->
**With facial + text features, label the clips the model is least sure about.** At a 5% budget (928 of 18,556 clips), uncertainty sampling reaches macro-F1 0.504 against 0.471 for random, better in 5 of 5 seeds; random picking needs 1,856 labels (10% of the pool) to reach the same.
<!-- /results:headline -->

**It depends on the features.** With facial features alone, no strategy beats random: the model's
uncertainty is mostly noise. Text carries most of the sentiment signal, and once the model is good
enough, its doubts point at the clips worth labelling. On clean synthetic clusters, diversity
(core-set) wins instead.

![Learning curves on CMU-MOSEI, facial + text features](docs/figures/learning_curve_mosei_facial_text.png)

<!-- results:table -->
| strategy | MOSEI facial + text (928 labels) | MOSEI text (935 labels) | MOSEI facial (928 labels) | Synthetic (80 labels) |
|---|---|---|---|---|
| Random | 0.471 | 0.468 | 0.380 | 0.518 |
| Uncertainty: least confidence | **0.504 (+0.033, 5/5)** | **0.502 (+0.034, 5/5)** | 0.375 (-0.006, 2/5) | 0.508 (-0.010, 3/5) |
| Uncertainty: margin | **0.495 (+0.023, 5/5)** | **0.491 (+0.024, 5/5)** | 0.372 (-0.008, 2/5) | 0.527 (+0.010, 3/5) |
| Uncertainty: entropy | **0.511 (+0.040, 5/5)** | **0.506 (+0.038, 5/5)** | 0.374 (-0.006, 2/5) | 0.515 (-0.002, 3/5) |
| Diversity: k-means | 0.465 (-0.007, 1/5) | 0.466 (-0.002, 1/5) | 0.364 (-0.016, 1/5) | 0.504 (-0.013, 2/5) |
| Diversity: core-set | 0.465 (-0.006, 2/5) | 0.465 (-0.003, 2/5) | 0.369 (-0.011, 1/5) | **0.573 (+0.055, 5/5)** |
| Hybrid: uncertain, then spread out | **0.503 (+0.031, 5/5)** | **0.499 (+0.031, 5/5)** | 0.378 (-0.002, 2/5) | 0.533 (+0.015, 4/5) |
| *All labels (ceiling)* | *0.572* | *0.558* | *0.406* | *0.654* |

Macro-F1 at 5% of the pool, mean of 5 seeds. In brackets: the mean difference from random (paired by seed) and the number of seeds where the strategy beat random. **Bold**: better than random in every seed. Source: `results/al_*.csv`, `results/baseline_*.json`.
<!-- /results:table -->

The headline variants (least confidence, k-means) were chosen before any run, and every other
variant is reported too. The feature sets were not fixed in advance: text features were added
after the facial-only run showed no strategy beating random, and the hybrid came later too. The full method, every plot and the limits are in
the [report](docs/report.md).

## The app

A labelling loop that runs the same code: annotators label one clip at a time with the keyboard,
finishing a batch retrains the model and queues the next uncertain clips, and the dashboard draws
the learning curve. Sign-in, roles (admin, annotator, guest) and project privacy are enforced by
the API and by row-level security in Postgres.

| Label | Dashboard |
|---|---|
| ![Labelling page](docs/screenshots/label.png) | ![Dashboard](docs/screenshots/dashboard.png) |
| **Sign in** | **Settings** |
| ![Sign-in page](docs/screenshots/login.png) | ![Settings page](docs/screenshots/settings.png) |

A [two-minute walkthrough video](docs/media/walkthrough.webm) shows the whole flow. (Demo data
is synthetic; its earlier rounds were labelled by a simulated expert. There are no clip videos
yet, so annotators see a placeholder where the clip would play.) The app runs locally and is
ready to deploy for free ([DEPLOY.md](DEPLOY.md)); it is not live yet.

![Architecture](docs/figures/architecture.svg)

## Reproduce

```bash
python -m experiments.reproduce --download
```

That downloads the public CMU-MOSEI features (about 3.2 GB, no access form), exports one row per
clip, runs every baseline and sweep (7 strategies × 5 seeds × budgets of 1–10%), redraws the
plots and rewrites the tables above from `results/*.csv`. On 7 Dec 2026 the whole path ran end to
end from the raw MOSEI files and reproduced every committed result exactly (all 8 result CSVs and
4 baselines, zero difference). It took about 4.5 hours on a busy laptop; expect 45–90 minutes on
an idle one. Without `--download` the MOSEI part is skipped, which leaves the synthetic
experiment only (about a minute, also checked in a fresh clone).

## Run it locally

```bash
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```

Then start the API and the web app: see [api/README.md](api/README.md) and
[web/README.md](web/README.md). To put it online for $0 (Cloudflare Pages, Render, Supabase,
Cloudflare R2), follow [DEPLOY.md](DEPLOY.md).

## What is where

| folder         | what                                                                     |
|----------------|--------------------------------------------------------------------------|
| `al_core/`     | shared Python package: data loading, the model, 7 strategies, the loop   |
| `experiments/` | export, baseline, sweep, plots, tables, `reproduce`                      |
| `results/`     | every number in this README and the report (CSV and JSON)                |
| `api/`         | FastAPI backend: database, migrations, sign-in, roles, clip storage      |
| `web/`         | React app: 4 pages, Playwright tests, Lighthouse and video scripts       |
| `docs/`        | report, figures, screenshots, walkthrough video                          |

## Tests

* **Python:** strategies, the simulation (no test-set leakage, same seed gives the same curve),
  the MOSEI export, the API loop, two annotators never getting the same clip, roles, expiring
  clip links, Postgres row-level security, a secret scan, README links and spelling, and the
  tables above matching `results/`.
* **Browser:** 10 Playwright tests: sign in → label 5 clips → new dashboard point; keyboard
  labelling; the chart matching the API; WCAG 2 AA on every page; a 375 px phone layout; loading
  and empty states; sign-out across tabs; the "waking up" message; the 404 page.
* **Performance:** Lighthouse on the dashboard scores 83 on mobile and 100 on desktop (7 Dec 2026).

## Data and licence

Code: MIT (see [LICENSE](LICENSE)). CMU-MOSEI belongs to Carnegie Mellon University and its
authors; this repo contains none of it. Its features come from an unofficial Hugging Face mirror
(`reeha-parkar/cmu-mosei-comp-seq`) because the official server is often offline.
