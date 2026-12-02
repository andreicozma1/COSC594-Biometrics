# BoT CA-Jaccard evaluation

[Results and CMC curves](../../experiment-log.md#9-bot-ca-jaccard-ablations).

Reused the [Market-trained BoT extraction](../market1501-bot-direct/README.md).
The [checkpoint record](../market1501-bot-direct/provenance.json) identifies the weights and SHA-256 hash.
The checkpoint was trained on Market-1501 training identities and evaluated on separate test identities.

**Original run revision:** `371a254749fa78cc2808a5412935ad10ab10e58e`.

One CPU process per variant on Apple M5, with 24 GiB system memory.
Times cover the evaluation command after imports, including saving.
Peak RSS covers each evaluation process.

| Configuration | Time (seconds) | Peak RSS (GiB) |
| --- | ---: | ---: |
| Camera-aware neighborhoods | 126.98 | 3.85 |
| Camera-aware expansion | 127.18 | 3.77 |
| Full CA-Jaccard | 93.10 | 3.60 |

## Reproduce the runs

Use the current CLI from the repository root after [setup](../../../README.md#3-setup).
Choose new output directories.

```bash
for variant in neighborhoods expansion both; do
  case "$variant" in
    neighborhoods) component_flags=(--camera-neighbors 5 20 --global-expansion 6) ;;
    expansion) component_flags=(--global-neighbors 20 --camera-expansion 2 4) ;;
    both) component_flags=(--camera-neighbors 5 20 --camera-expansion 2 4) ;;
  esac
  uv run reid-baseline evaluate \
    --extraction results/2026-10-24/bot-market1501-direct/extraction \
    --distance cosine \
    --rerank ca_jaccard \
    "${component_flags[@]}" --lambda-value 0.3 \
    --batch-size 64 \
    --output "results/reproduce-bot-ca-jaccard/$variant"
done
```

## Regenerate the figures

```bash
uv run reid-baseline plot \
  --run docs/experiments/market1501-bot-direct/bot --label "BoT ResNet-50" \
  --run docs/experiments/market1501-bot-k-reciprocal --label "BoT ResNet-50" \
  --run docs/experiments/market1501-bot-ca-jaccard/neighborhoods --label "BoT ResNet-50" \
  --run docs/experiments/market1501-bot-ca-jaccard/expansion --label "BoT ResNet-50" \
  --run docs/experiments/market1501-bot-ca-jaccard/both --label "BoT ResNet-50" \
  --output results/reproduce-bot-ca-jaccard/curves
```
