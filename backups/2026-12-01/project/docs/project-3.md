# Project 3: Camera-aware re-ranking at equal candidate budgets

Project 2 [reproduced CA-Jaccard](ca-jaccard-reproduction.md). On OSNet, the
full method had higher observed Rank-1 and lower mAP than ordinary re-ranking.
Project 3 asks whether allocating the same number of candidates by camera
retrieves more views of the correct person. A separate ablation measures
the effect of restoring reciprocal-set expansion.

All evaluations used the same Market-1501 test split of **3,368 queries**, **750
identities**, and **15,913 gallery images** after junk removal. Every query scored.

## 1. Camera coverage at a fixed budget

For each query or gallery image, pooled selection takes the 25 nearest
other images. Camera-aware selection reserves five slots for its own camera
and 20 for all other cameras combined. Both methods start with exactly 25
non-self candidates before reciprocal filtering. Global reciprocal-set
expansion uses a cutoff of 10 and requires more than two-thirds overlap.
Later local query expansion stays at 2 same-camera and 4 other-camera
neighbors, with fusion weight 0.3.

The primary outcome is the mean number of distinct gallery cameras that
provide a correct match among the top five results. Rank-5 measures whether
those five results include any correct match. The table gives camera-aware
minus pooled changes and pointwise 95% intervals from 10,000 paired
identity resamples.

| Outcome | OSNet | BoT |
| --- | ---: | ---: |
| Correct cameras per query in top five | +0.034 [+0.017, +0.051] | +0.027 [+0.012, +0.043] |
| mAP (percentage points) | +0.155 [+0.059, +0.278] | +0.217 [+0.129, +0.337] |
| Rank-5 (percentage points) | 0.000 [−0.179, +0.178] | +0.238 [+0.059, +0.476] |
| Rank-1 (percentage points) | 0.000 [−0.264, +0.212] | +0.386 [+0.147, +0.708] |

Both setups matched more distinct gallery cameras in the top five. On OSNet,
406 queries gained camera coverage and 307 lost it. Rank-5 gained
five correct queries and lost five, so its aggregate value stayed flat.
BoT uses cosine distance and OSNet uses squared Euclidean distance. The
contrasts hold distance fixed within each setup.

![Paired camera coverage, mAP, and Rank-5 changes at equal budgets](figures/market1501-bot-osnet-matched-neighbor-budget--paired-effects--v01.png)

The heatmap shows changes in top-five hits for each query and gallery
camera pair. Each cell uses queries with at least one eligible positive
from that gallery camera. OSNet queries from camera 4 had observed gains
of 5.2 and 5.0 percentage points toward gallery cameras 5 and 6.

![Directional top-five camera coverage changes on BoT and OSNet](figures/market1501-bot-osnet-matched-neighbor-budget--camera-pair-change--v01.png)

### 1.1 Real versus shuffled initial groups on OSNet

Three fixed shuffles changed only the camera group IDs used to choose and
test reciprocity for the initial 5+20 candidates. Group sizes stayed fixed
within the query and gallery splits. The cutoff of 10, later 2+4 expansion,
and scoring protocol stayed fixed. Later expansion and scoring used true
camera IDs. About 97% of graph nodes changed at least one initial candidate
under each shuffle.

The table shows changes in correct cameras per query in the top five.
Brackets give pointwise 95% paired identity-bootstrap intervals.

| Shuffled grouping | Shuffle minus pooled | Real minus shuffle |
| --- | ---: | ---: |
| Seed 17 | +0.009 [−0.009, +0.027] | +0.025 [+0.006, +0.043] |
| Seed 53 | +0.007 [−0.010, +0.025] | +0.026 [+0.007, +0.046] |
| Seed 101 | +0.018 [+0.001, +0.035] | +0.016 [−0.002, +0.035] |
| Mean of three shuffles | +0.012 [−0.002, +0.026] | **+0.022 [+0.007, +0.038]** |

True groups had higher observed coverage than all three shuffles. The
positive interval against their mean supports a role for the real labels
in initial candidate selection. The mean shuffle gain over pooling was
uncertain. Against the shuffle mean, the mAP difference was +0.079
percentage points, and the mAP, Rank-1, and Rank-5 intervals crossed zero.
These intervals describe the fixed OSNet graphs and three assignments.

## 2. BoT reciprocal-set expansion

Compared expansion on and off within ordinary and camera-aware reciprocal
neighborhoods. All four conditions used saved BoT BNNeck features, cosine
distance, camera-aware local query expansion, and the same fusion weight.

| Initial neighborhoods | Augmentation | mAP | Rank-1 |
| --- | --- | ---: | ---: |
| Ordinary | Off | 94.297% | 96.259% |
| Ordinary | On | 94.486% | 96.437% |
| Camera-aware | Off | 94.545% | 96.259% |
| Camera-aware | On | 94.723% | 96.437% |

Expansion increased mAP under both constructions. The table gives on-minus-off
effects in percentage points and paired 95% intervals.

| Initial neighborhoods | ΔmAP | ΔRank-1 | Rank-1 gains / losses |
| --- | ---: | ---: | ---: |
| Ordinary | +0.189 [+0.127, +0.266] | +0.178 [−0.059, +0.482] | 12 / 6 |
| Camera-aware | +0.179 [+0.110, +0.259] | +0.178 [0.000, +0.390] | 9 / 3 |

Restoring expansion improved mAP even with camera-aware neighbor selection in
place. The gain repeated across BoT and OSNet on the same Market-1501 split,
supporting expansion as a separate factor in re-ranking comparisons.

On BoT, the camera-aware mAP gain minus the ordinary gain was **−0.011 points**
[−0.069, +0.052]. Both Rank-1 intervals include zero. Rank-3 improved only
with camera-aware neighborhoods, and Rank-5 and Rank-10 stayed flat in both
comparisons. The practical benefit depends on how many results users review.

## 3. OSNet by query camera

### 3.1 Camera-aware versus ordinary neighborhoods

Each column holds reciprocal-set expansion fixed. The comparison changes the
initial camera partition and neighborhood sizes together. Later camera-aware
query expansion stays fixed. mAP differences are in percentage points.

| Query camera | Queries | ΔmAP off | ΔmAP on | Rank-1 gains / losses off | Rank-1 gains / losses on |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 668 | +0.246 | +0.022 | 3 / 3 | 1 / 4 |
| 2 | 530 | +0.312 | +0.067 | 3 / 4 | 2 / 4 |
| 3 | 717 | +0.225 | +0.232 | 3 / 1 | 2 / 1 |
| 4 | 248 | −0.042 | −0.157 | 0 / 3 | 1 / 3 |
| 5 | 622 | +0.193 | +0.111 | 2 / 4 | 2 / 2 |
| 6 | 583 | +0.221 | +0.036 | 6 / 4 | 3 / 2 |

Camera 4 had the only negative mAP point estimates in both columns. With
expansion on, 64 queries gained AP and 56 lost AP. Losses averaged 3.057 points
among affected queries, while gains averaged 2.065. The larger losses explain
the negative mean. Both mAP intervals include zero, so camera 4 is a lead for
inspecting regressions. Camera 3 gained mAP and net correct first matches at
both settings.

### 3.2 Expansion within each construction

Each column compares expansion on versus off within one neighborhood construction.

| Query camera | ΔmAP ordinary | ΔmAP camera-aware | Rank-1 gains / losses ordinary | Rank-1 gains / losses camera-aware |
| --- | ---: | ---: | ---: | ---: |
| 1 | +0.465 | +0.241 | 2 / 0 | 0 / 1 |
| 2 | +0.230 | −0.016 | 1 / 1 | 1 / 2 |
| 3 | +0.318 | +0.326 | 2 / 1 | 0 / 0 |
| 4 | +0.463 | +0.347 | 0 / 2 | 1 / 2 |
| 5 | +0.406 | +0.324 | 0 / 2 | 2 / 2 |
| 6 | +0.569 | +0.385 | 5 / 1 | 4 / 1 |

Camera 6 had the largest mAP gain in both columns. With camera-aware
neighborhoods, camera 4 gained 0.347 mAP points and lost one net correct first
match. The camera rows are paired summaries within each query camera. The
pointwise intervals condition on the fixed checkpoints, gallery, and graphs.

## 4. Reproduce the results

The [matched-budget study record](../.codex/artifacts/2026-11-04/ca-jaccard-followups/augmentation-001/osnet-camera-pairs/matched-neighbor-budget/bot-comparison/README.md)
provides the saved paired results, camera-pair denominators, and replay commands.
The [shuffle protocol](../.codex/artifacts/2026-11-04/ca-jaccard-followups/augmentation-001/osnet-camera-pairs/matched-neighbor-budget/camera-shuffle/protocol.md)
and [paired shuffle results](../.codex/artifacts/2026-11-04/ca-jaccard-followups/augmentation-001/osnet-camera-pairs/matched-neighbor-budget/camera-shuffle/summary.json)
record the fixed assignments, complete contrasts, and replay settings.

The [experiment record](experiments/market1501-reciprocal-expansion/README.md)
specifies the checkpoints, the four conditions for each encoder, and the commands
for the expansion comparison and OSNet query-camera breakdown.
