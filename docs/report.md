# Spending labels wisely: active learning for behaviour annotation

*Akshara · November 2026*

## 1. Question

Labelling behaviour in video is slow and needs experts. If an expert can only label 5% of a pool
of clips, which 5% gives the best model? This report compares random picking with uncertainty
sampling, diversity sampling and a hybrid of the two, on a public multimodal sentiment dataset
and on synthetic data.

## 2. Data

**CMU-MOSEI** is about 23,000 sentence-level clips from YouTube monologues, each rated for
sentiment from −3 to 3. Its precomputed features are public (no access form). We bin sentiment
into 3 classes (negative < 0, neutral = 0, positive > 0) and build one vector per clip by
averaging the frames inside it, ignoring missing and all-zero frames. There are three feature
sets:

* **Facial:** FACET 4.2 expression features, 35 dimensions.
* **Text:** GloVe word vectors, 300 dimensions.
* **Facial + text:** both side by side, 335 dimensions.

Clips are split 70/10/20 by video, so no video is in both training and test; train and
validation clips form the pool. Labels skew positive, so negative and neutral clips are the rarer
classes.

**Synthetic data** is a seeded pool of 2,000 vectors in 4 overlapping, imbalanced classes
(5/15/45/35%). Half its 32 dimensions are noise.

## 3. Method

* **Model:** standardised logistic regression with balanced class weights, the same for every
  strategy, retrained after every batch.
* **Loop:** every run starts from the same random seed set (1% of the pool, identical across
  strategies for a given seed). It then labels batches of 50 until the budget reaches 2%, 3% …
  10% of the pool. The pool's true labels play the expert. The test set is fixed and only ever
  used for scoring; a check fails the run if any test clip is queried.
* **Strategies:**
  * random;
  * uncertainty: least confidence, margin and entropy;
  * diversity: k-means (the clip nearest each cluster centre) and core-set (greedy k-centre);
  * hybrid: the 10k most uncertain clips, clustered into k groups, then the most uncertain clip
    in each group.
* **Metric:** macro-F1 on the test set (accuracy flatters always guessing "positive"). Mean of 5
  seeds; differences from random are paired by seed.
* **Pre-registration:** least confidence and k-means were fixed as the headline variants before
  any run.

## 4. Results

### Ceilings

The model trained on every pool label, against always guessing the most common class:

<!-- results:ceilings -->
| data | features | clips (pool / test) | macro-F1 | accuracy | majority-class macro-F1 |
|---|---|---|---|---|---|
| Synthetic | 32 | 1,600 / 400 | 0.654 | 0.730 | 0.152 |
| MOSEI facial | 35 | 18,556 / 4,527 | 0.406 | 0.423 | 0.222 |
| MOSEI text | 300 | 18,691 / 4,568 | 0.558 | 0.583 | 0.222 |
| MOSEI facial + text | 335 | 18,556 / 4,527 | 0.572 | 0.594 | 0.222 |
<!-- /results:ceilings -->

### Which 5% to label

<!-- results:headline -->
**With facial + text features, label the clips the model is least sure about.** At a 5% budget (928 of 18,556 clips), uncertainty sampling reaches macro-F1 0.504 against 0.471 for random, better in 5 of 5 seeds; random picking needs 1,856 labels (10% of the pool) to reach the same.
<!-- /results:headline -->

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

![Facial + text, every strategy](figures/learning_curve_mosei_facial_text_all.png)

The other datasets: [text](figures/learning_curve_mosei_text_all.png),
[facial](figures/learning_curve_mosei_facial_all.png),
[synthetic](figures/learning_curve_synthetic_all.png).

## 5. Discussion

* **Uncertainty needs a model worth listening to.** With facial features the full-data model
  only reaches macro-F1 0.41, so its uncertainty is mostly noise, and no strategy beats random.
  With text the ceiling rises to about 0.56–0.57, and every uncertainty variant beats random in
  every seed, halving the labels needed for the same quality.
* **Diversity helps when classes form clusters.** On synthetic data, core-set is the clear
  winner. On MOSEI the classes overlap heavily, and covering the feature space spends labels on
  easy, typical clips.
* **The hybrid matched plain uncertainty on MOSEI but did not beat it.** With batches of 50 out
  of more than 18,000 clips, the most uncertain clips are already varied, so spreading them out
  adds little. On the synthetic clusters it beat plain uncertainty (in 4 of 5 seeds against
  random), though core-set did better still.
* **Accuracy and macro-F1 can disagree.** Uncertainty sampling raises accuracy more than
  macro-F1, because it finds more of the common positive clips. Macro-F1 weighs each class
  equally, which is the fairer measure here.

## 6. Limits

* There is one linear model. A stronger model might change the ranking.
* Word vectors are averaged per clip, which ignores word order.
* Splits are by video but are not the official MOSEI folds.
* Each run has 5 seeds and budgets up to 10%. Several differences are within seed noise; the
  tables give the seed counts so this stays visible.
* The pool's true labels act as a perfect expert. Real annotators disagree and tire.

## 7. The app

The same `al_core` code powers a labelling app (FastAPI and React, on free hosting tiers).
Annotators label one clip at a time with keys 1–3. Finishing a batch retrains the model and
queues the most uncertain clips next. A dashboard shows the learning curve live. It has sign-in,
roles, project privacy (including Postgres row-level security), expiring clip links, and
accessibility and phone-layout tests. See the [README](../README.md) and
[DEPLOY.md](../DEPLOY.md).

## Reproduce

`python -m experiments.reproduce --download` regenerates every number and figure here from
scratch. All numbers come from `results/*.csv` through `experiments/make_tables.py`, and a test
fails if this report or the README disagrees with those files.
