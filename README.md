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
| `api/`         | FastAPI backend                                | 4     |
| `web/`         | React frontend                                 | 5     |

## Results so far

Phase 1 ceiling: logistic regression trained on all training labels, scored on the held-out test set.

| data                                   | clips (train / test) | macro-F1 | accuracy | majority-class macro-F1 |
|----------------------------------------|----------------------|----------|----------|-------------------------|
| Synthetic pool (4 classes)             | 1,600 / 400          | 0.654    | 0.730    | 0.152                   |
| CMU-MOSEI, facial features (3 classes) | 18,602 / 4,649       | 0.422    | 0.440    | 0.222                   |

On MOSEI the features beat the majority guess on macro-F1 (the main metric). Accuracy is below
the majority guess's 0.500 because balanced class weights trade majority-class hits for
recall on the rarer negative and neutral clips. Facial features alone are a weak signal for
spoken sentiment.

MOSEI export: 23,251 clips (8 skipped: no frames), 35 features, 83.5 s, 0.36 s per 100 clips.

### Phase 2: which 5% should the expert label?

**Finding.** On CMU-MOSEI facial features, no strategy reliably beats random picking. At a 5%
budget (930 of 18,602 clips), random reaches macro-F1 0.381, already 90% of the 0.422 you get
from labelling everything. Uncertainty sampling (least confidence) adds +0.004 on average and wins
in only 2 of 5 seeds; k-means diversity is worse by 0.010. On the cleaner synthetic data the
picture changes: core-set diversity beats random by +0.055 at 5% in all 5 seeds.

So the answer depends on the features. When classes form clear clusters (synthetic), covering the
feature space pays off. When the features only weakly separate the classes (facial expression vs
spoken sentiment), the model's uncertainty is mostly noise and random is hard to beat.

![Learning curves on CMU-MOSEI](docs/figures/learning_curve_mosei.png)

Macro-F1 at 5% of the pool, mean of 5 seeds (difference vs random is paired by seed):

| strategy                      | CMU-MOSEI (930 labels) | vs random      | synthetic (80 labels) | vs random       |
|-------------------------------|------------------------|----------------|-----------------------|-----------------|
| Random                        | 0.381                  | —              | 0.518                 | —               |
| Uncertainty: least confidence | 0.385                  | +0.004 (2/5)   | 0.508                 | −0.010 (3/5)    |
| Uncertainty: margin           | 0.388                  | +0.007 (3/5)   | 0.527                 | +0.010 (3/5)    |
| Uncertainty: entropy          | 0.380                  | −0.001 (2/5)   | 0.515                 | −0.002 (3/5)    |
| Diversity: k-means            | 0.371                  | −0.010 (2/5)   | 0.504                 | −0.013 (2/5)    |
| Diversity: core-set           | 0.370                  | −0.011 (1/5)   | **0.573**             | **+0.055 (5/5)**|

(n/5 = seeds where the strategy beat random.) Least confidence and k-means were picked as the
headline variants before running; margin and core-set are shown for completeness, not chosen
after the fact. Uncertainty does lift MOSEI *accuracy* (0.416 vs 0.405 at 5%) by finding more
positive clips, but that comes at the cost of neutral recall, so macro-F1 barely moves.

Full plots: [`docs/figures/learning_curve_mosei_all.png`](docs/figures/learning_curve_mosei_all.png),
[`docs/figures/learning_curve_synthetic_all.png`](docs/figures/learning_curve_synthetic_all.png).
Sweep time: 2.4 min for MOSEI (6 strategies × 5 seeds × 10 budgets), 0.5 min for synthetic.

Reproduce: `python -m experiments.run_al data/mosei_features.parquet`

**Limits.** Facial features only (35 dims), one linear model, 5 seeds. Text features would likely
raise the ceiling and could change the ranking; that is the obvious next experiment.

## Setup (Windows, PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install
pytest
python -m experiments.check_data
```
