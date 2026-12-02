# BoT direct-retrieval evaluation

[Results and CMC curves](../../experiment-log.md#6-bot-direct-retrieval-baseline).

Download and unpack the [original BoT release](https://drive.google.com/drive/folders/1hn0sXLZ5yJcxtmuY-ItQfYD7hBtHwt7A).
The [run record](provenance.json) identifies the checkpoint, hash, code revision,
and environment. The checkpoint used Market-1501 training identities;
evaluation uses separate test identities.

Extraction used **MPS** on an **Apple M5 with 24 GiB memory**; evaluation used
the CPU. Command wall times were **110.20 seconds** for extraction and **87.96
seconds** for evaluation, totaling **198.16 seconds**.

## Reproduce the run

Run from the repository root after [setup](../../../README.md#3-setup), using new
output directories:

```bash
uv run --locked --no-sync reid-baseline extract \
  --dataset-root datasets/Market-1501-v15.09.15 \
  --checkpoint checkpoints/market_resnet50_model_120_rank1_945.pth \
  --architecture bot_resnet50 \
  --device mps \
  --batch-size 64 \
  --output results/2026-10-24/bot-market1501-direct/extraction

uv run --locked --no-sync reid-baseline evaluate \
  --extraction results/2026-10-24/bot-market1501-direct/extraction \
  --distance cosine \
  --batch-size 64 \
  --output results/2026-10-24/bot-market1501-direct/evaluation
```

## Regenerate the figures

```bash
uv run --locked --no-sync reid-baseline plot \
  --run docs/experiments/market1501-bot-direct/osnet-market-reference \
  --label "OSNet-x1.0" \
  --run docs/experiments/market1501-bot-direct/bot \
  --label "BoT ResNet-50 BNNeck" \
  --output results/2026-10-24/bot-market1501-direct/curves
```
