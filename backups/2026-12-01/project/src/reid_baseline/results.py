"""Save extracted vectors and evaluate them using aligned image records.

Extraction writes arrays, image metadata, and settings. Evaluation reads those
files and writes aggregate and per-query results as JSON.
"""

import json
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, assert_never

import numpy as np
from numpy.typing import NDArray

from .artifacts import (
    CAMERA_METRICS_FILE,
    COMPARISON_FILE,
    EMBEDDINGS_FILE,
    EXECUTION_FILE,
    IMAGES_FILE,
    MANIFEST_FILE,
    METRICS_FILE,
    PER_QUERY_FILE,
    RESULT_PROVENANCE_FILE,
    SETTINGS_FILE,
    verify_manifest,
    write_result_provenance,
    write_manifest,
    read_result_provenance,
)
from .configuration import (
    CheckpointSpec,
    DistanceMetric,
    ExtractionSettings,
    ModelArchitecture,
    RerankingMethod,
)
from .data import ImageRecord, Market1501, MarketSplit, parse_filename
from .evaluation import Evaluation, QueryResult, _aggregate_metrics, metrics_by_camera
from .execution import ExecutionState


EVALUATION_FILES = {
    IMAGES_FILE, SETTINGS_FILE, EMBEDDINGS_FILE, METRICS_FILE, PER_QUERY_FILE
}


@dataclass(frozen=True)
class BenchmarkResult:
    """Summarize one checkpoint in ``comparison.json``.

    The checkpoint and directory fields identify the saved files. Metric values
    are fractions, and elapsed_seconds covers extraction, evaluation, and saving.
    """

    checkpoint: str
    directory: str
    architecture: ModelArchitecture
    distance: DistanceMetric
    mAP: float
    rank1: float
    rank2: float
    rank3: float
    rank5: float
    rank10: float
    total_queries: int
    valid_queries: int
    skipped_queries: int
    elapsed_seconds: float

    @classmethod
    def from_evaluation(
        cls,
        checkpoint: CheckpointSpec,
        evaluation: Evaluation,
        elapsed_seconds: float,
    ) -> "BenchmarkResult":
        """Build a comparison row from one completed checkpoint evaluation.

        Args:
            checkpoint: Weight file and the options used to evaluate it.
            evaluation: Aggregate Market-1501 scores for the checkpoint.
            elapsed_seconds: Total checkpoint processing time.

        Returns:
            A serializable result that identifies the checkpoint and its scores.
        """
        return cls(
            checkpoint=checkpoint.path.name,
            directory=checkpoint.path.stem,
            architecture=checkpoint.architecture,
            distance=evaluation.distance,
            **asdict(evaluation.metrics),
            elapsed_seconds=elapsed_seconds,
        )


@dataclass(frozen=True)
class ImageMetadata:
    """Pair the saved vectors with their source images.

    Attributes:
        dataset_root: Absolute location of the dataset on the extraction machine.
        query: Query records in embedding order, with paths relative to dataset_root.
        gallery: Gallery records in embedding order, using the same path convention.
    """

    dataset_root: str
    query: list[ImageRecord]
    gallery: list[ImageRecord]

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "ImageMetadata":
        """Decode metadata and validate both ordered image splits.

        JSON field access stays here; consumers receive ImageRecord objects.
        Invalid paths, labels, or ordering raise ValueError.
        """
        fields = dict(values)
        fields["query"] = _read_records(fields["query"], MarketSplit.QUERY)
        fields["gallery"] = _read_records(fields["gallery"], MarketSplit.GALLERY)
        return cls(**fields)


def _serialize_metadata(record: ImageMetadata | ExtractionSettings) -> str:
    """Prepare a metadata record for writing, without touching the filesystem.

    Args:
        record: Image labels or extraction settings to serialize.

    Returns:
        Indented JSON with a trailing newline.

    Raises:
        ValueError: The record contains a nonfinite number.
    """
    return json.dumps(asdict(record), indent=2, allow_nan=False) + "\n"


def save_embeddings(
    directory: Path,
    dataset: Market1501,
    query: NDArray[np.float32],
    gallery: NDArray[np.float32],
    settings: ExtractionSettings,
) -> None:
    """Save both embedding arrays and the metadata that identifies their rows.

    Args:
        directory: Existing output directory. The three output files must be new.
        dataset: Image records in the order used during extraction.
        query: Finite float32 query array, one row per record and the model's width.
        gallery: Gallery array with the same dtype and width, in gallery record order.
        settings: Checkpoint and inference details to save alongside the arrays.

    Raises:
        ValueError: Array shape, dtype, or values are invalid, or metadata contains
            a nonfinite number.
        OSError: An output file exists or cannot be written.

    Side Effects:
        Writes images.json, embeddings.npz, then settings.json. A failed write
        can leave earlier files in place; retry in a new directory.
    """
    # Validate both splits before writing either one, naming the failing split.
    settings.validate_format()
    _validate_saved_embeddings(
        query, len(dataset.queries), "Query", settings.embedding_dimensions
    )
    _validate_saved_embeddings(
        gallery, len(dataset.gallery), "Gallery", settings.embedding_dimensions
    )

    # Serialize both records first so invalid settings cannot leave earlier files behind.
    metadata = ImageMetadata(str(dataset.root), dataset.queries, dataset.gallery)
    images_json = _serialize_metadata(metadata)
    settings_json = _serialize_metadata(settings)

    # Image records and vectors use the same order; no sorting happens at the saving step.
    with (directory / IMAGES_FILE).open("x") as handle:
        handle.write(images_json)
    with (directory / EMBEDDINGS_FILE).open("xb") as handle:
        np.savez(handle, query=query, gallery=gallery)

    # An array-write failure must not leave a settings file suggesting the run finished.
    with (directory / SETTINGS_FILE).open("x") as handle:
        handle.write(settings_json)


def _read_records(rows: list[dict[str, Any]], split: MarketSplit) -> list[ImageRecord]:
    """Decode image records and check their saved path and label conventions.

    Returns:
        Nonempty, unique records sorted by filename. Paths must name an image
        directly inside the expected split folder.

    Raises:
        ValueError: Paths, filename labels, identities, or ordering disagree.
    """
    records = [ImageRecord(**row) for row in rows]
    for item in records:
        path = Path(item.path)
        if path.parts != (split.value, path.name):
            raise ValueError(f"Invalid saved image path: {item.path}")
        if parse_filename(item.filename) != (item.pid, item.camera):
            raise ValueError(
                f"Saved image labels disagree with filename: {item.filename}"
            )
        if item.pid < 0 or (split is MarketSplit.QUERY and item.pid == 0):
            raise ValueError(f"Invalid saved identity: {item.filename}")
    # Metadata order is the only link between an image and its saved vector row.
    names = [item.filename for item in records]
    if not records or names != sorted(set(names)):
        raise ValueError(
            f"Saved {split.value} records must be nonempty, unique, and sorted."
        )
    return records


def _validate_saved_embeddings(
    features: np.ndarray, count: int, split: str, dimensions: int
) -> None:
    """Check the saved array format before writing or reusing vectors.

    Args:
        features: Array to validate; its contents are never changed.
        count: Number of image records the rows must match.
        split: Query or Gallery, included in errors to identify the affected input.
        dimensions: Width required by the validated extraction settings.

    Raises:
        ValueError: Shape, dtype, or values violate the finite float32 [N, D] format.
    """
    expected_shape = (count, dimensions)
    if features.shape != expected_shape:
        raise ValueError(
            f"{split} embeddings have shape {features.shape}; expected {expected_shape}."
        )
    if features.dtype != np.float32:
        raise ValueError(
            f"{split} embeddings have dtype {features.dtype}; expected float32."
        )
    if not np.isfinite(features).all():
        raise ValueError(f"{split} embeddings contain NaN or infinity.")


def _load_embeddings(
    directory: Path,
    queries: list[ImageRecord],
    gallery: list[ImageRecord],
    dimensions: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Load saved vectors and check alignment with the image records.

    Returns:
        Query and gallery float32 matrices, in that order. Invalid shape,
        dtype, or values raise ValueError before the arrays are returned.
    """
    with np.load(directory / EMBEDDINGS_FILE, allow_pickle=False) as data:
        query_features, gallery_features = data["query"], data["gallery"]
    _validate_saved_embeddings(query_features, len(queries), "Query", dimensions)
    _validate_saved_embeddings(gallery_features, len(gallery), "Gallery", dimensions)

    return query_features, gallery_features


@dataclass(frozen=True)
class SavedExtraction:
    """Pair saved embeddings with the image labels used during extraction.

    Each array row corresponds to the record at the same position. Reading an
    extraction requires no checkpoint or original image files. The saved root
    and settings identify the sources needed for later query visualization.
    """

    queries: list[ImageRecord]
    gallery: list[ImageRecord]
    query_features: NDArray[np.float32]
    gallery_features: NDArray[np.float32]
    root: Path
    settings: ExtractionSettings


def load_extraction(directory: Path) -> SavedExtraction:
    """Load saved vectors and labels, checking benchmark integrity when present.

    Args:
        directory: Extraction directory, with a leading tilde expanded.

    Returns:
        Image labels and finite float32 embedding matrices in saved row order.

    Raises:
        ValueError: Files are missing, changed, malformed, or inconsistent with
            the extraction format. Original image paths are not opened.

    Completed benchmarks require a manifest. Standalone extraction still uses
    its three output files and needs neither a manifest nor an execution record.
    """
    directory = directory.expanduser().resolve()
    try:
        execution_path = directory / EXECUTION_FILE
        manifest_path = directory / MANIFEST_FILE
        if manifest_path.exists():
            verify_manifest(directory, EVALUATION_FILES)
        elif execution_path.exists():
            execution = json.loads(execution_path.read_text())
            if ExecutionState(execution["state"]) is ExecutionState.COMPLETED:
                raise ValueError("Completed checkpoint is missing manifest.json.")
        return _read_extraction(directory)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Cannot read extraction {directory}: {error}") from error


def _read_extraction(directory: Path) -> SavedExtraction:
    """Decode extraction files and check array alignment with image records.

    This also serves completion validation, before a manifest exists. The public
    loader adds integrity verification when reusing saved benchmark results.
    """
    try:
        # Settings are written last by extract; require them before using the arrays.
        settings_data = json.loads((directory / SETTINGS_FILE).read_text())
        if not isinstance(settings_data, dict):
            raise ValueError("Extraction settings must be a JSON object.")
        settings = ExtractionSettings.from_mapping(settings_data)
        settings.validate_format()

        metadata = ImageMetadata.from_mapping(json.loads((directory / IMAGES_FILE).read_text()))
        query_features, gallery_features = _load_embeddings(
            directory, metadata.query, metadata.gallery, settings.embedding_dimensions
        )
        return SavedExtraction(
            metadata.query, metadata.gallery, query_features, gallery_features,
            Path(metadata.dataset_root), settings,
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Cannot read extraction {directory}: {error}") from error


def finish_evaluation(
    directory: Path, dataset: Market1501, evaluation: Evaluation
) -> None:
    """Check saved results against the evaluated inputs, then inventory the files.

    Image records, embedding row counts, metric counts, and serialized scores
    must agree before the caller can mark the checkpoint complete. Validation
    reads saved vectors but does not repeat model inference or distance ranking.
    """
    extraction = _read_extraction(directory)
    if extraction.queries != dataset.queries or extraction.gallery != dataset.gallery:
        raise ValueError("Saved image records do not match the evaluated dataset.")

    labels = [(item.filename, item.pid, item.camera) for item in dataset.queries]
    result_labels = [(item.filename, item.pid, item.camera) for item in evaluation.queries]
    if result_labels != labels:
        raise ValueError("Per-query results do not align with the evaluated query split.")

    metrics = evaluation.metrics
    valid = sum(item.ap is not None for item in evaluation.queries)
    if (metrics.total_queries, metrics.valid_queries, metrics.skipped_queries) != (
        len(labels), valid, len(labels) - valid
    ):
        raise ValueError("Metric query counts do not match the per-query results.")

    # Compare with the values just evaluated; do not reimplement AP or CMC here.
    expected_metrics = {**_evaluation_metadata(evaluation), **asdict(metrics)}
    saved_metrics = json.loads((directory / METRICS_FILE).read_text())
    saved_queries = json.loads((directory / PER_QUERY_FILE).read_text())
    if saved_metrics != expected_metrics:
        raise ValueError("Saved metrics do not match the evaluation.")
    if saved_queries != [asdict(item) for item in evaluation.queries]:
        raise ValueError("Saved per-query results do not match the evaluation.")

    saved_cameras = json.loads((directory / CAMERA_METRICS_FILE).read_text())
    if saved_cameras != _camera_report(evaluation):
        raise ValueError("Saved camera metrics do not match the evaluation.")

    write_result_provenance(directory, dataset.gallery, include_gallery=False)
    # New reports are inventoried; the core reuse requirements stay unchanged.
    write_manifest(directory, EVALUATION_FILES | {CAMERA_METRICS_FILE, RESULT_PROVENANCE_FILE})


def _camera_report(evaluation: Evaluation) -> dict[str, object]:
    """Prepare the query-camera report at the JSON boundary.

    Keeping the report construction shared lets saving and completion checks
    compare the same distance, camera ordering, counts, and metric values.
    """
    return {
        **_evaluation_metadata(evaluation),
        "query_cameras": [asdict(row) for row in metrics_by_camera(evaluation.queries)],
    }


def _evaluation_metadata(evaluation: Evaluation) -> dict[str, object]:
    """Describe scoring; contextual results also carry their method parameters."""
    match evaluation.reranking.method:
        case RerankingMethod.NONE:
            return {"distance": evaluation.distance}
        case RerankingMethod.K_RECIPROCAL | RerankingMethod.CA_JACCARD:
            return {"distance": evaluation.distance, "reranking": evaluation.reranking.to_mapping()}
    assert_never(evaluation.reranking.method)


@dataclass(frozen=True)
class SavedScores:
    """Decoded metric and per-query outputs after shared integrity checks."""

    metrics: dict[str, Any]
    queries: tuple[QueryResult, ...]
    metrics_bytes: bytes
    query_bytes: bytes
    gallery_sha256: str | None
    gallery_status: str


def read_saved_scores(directory: Path) -> SavedScores:
    """Decode and cross-check saved aggregates, queries, manifests, and bindings."""
    gallery_sha256, gallery_status = read_result_provenance(directory)
    try:
        metrics_bytes = (directory / METRICS_FILE).read_bytes()
        query_bytes = (directory / PER_QUERY_FILE).read_bytes()
        metrics = json.loads(metrics_bytes)
        queries = tuple(QueryResult(**row) for row in json.loads(query_bytes))
        if not isinstance(metrics, dict) or not queries:
            raise ValueError("Metrics must be an object with at least one query.")
        for name in ("total_queries", "valid_queries", "skipped_queries"):
            if type(metrics.get(name)) is not int or metrics[name] < 0:
                raise ValueError("Saved query counts must be nonnegative integers.")
        if len({query.filename for query in queries}) != len(queries):
            raise ValueError("Saved query filenames must be unique.")
        for query in queries:
            if (
                not isinstance(query.filename, str)
                or not query.filename.strip()
                or type(query.pid) is not int
                or query.pid < 0
                or type(query.camera) is not int
                or query.camera < 0
            ):
                raise ValueError("Saved query identity fields are invalid.")
            if query.first_match_rank is None:
                if query.ap is not None:
                    raise ValueError("Skipped queries must have null AP and rank.")
            elif (
                type(query.first_match_rank) is not int
                or query.first_match_rank < 1
                or isinstance(query.ap, bool)
                or not isinstance(query.ap, (float, int))
                or not math.isfinite(query.ap)
                or not 0 <= query.ap <= 1
            ):
                raise ValueError(f"Invalid saved AP or rank for {query.filename}.")
        if not any(query.ap is not None for query in queries):
            raise ValueError("At least one evaluated query is required.")
        aggregate = _aggregate_metrics(queries)
        if (
            aggregate.total_queries,
            aggregate.valid_queries,
            aggregate.skipped_queries,
        ) != tuple(metrics[name] for name in ("total_queries", "valid_queries", "skipped_queries")):
            raise ValueError("Saved query counts disagree with the metric summary.")
        scores = {name: getattr(aggregate, name) for name in (
            "mAP", "rank1", "rank2", "rank3", "rank5", "rank10"
        )}
        for name, expected in scores.items():
            if name in {"mAP", "rank1"} or name in metrics:
                recorded = metrics[name]
                if (
                    isinstance(recorded, bool)
                    or not isinstance(recorded, (int, float))
                    or not math.isfinite(recorded)
                    or abs(recorded - expected) > 1e-12
                ):
                    raise ValueError(f"Saved {name} disagrees with per-query outcomes.")
        return SavedScores(
            metrics, queries, metrics_bytes, query_bytes, gallery_sha256, gallery_status
        )
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Cannot read saved evaluation in {directory}: {error}") from error


def save_metrics(directory: Path, evaluation: Evaluation) -> None:
    """Write overall, per-query, and query-camera results as JSON.

    Args:
        directory: Existing directory; the three result files must be new.
        evaluation: Distance measure, metric fractions, and query results in
            input order.

    Skipped queries have null AP and first_match_rank values. Cameras with no
    evaluated queries have null metric values. Serialization finishes before
    opening any output file; I/O errors may leave partial output.
    """
    metric_values = {
        **_evaluation_metadata(evaluation),
        **asdict(evaluation.metrics),
    }
    metrics_json = json.dumps(metric_values, indent=2, allow_nan=False) + "\n"
    queries_json = (
        json.dumps(
            [asdict(result) for result in evaluation.queries], indent=2, allow_nan=False
        )
        + "\n"
    )
    cameras_json = json.dumps(_camera_report(evaluation), indent=2, allow_nan=False) + "\n"
    with (directory / METRICS_FILE).open("x") as handle:
        handle.write(metrics_json)
    with (directory / PER_QUERY_FILE).open("x") as handle:
        handle.write(queries_json)
    with (directory / CAMERA_METRICS_FILE).open("x") as handle:
        handle.write(cameras_json)


def save_comparison(directory: Path, results: list[BenchmarkResult]) -> None:
    """Write ordered checkpoint summaries to ``comparison.json``.

    Args:
        directory: Benchmark directory; comparison.json must not already exist.
        results: Completed checkpoints in the order supplied to the command.

    Raises:
        ValueError: A result contains a nonfinite number.
        OSError: The destination exists or cannot be written.
    """
    contents = (
        json.dumps(
            {"results": [asdict(result) for result in results]},
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    with (directory / COMPARISON_FILE).open("x") as handle:
        handle.write(contents)
