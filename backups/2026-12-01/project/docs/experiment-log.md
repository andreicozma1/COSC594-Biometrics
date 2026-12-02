# Experiment log

| # | Experiment | mAP | Rank-1 |
| --- | --- | ---: | ---: |
| [1](#1-initial-cross-dataset-baseline) | Initial MSMT17-trained OSNet baseline | 37.37% | 66.33% |
| [2](#2-market-trained-reference) | Market-trained OSNet reference | 82.55% | 94.36% |
| [3](#3-msmt17-trained-osnet-ain) | MSMT17-trained OSNet-AIN | 43.28% | 69.83% |
| [4](#4-multi-source-osnet) | Multi-source OSNet | 44.30% | 72.62% |
| [5](#5-multi-source-osnet-ain) | Multi-source OSNet-AIN | 45.80% | 73.01% |
| [6](#6-bot-direct-retrieval-baseline) | Market-trained BoT direct retrieval | 85.95% | 94.63% |
| [7](#7-bot-k-reciprocal-re-ranking) | BoT with k-reciprocal re-ranking | 94.16% | 95.43% |
| [8](#8-osnet-k-reciprocal-re-ranking) | Market-trained OSNet with k-reciprocal re-ranking | 92.91% | 95.10% |
| [9](#9-bot-ca-jaccard-ablations) | BoT with full CA-Jaccard | 94.54% | 96.26% |
| [10](#10-osnet-ca-jaccard-ablations) | Market-trained OSNet with full CA-Jaccard | 92.72% | 95.58% |
| [11](#11-osnet-reciprocal-set-expansion) | OSNet camera-aware neighborhoods with restored reciprocal-set expansion | 93.15% | 95.28% |
| [12](#12-osnet-ca-jaccard-follow-ups) | OSNet distance, camera groups, neighbor changes, and checkpoint transfer | See results | See results |
| [13](#13-project-3-expansion-and-query-cameras) | BoT expansion ablation and OSNet query-camera effects | See results | See results |

## Evaluation setup

- All runs use Market-1501: 3,368 queries and 15,913 gallery images; no skipped queries.
- Exclude junk identity `-1` and same-person/same-camera matches; retain distractor identity `0`.
- Resize RGB crops to 256 high × 128 wide and apply ImageNet normalization.
- Extract 512-dimensional OSNet embeddings or 2,048-dimensional BoT features after BNNeck.
- Cosine normalizes vectors during scoring; squared Euclidean uses raw vectors.
- Extract on MPS in batches of 64 images.

Scores are percentages. Differences are percentage points.

[Paired comparison records](experiments/market1501-paired-comparisons/README.md)
add 95% identity-bootstrap intervals using 10,000 resamples across 750 identities.
The intervals are pointwise and conditional on the fixed gallery and ranking graph.

## 1. Initial cross-dataset baseline

Evaluated plain OSNet-x1.0 pretrained on MSMT17 with `combineall`.
Market-1501 was unseen during training.

- Ranked embeddings with squared Euclidean distance.
- Reached **37.37% mAP** and **66.33% Rank-1**.
- Completed the run in **152.17 seconds** on MPS.

This established the transfer baseline for subsequent checkpoint comparisons.

## 2. Market-trained reference

Evaluated plain OSNet-x1.0 on held-out identities from its training dataset.
This provides a same-dataset reference for the transfer experiments.

- Used squared Euclidean distance.
- Reached **82.55% mAP** and **94.36% Rank-1**.

The reference substantially outperformed the transfer baseline.
Training recipes also differ, so training data alone cannot explain the gap.

## 3. MSMT17-trained OSNet-AIN

Compared the available AIN checkpoint with plain OSNet for MSMT17-to-Market transfer.

- Used OSNet-AIN-x1.0 with cosine distance.
- Reached **43.28% mAP** and **69.83% Rank-1**.
- Improved over the initial baseline by **5.91 mAP points** and **3.50 Rank-1 points**.

Architecture, training recipe, and distance differ from the initial baseline.
A matched distance comparison remains needed to separate these effects.

## 4. Multi-source OSNet

Evaluated a checkpoint trained on MSMT17, DukeMTMC-reID, and CUHK03.
Market-1501 was excluded from training.

- Used plain OSNet-x1.0 with cosine distance.
- Reached **44.30% mAP** and **72.62% Rank-1**.
- Improved over the initial baseline by **6.93 mAP points** and **6.29 Rank-1 points**.

This configuration transferred better than the initial MSMT17 checkpoint.
Differences in training recipes and distance prevent isolating the training-data effect.

## 5. Multi-source OSNet-AIN

Evaluated OSNet-AIN trained on the same three source datasets.

- Used cosine distance.
- Reached **45.80% mAP** and **73.01% Rank-1**.
- Improved over the initial baseline by **8.44 mAP points** and **6.68 Rank-1 points**.

This was the strongest transfer checkpoint evaluated.
The comparison does not isolate the contributions of AIN and multi-source training.

## CMC curves

Cumulative matching characteristic (CMC) curves show how often retrieval finds a
correct match within the first *k* gallery images. Higher curves indicate better
retrieval accuracy.

- Each curve represents one checkpoint configuration from experiments 1–5.
- All curves use the same 3,368 evaluated queries, with no skipped queries.
- Gray shows the Market-trained reference; colored curves show transfer to Market-1501.
- Both vertical axes start at 60% to highlight differences.
- MS+D+C denotes training on MSMT17, DukeMTMC-reID, and CUHK03.

### Ranks 1–50

![Market-1501 CMC curves for five checkpoint configurations, at ranks 1–50](figures/market1501__osnet-x1-0-and-osnet-ain-x1-0__cmc__01-ranks-001-050__linear.png)

The multi-source checkpoints outperform the MSMT17 baseline across the first 50
ranks. The Market-trained reference remains ahead of all transfer configurations.

### Full rank range

![Market-1501 CMC curves across the full rank range, with a logarithmic horizontal axis](figures/market1501__osnet-x1-0-and-osnet-ain-x1-0__cmc__02-full-rank-range__log-x.png)

The logarithmic horizontal axis shows matches found much farther down the ranking.
All queries have a correct match by rank 13,013 across these five configurations.

Regenerate both views with the [plot command](../README.md#6-plot-retrieval-curves),
using the saved benchmark results.

## 6. BoT direct-retrieval baseline

Evaluated the Market-trained BoT ResNet-50 checkpoint using features after
BNNeck and cosine distance. The checkpoint was trained on Market-1501’s
training identities and evaluated on separate test identities. All 3,368
queries were evaluated against 15,913 gallery images.

| mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 85.95% | 94.63% | 96.59% | 97.36% | 98.22% | 98.99% |

- Exceeded the published reference by **0.05 mAP points** and **0.13 Rank-1 points**.
- Exceeded Market-trained OSNet by **3.40 mAP points** and **0.27 Rank-1 points**.
- Improved early retrieval, but the worst first-match rank increased from **3,867** to **6,725**.

Architecture, training recipe, and distance differ between BoT and OSNet.
These results establish the BoT baseline for re-ranking experiments.

Both curves use the same queries. OSNet uses squared Euclidean distance;
BoT uses cosine. Vertical axes start at 90%.

**Ranks 1–50**

![Market-1501 CMC comparison of Market-trained OSNet and BoT at ranks 1–50](figures/market1501__osnet-x1-0-and-bot-resnet-50-bnneck__cmc__01-ranks-001-050__linear.png)

**Full rank range, logarithmic horizontal axis**

![Market-1501 CMC comparison of Market-trained OSNet and BoT across the full rank range](figures/market1501__osnet-x1-0-and-bot-resnet-50-bnneck__cmc__02-full-rank-range__log-x.png)

[Commands and run details](experiments/market1501-bot-direct/README.md) ·
[Published reference](ca-jaccard-reproduction.md#3-published-and-measured-results)

## 7. BoT k-reciprocal re-ranking

Applied k-reciprocal re-ranking to the same BoT embeddings using cosine distance,
with `k1=20`, `k2=6`, and `lambda=0.3`. All 3,368 queries were evaluated.

| mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 94.16% | 95.43% | 96.94% | 97.42% | 97.83% | 98.43% |

- Gained **8.21 mAP points** and **0.80 Rank-1 points** over direct retrieval.
- Rank-5 declined **0.39 points**; Rank-10 declined **0.56 points**.
- Query AP improved for **2,235 queries**, declined for **170**, and stayed unchanged for **963**.
- Corrected **61** top-ranked errors and lost **34** previously correct top matches.

The published reference reports **94.2% mAP** and **95.4% Rank-1**. Measured scores
differ by **−0.04** and **+0.03 percentage points**, respectively.
This establishes the ordinary re-ranking control for the camera-aware experiments.

Both curves use all 3,368 queries. Vertical axes start at 90%; the second
horizontal axis is logarithmic.

**Ranks 1–50**

![Market-1501 BoT direct retrieval versus k-reciprocal CMC curves at ranks 1–50](figures/market1501__bot-resnet-50-direct-and-bot-resnet-50-k-reciprocal__cmc__01-ranks-001-050__linear.png)

**Full rank range**

![Market-1501 BoT direct retrieval versus k-reciprocal CMC curves across the full rank range](figures/market1501__bot-resnet-50-direct-and-bot-resnet-50-k-reciprocal__cmc__02-full-rank-range__log-x.png)

[Commands and run details](experiments/market1501-bot-k-reciprocal/README.md) ·
[Published reference](ca-jaccard-reproduction.md#3-published-and-measured-results)

## 8. OSNet k-reciprocal re-ranking

Applied k-reciprocal re-ranking to the Market-trained OSNet-x1.0 embeddings from
experiment 2. Kept squared Euclidean distance on raw features, with `k1=20`,
`k2=6`, and `lambda=0.3`. All 3,368 queries were evaluated.

| mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 92.91% | 95.10% | 96.67% | 97.21% | 97.54% | 97.98% |

- Gained **10.36 mAP points** and **0.74 Rank-1 points** over direct retrieval.
- Rank-5 declined **0.30 points**; Rank-10 declined **0.62 points**.
- Query AP improved for **2,324 queries**, declined for **255**, and stayed unchanged for **789**.
- Corrected **65** top-ranked errors and lost **40** previously correct top matches.

Both BoT and OSNet gained mAP and Rank-1 while losing Rank-5 and Rank-10 accuracy.
These results establish the ordinary re-ranking controls for the camera-aware comparisons.

Both curves use the same 3,368 queries. Vertical axes start at 90%.

**Ranks 1–50**

![Market-1501 Market-trained OSNet direct versus k-reciprocal CMC curves at ranks 1–50](figures/market1501__osnet-x1-0-market-direct-and-osnet-x1-0-market__cmc__01-ranks-001-050__linear.png)

**Full rank range, logarithmic horizontal axis**

![Market-1501 Market-trained OSNet direct versus k-reciprocal CMC curves across the full rank range](figures/market1501__osnet-x1-0-market-direct-and-osnet-x1-0-market__cmc__02-full-rank-range__log-x.png)

[Commands and run details](experiments/market1501-osnet-k-reciprocal/README.md)

## 9. BoT CA-Jaccard ablations

Kept the BoT features and cosine distance from experiment 7.
Compared ordinary re-ranking with camera-aware neighborhoods, camera-aware
expansion, and both components together. All conditions use the same **3,368 queries**
and **15,913 gallery images**, with no skipped queries.

| Configuration | mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct retrieval | 85.95% | 94.63% | 96.59% | 97.36% | 98.22% | 98.99% |
| Ordinary k-reciprocal | 94.16% | 95.43% | 96.94% | 97.42% | 97.83% | 98.43% |
| Camera-aware neighborhoods | 94.37% | 95.64% | 97.06% | 97.51% | 97.92% | 98.60% |
| Camera-aware expansion | 94.49% | 96.44% | 97.48% | 97.65% | 97.95% | 98.52% |
| Full CA-Jaccard | 94.54% | 96.26% | 97.24% | 97.62% | 98.13% | 98.60% |

- Full CA-Jaccard gained **0.38 mAP points** and **0.83 Rank-1 points** over ordinary re-ranking.
- Query AP improved for **539** queries, declined for **449**, and remained unchanged for **2,380**.
- Corrected **59** top-ranked errors and lost **31** previously correct top matches.
- Camera 4 gained **3.23 Rank-1 points** across **248** queries.

Full CA-Jaccard achieved the highest observed mAP. Camera-aware expansion alone
achieved the highest observed Rank-1, exceeding the full method by **0.18 points**.
The full method exceeded the published rounded scores by **0.04 mAP points**
and **0.06 Rank-1 points**.

All camera-aware variants had higher mAP and Rank-1 point estimates than ordinary re-ranking.
Full CA-Jaccard still lost **0.09 Rank-5 points** and **0.39 Rank-10 points**
relative to direct retrieval.

### BoT paired differences

Differences below use ordinary k-reciprocal as the reference, in percentage points.

| Configuration | ΔmAP [95% interval] | ΔRank-1 [95% interval] |
| --- | ---: | ---: |
| Camera-aware neighborhoods | +0.206 [+0.035, +0.394] | +0.208 [−0.089, +0.510] |
| Camera-aware expansion | +0.325 [+0.067, +0.589] | +1.010 [+0.485, +1.601] |
| Full CA-Jaccard | +0.383 [+0.096, +0.701] | +0.831 [+0.327, +1.394] |

Full CA-Jaccard's mAP and Rank-1 intervals remain positive against ordinary re-ranking.
Its smaller differences against expansion-only remain unresolved by both intervals.
The [complete record](experiments/market1501-paired-comparisons/README.md#bot-fixed-feature-comparisons)
includes those component comparisons and all rank intervals.

Both CMC views use all 3,368 queries. Gray dashed curves show direct retrieval;
colored curves show ordinary and camera-aware re-ranking. Vertical axes start at 90%.

**Ranks 1–50**

![Market-1501 BoT component-ablation CMC curves at ranks 1–50](figures/market1501__bot-resnet-50-ca-jaccard-ablations__cmc__01-ranks-001-050__linear.png)

**Full rank range, logarithmic horizontal axis**

![Market-1501 BoT component-ablation CMC curves across the full rank range](figures/market1501__bot-resnet-50-ca-jaccard-ablations__cmc__02-full-rank-range__log-x.png)

[Commands and saved results](experiments/market1501-bot-ca-jaccard/README.md).

## 10. OSNet CA-Jaccard ablations

Kept the Market-trained OSNet features and squared Euclidean distance from experiment 8.
Compared ordinary re-ranking with camera-aware neighborhoods, camera-aware
expansion, and both components together. All conditions use the same **3,368 queries**
and **15,913 gallery images**, with no skipped queries.

| Configuration | mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct retrieval | 82.55% | 94.36% | 96.17% | 97.12% | 97.83% | 98.60% |
| Ordinary k-reciprocal | 92.91% | 95.10% | 96.67% | 97.21% | 97.54% | 97.98% |
| Camera-aware neighborhoods | 92.86% | 95.31% | 96.79% | 97.21% | 97.62% | 98.10% |
| Camera-aware expansion | 92.90% | 95.72% | 96.73% | 97.21% | 97.62% | 97.95% |
| Full CA-Jaccard | 92.72% | 95.58% | 96.59% | 97.09% | 97.62% | 97.92% |

- Full CA-Jaccard lost **0.19 mAP points** but gained **0.48 Rank-1 points** over ordinary re-ranking.
- Query AP improved for **676** queries, declined for **703**, and remained unchanged for **1,989**.
- Corrected **51** top-ranked errors and lost **35** previously correct top matches.
- Only camera 3 gained mAP; the other five cameras declined.

Within this five-condition ablation, camera-aware expansion achieved the highest
observed Rank-1, at **95.72%**. Ordinary k-reciprocal retained the highest
observed mAP, at **92.91%**.
The full method also lost **0.09 Rank-2 points**, **0.12 Rank-3 points**, and
**0.06 Rank-10 points** relative to ordinary re-ranking.

The observed mAP effect differed between the BoT and OSNet feature configurations.
OSNet uses raw squared Euclidean distance; architecture and distance differ
between checkpoints. These results do not isolate which difference caused the outcome.

### OSNet paired differences

Differences below use ordinary k-reciprocal as the reference, in percentage points.

| Configuration | ΔmAP [95% interval] | ΔRank-1 [95% interval] |
| --- | ---: | ---: |
| Camera-aware neighborhoods | −0.054 [−0.287, +0.170] | +0.208 [−0.148, +0.566] |
| Camera-aware expansion | −0.005 [−0.258, +0.230] | +0.624 [+0.146, +1.137] |
| Full CA-Jaccard | −0.192 [−0.503, +0.110] | +0.475 [−0.059, +1.038] |

Both full-method intervals include zero. Expansion-only has a positive Rank-1
interval while its mAP difference remains unresolved. The
[complete record](experiments/market1501-paired-comparisons/README.md#osnet-fixed-feature-comparisons)
retains the other rank tradeoffs and component comparisons.

### Camera-aware neighborhoods: interpretation

Compared with ordinary k-reciprocal, neighborhoods-only gained **0.21 Rank-1 points**
but lost **0.05 mAP points** across **3,368 queries**.

**Observed changes**

- Corrected **25** first-match errors and lost **18** previously correct first matches.
- AP improved for **634** queries, declined for **563**, and remained unchanged for **2,171**.
- **505** AP regressions retained the same first correct rank.
  Their AP losses came from the ranking beyond the first correct match.

**Potential avenues for exploration and next steps**

1. **Replacing reciprocal-set expansion may discard useful context.**
   - Camera-aware construction omits ordinary reciprocal-set expansion, as described in [the paper](https://arxiv.org/html/2311.10605v2).
   - Changing query expansion alone nearly preserved mAP; changing neighborhood construction produced a larger decline.

2. **The fixed camera balance may suit some cameras better than others.**
   - mAP declined for cameras **1–4**, but improved for cameras **5–6**.
   - The **5/20** neighborhood setting comes from the paper’s BoT-based parameter study.

3. **Feature geometry and distance may affect the outcome.**
   - BoT uses cosine distance; OSNet uses raw squared Euclidean distance.
   - Architecture, feature layer, and distance differ together, leaving their individual effects unresolved.

The subsequent [reciprocal-set expansion experiment](#11-osnet-reciprocal-set-expansion)
followed inspection of added and removed neighbors in these loss cases.

### CMC curves

Both CMC views use all 3,368 queries. Gray dashed curves show direct retrieval;
colored curves show ordinary and camera-aware re-ranking. Vertical axes start at 90%.

**Ranks 1–50**

![Market-1501 OSNet component-ablation CMC curves at ranks 1–50](figures/market1501__osnet-x1-0-market-ca-jaccard-ablations__cmc__01-ranks-001-050__linear.png)

**Full rank range, logarithmic horizontal axis**

![Market-1501 OSNet component-ablation CMC curves across the full rank range](figures/market1501__osnet-x1-0-market-ca-jaccard-ablations__cmc__02-full-rank-range__log-x.png)

[Commands and saved results](experiments/market1501-osnet-ca-jaccard/README.md).

## 11. OSNet reciprocal-set expansion

Tested whether restoring ordinary reciprocal-set expansion recovers performance
lost by camera-aware neighborhood construction. Kept the OSNet embeddings,
squared Euclidean distance, camera-aware selection, ordinary query expansion,
and scoring rules fixed.

For each camera-aware reciprocal set C, a candidate contributed its global
half-k1 reciprocal set H when |H ∩ C| > (2/3)|H|. Expansion used the original
C throughout, followed by deduplication and the same normalized weights.
Settings remained **k1=20**, **k2=6**, camera reciprocal sizes **5/20**, and **lambda=0.3**.

| Configuration | mAP | Rank-1 | Rank-2 | Rank-3 | Rank-5 | Rank-10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary k-reciprocal | 92.91% | 95.10% | 96.67% | 97.21% | 97.54% | 97.98% |
| Camera-aware neighborhoods | 92.86% | 95.31% | 96.79% | 97.21% | 97.62% | 98.10% |
| Restored reciprocal-set expansion | 93.15% | 95.28% | 96.85% | 97.15% | 97.45% | 97.98% |

| Reference | ΔmAP [95% interval] | ΔRank-1 [95% interval] |
| --- | ---: | ---: |
| Ordinary k-reciprocal | +0.242 [+0.045, +0.444] | +0.178 [−0.206, +0.538] |
| Camera-aware neighborhoods | +0.296 [+0.189, +0.434] | −0.030 [−0.267, +0.204] |

- Against camera-aware neighborhoods, AP improved for **659** queries and regressed for **358**.
- Another **2,351** queries retained their AP.
- Of **505** queries that lost AP at the same first-match rank, **349** improved.
- Of those, **177** recovered to or exceeded their AP under ordinary re-ranking.
- Among the **20** largest same-first-rank AP losses, **18** improved.

Restoration improved mAP, but Rank-5 fell **0.178 points** against camera-aware
neighborhoods, with interval **[−0.388, −0.029]**. Its Rank-1 difference interval
includes zero. These AP recoveries coexist with early-rank regressions.

This exploratory variant followed inspection of OSNet failures. A fixed
comparison on another feature configuration would test its broader usefulness.
The [experiment record](experiments/market1501-paired-comparisons/README.md#restored-expansion-diagnostic)
includes the saved outcomes and exact code change.

## 12. OSNet CA-Jaccard follow-ups

These comparisons reused the same Market-1501 queries and gallery.

- Cosine did not clearly change the CA-Jaccard effects relative to ordinary re-ranking.
- Real camera groups beat three fixed shuffles by 0.30–0.35 mAP points.
- At unchanged first rank, 528 queries gained AP and 561 lost AP.
- Queries losing AP added more other-identity neighbors than queries gaining AP.
- The mAP point estimate changed sign on MSMT17-trained OSNet.

The [follow-up record](experiments/market1501-ca-jaccard-followups/README.md)
contains the paired intervals, query examples, and commands.

## 13. Project 3 expansion and query cameras

On BoT, reciprocal-set expansion increased mAP by **0.189 points** with ordinary
neighborhoods and **0.179 points** with camera-aware neighborhoods. This repeats
the OSNet mAP gain on the same Market-1501 split. Both BoT comparisons gained
six net correct first matches, with Rank-1 intervals that include zero.

On OSNet, camera 4 had the only negative mAP point estimates for camera-aware
versus ordinary neighborhoods at both expansion settings. With expansion on,
larger AP losses outweighed the more frequent gains. Both intervals include
zero, making camera 4 a lead for error analysis. Camera 3 gained mAP and net
correct first matches at both settings.

The [Project 3 results](project-3.md) give the full comparisons and link to the replay.

## Reproduce the OSNet comparison

The [compact transfer records](experiments/market1501-osnet-transfer/README.md)
preserve original metrics, per-query outcomes, and benchmark configuration.

Follow the [setup and download instructions](../README.md#3-setup).
This command reconstructs the evaluated configurations; it is not the original recorded invocation.
Checkpoint filenames are placeholders. Match downloaded weights to the hashes below.

```bash
uv sync --locked
uv run reid-baseline benchmark \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/market.pth osnet_x1_0 squared_euclidean \
  --checkpoint /path/to/msmt.pth osnet_x1_0 squared_euclidean \
  --checkpoint /path/to/ain-msmt.pth osnet_ain_x1_0 cosine \
  --checkpoint /path/to/multi.pth.tar osnet_x1_0 cosine \
  --checkpoint /path/to/multi-ain.pth.tar osnet_ain_x1_0 cosine \
  --device mps \
  --batch-size 64 \
  --output results/reproduce-baseline
```

Choose a new output directory. Use `--device auto` on another platform.

<details>
<summary>Checkpoint SHA-256 hashes</summary>

| Checkpoint | SHA-256 |
| --- | --- |
| OSNet, Market-1501 | `2809d3227f7d078f6045f7feb874a34d0684f0e0057b264b99adccf7d4519154` |
| OSNet, MSMT17 combineall | `48df972f72887b95cf3b43b3a07c3a7d2398381aea0f9cae64a7ef11d512b727` |
| OSNet-AIN, MSMT17 | `8a07e8da38946f7cee37f4561617bf8b6d2fe8f3a4027852893ea092e46d919f` |
| OSNet, multi-source | `53cb9f42394254105fcb1cc786f6c1b2fb1b06ef0c4cc1ea7112feaea2888515` |
| OSNet-AIN, multi-source | `2f38acc25e28cb29407635db2be315edc08d5457a904b72a9a11e427f41f3242` |

</details>
