# CA-Jaccard reproduction

**Completed:** direct retrieval, ordinary k-reciprocal, and CA-Jaccard component ablations on BoT and Market-trained OSNet.

This study investigates **cross-camera person re-identification** on
**Market-1501** using fixed features from RGB person images. It reproduces
CA-Jaccard and tests its two camera-aware components on BoT and the Project 1
OSNet baseline.

## Contents

1. [Objective and motivation](#1-objective-and-motivation)
2. [Method and pipeline scope](#2-method-and-pipeline-scope)
3. [Published and measured results](#3-published-and-measured-results)
4. [Experimental design](#4-experimental-design)
5. [Reproducibility](#5-reproducibility)
6. [Results and interpretation](#6-results-and-interpretation)
7. [Further investigations](#7-further-investigations)

## 1. Objective and motivation

Can camera-aware re-ranking improve retrieval beyond ordinary k-reciprocal
re-ranking? Which components account for the difference?

Images from the same camera can dominate the nearest neighbors because they
share lighting or background. These neighbors may depict different people and
displace correct matches from other cameras.

**Hypothesis:** selecting and combining neighbors using camera labels improves
retrieval. The component ablations tested this hypothesis on BoT and OSNet.

## 2. Method and pipeline scope

**Publication:** Yiyu Chen, Zheyi Fan, Zhaoru Chen, and Yixuan Zhu,
[*CA-Jaccard: Camera-aware Jaccard Distance for Person Re-identification*](https://openaccess.thecvf.com/content/CVPR2024/html/Chen_CA-Jaccard_Camera-aware_Jaccard_Distance_for_Person_Re-identification_CVPR_2024_paper.html),
**CVPR 2024**, pp. 17532–17541.
[Official implementation](https://github.com/chenyiyuu/CA-Jaccard).

CA-Jaccard changes **matching and ranking** after feature extraction:

- **Camera-aware reciprocal neighborhoods:** select neighbors from separate within-camera and cross-camera rankings.
- **Camera-aware local query expansion:** combine neighborhood encodings using camera relationships.

The paper used the same defaults for clustering and re-ranking. Its reciprocal
cutoffs are **5 within-camera** and **20 cross-camera**. Local query expansion
uses **2 within-camera** and **4 cross-camera** neighbors. The authors selected
these values using mAP sweeps on Market-1501 and MSMT17. The best split for
top-five camera coverage remains open. [Implementation details](https://arxiv.org/html/2311.10605v2#S4.SS2) · [Parameter analysis](https://arxiv.org/html/2311.10605v2#S4.SS6)

The reference-style implementation reads `k+1` slots from each ranking. A
cross-camera list excludes the image itself, so a cutoff of 20 examines
21 candidates. The exact-budget comparison uses five same-camera and
20 cross-camera candidates, all excluding self.

The resulting encodings define contextual distances for ranking gallery images.
The study keeps pretrained features fixed while comparing ranking methods.
Market-trained **Bag of Tricks (BoT)** reproduces the paper’s starting baseline.
**Market-trained OSNet** provides the [same-dataset comparison](experiment-log.md#2-market-trained-reference);
other OSNet checkpoints measure **cross-dataset transfer**.

## 3. Published and measured results

Published BoT scores come from [Tables 2 and 3 of the paper](https://arxiv.org/html/2311.10605v2).
Scores are percentages; differences are percentage points against the rounded
published values. ECN remains a published reference and has not been evaluated here.

| Method | Published mAP | Measured mAP | mAP difference | Published Rank-1 | Measured Rank-1 | Rank-1 difference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Direct retrieval | 85.9 | 85.95 | +0.05 | 94.5 | 94.63 | +0.13 |
| Ordinary k-reciprocal | 94.2 | 94.16 | −0.04 | 95.4 | 95.43 | +0.03 |
| Camera-aware neighborhoods | 94.4 | 94.37 | −0.03 | 95.7 | 95.64 | −0.06 |
| Camera-aware expansion | 94.3 | 94.49 | +0.19 | 95.7 | 96.44 | +0.74 |
| Full CA-Jaccard | 94.5 | 94.54 | +0.04 | 96.2 | 96.26 | +0.06 |
| ECN (reference only) | 94.4 | — | — | 95.9 | — | — |

Expansion alone exceeded the published result by **0.19 mAP points** and
**0.74 Rank-1 points**. Explaining this difference remains a reproduction question.

### 3.1. Checkpoint and features

The [original BoT repository](https://github.com/michuanhaohao/reid-strong-baseline)
links a [Market-1501 ResNet-50 checkpoint](https://drive.google.com/drive/folders/1hn0sXLZ5yJcxtmuY-ItQfYD7hBtHwt7A)
used for the direct-retrieval run. The
[run record](experiments/market1501-bot-direct/provenance.json) identifies the
downloaded weights, extraction settings, and evaluation environment.

BoT extraction uses
[BoT revision 3da7e6f](https://github.com/michuanhaohao/reid-strong-baseline/tree/3da7e6f03164a92e696cb6da059b1cd771b0346d):

- ResNet-50 with last stride 1 and the reference backbone's omitted stem ReLU.
- 2,048-value features after BNNeck, saved before L2 normalization.
- RGB, 256×128 resize, and ImageNet normalization from `configs/softmax_triplet.yml`.
- Cosine evaluation, equivalent in ranking to the authors' normalized squared Euclidean distance.

Ordinary k-reciprocal evaluation uses the
[pinned Torchreid implementation](https://github.com/KaiyangZhou/deep-person-reid/blob/f8cd150fdf77e8d9e1ed143b7f308c2c609ded50/torchreid/utils/rerank.py).

### 3.2. Reference agreement

**Reference agreement.** On a fixed sample of **96 queries and 384 gallery
images**, all four component combinations produced identical distances,
rankings, and per-query outcomes to the
[pinned author implementation](https://github.com/chenyiyuu/CA-Jaccard/blob/979a1f09a3f7ff3bcadece6a27ab670f316a9318/caj/utils/rerank.py).
The comparison reused saved BoT features and supplied identical cosine-distance
matrices, camera labels, and recorded settings. This sample check establishes
implementation agreement on those inputs; the full-split discrepancy remains unresolved.

With custom expansion sizes, this implementation selects the nearest neighbors
specified by Equation 12. The author code can reach beyond its sorted prefix
when those sizes exceed the neighborhood partition. The agreement check used
the recorded study settings.

Using normalized squared Euclidean inputs instead of cosine changed re-ranked
distances by at most `4.2e-7` on this sample. Three query rankings changed, but
AP and first-correct ranks remained identical for every query.

## 4. Experimental design

### 4.1. Published-reference comparison

The fixed-feature reproduction compares direct retrieval, ordinary k-reciprocal,
and CA-Jaccard on the standard Market-1501 single-query split.

The paper specifies these CA-Jaccard neighborhood sizes:

| Component | Intra-camera | Inter-camera |
| --- | ---: | ---: |
| Reciprocal neighborhoods | 5 | 20 |
| Local query expansion | 2 | 4 |

The recorded runs use `k1=20`, `k2=6`, and `lambda=0.3`, with the paper's
expansion sizes 2 and 4. The
[pinned author test script](https://github.com/chenyiyuu/CA-Jaccard/blob/979a1f09a3f7ff3bcadece6a27ab670f316a9318/test.py)
defaults to `k1=30` and expansion sizes 3 and 3. Script defaults alone do not
identify the settings behind each published ablation.

The expansion-only condition retains ordinary reciprocal neighborhoods, so
`k1` affects its results. A matched comparison of these configurations on fixed
BoT features is a next step for explaining the published-score difference.

### 4.2. Component ablations and OSNet comparison

| Condition | Reciprocal neighborhoods | Local query expansion | What it establishes |
| --- | --- | --- | --- |
| Direct retrieval | — | — | Performance before contextual re-ranking |
| Ordinary k-reciprocal | Ordinary | Ordinary | Benefit of contextual re-ranking without camera-aware components |
| Camera-aware neighborhoods only | Camera-aware | Ordinary | Contribution of neighborhood construction |
| Camera-aware expansion only | Ordinary | Camera-aware | Contribution of expansion |
| Full CA-Jaccard | Camera-aware | Camera-aware | Combined effect of both components |

Each camera-aware component was compared with ordinary k-reciprocal re-ranking.
The combined gain was compared with the sum of individual gains to assess interaction.

At the recorded settings, combined gains fell below the sum of separate gains.
Interaction equals full minus neighborhoods-only minus expansion-only plus ordinary re-ranking.

| Checkpoint | mAP interaction (points) | Rank-1 interaction (points) |
| --- | ---: | ---: |
| BoT | −0.15 | −0.39 |
| Market-trained OSNet | −0.13 | −0.36 |

The same comparisons used fixed **OSNet** embeddings from Project 1.
Within each checkpoint, the ranking methods used identical features to isolate
their effects from differences in architecture or training recipe.

The [OSNet control experiment](experiment-log.md#8-osnet-k-reciprocal-re-ranking)
records direct and ordinary k-reciprocal results for the Market-trained checkpoint.

### 4.3. Fair comparison

- Fixed embeddings, input distance, image order, and query/gallery membership within each checkpoint.
- Applied identical gallery filtering and filename tie-breaking rules.
- Evaluated all 3,368 queries against 15,913 gallery images; none were skipped.

Scoring excludes junk identity `-1` and gallery images sharing the query's
identity and camera. Distractor identity `0` remains.

Neighborhood construction jointly uses all query and gallery features, including
same-person/same-camera candidates. Identity labels only score the resulting rankings;
camera labels guide neighborhood construction and expansion. Scoring exclusions apply afterward.

## 5. Reproducibility

The [extraction and evaluation examples](../README.md#4-commands) cover OSNet
and BoT, including ordinary k-reciprocal and independently selectable CA-Jaccard components.

Exact commands and saved records accompany each experiment:

- [BoT direct retrieval](experiments/market1501-bot-direct/README.md).
- [BoT k-reciprocal re-ranking](experiments/market1501-bot-k-reciprocal/README.md).
- [BoT CA-Jaccard ablations](experiments/market1501-bot-ca-jaccard/README.md).
- [OSNet k-reciprocal re-ranking](experiments/market1501-osnet-k-reciprocal/README.md).
- [OSNet CA-Jaccard ablations](experiments/market1501-osnet-ca-jaccard/README.md).

The run READMEs identify source features or checkpoint records and explain
runtime measurements. Saved metrics, per-query outcomes, and camera summaries
support the [CMC plotting commands](../README.md#6-plot-retrieval-curves) and further analysis.

The [paired comparison record](experiments/market1501-paired-comparisons/README.md#reproduce-one-comparison)
links the saved results and shows how to recalculate an interval.

For new experiments, retain:

- Exact commands, checkpoint SHA-256 hashes, and the code revision.
- Preprocessing, feature layer, normalization, distance, and re-ranking settings.
- Numerical precision, hardware, elapsed runtime, peak memory, and measurement scope.

## 6. Results and interpretation

**BoT reproduction.** Full CA-Jaccard reached **94.54% mAP** and **96.26% Rank-1**,
closely matching the published 94.5% and 96.2%. It improved ordinary
k-reciprocal by 0.38 mAP points and 0.83 Rank-1 points.

**Project 1 comparison.** On Market-trained OSNet, full CA-Jaccard improved direct
retrieval by **10.17 mAP points** and **1.22 Rank-1 points**. Against ordinary
k-reciprocal, it lost 0.19 mAP points while gaining 0.48 Rank-1 points.

**Component findings.** Among the original five conditions, expansion alone
achieved the highest observed Rank-1 on both backbones. Full CA-Jaccard had
the highest BoT mAP; ordinary k-reciprocal had the highest OSNet mAP.
These point estimates do not establish a complete ordering of the methods.

### Paired uncertainty

Against ordinary k-reciprocal re-ranking, full CA-Jaccard's paired intervals
for mAP and Rank-1 were above zero on BoT and included zero on OSNet. On OSNet,
camera-aware query expansion alone had a positive Rank-1 interval, while its
mAP interval included zero. These pointwise 95% intervals apply to the saved
evaluations under their fixed settings.

See the [BoT](experiment-log.md#bot-paired-differences) and
[OSNet](experiment-log.md#osnet-paired-differences) results in the experiment log
and the [full record of 19 comparisons](experiments/market1501-paired-comparisons/README.md).

### Exploratory reciprocal-set expansion

Restoring ordinary reciprocal-set expansion to camera-aware neighborhoods
reached **93.15% mAP** and **95.28% Rank-1** on the same OSNet features.
Against camera-aware neighborhoods, Rank-5 declined **0.178 points**, with
interval **[−0.388, −0.029]**. The mAP improvement therefore accompanies a
rank tradeoff. This post-hoc diagnostic remains separate from the published
CA-Jaccard ablation.

The [restoration experiment](experiment-log.md#11-osnet-reciprocal-set-expansion)
records the intervention, query recovery, and remaining regressions.

The [experiment log](experiment-log.md#9-bot-ca-jaccard-ablations) records the full
ablation results, query changes, camera breakdowns, and CMC curves.
Potential avenues for exploration appear in the
[OSNet neighborhood analysis](experiment-log.md#camera-aware-neighborhoods-interpretation).

## 7. Further investigations

These follow-ups use saved OSNet embeddings and the original Market-1501 gallery.
The [results record](experiments/market1501-ca-jaccard-followups/README.md)
contains the measured effects, commands, and settings for each question below.

### 7.1. Distance on fixed embeddings

Does the distance choice change what CA-Jaccard adds over ordinary
k-reciprocal? Cosine may change which correct cross-camera matches enter the
neighborhoods, altering the effect of each camera-aware component.

Repeat the five OSNet ranking conditions with cosine on the same embeddings,
queries, and gallery. Keep filtering and re-ranking settings fixed. Compare each
variant with ordinary k-reciprocal under the same distance, then compare those
gains and losses across distances. Testing whether distance explains part of the
BoT–OSNet difference requires both checkpoints under both distances.

### 7.2. Real and shuffled camera groups

Do real camera groups improve retrieval beyond arbitrary groups of the same
size? The hypothesis is that real groups recover useful cross-camera matches.

Compare full CA-Jaccard with true assignments, several fixed image-level
shuffles that preserve group sizes, and ordinary k-reciprocal. Use shuffled
assignments only in re-ranking and keep true camera IDs for scoring. The
shuffled runs test whether the actual grouping matters. The ordinary control
shows whether using camera groups improves on the existing method.

### 7.3. Which neighbors change the ranking?

What changes when we add camera-aware reciprocal neighborhoods to camera-aware
query expansion? Expansion alone had the highest observed Rank-1 on both
checkpoints, but the paired Rank-1 intervals against the full method include zero.

One hypothesis is that camera-aware neighborhoods drop some correct matches
that ordinary reciprocal-set expansion would retain. Compare the full method
with expansion alone, trace correct and incorrect neighbors added or removed,
and check first-match rank and AP across gains and losses. The earlier
505 AP regressions describe [neighborhoods-only versus ordinary re-ranking](experiment-log.md#camera-aware-neighborhoods-interpretation).

### 7.4. OSNet checkpoint transfer

Does a finding from Market-trained OSNet repeat with MSMT17-trained OSNet-x1.0?
A result that persists with the second checkpoint would show that the effect
extends beyond the original feature set on Market-1501.

Choose the finding and freeze the settings before evaluating the second
checkpoint. Use the same Market-1501 queries, gallery, and scoring protocol.
This compares training setups on the same target dataset, with differences
between training recipes still in play.
