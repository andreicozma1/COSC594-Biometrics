"""Run the Project 3 experimental arms or summarize saved OSNet query-camera pairs."""

import argparse
import hashlib
import importlib.util
import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from reid_baseline.analysis import (
    AnalysisSource,
    BootstrapSettings,
    RetrievalMetric,
    _intervals,
    _read_scores,
    _score_matrix,
    analyze_pairs,
)
from reid_baseline.artifacts import EMBEDDINGS_FILE, METRICS_FILE, FileInfo, write_json
from reid_baseline.configuration import (
    CameraAwareSettings,
    DistanceMetric,
    ModelArchitecture,
    NeighborMode,
    RerankingMethod,
    RerankingSettings,
)
from reid_baseline.data import ImageRecord
from reid_baseline.evaluation import (
    Evaluation,
    QueryResult,
    _aggregate_metrics,
    _evaluate_query,
    pairwise_distances,
)
from reid_baseline.results import load_extraction, save_metrics

LOG = logging.getLogger("project-3-replay")
KERNEL_SHA256 = "9b83a3085b549733b5f62ce9df606cad5bd911cd2044b16aa6f1c7706198ced5"
INTERVENTION_FILE = "intervention.json"
ORDERED_SPLITS = {
    "query_sha256": "e10f60f44fbaecab6d95099300886ba1d66f34d03f9ebf0eea4bcee27c164016",
    "gallery_sha256": "a124d5172b79f1d8750d3777158c072f8c8008ae98d7dcc4e3b64c4fc1a7260e",
}
CONDITIONS = {
    "ordinary-off": (NeighborMode.GLOBAL, False),
    "ordinary-on": (NeighborMode.GLOBAL, True),
    "camera-off": (NeighborMode.CAMERA_AWARE, False),
    "camera-on": (NeighborMode.CAMERA_AWARE, True),
}
CONTRASTS = {
    "camera-minus-ordinary-off": ("ordinary-off", "camera-off"),
    "camera-minus-ordinary-on": ("ordinary-on", "camera-on"),
    "ordinary-augmentation": ("ordinary-off", "ordinary-on"),
    "camera-augmentation": ("camera-off", "camera-on"),
}
ARCHIVED_DIGESTS = Path(__file__).with_name("archived-evaluations.json")


@dataclass(frozen=True)
class ModelInputs:
    architecture: ModelArchitecture
    distance: DistanceMetric
    checkpoint_sha256: str
    archived_embeddings_sha256: str


MODELS = {
    "bot": ModelInputs(
        ModelArchitecture.BOT_RESNET50, DistanceMetric.COSINE,
        "ce179f4f5b1458f6bc5309ab23700c430c4b51bc60b573ddddf59479673137d0",
        "f2b71adc53f3e4d87928e6eba9a2117af4f2258595b3cebf32d356e99dbea606",
    ),
    "osnet": ModelInputs(
        ModelArchitecture.OSNET_X1_0, DistanceMetric.SQUARED_EUCLIDEAN,
        "2809d3227f7d078f6045f7feb874a34d0684f0e0057b264b99adccf7d4519154",
        "42d8c22a9c3daf894822d99a356824b7296234eb828afbb08d1aa92ea5e94b07",
    ),
}


def ranking_settings(condition: str) -> RerankingSettings:
    mode, _ = CONDITIONS[condition]
    return RerankingSettings(
        method=RerankingMethod.CA_JACCARD, k1=20, k2=6, lambda_value=0.3,
        camera_aware=CameraAwareSettings(
            neighbors=mode, expansion=NeighborMode.CAMERA_AWARE,
            k1_intra=5, k1_inter=20, k2_intra=2, k2_inter=4,
        ),
    )


def split_digest(records: Sequence[ImageRecord]) -> str:
    payload = json.dumps([asdict(row) for row in records], sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def input_provenance(model: ModelInputs, embedding_digest: str) -> dict[str, str]:
    return {
        "architecture": model.architecture,
        "distance": model.distance,
        "checkpoint_sha256": model.checkpoint_sha256,
        "embeddings_sha256": embedding_digest,
        **ORDERED_SPLITS,
    }


def evaluation_digests(source: AnalysisSource) -> dict[str, str]:
    return {"metrics": source.metrics.sha256, "per_query": source.per_query.sha256}


def condition_proof(
    condition: str, model: ModelInputs, embedding_digest: str, source: AnalysisSource
) -> dict[str, object]:
    return {
        "condition": condition, "reciprocal_set_augmentation": CONDITIONS[condition][1],
        "kernel_sha256": KERNEL_SHA256, "inputs": input_provenance(model, embedding_digest),
        "outputs_sha256": evaluation_digests(source),
    }


def evaluate(args: argparse.Namespace) -> None:
    if args.output.exists():
        raise FileExistsError(args.output)
    if FileInfo.read(args.kernel).sha256 != KERNEL_SHA256:
        raise ValueError("The patched kernel does not match the recorded experiment.")
    spec = importlib.util.spec_from_file_location("reid_baseline._project3_kernel", args.kernel)
    if spec is None or spec.loader is None:
        raise ValueError(f"Cannot load the experiment kernel at {args.kernel}.")
    kernel = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kernel)

    started = perf_counter()
    torch.set_num_threads(4)
    extraction_dir = args.extraction.expanduser().resolve()
    extraction = load_extraction(extraction_dir)
    settings = ranking_settings(args.condition)
    _, augment = CONDITIONS[args.condition]
    model = MODELS[args.model]
    distance = model.distance
    if (extraction.settings.model, extraction.settings.checkpoint_sha256) != (
        model.architecture, model.checkpoint_sha256
    ):
        raise ValueError(f"Extraction must use the recorded {args.model} checkpoint.")
    q, g = extraction.query_features, extraction.gallery_features
    queries, gallery = extraction.queries, extraction.gallery
    split_digests = {"query_sha256": split_digest(queries), "gallery_sha256": split_digest(gallery)}
    if split_digests != ORDERED_SPLITS:
        raise ValueError("Extraction does not use the recorded Market-1501 query and gallery splits.")
    embedding_digest = FileInfo.read(extraction_dir / EMBEDDINGS_FILE).sha256
    cameras = np.array([row.camera for row in (*queries, *gallery)])
    LOG.info(
        "model=%s condition=%s augmentation=%s distance=%s queries=%d gallery=%d settings=%s",
        model.architecture, args.condition, augment, distance,
        len(queries), len(gallery), settings.to_mapping(),
    )
    blocks = []
    for name, lhs, rhs in (("query-gallery", q, g), ("query-query", q, q), ("gallery-gallery", g, g)):
        LOG.info("computing %s distances", name)
        blocks.append(pairwise_distances(lhs, rhs, distance))
    LOG.info("ranking with the verified augmentation kernel")
    scores = kernel.camera_aware_distances(*blocks, cameras, settings, augment_reciprocal_sets=augment)
    del blocks
    LOG.info("scoring queries under the Market-1501 protocol")
    outcomes = [_evaluate_query(query, gallery, row) for query, row in zip(queries, scores, strict=True)]
    metrics = _aggregate_metrics(outcomes)
    args.output.mkdir(parents=True)
    save_metrics(args.output, Evaluation(metrics, outcomes, distance, settings))
    _, source = _read_scores(args.output)
    proof = condition_proof(args.condition, model, embedding_digest, source)
    write_json(args.output / INTERVENTION_FILE, {**proof, "seconds": perf_counter() - started})
    LOG.info("saved and verified %s: %s", args.output, asdict(metrics))


def read_arms(
    args: argparse.Namespace, model_name: str
) -> tuple[dict[str, tuple[QueryResult, ...]], dict[str, dict[str, object]]]:
    outcomes, sources = {}, {}
    archive = json.loads(ARCHIVED_DIGESTS.read_text())[model_name]
    model = MODELS[model_name]
    ordered_queries = None
    shared_inputs = None
    seen_directories = set()
    for condition in CONDITIONS:
        directory = getattr(args, condition.replace("-", "_")).expanduser().resolve()
        if directory in seen_directories:
            raise ValueError(f"Evaluation directory assigned to more than one condition: {directory}")
        seen_directories.add(directory)
        rows, source = _read_scores(directory)
        metrics = (directory / METRICS_FILE).read_bytes()
        if hashlib.sha256(metrics).hexdigest() != source.metrics.sha256:
            raise ValueError(f"Evaluation metrics changed during readback: {directory}")
        settings = json.loads(metrics)
        if settings["distance"] != model.distance or (
            settings["reranking"] != ranking_settings(condition).to_mapping()
        ):
            raise ValueError(f"Unexpected evaluation settings for {condition}: {directory}")
        if evaluation_digests(source) == archive[condition]:
            inputs = input_provenance(model, model.archived_embeddings_sha256)
            provenance = "archived output digests"
        else:
            try:
                proof = json.loads((directory / INTERVENTION_FILE).read_text())
                proof.pop("seconds", None)
                embedding_digest = proof["inputs"]["embeddings_sha256"]
                if (not isinstance(embedding_digest, str) or len(embedding_digest) != 64
                        or any(c not in "0123456789abcdef" for c in embedding_digest)):
                    raise ValueError("Invalid embedding digest.")
                expected = condition_proof(condition, model, embedding_digest, source)
                if (proof != expected or
                        proof["reciprocal_set_augmentation"] is not CONDITIONS[condition][1]):
                    raise ValueError("Condition record disagrees with the required arm or saved scores.")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                raise ValueError(
                    f"Cannot verify {model_name} {condition} in {directory}: {error}"
                ) from error
            inputs = input_provenance(model, embedding_digest)
            provenance = "replay condition record"
        if shared_inputs is None:
            shared_inputs = inputs
        elif inputs != shared_inputs:
            raise ValueError(f"Extraction fingerprints differ for {condition}: {directory}")
        query_keys = [(row.filename, row.pid, row.camera, row.ap is None) for row in rows]
        if ordered_queries is None:
            ordered_queries = query_keys
        elif query_keys != ordered_queries:
            raise ValueError(f"Query order, labels, or skips differ for {condition}: {directory}")
        outcomes[condition] = rows
        sources[condition] = {**asdict(source), "inputs": inputs, "verification": provenance}
        LOG.info(
            "verified %s %s from %s using %s (%d queries)",
            model_name, condition, directory, provenance, len(rows),
        )
    return outcomes, sources


def compare_by_camera(args: argparse.Namespace) -> None:
    if args.output.exists():
        raise FileExistsError(args.output)
    outcomes, sources = read_arms(args, "osnet")
    summaries = {}
    for name, (left, right) in CONTRASTS.items():
        cameras = sorted({row.camera for row in outcomes[left]} | {row.camera for row in outcomes[right]})
        per_camera = {}
        for camera in cameras:
            reference = [row for row in outcomes[left] if row.camera == camera]
            candidate = [row for row in outcomes[right] if row.camera == camera]
            result = analyze_pairs(reference, candidate)
            per_camera[camera] = {
                "queries": result.valid_queries, "identities": result.identities,
                "metrics": {
                    score.metric: asdict(score) for score in result.metrics
                    if score.metric in {RetrievalMetric.MAP, RetrievalMetric.RANK1}
                },
                "ap_changes": asdict(result.ap_changes),
                "first_match_changes": asdict(result.first_match_changes),
            }
            LOG.info("%s camera=%d evaluated_queries=%d", name, camera, result.valid_queries)
        summaries[name] = per_camera
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, {"units": "score fractions", "sources": sources, "contrasts": summaries})
    LOG.info("saved %s", args.output)


def compare_interaction(args: argparse.Namespace) -> None:
    if args.output.exists():
        raise FileExistsError(args.output)
    results, sources = read_arms(args, "bot")
    valid = {name: [row for row in rows if row.ap is not None] for name, rows in results.items()}
    pids = [row.pid for row in valid["ordinary-off"]]
    identities, index, counts = np.unique(pids, return_inverse=True, return_counts=True)
    if len(identities) < 2:
        raise ValueError("Identity bootstrap needs at least two evaluated identities.")
    scores = {name: _score_matrix(rows) for name, rows in valid.items()}
    change = (scores["camera-on"] - scores["camera-off"]) - (
        scores["ordinary-on"] - scores["ordinary-off"]
    )
    totals = np.zeros((len(identities), len(RetrievalMetric)))
    np.add.at(totals, index, change)
    settings = BootstrapSettings()
    intervals = _intervals(totals, counts, settings)
    augmentation = {}
    for name in ("ordinary-augmentation", "camera-augmentation"):
        left, right = CONTRASTS[name]
        paired = analyze_pairs(results[left], results[right], settings)
        augmentation[name] = {
            "metrics": {score.metric: asdict(score) for score in paired.metrics},
            "ap_changes": asdict(paired.ap_changes), "first_match_changes": asdict(paired.first_match_changes),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, {
        "contrast": "camera-aware augmentation gain minus ordinary augmentation gain",
        "units": "score fractions", "settings": asdict(settings), "sources": sources,
        "metrics": {name: asdict(interval) for name, interval in zip(RetrievalMetric, intervals, strict=True)},
        "augmentation": augmentation,
    })
    LOG.info("saved %s", args.output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    evaluation = commands.add_parser("evaluate")
    evaluation.add_argument("--condition", choices=CONDITIONS, required=True)
    evaluation.add_argument("--model", choices=MODELS, required=True)
    evaluation.add_argument("--kernel", type=Path, required=True)
    evaluation.add_argument("--extraction", type=Path, required=True)
    evaluation.add_argument("--output", type=Path, required=True)
    evaluation.set_defaults(run=evaluate)
    for command, operation in (
        ("compare-by-camera", compare_by_camera), ("compare-interaction", compare_interaction),
    ):
        comparison = commands.add_parser(command)
        for condition in CONDITIONS:
            comparison.add_argument("--" + condition, type=Path, required=True)
        comparison.add_argument("--output", type=Path, required=True)
        comparison.set_defaults(run=operation)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.captureWarnings(True)
    args.run(args)


if __name__ == "__main__":
    main()
