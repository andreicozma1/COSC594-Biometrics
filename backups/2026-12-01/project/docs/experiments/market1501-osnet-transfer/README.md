# OSNet transfer evaluations

[Experiments 1–5](../../experiment-log.md#1-initial-cross-dataset-baseline) compare
OSNet checkpoints on Market-1501. These four transfer configurations use
3,368 queries and 15,913 gallery images, with no skipped queries.

| Saved evaluation | Architecture | Training data | Distance |
| --- | --- | --- | --- |
| [MSMT17 OSNet](msmt17-osnet/metrics.json) | OSNet-x1.0 | MSMT17 combineall | Squared Euclidean |
| [MSMT17 OSNet-AIN](msmt17-osnet-ain/metrics.json) | OSNet-AIN-x1.0 | MSMT17 | Cosine |
| [Multi-source OSNet](multi-source-osnet/metrics.json) | OSNet-x1.0 | MSMT17 + DukeMTMC-reID + CUHK03 | Cosine |
| [Multi-source OSNet-AIN](multi-source-osnet-ain/metrics.json) | OSNet-AIN-x1.0 | MSMT17 + DukeMTMC-reID + CUHK03 | Cosine |

The files preserve the original generated records unchanged:

- `metrics.json`: aggregate retrieval scores and query counts.
- `per-query.json`: AP and first correct rank for every query.
- [config.json](config.json): five-checkpoint benchmark configuration, including the Market-trained reference.

The [Market-trained results](../market1501-bot-direct/osnet-market-reference/metrics.json)
are preserved separately.

The original command, code revision, and software environment were not recorded.
Use the [checkpoint hashes and reproduction command](../../experiment-log.md#reproduce-the-osnet-comparison)
to repeat these evaluations with the current CLI.

## Regenerate transfer CMC curves

Run from the repository root after [setup](../../../README.md#3-setup).
Choose a new output directory:

```bash
uv run reid-baseline plot \
  --run docs/experiments/market1501-osnet-transfer/msmt17-osnet \
  --label "OSNet MSMT17" \
  --run docs/experiments/market1501-osnet-transfer/msmt17-osnet-ain \
  --label "OSNet-AIN MSMT17" \
  --run docs/experiments/market1501-osnet-transfer/multi-source-osnet \
  --label "OSNet MS+D+C" \
  --run docs/experiments/market1501-osnet-transfer/multi-source-osnet-ain \
  --label "OSNet-AIN MS+D+C" \
  --output results/osnet-transfer-curves
```
