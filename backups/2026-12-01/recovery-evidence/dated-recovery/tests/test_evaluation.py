"""Hand-checkable metrics and independent parity with the pinned evaluator."""

from dataclasses import asdict

import numpy as np
import pytest
import torch
from torchreid.metrics import compute_distance_matrix
from torchreid.metrics.rank import eval_market1501

from reid_baseline.data import ImageRecord
from reid_baseline.configuration import DistanceMetric
from reid_baseline.evaluation import (
    evaluate,
    pairwise_distances,
    rank_gallery,
    squared_distances,
)


def record(pid, camera, index):
    return ImageRecord(f"{pid:04}_c{camera}s1_{index:06}_00.jpg", pid, camera)


def test_filtering_ap_cmc_and_skipped_queries():
    queries = [record(1, 1, 0), record(9, 1, 1)]
    gallery = [record(-1, 2, 0), record(1, 1, 1), record(0, 2, 2),
               record(1, 2, 3), record(2, 1, 4), record(1, 3, 5)]
    q = np.array([[0.], [0.]])
    g = np.arange(6, dtype=float)[:, None]
    result = evaluate(queries, gallery, q, g, batch_size=1)
    # After filtering: distractor, positive, other person in query camera, positive.
    assert rank_gallery(queries[0], gallery, squared_distances(q[:1], g)[0]).tolist() == [2, 3, 4, 5]
    assert result.queries[0].ap == pytest.approx((1 / 2 + 2 / 4) / 2)
    assert result.queries[0].first_match_rank == 2
    assert result.queries[1].ap is None
    assert result.distance is DistanceMetric.SQUARED_EUCLIDEAN
    assert asdict(result.metrics) == dict(mAP=.5, rank1=0., rank2=1., rank3=1., rank5=1., rank10=1., total_queries=2, valid_queries=1, skipped_queries=1)


def test_ties_use_filename_order_even_when_input_is_unsorted():
    gallery = [record(2, 2, 4), record(1, 2, 2), record(1, 2, 1)]
    assert rank_gallery(record(1, 1, 0), gallery, np.ones(3)).tolist() == [2, 1, 0]


def test_all_queries_without_eligible_positives_fail():
    with pytest.raises(ValueError, match="No query"):
        evaluate([record(1, 1, 0)], [record(1, 1, 1)], np.zeros((1, 2)), np.zeros((1, 2)))


def test_rank_thresholds_and_multiple_positive_ap():
    gallery = [record(2, 2, i) for i in range(10)] + [record(1, 2, 10)]
    result = evaluate([record(1, 1, 0)], gallery, np.zeros((1, 1)), np.arange(11.)[:, None])
    assert result.metrics.rank10 == 0
    assert result.metrics.mAP == pytest.approx(1 / 11)


def test_distance_is_squared_and_not_normalized():
    q = np.array([[3., 4.]], dtype=np.float32)
    g = np.array([[6., 8.], [0., 0.]], dtype=np.float32)
    np.testing.assert_array_equal(squared_distances(q, g), [[25., 25.]])


def test_cosine_distance_normalizes_each_embedding():
    query = np.array([[1.0, 0.0]], dtype=np.float32)
    gallery = np.array([[10.0, 0.0], [1.0, 1.0]], dtype=np.float32)

    result = pairwise_distances(query, gallery, DistanceMetric.COSINE)

    np.testing.assert_allclose(result, [[0.0, 1 - 1 / np.sqrt(2)]])


def test_cosine_distance_uses_torchreid_zero_vector_behavior():
    result = pairwise_distances(
        np.zeros((1, 2), dtype=np.float32),
        np.ones((1, 2), dtype=np.float32),
        DistanceMetric.COSINE,
    )

    np.testing.assert_array_equal(result, [[1.0]])


@pytest.mark.parametrize(
    ("metric", "upstream_name"),
    [
        (DistanceMetric.SQUARED_EUCLIDEAN, "euclidean"),
        (DistanceMetric.COSINE, "cosine"),
    ],
)
def test_pairwise_distances_match_torchreid(metric, upstream_name):
    queries = np.array([[0.25, -0.5, 1.5], [2.0, 0.75, -1.0]], dtype=np.float32)
    gallery = np.array([[1.0, 2.0, -0.5], [-0.25, 0.5, 1.0]], dtype=np.float32)
    expected = compute_distance_matrix(
        torch.from_numpy(queries),
        torch.from_numpy(gallery),
        metric=upstream_name,
    ).numpy()

    result = pairwise_distances(queries, gallery, metric)

    assert result.dtype == expected.dtype
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_embeddings_fail(value):
    with pytest.raises(ValueError, match="finite"):
        squared_distances(np.array([[value]]), np.ones((1, 1)))


def test_matches_upstream_python_evaluator_without_ties():
    rng = np.random.default_rng(13)
    queries = [record(i, 1, i) for i in range(1, 5)]
    gallery = [record(i % 5, i % 3 + 1, i) for i in range(45)]
    q, g = rng.normal(size=(4, 7)), rng.normal(size=(45, 7))
    distances = squared_distances(q, g)
    assert all(len(np.unique(row)) == len(row) for row in distances)
    cmc, mean_ap = eval_market1501(
        distances, np.array([r.pid for r in queries]), np.array([r.pid for r in gallery]),
        np.array([r.camera for r in queries]), np.array([r.camera for r in gallery]), max_rank=10,
    )
    result = evaluate(queries, gallery, q, g, batch_size=2)
    assert result.metrics.mAP == pytest.approx(mean_ap, abs=1e-7)
    for rank in (1, 2, 3, 5, 10):
        assert getattr(result.metrics, f"rank{rank}") == pytest.approx(cmc[rank - 1], abs=1e-7)


def test_batch_size_does_not_change_metrics():
    queries = [record(1, 1, i) for i in range(7)]
    gallery = [record(1 if i % 2 else 2, 2, i) for i in range(15)]
    rng = np.random.default_rng(18)
    q, g = rng.normal(size=(7, 4)), rng.normal(size=(15, 4))
    assert evaluate(queries, gallery, q, g, batch_size=1) == evaluate(queries, gallery, q, g, batch_size=4)
