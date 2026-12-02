"""Check the requested rank thresholds and their saved and printed summaries."""

import json

import numpy as np
import pytest

from reid_baseline.cli import main
from reid_baseline.data import ImageRecord
from reid_baseline.evaluation import evaluate
from reid_baseline.execution import ExecutionState
from reid_baseline.status import inspect_status


def test_rank_thresholds_exclude_skipped_queries():
    queries = [ImageRecord(f"{pid:04}_c1s1_000001_00.jpg", pid, 1) for pid in range(1, 7)]
    gallery = []
    positions = []
    for pid, first_rank in enumerate((1, 2, 3, 5, 10), start=1):
        for rank in range(1, first_rank + 1):
            gallery_pid = pid if rank == first_rank else 0
            name = f"{gallery_pid:04}_c2s1_{len(gallery):06}_00.jpg"
            gallery.append(ImageRecord(name, gallery_pid, 2))
            positions.append(100 * pid + rank / 10)

    result = evaluate(
        queries,
        gallery,
        np.arange(100, 601, 100, dtype=np.float32)[:, None],
        np.array(positions, dtype=np.float32)[:, None],
    )

    assert [item.first_match_rank for item in result.queries] == [1, 2, 3, 5, 10, None]
    assert result.metrics.valid_queries == 5
    assert result.metrics.skipped_queries == 1
    assert result.metrics.rank1 == pytest.approx(0.2)
    assert result.metrics.rank2 == pytest.approx(0.4)
    assert result.metrics.rank3 == pytest.approx(0.6)
    assert result.metrics.rank5 == pytest.approx(0.8)
    assert result.metrics.rank10 == pytest.approx(1.0)


def test_benchmark_and_evaluate_save_and_print_all_ranks(dataset_root, checkpoint, tmp_path, capsys):
    benchmark = tmp_path / "benchmark"
    assert main([
        "benchmark", "--dataset-root", str(dataset_root),
        "--checkpoint", str(checkpoint), "--device", "cpu", "--output", str(benchmark),
    ]) == 0
    printed = capsys.readouterr().out
    directory = benchmark / checkpoint.stem
    metrics = json.loads((directory / "metrics.json").read_text())
    comparison = json.loads((benchmark / "comparison.json").read_text())
    for rank in (1, 2, 3, 5, 10):
        assert f"Rank-{rank}" in printed
        assert comparison["results"][0][f"rank{rank}"] == metrics[f"rank{rank}"]
    assert inspect_status(benchmark).state is ExecutionState.COMPLETED

    output = tmp_path / "evaluation"
    assert main(["evaluate", "--extraction", str(directory), "--output", str(output)]) == 0
    printed = capsys.readouterr().out
    assert json.loads((output / "metrics.json").read_text()) == metrics
    for rank in (1, 2, 3, 5, 10):
        assert f"Rank-{rank}: {metrics[f'rank{rank}']:.2%}" in printed

    # Status uses checkpoint locations, independently of the summary's metric columns.
    del comparison["results"][0]["rank2"]
    del comparison["results"][0]["rank3"]
    (benchmark / "comparison.json").write_text(json.dumps(comparison))
    assert inspect_status(benchmark).state is ExecutionState.COMPLETED
