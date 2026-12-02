# Reproduce the Market-1501 reciprocal-set expansion study

The [Project 3 report](../../project-3.md) gives the BoT comparison and OSNet
query-camera results. This replay builds all four conditions for each encoder.
The comparison commands can also use saved evaluations from the same extraction.

## 1. Match the inputs

Use the [project setup and Market-1501 download instructions](../../../README.md#3-setup).
The two models use Market-1501 training identities. Evaluation uses 3,368
queries from 750 separate test identities and 15,913 gallery images.

| Checkpoint | Architecture | Distance |
| --- | --- | --- |
| [Market-trained BoT](../market1501-bot-direct/README.md) | `bot_resnet50` | Cosine |
| [Market-trained OSNet](../../experiment-log.md#reproduce-the-osnet-comparison) | `osnet_x1_0` | Squared Euclidean |

Check downloaded weights against these SHA-256 digests.

| Checkpoint | SHA-256 |
| --- | --- |
| BoT | `ce179f4f5b1458f6bc5309ab23700c430c4b51bc60b573ddddf59479673137d0` |
| OSNet | `2809d3227f7d078f6045f7feb874a34d0684f0e0057b264b99adccf7d4519154` |

The ranking and scoring code matches revision
`916c19ce65da39c3fa4c175129610bb7c564244a`. Run the commands below in Bash
from the project root. If the source or lockfile check reports changes, use
a separate checkout at that revision and copy this experiment directory there.

```bash
set -euo pipefail
revision=916c19ce65da39c3fa4c175129610bb7c564244a
git diff --exit-code "$revision" -- src/reid_baseline uv.lock
uv sync --locked

record=docs/experiments/market1501-reciprocal-expansion
run=results/project-3-replay
dataset=/path/to/Market-1501-v15.09.15
bot_checkpoint=/path/to/market_resnet50_model_120_rank1_945.pth
osnet_checkpoint=/path/to/market_osnet_x1_0.pth

mkdir -p results
mkdir "$run"
shasum -a 256 "$bot_checkpoint" "$osnet_checkpoint"

uv run --locked reid-baseline extract \
  --dataset-root "$dataset" --checkpoint "$bot_checkpoint" \
  --architecture bot_resnet50 --batch-size 64 --device mps \
  --output "$run/bot/extraction"

uv run --locked reid-baseline extract \
  --dataset-root "$dataset" --checkpoint "$osnet_checkpoint" \
  --architecture osnet_x1_0 --batch-size 64 --device mps \
  --output "$run/osnet/extraction"
```

Use `--device auto` if MPS is unavailable. Rebuild all four conditions for
each regenerated extraction. The original local paths were
`results/2026-10-24/bot-market1501-direct/extraction` for BoT and
`results/2026-10-24/ca-jaccard-investigation/inputs/osnet-extraction` for OSNet.
To reuse them, compare the SHA-256 of `embeddings.npz` with the corresponding
digest below and keep its original ordered image records.

| Recorded embeddings | SHA-256 |
| --- | --- |
| BoT | `f2b71adc53f3e4d87928e6eba9a2117af4f2258595b3cebf32d356e99dbea606` |
| OSNet | `42d8c22a9c3daf894822d99a356824b7296234eb828afbb08d1aa92ea5e94b07` |

The recorded `images.json` digest for both extractions is
`a117ce2fddfaf6658f82fc18ed64f7c49201ed6a5dfc5e8c78470dbc90c10689`.

## 2. Evaluate the four conditions

Fix the distance within each model, fusion at 0.3, and later camera-aware
local query expansion at 2 within-camera and 4 cross-camera neighbors.
Use 20 neighbors for ordinary reciprocal selection and 5 within-camera
plus 20 cross-camera for camera-aware selection.

Reciprocal-set expansion is the earlier operation. When enabled, it adds
global half-size reciprocal sets with overlap greater than two-thirds of
the smaller set. The [recorded patch](augmentation.diff) separates this
operation from the choice of neighborhood construction.

| Output directory | Initial neighborhoods | Reciprocal-set expansion |
| --- | --- | --- |
| `ordinary-off` | Ordinary | Off |
| `ordinary-on` | Ordinary | On |
| `camera-off` | Camera-aware | Off |
| `camera-on` | Camera-aware | On |

Apply the patch to a separate kernel file. The replay generates all four
conditions using that kernel. The model selects the distance and the replay
checks the checkpoint and ordered splits before scoring.

```bash
patch -s -o "$run/augmentation-kernel.py" \
  src/reid_baseline/ca_jaccard.py "$record/augmentation.diff"

for model in bot osnet; do
  model_run="$run/$model"
  for condition in ordinary-off ordinary-on camera-off camera-on; do
    uv run --locked python "$record/replay-expansion.py" evaluate \
      --extraction "$model_run/extraction" --model "$model" \
      --kernel "$run/augmentation-kernel.py" --condition "$condition" \
      --output "$model_run/$condition" 2>&1 | tee "$model_run/$condition.log"
  done
done
```

For an exact archived extraction, `ordinary-on` and `camera-off` correspond
to the saved `expansion` and `both` directories for
[BoT](../market1501-bot-ca-jaccard/README.md) and
[OSNet](../market1501-osnet-ca-jaccard/README.md). The analysis accepts these
controls by their [recorded output digests](archived-evaluations.json). Reuse
them only with evaluations from the exact recorded embeddings.

The two recorded BoT experimental runs took 138 and 180 seconds on an Apple
M5 CPU. Those times cover distance calculation, ranking, scoring, and metric
readback. The replay writes metrics, per-query outcomes, camera summaries,
and a condition record binding the inputs, kernel, and outputs.

## 3. Recompute the paired results

### 3.1 BoT augmentation effects and interaction

```bash
uv run --locked python "$record/replay-expansion.py" compare-interaction \
  --ordinary-off "$run/bot/ordinary-off" --ordinary-on "$run/bot/ordinary-on" \
  --camera-off "$run/bot/camera-off" --camera-on "$run/bot/camera-on" \
  --output "$run/paired/bot-interaction.json"
```

### 3.2 OSNet query-camera breakdown

```bash
uv run --locked python "$record/replay-expansion.py" compare-by-camera \
  --ordinary-off "$run/osnet/ordinary-off" --ordinary-on "$run/osnet/ordinary-on" \
  --camera-off "$run/osnet/camera-off" --camera-on "$run/osnet/camera-on" \
  --output "$run/paired/osnet-query-camera.json"
```

Both commands read saved outcomes. Each arm must match its archived output
digests or its replay condition record. The analyses require identical
embeddings and ordered splits across all four arms, along with matching query
order and skip status. They use 10,000 paired identity resamples, a 95%
pointwise interval, and seed 0. Multiply the saved score changes by 100 to read
them in percentage points.
