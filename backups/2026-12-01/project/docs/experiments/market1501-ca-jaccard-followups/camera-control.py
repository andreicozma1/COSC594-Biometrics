"""Evaluate full CA-Jaccard with shuffled grouping and true scoring records."""

import argparse
from dataclasses import asdict
import hashlib
from pathlib import Path
from time import perf_counter

import numpy as np

from reid_baseline.artifacts import write_json
from reid_baseline.configuration import (
    CameraAwareSettings,
    DistanceMetric,
    NeighborMode,
    RerankingMethod,
    RerankingSettings,
)
from reid_baseline.evaluation import (
    Evaluation,
    _aggregate_metrics,
    _contextual_distances,
    _evaluate_query,
)
from reid_baseline.results import SavedExtraction, load_extraction, save_metrics

SETTINGS = RerankingSettings(
    method=RerankingMethod.CA_JACCARD,
    k1=20,
    k2=6,
    lambda_value=0.3,
    camera_aware=CameraAwareSettings(
        neighbors=NeighborMode.CAMERA_AWARE,
        expansion=NeighborMode.CAMERA_AWARE,
        k1_intra=5,
        k1_inter=20,
        k2_intra=2,
        k2_inter=4,
    ),
)
DISTANCE = DistanceMetric.SQUARED_EUCLIDEAN
SEEDS = (17, 53, 101)


def groups(extraction: SavedExtraction, seed: int) -> list[int]:
    rng = np.random.default_rng(seed)
    assignments = []
    for records in (extraction.queries, extraction.gallery):
        original = np.array([record.camera for record in records])
        shuffled = rng.permutation(original)
        np.testing.assert_array_equal(np.sort(original), np.sort(shuffled))
        assignments.extend(shuffled.tolist())
    return assignments


def evaluate_groups(extraction: SavedExtraction, assignments: list[int]) -> Evaluation:
    if len(assignments) != len(extraction.queries) + len(extraction.gallery):
        raise ValueError("Groups must align with all query and gallery rows.")
    distances = _contextual_distances(
        extraction.query_features, extraction.gallery_features, DISTANCE, SETTINGS, assignments
    )
    assert distances is not None
    queries = [
        _evaluate_query(query, extraction.gallery, row)
        for query, row in zip(extraction.queries, distances, strict=True)
    ]
    return Evaluation(_aggregate_metrics(queries), queries, DISTANCE, SETTINGS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extraction", type=Path, required=True)
    parser.add_argument("--seed", type=int, choices=SEEDS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    extraction_dir = args.extraction.expanduser()
    extraction = load_extraction(extraction_dir)
    assignments = groups(extraction, args.seed)
    args.output.mkdir(parents=True, exist_ok=False)
    write_json(args.output / "camera-groups.json", {
        "seed": args.seed, "generator": "numpy.default_rng", "numpy": np.__version__,
        "strategy": "independent image-level permutation within each split",
        "query": assignments[:len(extraction.queries)], "gallery": assignments[len(extraction.queries):],
        "scoring_cameras": "true", "distance": DISTANCE, "reranking": SETTINGS.to_mapping(),
        "extraction": str(args.extraction),
        "input_sha256": {
            name: hashlib.sha256((extraction_dir / name).read_bytes()).hexdigest()
            for name in ("embeddings.npz", "images.json", "settings.json")
        },
    })
    started = perf_counter()
    result = evaluate_groups(extraction, assignments)
    assert all((r.filename, r.pid, r.camera) == (q.filename, q.pid, q.camera)
               for r, q in zip(result.queries, extraction.queries, strict=True))
    save_metrics(args.output, result)
    write_json(args.output / "complete.json", {
        "elapsed_seconds": perf_counter() - started,
        "files": {
            name: hashlib.sha256((args.output / name).read_bytes()).hexdigest()
            for name in ("metrics.json", "per-query.json", "camera-metrics.json", "camera-groups.json")
        },
    })
    print(asdict(result.metrics), flush=True)


if __name__ == "__main__":
    main()
