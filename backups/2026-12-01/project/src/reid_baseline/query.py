"""Rank a saved query and render its gallery matches.

Inspection uses a completed checkpoint's original distance measure and saved
embeddings. Original images are opened only by the figure renderer.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .artifacts import EXECUTION_FILE, METRICS_FILE, SCHEMA_VERSION
from .configuration import DistanceMetric, RerankingMethod, RerankingSettings
from .data import ImageRecord
from .evaluation import _direct_distance_block, rank_gallery
from .execution import ExecutionState
from .results import SavedExtraction, load_extraction
from .visualization import save_match_grid


_DISTANCE_LABELS = {
    DistanceMetric.SQUARED_EUCLIDEAN: "Squared Euclidean distance",
    DistanceMetric.COSINE: "Cosine distance",
}


@dataclass(frozen=True)
class QueryRanking:
    """Pair one query with its complete filtered gallery ranking.

    Indices refer to the extraction's gallery records. Distances follow the
    same order, from best to worst, before the renderer groups images by camera.
    """

    query: ImageRecord
    indices: NDArray[np.int64]
    distances: NDArray[np.float32]


def rank_query(
    extraction: SavedExtraction, filename: str, distance: DistanceMetric
) -> QueryRanking:
    """Rank an exact query filename using the evaluation's retrieval rules.

    Args:
        extraction: Validated vectors and image records in their saved order.
        filename: Basename from the saved query split, including its extension.
        distance: Measure recorded by the checkpoint evaluation.

    Returns:
        The query and its full gallery ranking after Market-1501 exclusions.

    Raises:
        ValueError: The filename is absent or distance calculation fails.
    """
    index = next(
        (i for i, item in enumerate(extraction.queries) if item.filename == filename),
        None,
    )
    if index is None:
        raise ValueError(f"Query filename is not in the saved query split: {filename}")

    query = extraction.queries[index]
    # Match the saved evaluation's query block shape. CPU float32 matrix
    # multiplication can order near-ties differently for a one-row call.
    batch_size = extraction.settings.batch_size
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError(
            f"Saved extraction has an invalid scoring batch size: {batch_size!r}."
        )
    start = (index // batch_size) * batch_size
    stop = min(start + batch_size, len(extraction.queries))
    scores = _direct_distance_block(
        extraction.query_features[start:stop],
        extraction.gallery_features,
        distance,
    )[index - start]
    # Reuse evaluation filtering and tie-breaking before any per-camera selection.
    order = rank_gallery(query, extraction.gallery, scores)
    return QueryRanking(query, order, scores[order])


def _completed_distance(directory: Path) -> DistanceMetric:
    """Read the distance measure only from an evaluation marked complete.

    Missing or malformed records become a contextual ValueError. Integrity
    checks on the extraction and metric files are performed by load_extraction.
    """
    try:
        metrics = json.loads((directory / METRICS_FILE).read_text())
        if "reranking" in metrics:
            settings = RerankingSettings(**metrics["reranking"])
            match settings.method:
                case RerankingMethod.K_RECIPROCAL | RerankingMethod.CA_JACCARD:
                    raise ValueError(
                        f"Query inspection does not support {settings.label} results. "
                        "Use the saved per-query results or CMC plot command."
                    )
                case RerankingMethod.NONE:
                    pass
        execution = json.loads((directory / EXECUTION_FILE).read_text())
        if execution["schema_version"] != SCHEMA_VERSION:
            raise ValueError("Unsupported execution schema version.")
        if ExecutionState(execution["state"]) is not ExecutionState.COMPLETED:
            raise ValueError("Query inspection requires a completed checkpoint evaluation.")
        return DistanceMetric(metrics["distance"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"Cannot read completed checkpoint {directory}: {error}") from error


def save_query_figure(directory: Path, filename: str, output: Path) -> None:
    """Render one query from a completed benchmark checkpoint to a new PNG.

    Args:
        directory: Checkpoint directory containing its extraction and metrics.
        filename: Exact query basename, including its extension.
        output: New PNG file; parent directories may be created by the renderer.

    Original dataset images must remain available at the saved dataset root.
    Existing output files are rejected before reading or ranking the run.
    """
    directory = directory.expanduser().resolve()
    output = output.expanduser().absolute()
    if output.suffix.lower() != ".png":
        raise ValueError("Query output must have a .png extension.")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")

    distance = _completed_distance(directory)
    extraction = load_extraction(directory)
    ranking = rank_query(extraction, filename, distance)
    checkpoint = Path(extraction.settings.checkpoint).stem
    title = f"Market-1501 | {extraction.settings.model} | {checkpoint}"
    shown = save_match_grid(
        extraction.root,
        ranking.query,
        [extraction.gallery[i] for i in ranking.indices],
        ranking.distances.tolist(),
        output,
        title,
        gallery=extraction.gallery,
        metric_label=_DISTANCE_LABELS[distance],
    )
    print(f"Saved retrieval figure with {shown} gallery images: {output}")
