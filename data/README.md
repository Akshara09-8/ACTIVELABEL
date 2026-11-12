# data/

Nothing in this folder is committed except this file. No dataset needs an access form.

## Option 1: synthetic (default, no download)

`al_core.data.make_synthetic_pool()` builds an imbalanced 4-class pool that looks like
per-clip feature vectors. Every phase can run on it, so nothing waits on data.

## Option 2: CMU-MOSEI (free download, no application)

Its precomputed features are public. The official CMU server is often offline; an unofficial
Hugging Face mirror (`reeha-parkar/cmu-mosei-comp-seq`, CC BY-SA 4.0) has the same `.csd` files.
Three are used (about 3.2 GB):

| file                              | size     | what                                   |
|-----------------------------------|----------|----------------------------------------|
| `CMU_MOSEI_Labels.csd`            | 23 MB    | sentiment score per labelled clip      |
| `CMU_MOSEI_VisualFacet42.csd`     | 1.66 GB  | facial expression features per frame   |
| `CMU_MOSEI_TimestampedWordVectors.csd` | 1.55 GB | GloVe vector per spoken word       |

Put them in `data/mosei/`, then export one row per clip (averaging the frames inside each clip,
splitting 70/10/20 by video so no video is in both train and test):

```bash
python -m experiments.export_mosei --labels data/mosei/CMU_MOSEI_Labels.csd --features data/mosei/CMU_MOSEI_VisualFacet42.csd data/mosei/CMU_MOSEI_TimestampedWordVectors.csd --out data/mosei_facial_text_features.parquet
```

`experiments/run_mosei_all.sh` exports the facial, text and facial + text tables and runs every
experiment on them.

Sentiment (-3 to 3) becomes 3 classes: 0 negative (< 0), 1 neutral (= 0), 2 positive (> 0).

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
python -m experiments.check_data data/mosei_facial_text_features.parquet
```
