# COSC594 Biometrics: Person Re-identification

This repository studies person re-identification across camera views.

**Project 1** establishes a retrieval baseline, comparing pretrained models and
cross-dataset transfer on Market-1501. **Project 2** builds on those results to
reproduce CA-Jaccard re-ranking and investigate its camera-aware components.

## 1. Quick links

- [Project overview](#2-project-overview)
- [Setup](#3-setup)
- [Commands](#4-commands)
- [Evaluation](#5-evaluation)
- [Retrieval curves](#6-plot-retrieval-curves)
- [Benchmark results](#7-benchmark-results)
- [CA-Jaccard reproduction](docs/ca-jaccard-reproduction.md)
- [Project 3 results](docs/project-3.md)
- [Experiment log](docs/experiment-log.md)
- [Paired comparisons](docs/paired-comparisons.md)
- [Dataset reference](docs/contender-datasets.md)
- [Ideas and potential next steps](#8-ideas-and-potential-next-steps)

## 2. Project overview

### 2.1. Problem statement

The task is **cross-camera person re-identification**. Given an image of a
person, the system ranks images from other cameras so that images of the same
person appear first.

### 2.2. Datasets and biometric modality

The baseline uses **full-body visual appearance** in **visible-light RGB images**
as its biometric modality.
[Market-1501](https://zheng-lab-anu.github.io/Project/project_reid.html) is the
**current evaluation dataset**. A checkpoint trained on Market-1501 provides a
**same-dataset reference**, while checkpoints trained on other datasets measure
**cross-dataset transfer**.

Additional datasets would test transfer to other camera networks and extend
the task to video retrieval or person search:

- **Image retrieval:** MSMT17 and CUHK03.
- **Video retrieval:** MARS, LS-VID, and MEVID.
- **Person search:** CUHK-SYSU and PRW.

The [dataset reference](docs/contender-datasets.md) covers these candidates and
broader settings, including aerial views, infrared imagery, gait, and clothing changes.

### 2.3. Biometric pipeline and project scope

The baseline starts with pre-cropped person images and follows four stages:

1. **Preprocessing:** prepare the RGB person crops for feature extraction.
2. **Feature extraction:** extract embeddings with pretrained **OSNet** or
   **BoT ResNet-50** models.
3. **Matching and ranking:** compare query and gallery embeddings, optionally applying contextual re-ranking.
4. **Evaluation:** calculate retrieval metrics and inspect the ranked images.

### 2.4. Relevance and motivation

Person re-identification connects observations across cameras that do not share
a continuous field of view. Changes in **viewpoint, pose, lighting, occlusion,
image quality, and clothing** can make the same person look different. Comparing
checkpoints and datasets shows how well learned identity representations carry
over to new recording conditions.

### 2.5. Camera-aware re-ranking

Project 2 reproduces **CA-Jaccard**, a person re-identification method
published by Chen et al. at **CVPR 2024**. It uses camera labels to select and
combine neighbors during **matching and ranking**.

The [reproduction study](docs/ca-jaccard-reproduction.md) reports the
**Market-1501** experiments: published-reference comparisons using Bag of Tricks
(BoT), component ablations, and re-ranking on the OSNet baseline.

## 3. Setup

Install [uv](https://docs.astral.sh/uv/getting-started/installation/). The
project uses Python 3.12 and locked dependencies. From the project directory,
create the environment with:

```bash
uv sync --locked
```

Download [Market-1501](https://zheng-lab-anu.github.io/Project/project_reid.html)
and extract it. The dataset root must contain `query/` and `bounding_box_test/`.
Use the standard gallery, without the optional 500,000-image extension.

Download OSNet checkpoints from the [benchmark results](#7-benchmark-results)
or the original [BoT Market-1501 release](https://drive.google.com/drive/folders/1hn0sXLZ5yJcxtmuY-ItQfYD7hBtHwt7A).
Extraction defaults to plain OSNet-x1.0; evaluation defaults to squared Euclidean distance.

## 4. Commands

1. **Extract:** save embeddings from one checkpoint.
2. **Evaluate:** score those embeddings directly or apply contextual re-ranking.
3. **Inspect:** view query matches or plot CMC curves from saved results.
4. **Compare:** compare saved evaluations with paired intervals and AP-change summaries.

For several checkpoints, `benchmark` combines extraction and direct evaluation
and saves a comparison. Use `evaluate` on each saved extraction to test re-ranking.
Run `uv run reid-baseline COMMAND --help` for all options.

### 4.1. Extract embeddings

Process the standard query and gallery splits with one local checkpoint. The
output directory must be new:

```bash
uv run reid-baseline extract \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/checkpoint.pth \
  --architecture osnet_x1_0 \
  --output results/first-extraction
```

For the original BoT ResNet-50/BNNeck checkpoint:

```bash
uv run reid-baseline extract \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/market-bot.pth \
  --architecture bot_resnet50 \
  --output results/bot-extraction
```

Images are read in filename order, converted to RGB, resized to **256 high × 128
wide**, and normalized with ImageNet statistics. Each image produces one
float32 vector: **512 values for OSNet**, or **2,048 values after BNNeck for BoT**.
Vectors retain image-record order and are saved before L2 normalization.

Extraction automatically uses an available accelerator and otherwise runs on
CPU.

The extraction directory contains:

- `embeddings.npz`: query and gallery float32 arrays, one image per row.
- `images.json`: the dataset location and ordered image paths, identities, and
  cameras for both splits.
- `settings.json`: the model, feature layer, dimensions, checkpoint hash,
  preprocessing, device, batch size, and extraction time.

### 4.2. Evaluate saved embeddings

Evaluate the saved OSNet extraction. Choose a new result directory:

```bash
uv run reid-baseline evaluate \
  --extraction results/first-extraction \
  --output results/first-evaluation
```

For BoT, use cosine distance to match the authors' L2-normalized retrieval:

```bash
uv run reid-baseline evaluate \
  --extraction results/bot-extraction \
  --distance cosine \
  --output results/bot-evaluation
```

Choose `squared_euclidean` (the default) or `cosine` with `--distance`.
Cosine normalizes vectors during distance calculation; saved embeddings stay unchanged.
When distances are equal, gallery images are ordered alphabetically by filename.

To apply k-reciprocal re-ranking to the same saved BoT embeddings:

```bash
uv run reid-baseline evaluate \
  --extraction results/bot-extraction \
  --distance cosine \
  --rerank k_reciprocal \
  --k1 20 --k2 6 --lambda-value 0.3 \
  --output results/bot-k-reciprocal
```

Direct retrieval is the default (`--rerank none`). Re-ranking parameters:

| Option | Default | Meaning |
| --- | ---: | --- |
| `--k1` | 20 | Reciprocal neighborhood size for `k_reciprocal` |
| `--k2` | 6 | Query-expansion size for `k_reciprocal` |
| `--lambda-value` | 0.3 | Weight on normalized input distance for either re-ranking method |

For CA-Jaccard, use camera labels to select reciprocal neighbors and expand their encodings:

```bash
uv run reid-baseline evaluate \
  --extraction results/bot-extraction \
  --distance cosine \
  --rerank ca_jaccard \
  --camera-neighbors 5 20 --camera-expansion 2 4 \
  --output results/bot-ca-jaccard
```

Choose one option per component for CA-Jaccard ablations.

| Configuration | Reciprocal neighbors | Query expansion |
| --- | --- | --- |
| Both global | `--global-neighbors 20` | `--global-expansion 6` |
| Camera-aware neighborhoods only | `--camera-neighbors 5 20` | `--global-expansion 6` |
| Camera-aware expansion only | `--global-neighbors 20` | `--camera-expansion 2 4` |
| Full CA-Jaccard | `--camera-neighbors 5 20` | `--camera-expansion 2 4` |

An omitted component uses the camera-aware defaults shown above. Camera-aware
flags take the same-camera count first and the other-camera count second.

Re-ranking builds neighborhoods from all saved query and gallery vectors.
The [gallery exclusions](#52-gallery-filtering) apply when scoring the resulting rankings.
It runs on CPU with memory proportional to the square of the combined image count.
Reducing `--batch-size` does not reduce these dense allocations.

The evaluation directory contains:

- `metrics.json`: the distance measure, mAP, Rank-1/2/3/5/10, and evaluated and
  skipped query counts.
- `per-query.json`: AP and the one-based first correct rank for every query, in
  query order.
- `camera-metrics.json`: counts, mAP, and Rank-1/2/3/5/10 for each query camera.
- `result-provenance.json`: ordered gallery records and fingerprints for the saved scores.
- `manifest.json`: file sizes and hashes for the evaluation outputs.

Aggregate and camera reports also save the re-ranking parameters when enabled.
Evaluation saves metric fractions and prints overall and query-camera scores as percentages.
Queries with no same-identity gallery image after filtering have `null` AP and first-rank values
and are excluded from averages.

### 4.3. Benchmark checkpoints

Pass `--checkpoint` once per model. The command evaluates them in the supplied
order and gives each checkpoint its own result directory:

```bash
uv run reid-baseline benchmark \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/market-checkpoint.pth \
  --checkpoint /path/to/msmt-ain-checkpoint.pth osnet_ain_x1_0 cosine \
  --output results/first-benchmark
```

Checkpoint options:

- Repeat `--checkpoint` for each model.
- `--checkpoint PATH` uses `osnet_x1_0` and `squared_euclidean`.
- `--checkpoint PATH ARCHITECTURE DISTANCE` sets both values explicitly.
- Checkpoint filenames must have unique stems because each stem names its result
  directory.

Supported architectures: `osnet_x1_0`, `osnet_ibn_x1_0`, `osnet_ain_x1_0`, and `bot_resnet50`.
Supported distances: `squared_euclidean` and `cosine`.

Outputs:

- `<checkpoint>/`: the extraction and evaluation files described above. Each
  directory can be reused independently with `evaluate --extraction`.
- `comparison.json`: metrics and elapsed times for all checkpoints.
- `<checkpoint>/execution.json`: completion status, stage timings, and failure details.
- `<checkpoint>/manifest.json`: file sizes and hashes for the saved results.

A checkpoint is marked complete after its saved embeddings, image records, and
metrics pass validation. Reusing completed benchmark results checks the manifest
for missing or changed files.
Completed checkpoint results remain usable if a later evaluation fails or is
interrupted.

### 4.4. Inspect a query

Choose an exact filename from a completed benchmark checkpoint's query split.
Set `--run` to that checkpoint's result directory:

```bash
uv run reid-baseline query \
  --run results/first-benchmark/market-checkpoint \
  --query 0001_c1s1_001051_00.jpg \
  --output results/query-matches.png
```

- Reuses saved embeddings and the distance measure recorded by that evaluation.
- Supports direct retrieval; use CMC plots to inspect contextual re-ranking results.
- Requires the original dataset images at the saved location and a new PNG path.
- Shows up to five matches per camera, preserving ranks from the full filtered
  gallery. The query appears in its camera's row.
- Reports query AP and the number of correct matches shown out of all remaining
  same-identity gallery images. Border colors show score quality; green and red
  text distinguish matching and other identities.

### 4.5. Inspect benchmark status

Check a benchmark or one of its checkpoint directories:

```bash
uv run reid-baseline status --run results/first-benchmark
```

- Reports recorded states, progress, stage timings, and failure details as JSON.
- Verifies completed checkpoints and returns exit code 2 for missing, changed,
  or invalid results. Valid pending, running, failed, and cancelled records return 0.
- A recorded running state does not confirm that the process is still alive.

### 4.6. Compare saved evaluations

Use two evaluations with the same queries, gallery, and scoring protocol.
Choose a new output directory.

```bash
uv run reid-baseline compare-evaluations \
  --reference docs/experiments/market1501-bot-k-reciprocal \
  --candidate docs/experiments/market1501-bot-ca-jaccard/both \
  --output results/bot-full-vs-k-reciprocal-analysis
```

The command checks query alignment and rejects conflicting gallery fingerprints.
Older exports without gallery provenance produce an explicit warning.
It saves paired identity-bootstrap intervals and query-level changes.
See the [paired comparisons guide](docs/paired-comparisons.md) for settings,
outputs, and interpretation.

## 5. Evaluation

### 5.1. Comparing checkpoints

- All checkpoints are evaluated on Market-1501.
- Market-trained weights provide a same-dataset reference using held-out identities.
- Weights trained on other datasets measure cross-dataset transfer.
- Architecture, training recipes, and distance measures also vary, so these
  comparisons do not isolate the effect of training data.

### 5.2. Gallery filtering

- Exclude ambiguous detections labeled as junk identity `-1`.
- Retain distractor identity `0`.
- For each query, exclude gallery images with both the same identity and camera.
- Skip queries with no remaining same-identity match when calculating aggregate
  metrics.

### 5.3. Metrics

- **mAP:** mean average precision across evaluated queries.
- **AP:** average precision for one query, based on all correct matches in its ranking.
- **Rank-1/2/3/5/10:** percentage of evaluated queries with a correct match among
  the first 1, 2, 3, 5, or 10 results.

### 5.4. Query-camera breakdowns

Evaluation and benchmarking save and print a breakdown by query camera.
Each group uses the full gallery with the same filtering rules as the overall evaluation.

- Camera records appear in numeric order under `query_cameras` in `camera-metrics.json`.
- Each record includes total, evaluated, and skipped query counts.
- mAP and Rank-1/2/3/5/10 use only that camera's evaluated queries.
- Cameras with no evaluated queries retain their counts and have `null` scores.
- Terminal tables show percentages and use a dash for undefined scores.

## 6. Plot retrieval curves

Cumulative matching characteristic (CMC) curves show the percentage of evaluated
queries with a correct match within the first *k* results.

### 6.1. Plot a benchmark

```bash
uv run reid-baseline plot \
  --run results/first-benchmark \
  --output results/first-cmc
```

- Writes two PNGs: ranks 1–50 and the full range with a logarithmic horizontal axis.
- Reads saved metrics and per-query results; model weights and original images are unnecessary.
- Checks that per-query scores agree with the summary metrics and available manifests.
- Supports direct and re-ranked evaluations; legends identify the re-ranking method.
- Comparisons require matching query populations and skipped-query status.
- Optionally repeat `--label` once per curve to supply shorter legend labels.
- Use descriptive labels for standalone evaluations, which do not record the model architecture.
- The output directory must be new. Filenames group plots by dataset, models, and view.

### 6.2. Plot CMC curves for multiple evaluations

Repeat `--run` to plot separate evaluation or checkpoint directories together.
Provide labels in the same order as the curves.

```bash
uv run reid-baseline plot \
  --run results/msmt-evaluation --label "OSNet | MSMT17" \
  --run results/multi-evaluation --label "OSNet | MS+D+C" \
  --output results/transfer-cmc
```

## 7. Benchmark results

### 7.1. Official reference

These Market-1501 results and checkpoint downloads come from the
[Torchreid model zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO).

| Checkpoint | Training data | mAP | Rank-1 |
| --- | --- | ---: | ---: |
| [OSNet-x1.0](https://drive.google.com/file/d/1vduhq5DpN2q1g4fYEZfPI17MJeh9qyrA/view?usp=sharing) | Market-1501 | 82.60% | 94.20% |
| [OSNet-x1.0](https://drive.google.com/file/d/1IosIFlLiulGIjwW3H8uMRmx3MzPwf86x/view?usp=sharing) | MSMT17 | 37.50% | 66.60% |
| [OSNet-AIN-x1.0](https://drive.google.com/file/d/1SigwBE6mPdqiJMqhuIY4aqC7--5CsMal/view?usp=sharing) | MSMT17 | 43.30% | 70.10% |
| [OSNet-x1.0](https://drive.google.com/file/d/1QeQ4WC3i8YGb7Pzd5EX6kHLUUIoGIU_Z/view?usp=sharing) | MS+D+C | 44.20% | 72.50% |
| [OSNet-AIN-x1.0](https://drive.google.com/file/d/1nIrszJVYSHf3Ej8-j6DTFdWz8EnO42PB/view?usp=sharing) | MS+D+C | 45.80% | 73.30% |

`MS+D+C` combines MSMT17, DukeMTMC-reID, and CUHK03 for training, with
Market-1501 held out for evaluation.

### 7.2. Our results

| Checkpoint | Training data | Distance | mAP | Rank-1 | Rank-5 | Rank-10 |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| OSNet-x1.0 | Market-1501 | Squared Euclidean | 82.55% | 94.36% | 97.83% | 98.60% |
| OSNet-x1.0 | MSMT17 | Squared Euclidean | 37.37% | 66.33% | 80.29% | 85.75% |
| OSNet-AIN-x1.0 | MSMT17 | Cosine | 43.28% | 69.83% | 83.97% | 88.45% |
| OSNet-x1.0 | MS+D+C | Cosine | 44.30% | 72.62% | 85.93% | 90.38% |
| OSNet-AIN-x1.0 | MS+D+C | Cosine | 45.80% | 73.01% | 86.55% | 90.50% |
| BoT ResNet-50 | Market-1501 | Cosine | 85.95% | 94.63% | 98.22% | 98.99% |

All six direct-retrieval runs evaluated 3,368 queries against 15,913 gallery
images after junk removal, with no skipped queries. The five OSNet runs differ
from the official rounded values by at most 0.13 mAP points and 0.29 Rank-1 points.

The [BoT reproduction comparison](docs/ca-jaccard-reproduction.md#3-published-and-measured-results)
compares the measured baseline with its published reference. The
[experiment log](docs/experiment-log.md#6-bot-direct-retrieval-baseline) includes
full rank metrics, comparisons, and CMC curves.

### 7.3. BoT re-ranking comparison

All five evaluations use the same BoT embeddings, cosine distance, and Market-1501 splits.

| Method | mAP | Rank-1 | Rank-5 | Rank-10 |
| --- | ---: | ---: | ---: | ---: |
| Direct retrieval | 85.95% | 94.63% | 98.22% | 98.99% |
| K-reciprocal | 94.16% | 95.43% | 97.83% | 98.43% |
| Camera-aware neighborhoods | 94.37% | 95.64% | 97.92% | 98.60% |
| Camera-aware expansion | 94.49% | 96.44% | 97.95% | 98.52% |
| Full CA-Jaccard | 94.54% | 96.26% | 98.13% | 98.60% |

Full CA-Jaccard achieved the highest observed mAP; camera-aware expansion achieved
the highest observed Rank-1. Rank-5 and Rank-10 remained below direct retrieval.
The [reproduction page](docs/ca-jaccard-reproduction.md#3-published-and-measured-results)
compares published scores. The [experiment log](docs/experiment-log.md#9-bot-ca-jaccard-ablations)
records full rank metrics, query changes, and CMC curves.

### 7.4. OSNet re-ranking comparison

All five evaluations use the same Market-trained OSNet-x1.0 embeddings and squared
Euclidean distance.

| Method | mAP | Rank-1 | Rank-5 | Rank-10 |
| --- | ---: | ---: | ---: | ---: |
| Direct retrieval | 82.55% | 94.36% | 97.83% | 98.60% |
| K-reciprocal | 92.91% | 95.10% | 97.54% | 97.98% |
| Camera-aware neighborhoods | 92.86% | 95.31% | 97.62% | 98.10% |
| Camera-aware expansion | 92.90% | 95.72% | 97.62% | 97.95% |
| Full CA-Jaccard | 92.72% | 95.58% | 97.62% | 97.92% |

Among these five conditions, ordinary k-reciprocal retained the highest mAP;
camera-aware expansion achieved the highest Rank-1. The full method's point
estimates gained Rank-1 over ordinary re-ranking but lost mAP.
The [experiment log](docs/experiment-log.md#10-osnet-ca-jaccard-ablations)
includes all rank metrics, query changes, and CMC curves.

### 7.5. Paired intervals and AP changes

The paired intervals are conditional on the fixed gallery and ranking graph.

- BoT full-method mAP and Rank-1 gains remain positive within the conditional intervals.
- OSNet full-method mAP and Rank-1 difference intervals include zero.
- The exploratory OSNet hybrid improves mAP but reduces Rank-5 against camera-aware neighborhoods.

The [results record](docs/experiments/market1501-paired-comparisons/README.md)
contains all 19 comparisons. To run one, see
[Compare saved evaluations](#46-compare-saved-evaluations).

### 7.6. OSNet CA-Jaccard follow-ups

The follow-ups vary distance, shuffle camera groups, trace changes to neighbors,
and repeat one comparison with MSMT17-trained OSNet. See the
[results and reproduction commands](docs/experiments/market1501-ca-jaccard-followups/README.md).

## 8. Ideas and potential next steps

### 8.1. Research

- Compare [CAS re-ranking](docs/reranking-literature-review.md#28-cluster-aware-similarity-diffusion) with the existing k-reciprocal and CA-Jaccard baselines.
- Investigate SOLIDER and CLIP-ReID as additional person re-identification methods.
- Evaluate Duke-trained original BoT ResNet-50/BNNeck on Market-1501 for cross-dataset transfer.
- Evaluate MSMT17-trained FastReID BoT ResNet-50 on Market-1501 for cross-dataset transfer.
- Compare Market-trained FastReID BoT ResNet-50, ResNet-50-IBN, ResNeSt-50, and ResNet-101-IBN on Market-1501.
- Evaluate test-time augmentation strategies during extraction.
- Evaluate PCA whitening fitted on training embeddings for cross-domain
  retrieval.

### 8.2. Analysis

- Add precision–recall curves with per-query averaging and standard gallery filtering.
- Plot per-query AP distributions and paired changes between methods.
- Plot metrics by query camera and query-to-gallery camera pair.
- Plot same-identity and different-identity distance distributions by camera relationship.
- Plot neighborhood purity and camera composition before and after re-ranking.
- Plot retrieval accuracy against runtime and peak memory.

### 8.3. Engineering

- Standardize saved and printed phase runtimes and peak CPU/accelerator memory.
- Add mINP when reproducing papers that report it.
