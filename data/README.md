# data/

Nothing in this folder is committed except this file. No dataset needs an access form.

## Option 1: synthetic (default, no download)

`al_core.data.make_synthetic_pool()` builds an imbalanced 4-class pool that looks like
per-clip feature vectors. Every phase can run on it, so nothing waits on data.

## Option 2: CMU-MOSEI (free download, no application)

Its precomputed per-clip features (facial, audio and text) are public.
Phase 1 adds a script that exports them to `data/mosei_features.parquet`.

## Format any features table must follow

One row per clip:

| column      | meaning                                |
|-------------|----------------------------------------|
| `clip_id`   | unique string id                       |
| `label`     | class (int or string)                  |
| `split`     | optional: `train` / `valid` / `test`   |
| `f_0 … f_n` | numeric feature columns (prefix `f_`)  |

Check a file loads:

```bash
python -m experiments.check_data data/mosei_features.parquet
```
