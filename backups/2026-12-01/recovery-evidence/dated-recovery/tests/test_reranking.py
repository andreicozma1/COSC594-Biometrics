"""Reference parity and saved-result behavior for k-reciprocal evaluation."""

import json

import numpy as np
import pytest
from torchreid.utils import re_ranking

from reid_baseline.cli import main
from reid_baseline.configuration import ExtractionSettings
from reid_baseline.data import load_market1501
from reid_baseline.evaluation import evaluate, pairwise_distances, rank_gallery, average_precision
from reid_baseline.results import save_embeddings


@pytest.fixture
def saved_features(dataset_root, tmp_path, features):
    dataset = load_market1501(dataset_root)
    queries, gallery = features(len(dataset.queries)), features(len(dataset.gallery))
    directory = tmp_path / 'extraction'
    directory.mkdir()
    save_embeddings(directory, dataset, queries, gallery,
                    ExtractionSettings('absent.pth', 'test', 'cpu', 64, 1.0))
    return directory, dataset, queries, gallery


def arguments(extraction, output, *extra):
    return ['evaluate', '--extraction', str(extraction), '--output', str(output), *extra]


def test_cli_saves_reranking_parameters_and_preserves_extraction(saved_features, tmp_path):
    directory, _, _, _ = saved_features
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    output = tmp_path / 'reranked'
    assert main(arguments(directory, output, '--rerank', 'k_reciprocal',
                          '--k1', '3', '--k2', '2', '--lambda-value', '0.3')) == 0
    metrics = json.loads((output / 'metrics.json').read_text())
    assert metrics['reranking'] == dict(method='k_reciprocal', k1=3, k2=2, lambda_value=0.3)
    assert json.loads((output / 'camera-metrics.json').read_text())['reranking'] == metrics['reranking']
    assert metrics['total_queries'] == 3
    assert before == {p.name: p.read_bytes() for p in directory.iterdir()}


@pytest.mark.parametrize('distance', ['cosine', 'squared_euclidean'])
@pytest.mark.parametrize('k2', [1, 2])
def test_results_match_pinned_reference(saved_features, distance, k2):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    _, dataset, queries, gallery = saved_features
    settings = RerankingSettings(RerankingMethod.K_RECIPROCAL, 3, k2, 0.3)
    actual = evaluate(dataset.queries, dataset.gallery, queries, gallery,
                      distance=distance, reranking=settings)
    expected_distances = re_ranking(pairwise_distances(queries, gallery, distance),
                                   pairwise_distances(queries, queries, distance),
                                   pairwise_distances(gallery, gallery, distance),
                                   k1=3, k2=k2, lambda_value=0.3)
    expected_ap = []
    for query, row, distances in zip(dataset.queries, actual.queries, expected_distances, strict=True):
        order = rank_gallery(query, dataset.gallery, distances)
        positives = np.flatnonzero([dataset.gallery[i].pid == query.pid for i in order]) + 1
        expected_ap.append(average_precision(positives))
        assert row.ap == expected_ap[-1]
        assert row.first_match_rank == int(positives[0])
    assert actual.metrics.mAP == pytest.approx(np.mean(expected_ap))


def test_query_rejects_contextual_results(saved_features, tmp_path, capsys):
    directory, dataset, _, _ = saved_features
    output = tmp_path / 'reranked'
    assert main(arguments(directory, output, '--rerank', 'k_reciprocal', '--k1', '3', '--k2', '2')) == 0
    png = tmp_path / 'query.png'
    assert main(['query', '--run', str(output), '--query', dataset.queries[0].filename,
                 '--output', str(png)]) == 2
    assert 'k-reciprocal' in capsys.readouterr().err.lower()
    assert not png.exists()


@pytest.mark.parametrize('extra', [('--k1', '3'), ('--k2', '2'), ('--lambda-value', '0.2')])
def test_direct_command_rejects_inactive_reranking_flags(extra, capsys):
    with pytest.raises(SystemExit) as error:
        main(arguments('absent', 'unused', *extra))
    assert error.value.code == 2
    assert '--rerank k_reciprocal' in capsys.readouterr().err


@pytest.mark.parametrize('parameters', [dict(k1=0), dict(k1=True), dict(k1=2.5),
                                        dict(k2=0), dict(k2=2.5),
                                        dict(lambda_value=float('nan')),
                                        dict(lambda_value=float('inf')),
                                        dict(lambda_value=-0.1), dict(lambda_value=1.1)])
def test_invalid_parameters_fail_before_evaluation(parameters):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    with pytest.raises(ValueError):
        RerankingSettings(RerankingMethod.K_RECIPROCAL, **parameters)


@pytest.mark.parametrize('extra', [('--k1', '14'), ('--k2', '15'), ('--lambda-value', 'nan')])
def test_invalid_settings_leave_no_result_directory(saved_features, tmp_path, extra):
    directory, _, _, _ = saved_features
    output = tmp_path / 'invalid'
    try:
        code = main(arguments(directory, output, '--rerank', 'k_reciprocal', *extra))
    except SystemExit as error:
        code = error.code
    assert code == 2
    assert not output.exists()


def test_degenerate_features_fail_clearly(saved_features):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    _, dataset, queries, gallery = saved_features
    with pytest.raises(ValueError, match='normalization'):
        evaluate(dataset.queries, dataset.gallery, np.zeros_like(queries),
                 np.zeros_like(gallery), reranking=RerankingSettings(RerankingMethod.K_RECIPROCAL, 3, 2))


def test_skipped_queries_keep_null_scores_after_reranking(saved_features):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    from reid_baseline.data import ImageRecord
    _, dataset, queries, gallery = saved_features
    skipped = ImageRecord('query/9999_c1s1_000001_00.jpg', 9999, 1)
    result = evaluate([*dataset.queries[:2], skipped], dataset.gallery, queries, gallery,
                      reranking=RerankingSettings(RerankingMethod.K_RECIPROCAL, 3, 2))
    assert result.metrics.valid_queries == 2
    assert result.metrics.skipped_queries == 1
    assert result.queries[-1].ap is None
    assert result.queries[-1].first_match_rank is None


def test_reranked_results_survive_completion_validation(saved_features):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    from reid_baseline.results import finish_evaluation, save_metrics, load_extraction
    _, dataset, queries, gallery = saved_features
    directory = saved_features[0]
    result = evaluate(dataset.queries, dataset.gallery, queries, gallery,
                      reranking=RerankingSettings(RerankingMethod.K_RECIPROCAL, 3, 2))
    save_metrics(directory, result)
    finish_evaluation(directory, dataset, result)
    assert load_extraction(directory).queries == dataset.queries
    target = directory / 'metrics.json'
    values = json.loads(target.read_text())
    values['reranking']['k1'] = 4
    target.write_text(json.dumps(values))
    with pytest.raises(ValueError, match='(?i)changed|integrity|hash|match'):
        load_extraction(directory)


def test_cmc_legend_identifies_reranking(saved_features, tmp_path):
    from reid_baseline.plotting import _cmc_figure, load_cmc_curves
    directory, _, _, _ = saved_features
    output = tmp_path / 'reranked'
    assert main(arguments(directory, output, '--rerank', 'k_reciprocal', '--k1', '3', '--k2', '2')) == 0
    curves = load_cmc_curves([output], ['fixture'])
    figure = _cmc_figure(curves, full_range=False)
    try:
        assert 'k-reciprocal' in figure.legends[0].get_texts()[0].get_text()
    finally:
        figure.clear()


def test_neighborhood_size_checked_before_allocating_distances(saved_features, monkeypatch):
    from reid_baseline.configuration import RerankingMethod, RerankingSettings
    from reid_baseline import evaluation
    _, dataset, queries, gallery = saved_features
    def forbidden(*args, **kwargs):
        raise AssertionError('distance allocation happened before size validation')
    monkeypatch.setattr(evaluation, 'pairwise_distances', forbidden)
    with pytest.raises(ValueError, match='k1'):
        evaluate(dataset.queries, dataset.gallery, queries, gallery,
                 reranking=RerankingSettings(RerankingMethod.K_RECIPROCAL))
