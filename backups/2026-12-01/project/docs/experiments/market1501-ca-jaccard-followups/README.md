# Market-1501 CA-Jaccard follow-ups

The [investigation plan](../../ca-jaccard-reproduction.md#7-further-investigations)
defines the questions and controls. The Market-trained OSNet runs use 3,368
queries from 750 identities and 15,913 gallery images. All queries were scored.
Intervals use 10,000 paired identity resamples, 95% BCa, and seed 0. They
apply to each metric separately and condition on the saved features, gallery,
and ranking graphs.

## 1. Distance on fixed OSNet embeddings

Reused the [squared-Euclidean controls](../market1501-paired-comparisons/README.md#osnet-fixed-feature-comparisons)
and ran the same five conditions with cosine. The checkpoint, embeddings,
image order, scoring, and re-ranking settings were fixed. [Saved results](distance.json)

| Ranking method | Cosine mAP | Cosine Rank-1 | Cosine Rank-5 |
| --- | ---: | ---: | ---: |
| Direct | 83.57% | 94.24% | 97.80% |
| Ordinary k-reciprocal | 92.61% | 95.43% | 97.62% |
| Camera-aware neighborhoods | 92.54% | 95.55% | 97.74% |
| Camera-aware query expansion | 92.63% | 95.61% | 97.54% |
| Full CA-Jaccard | 92.46% | 95.69% | 97.57% |

The table below shows how much cosine changed each variant's effect relative
to ordinary k-reciprocal. Each bootstrap draw resamples identities jointly across the four arms,
retaining every query for each sampled identity. Values are percentage points.

| Variant | Change in mAP effect | Change in Rank-1 effect | Change in Rank-5 effect |
| --- | ---: | ---: | ---: |
| Camera-aware neighborhoods | −0.011 [−0.172, +0.154] | −0.089 [−0.537, +0.359] | +0.030 [−0.238, +0.297] |
| Camera-aware query expansion | +0.030 [−0.191, +0.262] | −0.445 [−1.043, +0.119] | −0.178 [−0.507, +0.119] |
| Full CA-Jaccard | +0.040 [−0.212, +0.296] | −0.208 [−0.889, +0.444] | −0.148 [−0.508, +0.180] |

Expansion alone gained **0.624 Rank-1 points** over ordinary re-ranking with
squared Euclidean and **0.178 points** with cosine. The interval for the change
spans zero. Full CA-Jaccard had lower observed mAP and higher observed Rank-1
than ordinary re-ranking under both distances. Its Rank-5 difference changed
from **+0.089** to **−0.059** points. All 18 interaction intervals span zero.

Cosine changes the input to neighborhood selection, weighting, and distance
fusion. These intervals describe the full re-ranking procedures on fixed
OSNet features and a fixed gallery.

### Run the cosine evaluations

Follow the [Market-trained OSNet extraction instructions](../market1501-osnet-k-reciprocal/README.md#reproduce-the-run).
The original `embeddings.npz` archive has SHA-256
`42d8c22a9c3daf894822d99a356824b7296234eb828afbb08d1aa92ea5e94b07`.
Reuse the saved squared-Euclidean controls only if the archive hash and
ordered image records match the original inputs. For a fresh extraction
that differs, run both distances on that extraction with the same settings.

Run full CA-Jaccard from the repository root.

```bash
uv run --locked reid-baseline evaluate \
  --extraction results/reproduce-osnet-market/extraction \
  --distance cosine --batch-size 64 --rerank ca_jaccard \
  --camera-neighbors 5 20 --camera-expansion 2 4 --lambda-value 0.3 \
  --output results/osnet-distance/cosine-full
```

For the other conditions, replace the re-ranking options and replace the
last part of the output directory name. To regenerate the controls, repeat
all five conditions with `--distance squared_euclidean` and use
`euclidean-` in place of `cosine-` in the output directory names.

| Output suffix | Re-ranking options |
| --- | --- |
| `direct` | `--rerank none` |
| `ordinary` | `--rerank k_reciprocal --k1 20 --k2 6 --lambda-value 0.3` |
| `neighborhoods` | `--rerank ca_jaccard --camera-neighbors 5 20 --global-expansion 6 --lambda-value 0.3` |
| `expansion` | `--rerank ca_jaccard --global-neighbors 20 --camera-expansion 2 4 --lambda-value 0.3` |

Use [compare-evaluations](../../paired-comparisons.md#run-a-comparison) with the
ordinary result under the same distance as the reference. To compare the
effects across distances, run [compare-interaction.py](compare-interaction.py).
The example uses the archived squared-Euclidean controls and new cosine runs.

```bash
uv run --locked python docs/experiments/market1501-ca-jaccard-followups/compare-interaction.py \
  --reference-a docs/experiments/market1501-osnet-k-reciprocal \
  --candidate-a docs/experiments/market1501-osnet-ca-jaccard/both \
  --reference-b results/osnet-distance/cosine-ordinary \
  --candidate-b results/osnet-distance/cosine-full \
  --output results/osnet-distance/full-interaction.json
```

If you regenerated the controls, point both A arguments at those new outputs.
Repeat with each variant as the candidate in both distances. The script
computes `(candidate B − reference B) − (candidate A − reference A)` and writes
estimates and intervals as fractions to a new JSON file. It checks query
filenames, identities, cameras, and skip status across all four evaluations.
Use the same gallery and scoring protocol in all four runs.

## 2. Real and shuffled camera groups

Ran full CA-Jaccard with real camera groups and three fixed shuffles. Each
shuffle preserved group sizes separately in the query and gallery splits.
Only the group IDs used by re-ranking changed. Scoring always used real
camera IDs and the same Market-1501 protocol. [Saved results](camera-groups.json)

The table shows full CA-Jaccard with real groups minus each reference.
Differences and intervals are in
percentage points.

| Reference | ΔmAP | ΔRank-1 | ΔRank-5 | AP improved / regressed / unchanged |
| --- | ---: | ---: | ---: | ---: |
| Shuffle 17 | +0.351 [+0.092, +0.609] | +0.564 [+0.089, +1.085] | +0.089 [−0.211, +0.444] | 809 / 615 / 1,944 |
| Shuffle 53 | +0.296 [+0.019, +0.572] | +0.445 [−0.060, +0.992] | +0.030 [−0.325, +0.386] | 745 / 638 / 1,985 |
| Shuffle 101 | +0.354 [+0.084, +0.624] | +0.564 [+0.059, +1.128] | +0.119 [−0.205, +0.447] | 778 / 630 / 1,960 |
| Ordinary k-reciprocal | −0.192 [−0.503, +0.110] | +0.475 [−0.059, +1.038] | +0.089 [−0.236, +0.446] | 676 / 703 / 1,989 |

Real groups scored **92.72% mAP** and **95.58% Rank-1**. The shuffles
ranged from **92.36% to 92.42% mAP** and **95.01% to 95.13% Rank-1**.
Real assignments helped relative to these three arbitrary partitions.
Against ordinary k-reciprocal, the mAP and Rank-1 point estimates moved
in opposite directions and both intervals include zero. The intervals
condition on each fixed partition. The three shuffles give a descriptive
comparison of assignments.

### Run the camera shuffle

Use the same Market-trained OSNet extraction as in section 1. The
[study script](camera-control.py) runs full CA-Jaccard with squared Euclidean,
reciprocal sizes 5/20, local expansion sizes 2/4, and fusion weight 0.3.

```bash
uv run --locked python docs/experiments/market1501-ca-jaccard-followups/camera-control.py \
  --extraction results/reproduce-osnet-market/extraction \
  --seed 17 --output results/osnet-camera-groups/seed-17
```

Repeat with seeds 53 and 101 in separate directories. When the inputs match the
original run, use the [saved real-group result](../market1501-osnet-ca-jaccard/both)
and [ordinary k-reciprocal control](../market1501-osnet-k-reciprocal).
For a different extraction, rerun the full and ordinary squared-Euclidean
conditions from section 1 on that extraction. Use
[compare-evaluations](../../paired-comparisons.md#run-a-comparison) with the
real-group result as the candidate and each shuffle or the ordinary run as
the reference.

## 3. Neighbor changes with the first correct rank held fixed

Compared full CA-Jaccard with camera-aware query expansion alone on the same
Market-trained OSNet embeddings and squared Euclidean distances. The global
construction includes reciprocal-set augmentation. The camera-aware
construction combines within-camera and cross-camera sets without that
augmentation. Both arms use the same camera-aware local query expansion.
The trace reproduced every saved query’s AP and first correct rank.
[Saved trace summaries and gallery ranks](neighbors.json)

Across all queries, AP improved for **591**, regressed for **623**, and
stayed unchanged for **2,154**. The table focuses on queries whose first
correct rank stayed fixed. It shows average changes per query in the
context *after* local expansion. Counts track entries that gained or lost
nonzero weight, excluding the query itself. The weight column measures the change in
total normalized weight assigned to same-identity, cross-camera neighbors.
AP changes of at most 10⁻¹² are counted as unchanged.

| AP change | Queries | Correct cross-camera added | Correct cross-camera removed | Other-identity added | Other-identity removed | Correct cross-camera weight change |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Improved | 528 | 1.87 | 0.70 | 3.89 | 0.85 | −0.11 pp |
| Regressed | 561 | 0.79 | 0.70 | 5.94 | 1.24 | −3.87 pp |

Queries that lost AP still added slightly more correct cross-camera
neighbors than they removed. They assigned those correct neighbors less
weight overall and added more other-identity neighbors than the gain group.
Counting removals alone would miss that pattern.

| Example query | ΔAP | First correct rank | Eligible correct gallery images | Correct images ranked better / worse |
| --- | ---: | ---: | ---: | ---: |
| `0078_c2s1_011251_00.jpg` | +37.99 pp | 1 → 1 | 31 | 27 / 2 |
| `1460_c6s3_090517_00.jpg` | −52.25 pp | 1 → 1 | 10 | 0 / 7 |

The trace counts neighbors from both query and gallery splits. The last
table counts only eligible gallery matches. Full CA-Jaccard also changes
gallery encodings, so the query-side patterns describe where gains and
losses occurred without isolating what caused them.

### Run the neighbor trace

Use the original Market-trained embedding archive identified in section 1.
The [trace script](trace-expansion.py) checks its hash and the ranking source
before computing distances. The source matches revision
`916c19ce65da39c3fa4c175129610bb7c564244a`. The trace checks AP and first
correct rank against both saved evaluations.

```bash
uv run --locked python docs/experiments/market1501-ca-jaccard-followups/trace-expansion.py \
  --extraction results/reproduce-osnet-market/extraction \
  --output results/osnet-neighbor-trace.json
```

If you only have a fresh extraction with a different hash, you can repeat the
score comparison by running the squared-Euclidean full and expansion-only
conditions in section 1 on that extraction.

## 4. Transfer to MSMT17-trained OSNet

Before evaluating either transfer arm, selected mAP as the primary endpoint
for full CA-Jaccard versus camera-aware query expansion alone. Both arms
used the same settings as section 3. Only the checkpoint changed between
the two comparisons. The ordered Market-1501 queries and gallery matched.
[Saved results](checkpoint-transfer.json)

| OSNet training data | Expansion-only mAP | Full mAP | ΔmAP [95% interval] | ΔRank-1 [95% interval] | ΔRank-5 [95% interval] |
| --- | ---: | ---: | ---: | ---: | ---: |
| Market-1501 | 92.90% | 92.72% | −0.187 [−0.394, −0.002] | −0.148 [−0.478, +0.209] | 0.000 [−0.206, +0.207] |
| MSMT17 combineall | 58.68% | 58.80% | +0.126 [−0.134, +0.387] | +0.178 [−0.476, +0.835] | +0.445 [−0.060, +0.970] |

The mAP point estimate changed sign with MSMT17-trained OSNet. The
MSMT17-minus-Market difference between checkpoint effects was
**+0.313 points [+0.004, +0.634]**, using the same identity draws across
all four arms. The lower bound is close to zero, and the MSMT17 mAP
interval includes zero. This comparison describes the two saved feature
sets. Their training datasets and recipes differ together.

With MSMT17-trained OSNet, full CA-Jaccard improved AP for **1,462** queries
and reduced it for **1,562**, with **344** unchanged. The gains were larger
in aggregate, giving a positive mAP difference. Rank-3 improved
**0.802 points [+0.295, +1.337]** as a secondary, pointwise result.

### Repeat the checkpoint comparison

The run reused features from the [original MSMT17-trained OSNet run](../market1501-osnet-transfer/README.md).
To recreate the input, use the [extraction command](../../../README.md#41-extract-embeddings)
with the [MSMT17 combineall checkpoint](../../experiment-log.md#reproduce-the-osnet-comparison),
architecture `osnet_x1_0`, device `mps`, and batch size 64. Save the extraction
to `results/reproduce-osnet-msmt17/extraction`. The original
embedding archive has SHA-256
`74b64cbcae33e367fd08b02845c390cf137eab7645f57f613ab75bedff11dc48`.
A fresh extraction on different hardware or software may produce different bytes.

```bash
uv run --locked reid-baseline evaluate \
  --extraction results/reproduce-osnet-msmt17/extraction \
  --distance squared_euclidean --batch-size 64 --rerank ca_jaccard \
  --global-neighbors 20 --camera-expansion 2 4 --lambda-value 0.3 \
  --output results/osnet-checkpoint-transfer/expansion
```

For the full arm, replace `--global-neighbors 20` with
`--camera-neighbors 5 20` and save to `results/osnet-checkpoint-transfer/full`.
Use the same extraction for both arms of each checkpoint. Compare full with
expansion using [compare-evaluations](../../paired-comparisons.md#run-a-comparison).
To estimate the checkpoint interaction, use the Market-trained pair as A and
the MSMT17-trained pair as B.

```bash
uv run --locked python docs/experiments/market1501-ca-jaccard-followups/compare-interaction.py \
  --reference-a docs/experiments/market1501-osnet-ca-jaccard/expansion \
  --candidate-a docs/experiments/market1501-osnet-ca-jaccard/both \
  --reference-b results/osnet-checkpoint-transfer/expansion \
  --candidate-b results/osnet-checkpoint-transfer/full \
  --output results/osnet-checkpoint-transfer/interaction.json
```

If you re-extracted Market-trained features for this comparison, use the two
new Market-trained evaluations as A.
