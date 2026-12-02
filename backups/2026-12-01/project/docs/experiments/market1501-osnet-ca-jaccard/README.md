# Market-trained OSNet CA-Jaccard evaluation

[Results and CMC curves](../../experiment-log.md#10-osnet-ca-jaccard-ablations).

Reused the Market-trained OSNet-x1.0 embeddings from [experiment 2](../../experiment-log.md#2-market-trained-reference).
The [checkpoint instructions](../market1501-osnet-k-reciprocal/README.md) identify the weights and SHA-256 hash.
The checkpoint was trained on Market-1501 training identities and evaluated on separate test identities.

**Original run revision:** `371a254749fa78cc2808a5412935ad10ab10e58e`.

One CPU process per variant on Apple M5, with 24 GiB system memory.
Times cover the evaluation command after imports, including saving.
Peak RSS covers each evaluation process.

| Configuration | Time (seconds) | Peak RSS (GiB) |
| --- | ---: | ---: |
| Camera-aware neighborhoods | 110.75 | 3.09 |
| Camera-aware expansion | 150.79 | 2.98 |
| Full CA-Jaccard | 116.70 | 4.02 |

## Reproduce the runs

Use the current CLI from the repository root after [setup](../../../README.md#3-setup).
Choose new output directories.

```bash
uv run reid-baseline extract \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/osnet-market.pth \
  --architecture osnet_x1_0 \
  --output results/reproduce-osnet-market/extraction

for variant in neighborhoods expansion both; do
  case "$variant" in
    neighborhoods) component_flags=(--camera-neighbors 5 20 --global-expansion 6) ;;
    expansion) component_flags=(--global-neighbors 20 --camera-expansion 2 4) ;;
    both) component_flags=(--camera-neighbors 5 20 --camera-expansion 2 4) ;;
  esac
  uv run reid-baseline evaluate \
    --extraction results/reproduce-osnet-market/extraction \
    --distance squared_euclidean \
    --rerank ca_jaccard \
    "${component_flags[@]}" --lambda-value 0.3 \
    --batch-size 64 \
    --output "results/reproduce-osnet-ca-jaccard/$variant"
done
```

## Regenerate the figures

```bash
uv run reid-baseline plot \
  --run docs/experiments/market1501-bot-direct/osnet-market-reference --label "OSNet-x1.0 Market" \
  --run docs/experiments/market1501-osnet-k-reciprocal --label "OSNet-x1.0 Market" \
  --run docs/experiments/market1501-osnet-ca-jaccard/neighborhoods --label "OSNet-x1.0 Market" \
  --run docs/experiments/market1501-osnet-ca-jaccard/expansion --label "OSNet-x1.0 Market" \
  --run docs/experiments/market1501-osnet-ca-jaccard/both --label "OSNet-x1.0 Market" \
  --output results/reproduce-osnet-ca-jaccard/curves
```
