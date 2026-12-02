# Market-1501 paired comparisons

This record adds uncertainty estimates and AP-change summaries to the saved
BoT, OSNet, and reciprocal-expansion experiments. It contains **19 comparisons**
across **3,368 queries**, **750 identities**, and **15,913 gallery images**.
Every query was evaluated. Original scores remain unchanged.

[Experiment log](../../experiment-log.md) · [Statistical method](../../paired-comparisons.md) · [Generated summaries](comparisons.json)

## Reading the tables

All differences and interval endpoints are **percentage points**, candidate minus reference.
**Ordinary** means k-reciprocal re-ranking; **full** means both CA-Jaccard components.
**Neighborhoods** and **expansion** identify the independently selected camera-aware components.

Intervals use **10,000 paired identity resamples**, **95% BCa**, and **seed 0**.
Each sampled identity contributes all its queries; metrics remain query-weighted.

These approximate, pointwise intervals are conditional on the fixed gallery,
checkpoint, settings, and ranking graph. They do not cover training variation,
new galleries, or all dependence introduced between identities by re-ranking.
The comparisons are exploratory; no multiple-comparison adjustment was applied.

## BoT fixed-feature comparisons

| Candidate versus reference | ΔmAP [95% interval] | ΔRank-1 [95% interval] | AP improved / regressed / unchanged |
| --- | ---: | ---: | ---: |
| BoT ordinary vs BoT direct | +8.214 [+7.566, +8.903] | +0.802 [+0.210, +1.396] | 2,235 / 170 / 963 |
| BoT neighborhoods vs BoT ordinary | +0.206 [+0.035, +0.394] | +0.208 [-0.089, +0.510] | 496 / 350 / 2,522 |
| BoT expansion vs BoT ordinary | +0.325 [+0.067, +0.589] | +1.010 [+0.485, +1.601] | 491 / 430 / 2,447 |
| BoT full vs BoT ordinary | +0.383 [+0.096, +0.701] | +0.831 [+0.327, +1.394] | 539 / 449 / 2,380 |
| BoT full vs BoT neighborhoods | +0.177 [-0.048, +0.416] | +0.624 [+0.149, +1.174] | 464 / 460 / 2,444 |
| BoT full vs BoT expansion | +0.058 [-0.069, +0.198] | -0.178 [-0.567, +0.118] | 432 / 400 / 2,536 |

## OSNet fixed-feature comparisons

| Candidate versus reference | ΔmAP [95% interval] | ΔRank-1 [95% interval] | AP improved / regressed / unchanged |
| --- | ---: | ---: | ---: |
| OSNet ordinary vs OSNet direct | +10.360 [+9.576, +11.170] | +0.742 [+0.089, +1.392] | 2,324 / 255 / 789 |
| OSNet neighborhoods vs OSNet ordinary | -0.054 [-0.287, +0.170] | +0.208 [-0.148, +0.566] | 634 / 563 / 2,171 |
| OSNet expansion vs OSNet ordinary | -0.005 [-0.258, +0.230] | +0.624 [+0.146, +1.137] | 622 / 625 / 2,121 |
| OSNet full vs OSNet ordinary | -0.192 [-0.503, +0.110] | +0.475 [-0.059, +1.038] | 676 / 703 / 1,989 |
| OSNet full vs OSNet neighborhoods | -0.139 [-0.362, +0.075] | +0.267 [-0.204, +0.775] | 634 / 682 / 2,052 |
| OSNet full vs OSNet expansion | -0.187 [-0.394, -0.002] | -0.148 [-0.478, +0.209] | 591 / 623 / 2,154 |

## Restored-expansion diagnostic

| Candidate versus reference | ΔmAP [95% interval] | ΔRank-1 [95% interval] | AP improved / regressed / unchanged |
| --- | ---: | ---: | ---: |
| OSNet restored expansion vs OSNet ordinary | +0.242 [+0.045, +0.444] | +0.178 [-0.206, +0.538] | 705 / 444 / 2,219 |
| OSNet restored expansion vs OSNet neighborhoods | +0.296 [+0.189, +0.434] | -0.030 [-0.267, +0.204] | 659 / 358 / 2,351 |

This post-hoc variant restores ordinary reciprocal-set expansion to camera-aware
neighborhoods while retaining ordinary local query expansion. It uses fixed
Market-trained OSNet features, squared Euclidean distance, reciprocal sizes
**5/20**, global **k1=20**, **k2=6**, and fusion weight **0.3**.

For each camera-aware reciprocal set C, a candidate contributes its global
half-k1 reciprocal set H when |H ∩ C| > (2/3)|H|. Selection is one pass
against the original C, followed by deduplication and the original normalized
exponential weighting. The [exact change](hybrid/reciprocal-expansion.diff) records this intervention.

Against camera-aware neighborhoods, ΔRank-5 was **−0.178 [−0.388, −0.029] points**.
The mAP gain therefore coexists with an early-rank tradeoff. This diagnostic
remains separate from the published CA-Jaccard ablation.

## Checkpoint comparisons

These checkpoints differ in training recipes, architecture, and/or distance.
Their differences describe saved performance rather than isolating one factor.

| Candidate versus reference | ΔmAP [95% interval] | ΔRank-1 [95% interval] | AP improved / regressed / unchanged |
| --- | ---: | ---: | ---: |
| OSNet direct vs MSMT17 OSNet | +45.182 [+43.667, +46.689] | +28.029 [+25.981, +30.052] | 3,234 / 107 / 27 |
| MSMT17 OSNet-AIN vs MSMT17 OSNet | +5.914 [+5.147, +6.678] | +3.504 [+1.995, +5.103] | 2,180 / 1,164 / 24 |
| Multi-source OSNet vs MSMT17 OSNet | +6.935 [+6.031, +7.849] | +6.295 [+4.748, +7.889] | 2,234 / 1,117 / 17 |
| Multi-source OSNet-AIN vs MSMT17 OSNet-AIN | +2.521 [+1.730, +3.285] | +3.177 [+1.713, +4.692] | 1,927 / 1,394 / 47 |
| Multi-source OSNet-AIN vs Multi-source OSNet | +1.501 [+0.836, +2.175] | +0.386 [-0.903, +1.711] | 1,814 / 1,504 / 50 |

## Interpretation

- BoT full CA-Jaccard gains mAP and Rank-1 over ordinary re-ranking under these conditional intervals.
- OSNet full-method mAP and Rank-1 difference intervals include zero.
- OSNet expansion-only gains Rank-1; its mAP difference interval includes zero.
- Restored expansion gains OSNet mAP while losing Rank-5 against camera-aware neighborhoods.

Ordinary re-ranking also reduced Rank-10 against direct retrieval on both models:
**BoT −0.564 [−0.959, −0.208]** and **OSNet −0.624 [−1.011, −0.298]** points.
Consider these rank losses alongside the larger mAP gains.

An interval containing zero does not establish equivalence. Excluding zero does
not establish practical importance or independent confirmation. Some secondary
endpoints are near zero; retain the effect sizes and protocol limits together.

## Saved records

- `comparisons.json` records input paths, hashes, settings, intervals, and AP changes.
- `hybrid/` contains the saved OSNet outcomes and the exact code change.

## Reproduce one comparison

Run from the repository root after [setup](../../../README.md#3-setup).
This example compares full CA-Jaccard with ordinary k-reciprocal on saved
OSNet query outcomes. Choose a new output directory.

```bash
uv run --locked reid-baseline compare-evaluations \
  --reference docs/experiments/market1501-osnet-k-reciprocal \
  --candidate docs/experiments/market1501-osnet-ca-jaccard/both \
  --resamples 10000 --confidence-level 0.95 --seed 0 \
  --output results/osnet-full-vs-ordinary
```

Check the output against the OSNet full versus ordinary row above or the
`osnet-full-vs-k-reciprocal` entry in [`comparisons.json`](comparisons.json).
For another pair, use its reference and candidate paths from the same record.
See the [command guide](../../paired-comparisons.md#run-a-comparison) for output units and interpretation.
