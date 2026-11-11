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

## Setup (Windows, PowerShell)

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pre-commit install
pytest
python -m experiments.check_data
```
