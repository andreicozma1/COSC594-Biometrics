# BoT k-reciprocal evaluation

[Results and CMC curves](../../experiment-log.md#7-bot-k-reciprocal-re-ranking).

Reused the [Market-trained BoT ResNet-50/BNNeck extraction](../market1501-bot-direct/README.md).
The [checkpoint record](../market1501-bot-direct/provenance.json) identifies the weights and SHA-256 hash.

- **Code revision:** `7f9d5823b54e4db006d5b4e0a696c330969d3e1c`.
- **Wall time:** 141.76 seconds on CPU, including startup and saving; peak memory unavailable.

## Reproduce the run

Run from the repository root after [setup](../../../README.md#3-setup).
Choose a new output directory:

```bash
uv run --locked --no-sync reid-baseline evaluate \
  --extraction results/2026-10-24/bot-market1501-direct/extraction \
  --distance cosine \
  --rerank k_reciprocal \
  --k1 20 --k2 6 --lambda-value 0.3 \
  --batch-size 64 \
  --output results/2026-10-24/bot-k-reciprocal/evaluation
```

## Regenerate the figures

```bash
uv run --locked --no-sync reid-baseline plot \
  --run docs/experiments/market1501-bot-direct/bot \
  --label "BoT ResNet-50 direct" \
  --run docs/experiments/market1501-bot-k-reciprocal \
  --label "BoT ResNet-50 k-reciprocal" \
  --output results/2026-10-24/bot-k-reciprocal/curves
```
