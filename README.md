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

## Setup (Windows, PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install
pytest
python -m experiments.check_data
```
