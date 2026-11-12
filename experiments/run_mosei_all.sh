#!/usr/bin/env bash
# Export the three MOSEI feature sets and run the baseline + active-learning sweep on each.
# Run from the repo root with the virtual environment active.
set -euo pipefail
M=data/mosei
L=$M/CMU_MOSEI_Labels.csd
FACET=$M/CMU_MOSEI_VisualFacet42.csd
WORDS=$M/CMU_MOSEI_TimestampedWordVectors.csd

python -m experiments.export_mosei --labels $L --features $FACET --out data/mosei_facial_features.parquet
python -m experiments.export_mosei --labels $L --features $WORDS --out data/mosei_text_features.parquet
python -m experiments.export_mosei --labels $L --features $FACET $WORDS --out data/mosei_facial_text_features.parquet

for name in mosei_facial mosei_text mosei_facial_text; do
  python -m experiments.baseline data/${name}_features.parquet
  python -m experiments.run_al data/${name}_features.parquet
done
