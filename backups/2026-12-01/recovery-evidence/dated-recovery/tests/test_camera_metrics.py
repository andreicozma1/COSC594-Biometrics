"""Check query-camera summaries and their saved and printed representations."""

from dataclasses import asdict
import json

import pytest

from reid_baseline.cli import main
from reid_baseline.evaluation import QueryResult
from reid_baseline.status import InspectionState, inspect_status


def results():
    return [
        QueryResult("a.jpg", 1, 2, 0.8, 1),
        QueryResult("b.jpg", 2, 1, 0.6, 3),
        QueryResult("c.jpg", 3, 2, 0.4, 2),
        QueryResult("d.jpg", 4, 1, None, None),
        QueryResult("e.jpg", 5, 3, None, None),
    ]


def test_camera_summaries_use_evaluated_queries():
    from reid_baseline.evaluation import metrics_by_camera

    rows = metrics_by_camera(results())
    assert [row.camera for row in rows] == [1, 2, 3]
    first, second, skipped = rows
    assert (first.total_queries, first.valid_queries, first.skipped_queries) == (2, 1, 1)
    assert first.mAP == pytest.approx(0.6)
    assert [first.rank1, first.rank2, first.rank3, first.rank5, first.rank10] == [0, 0, 1, 1, 1]
    assert second.mAP == pytest.approx(0.6)
    assert [second.rank1, second.rank2, second.rank3, second.rank5, second.rank10] == [0.5, 1, 1, 1, 1]
    assert (skipped.total_queries, skipped.valid_queries, skipped.skipped_queries) == (1, 0, 1)
    assert all(getattr(skipped, key) is None for key in ('mAP', 'rank1', 'rank2', 'rank3', 'rank5', 'rank10'))


def test_camera_summaries_reconstruct_the_overall_scores():
    from reid_baseline.evaluation import metrics_by_camera, _aggregate_metrics

    queries = results()
    original = [asdict(row) for row in queries]
    rows = metrics_by_camera(queries)
    overall = _aggregate_metrics(queries)
    assert sum(row.total_queries for row in rows) == overall.total_queries
    assert sum(row.skipped_queries for row in rows) == overall.skipped_queries
    for name in ('mAP', 'rank1', 'rank2', 'rank3', 'rank5', 'rank10'):
        weighted = sum(getattr(row, name) * row.valid_queries for row in rows if row.valid_queries)
        assert weighted / overall.valid_queries == pytest.approx(getattr(overall, name))
    assert [asdict(row) for row in queries] == original


def test_empty_camera_input():
    from reid_baseline.evaluation import metrics_by_camera

    assert metrics_by_camera([]) == []


def test_camera_json_keeps_undefined_scores_null(tmp_path):
    from reid_baseline.configuration import DistanceMetric
    from reid_baseline.evaluation import Evaluation, _aggregate_metrics
    from reid_baseline.results import save_metrics

    queries = results()
    evaluation = Evaluation(_aggregate_metrics(queries), queries, DistanceMetric.COSINE)
    save_metrics(tmp_path, evaluation)
    report = json.loads((tmp_path / "camera-metrics.json").read_text())
    assert report['distance'] == 'cosine'
    rows = report['query_cameras']
    assert [row['camera'] for row in rows] == [1, 2, 3]
    assert rows[-1]['mAP'] is None and rows[-1]['rank10'] is None
    assert rows[1]['rank1'] == 0.5


def test_terminal_camera_table_includes_skipped_only_camera(capsys):
    from reid_baseline.evaluation import Evaluation, _aggregate_metrics
    from reid_baseline.pipeline import _print_camera_metrics

    queries = results()
    _print_camera_metrics(Evaluation(_aggregate_metrics(queries), queries))
    output = capsys.readouterr().out
    assert 'Query-camera breakdown:' in output
    assert '60.00%' in output
    row = next(line for line in output.splitlines() if line.split()[:1] == ['3'])
    assert '0/1' in row and row.count('—') == 6


def test_benchmark_and_evaluation_save_and_print_camera_metrics(dataset_root, checkpoint, tmp_path, capsys):
    benchmark = tmp_path / 'benchmark'
    assert main(['benchmark', '--dataset-root', str(dataset_root), '--checkpoint', str(checkpoint),
                 '--device', 'cpu', '--output', str(benchmark)]) == 0
    printed = capsys.readouterr().out
    assert 'Query-camera breakdown' in printed
    assert 'Evaluated/total' in printed and 'Rank-2' in printed
    directory = benchmark / checkpoint.stem
    camera_report = json.loads((directory / 'camera-metrics.json').read_text())
    assert camera_report['query_cameras'][0]['camera'] == 1
    manifest = json.loads((directory / 'manifest.json').read_text())
    assert 'camera-metrics.json' in manifest['files']

    output = tmp_path / 'evaluation'
    assert main(['evaluate', '--extraction', str(directory), '--output', str(output)]) == 0
    assert 'Query-camera breakdown' in capsys.readouterr().out
    assert json.loads((output / 'camera-metrics.json').read_text()) == camera_report

    (directory / 'camera-metrics.json').write_text('{}')
    assert inspect_status(directory).state is InspectionState.INCONSISTENT


def test_camera_free_inventory_remains_readable(dataset_root, checkpoint, tmp_path, capsys):
    from reid_baseline.execution import ExecutionState

    benchmark = tmp_path / 'benchmark'
    assert main(['benchmark', '--dataset-root', str(dataset_root), '--checkpoint', str(checkpoint),
                 '--device', 'cpu', '--output', str(benchmark)]) == 0
    directory = benchmark / checkpoint.stem
    manifest_file = directory / 'manifest.json'
    manifest = json.loads(manifest_file.read_text())
    manifest['files'].pop('camera-metrics.json')
    manifest_file.write_text(json.dumps(manifest))
    (directory / 'camera-metrics.json').unlink()
    assert inspect_status(directory).state is ExecutionState.COMPLETED
    output = tmp_path / 'evaluation'
    assert main(['evaluate', '--extraction', str(directory), '--output', str(output)]) == 0
    assert (output / 'camera-metrics.json').is_file()
