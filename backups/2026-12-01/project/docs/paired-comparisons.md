# Paired retrieval comparisons

Use `compare-evaluations` to compare mAP, Rank-1/2/3/5/10, and individual query outcomes
from two saved evaluations.

## Run a comparison

After [setup](../README.md#3-setup), run from the repository root and choose
a new output directory.

```bash
uv run reid-baseline compare-evaluations \
  --reference docs/experiments/market1501-bot-k-reciprocal \
  --candidate docs/experiments/market1501-bot-ca-jaccard/both \
  --output results/bot-full-vs-k-reciprocal-analysis
```

Both directories need `metrics.json` and `per-query.json`. The command checks
that query filenames, identities, cameras, and skip status match. When both
results record the gallery, their ordered fingerprints must also match. For
older exports without gallery provenance, the command warns and records that
gallery identity is unverified. Confirm the gallery and scoring protocol from
the experiment record before interpreting those results.

## Read the results

- `analysis.json` contains scores, confidence intervals, and counts of AP gains and losses.
- `query-changes.json` records both AP values and first correct ranks for each query.

Read the **candidate-minus-reference** interval to assess the difference.
Positive values favor the candidate. The terminal uses percentage points
for differences and their bounds. JSON uses fractions. Undefined bounds
appear as `null` in JSON.

## How the intervals work

By default, the command uses 10,000 resamples, 95% BCa intervals, and seed 0.
It draws whole groups of queries from the same person, using the same draws
for both evaluations. Scores give each evaluated query equal weight.

Intervals apply to each metric separately and assume fixed checkpoints,
galleries, settings, and ranking graphs. They reflect variation from
resampling the observed identities.
