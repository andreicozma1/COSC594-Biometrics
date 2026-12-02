"""Run extraction, saved-vector evaluation, and checkpoint benchmarks.

Each command requires a new output directory. Benchmarking applies one dataset
and runtime configuration to every supplied checkpoint.
"""

import hashlib
import sys
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from .artifacts import CAMERA_METRICS_FILE, METRICS_FILE, PER_QUERY_FILE, RESULT_PROVENANCE_FILE, write_manifest, write_result_provenance
from .configuration import (
    BenchmarkOptions,
    CheckpointSpec,
    EmbeddingEvaluationOptions,
    ExtractionOptions,
    ExtractionSettings,
)
from .data import (
    STANDARD_GALLERY_COUNT,
    STANDARD_QUERY_COUNT,
    Market1501,
    load_market1501,
)
from .evaluation import Evaluation, evaluate, metrics_by_camera
from .execution import CheckpointMetadata, Execution, ExecutionState, Failure, Progress, Stage
from .results import (
    BenchmarkResult,
    finish_evaluation,
    load_extraction,
    save_comparison,
    save_embeddings,
    save_metrics,
)

if TYPE_CHECKING:
    import torch


def _progress(
    split: str, total: int, execution: Execution | None
) -> Callable[[int, int], None] | None:
    """Prepare a split's initial record and its batch callback.

    Standalone extraction has no execution record. Benchmark updates are
    reported at roughly ten-percent intervals to limit writes during inference.
    """
    if execution is None:
        return None

    execution.update(progress=Progress(split, 0, total))
    last_tenth = -1

    def report(done: int, total: int) -> None:
        nonlocal last_tenth
        tenth = 10 * done // total
        if tenth > last_tenth:
            execution.update(progress=Progress(split, done, total))
            print(f"  {split}: {done}/{total} images", flush=True)
            last_tenth = tenth

    return report


def _extract_and_save(
    options: ExtractionOptions,
    dataset: Market1501,
    output: Path,
    device: "torch.device",
    started_at: float,
    execution: Execution | None = None,
) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    """Extract both splits and save files understood by ``evaluate``.

    Args:
        options: Checkpoint, architecture, output, and batching settings.
        dataset: Ordered query and gallery image records.
        output: Existing directory that receives the extraction files.
        device: Resolved backend that runs the model.
        started_at: Timer value used to record extraction duration.
        execution: Benchmark progress record, or None for standalone extraction.

    Returns:
        Query and gallery embeddings in the dataset's saved record order.

    Raises:
        OSError: An input cannot be read or an output cannot be written.
        ValueError: The checkpoint, image, or embedding output is invalid.
        RuntimeError: PyTorch cannot complete inference.

    The caller creates the output directory and resolves the dataset and device.
    Keeping this sequence shared ensures standalone and benchmark extractions
    produce the same files.
    """
    from .model import extract_embeddings, load_model

    checkpoint = options.checkpoint.expanduser().resolve()
    with execution.stage(Stage.LOAD) if execution else nullcontext():
        model = load_model(checkpoint, device, options.architecture)
        with checkpoint.open("rb") as handle:
            checkpoint_hash = hashlib.file_digest(handle, "sha256").hexdigest()
        if execution:
            execution.update(checkpoint_sha256=checkpoint_hash)

    with execution.stage(Stage.EXTRACT) if execution else nullcontext():
        print(f"Extracting {len(dataset.queries)} query images", flush=True)
        query = extract_embeddings(
            model, dataset.root, dataset.queries, device, options.batch_size,
            _progress("query", len(dataset.queries), execution),
            architecture=options.architecture,
        )

        print(f"Extracting {len(dataset.gallery)} gallery images", flush=True)
        gallery = extract_embeddings(
            model, dataset.root, dataset.gallery, device, options.batch_size,
            _progress("gallery", len(dataset.gallery), execution),
            architecture=options.architecture,
        )

    settings = ExtractionSettings(
        checkpoint=str(checkpoint),
        checkpoint_sha256=checkpoint_hash,
        device=str(device),
        batch_size=options.batch_size,
        extraction_seconds=perf_counter() - started_at,
        model=options.architecture,
        embedding_dimensions=options.architecture.embedding_dimensions,
        feature_layer=options.architecture.feature_layer,
    )
    with execution.stage(Stage.SAVE) if execution else nullcontext():
        save_embeddings(output, dataset, query, gallery, settings)
    return query, gallery


def extract(options: ExtractionOptions) -> None:
    """Extract both Market-1501 splits with one local checkpoint.

    Args:
        options: Input paths and inference settings. The output directory must
            not already exist; paths may contain a leading tilde.

    Side Effects:
        Creates the output directory and writes embeddings plus JSON metadata.
        Prints the selected device, split sizes, and output location.

    Raises:
        OSError: An input is missing, the output exists, or a file cannot be written.
        ValueError: The dataset, checkpoint, or model output is invalid.
        RuntimeError: PyTorch cannot complete inference on the selected device.

    A failed or interrupted extraction may leave partial output. Retry with a new
    output directory.
    """
    # Saved-vector evaluation does not need PyTorch, so import device selection
    # only for commands that actually run inference.
    from .model import select_device

    # Load the inputs before creating a directory that could be left incomplete.
    started = perf_counter()
    output = options.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}. Choose a new directory to keep the existing files."
        )

    dataset = load_market1501(options.dataset_root)
    device = select_device(options.device)

    output.mkdir(parents=True, exist_ok=False)
    print(f"Output: {output}\nDevice: {device}", flush=True)
    _extract_and_save(options, dataset, output, device, started)
    print(f"Saved embeddings and metadata: {output}", flush=True)


def _resolve_checkpoints(
    checkpoints: tuple[CheckpointSpec, ...],
) -> list[CheckpointSpec]:
    """Resolve checkpoint paths and reject missing files or duplicate names.

    Args:
        checkpoints: Models in command-line order.

    Returns:
        Equivalent settings with absolute checkpoint paths.

    Raises:
        FileNotFoundError: A checkpoint does not exist.
        ValueError: No checkpoint was supplied or filename stems collide.

    Result directory names come from filename stems. Validation happens before
    creating the benchmark directory so a naming error leaves no output behind.
    """
    if not checkpoints:
        raise ValueError("Provide at least one --checkpoint.")

    resolved: list[CheckpointSpec] = []
    names: set[str] = set()
    for checkpoint in checkpoints:
        path = checkpoint.path.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Missing checkpoint: {path}")

        name = path.stem.casefold()
        if name in names:
            raise ValueError(
                f"Checkpoint filenames must have distinct stems: {path.name}"
            )
        names.add(name)
        resolved.append(
            CheckpointSpec(path, checkpoint.architecture, checkpoint.distance)
        )

    return resolved


def _print_comparison(results: list[BenchmarkResult]) -> None:
    """Print the aggregate metrics stored in ``comparison.json``.

    Args:
        results: Completed checkpoints in the order supplied to the command.

    Side Effects:
        Writes one heading and one metric row per checkpoint to standard output.
    """
    print(
        f"{'Checkpoint':<24} {'mAP':>8} {'Rank-1':>8} "
        f"{'Rank-2':>8} {'Rank-3':>8} {'Rank-5':>8} {'Rank-10':>8} {'Seconds':>9}"
    )
    for result in results:
        scores = " ".join(
            f"{score:>7.2%}"
            for score in (
                result.mAP,
                result.rank1,
                result.rank2,
                result.rank3,
                result.rank5,
                result.rank10,
            )
        )
        print(f"{result.checkpoint:<24} {scores} {result.elapsed_seconds:>9.2f}")


def _print_camera_metrics(evaluation: Evaluation) -> None:
    """Print query-camera counts and scores beside the overall results.

    Percentages use each camera's evaluated queries as the denominator. A dash
    marks an undefined score when a camera has no evaluated queries.
    """
    print("\nQuery-camera breakdown:")
    print(
        f"{'Camera':>6} {'Evaluated/total':>15} {'Skipped':>8} {'mAP':>8} "
        f"{'Rank-1':>8} {'Rank-2':>8} {'Rank-3':>8} {'Rank-5':>8} {'Rank-10':>8}"
    )
    for row in metrics_by_camera(evaluation.queries):
        scores = " ".join(
            f"{score:>7.2%}" if score is not None else f"{'—':>8}"
            for score in (row.mAP, row.rank1, row.rank2, row.rank3, row.rank5, row.rank10)
        )
        counts = f"{row.valid_queries}/{row.total_queries}"
        print(f"{row.camera:>6} {counts:>15} {row.skipped_queries:>8} {scores}")


def _record_failure(execution: Execution, error: BaseException, started: float) -> None:
    """Persist a failed or cancelled evaluation while retaining its original error.

    A disk failure can also prevent recording the failure. Report that secondary
    error to stderr so the original exception still reaches the CLI.
    """
    state = (
        ExecutionState.CANCELLED if isinstance(error, KeyboardInterrupt)
        else ExecutionState.FAILED
    )
    try:
        execution.update(
            state=state,
            timings_seconds={
                **execution.timings,
                "elapsed_before_failure": perf_counter() - started,
            },
            error=Failure(type(error).__name__, str(error) or "Interrupted by user."),
        )
    except (OSError, ValueError) as recording_error:
        print(f"Could not record failure in {execution.path}: {recording_error}", file=sys.stderr)


def _evaluate_checkpoint(
    checkpoint: CheckpointSpec,
    execution: Execution,
    dataset: Market1501,
    device: "torch.device",
    batch_size: int,
) -> BenchmarkResult:
    """Extract and score a checkpoint, recording its outcome before returning.

    Completion follows validation of the saved extraction and metric files.
    Exceptions retain the active stage and propagate after recording failure.
    """
    started = perf_counter()
    directory = execution.path.parent
    try:
        execution.update(state=ExecutionState.RUNNING, device=str(device))
        print(f"\n{checkpoint.path.name}", flush=True)
        extraction = ExtractionOptions(
            dataset_root=dataset.root,
            checkpoint=checkpoint.path,
            output=directory,
            architecture=checkpoint.architecture,
            batch_size=batch_size,
        )
        query, gallery = _extract_and_save(
            extraction, dataset, directory, device, started, execution
        )
        with execution.stage(Stage.EVALUATE):
            evaluation = evaluate(
                dataset.queries, dataset.gallery, query, gallery,
                batch_size, checkpoint.distance,
            )
        with execution.stage(Stage.SAVE):
            save_metrics(directory, evaluation)

        # Publish the inventory only after saved files agree with this evaluation.
        with execution.stage(Stage.VALIDATE):
            finish_evaluation(directory, dataset, evaluation)
        elapsed = perf_counter() - started
        execution.update(
            state=ExecutionState.COMPLETED, stage=None,
            timings_seconds={**execution.timings, "total": elapsed},
        )
    except (Exception, KeyboardInterrupt) as error:
        _record_failure(execution, error, started)
        raise

    _print_camera_metrics(evaluation)
    return BenchmarkResult.from_evaluation(checkpoint, evaluation, elapsed)


def benchmark(options: BenchmarkOptions) -> None:
    """Extract and evaluate checkpoints against the same Market-1501 split.

    Each checkpoint receives a subdirectory containing the standard extraction
    and evaluation files. ``comparison.json`` preserves command-line order and
    is written after every checkpoint completes.

    An execution record tracks each checkpoint. Later checkpoints remain
    pending if an earlier checkpoint fails or is interrupted.

    Args:
        options: Dataset, checkpoint, output, device, and batching settings.

    Side Effects:
        Creates the benchmark directory, saves each checkpoint's embeddings and
        metrics, writes ``comparison.json``, and prints aggregate results.

    Raises:
        OSError: An input is missing or an output cannot be created.
        ValueError: Checkpoint names collide or model/evaluation data is invalid.
        RuntimeError: Model loading or inference fails.
    """
    from .model import select_device

    checkpoints = _resolve_checkpoints(options.checkpoints)
    output = options.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}. Choose a new directory."
        )

    dataset = load_market1501(options.dataset_root)
    device = select_device(options.device)
    output.mkdir(parents=True, exist_ok=False)
    print(f"Output: {output}\nDevice: {device}", flush=True)

    if not dataset.has_standard_counts:
        print(
            f"Nonstandard split sizes: found {dataset.raw_query_count} query and "
            f"{dataset.raw_gallery_count} gallery files; standard counts are "
            f"{STANDARD_QUERY_COUNT} and {STANDARD_GALLERY_COUNT}.",
            flush=True,
        )

    # Record every requested checkpoint before starting the first evaluation.
    executions: list[Execution] = []
    for checkpoint in checkpoints:
        directory = output / checkpoint.path.stem
        directory.mkdir()
        metadata = CheckpointMetadata(
            checkpoint_name=checkpoint.path.stem,
            checkpoint=str(checkpoint.path),
            architecture=checkpoint.architecture,
            distance=checkpoint.distance,
        )
        executions.append(Execution(directory, metadata))

    results: list[BenchmarkResult] = []
    for checkpoint, execution in zip(checkpoints, executions, strict=True):
        results.append(
            _evaluate_checkpoint(
                checkpoint, execution, dataset, device, options.batch_size
            )
        )

    save_comparison(output, results)
    _print_comparison(results)
    print(f"Saved benchmark: {output}")


def evaluate_extraction(options: EmbeddingEvaluationOptions) -> None:
    """Score a saved extraction and write JSON results to a new directory.

    Args:
        options: Extraction directory, output directory, and query batch size.

    Side Effects:
        Writes overall, per-query, and camera JSON results, then prints summaries.
        Neither the extraction files nor original images are modified.

    Raises:
        ValueError: Saved inputs are invalid or no query has a usable positive match.
        OSError: The output already exists or cannot be written.
    """
    output = options.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}. Choose a new directory."
        )

    extraction = load_extraction(options.extraction)
    evaluation = evaluate(
        extraction.queries,
        extraction.gallery,
        extraction.query_features,
        extraction.gallery_features,
        options.batch_size,
        options.distance,
        options.reranking,
    )
    # Invalid inputs and unscorable queries should not leave an empty output directory.
    output.mkdir(parents=True, exist_ok=False)
    save_metrics(output, evaluation)
    write_result_provenance(output, extraction.gallery)
    write_manifest(
        output,
        {CAMERA_METRICS_FILE, METRICS_FILE, PER_QUERY_FILE, RESULT_PROVENANCE_FILE},
    )

    metrics = evaluation.metrics
    print(f"Ranking method: {evaluation.reranking.label}")
    print(
        f"Evaluated {metrics.valid_queries}/{metrics.total_queries} queries; "
        f"skipped {metrics.skipped_queries}."
    )
    print(
        f"mAP: {metrics.mAP:.2%} | Rank-1: {metrics.rank1:.2%} | "
        f"Rank-2: {metrics.rank2:.2%} | Rank-3: {metrics.rank3:.2%} | "
        f"Rank-5: {metrics.rank5:.2%} | Rank-10: {metrics.rank10:.2%}"
    )
    _print_camera_metrics(evaluation)
    print(f"Saved evaluation: {output}")
