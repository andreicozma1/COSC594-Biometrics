# Market-trained OSNet k-reciprocal evaluation

[Results and CMC curves](../../experiment-log.md#8-osnet-k-reciprocal-re-ranking).

Reused the Market-trained OSNet-x1.0 embeddings from
[experiment 2](../../experiment-log.md#2-market-trained-reference).
The checkpoint used Market-1501 training identities; evaluation uses separate test identities.

- **Code revision:** `7f9d5823b54e4db006d5b4e0a696c330969d3e1c`.
- **Evaluation time:** 129.12 seconds on CPU, excluding startup and saving.
- **Process peak RSS:** 3.64 GiB.

Peak RSS covers the shared process that evaluated direct retrieval before re-ranking.

Download the [original Market-trained OSNet-x1.0 checkpoint](https://drive.google.com/file/d/1vduhq5DpN2q1g4fYEZfPI17MJeh9qyrA/view?usp=sharing).
Its SHA-256 is `2809d3227f7d078f6045f7feb874a34d0684f0e0057b264b99adccf7d4519154`.

## Reproduce the run

Run from the repository root after [setup](../../../README.md#3-setup), using new
output directories:

```bash
uv run reid-baseline extract \
  --dataset-root /path/to/Market-1501-v15.09.15 \
  --checkpoint /path/to/osnet-market.pth \
  --architecture osnet_x1_0 \
  --output results/reproduce-osnet-market/extraction

uv run reid-baseline evaluate \
  --extraction results/reproduce-osnet-market/extraction \
  --distance squared_euclidean \
  --rerank k_reciprocal \
  --k1 20 --k2 6 --lambda-value 0.3 \
  --output results/reproduce-osnet-market/k-reciprocal
```

## Regenerate the figures

```bash
uv run reid-baseline plot \
  --run docs/experiments/market1501-bot-direct/osnet-market-reference \
  --label "OSNet-x1.0 Market direct" \
  --run docs/experiments/market1501-osnet-k-reciprocal \
  --label "OSNet-x1.0 Market" \
  --output results/reproduce-osnet-market/curves
```
