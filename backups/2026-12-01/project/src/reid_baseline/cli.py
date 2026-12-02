"""Parse commands for extraction, evaluation, and saved-result inspection.

Processing commands require an explicit output path. Status inspection reads
existing results and writes its report to standard output.
"""

import argparse
import json
import sys
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path
from typing import assert_never

from .analysis import BootstrapSettings, save_paired_analysis
from .configuration import (
    BenchmarkOptions,
    CameraAwareSettings,
    CheckpointSpec,
    DEFAULT_BATCH_SIZE,
    DeviceName,
    DistanceMetric,
    EmbeddingEvaluationOptions,
    ExtractionOptions,
    ModelArchitecture,
    NeighborMode,
    RerankingMethod,
    RerankingSettings,
)
from .execution import ExecutionState
from .pipeline import benchmark, evaluate_extraction, extract
from .plotting import save_cmc_plots
from .query import save_query_figure
from .status import InspectionState, inspect_status


class Command(StrEnum):
    """Identify a top-level CLI action.

    Each value is the exact command name accepted by argparse.
    """

    EXTRACT = "extract"
    EVALUATE = "evaluate"
    BENCHMARK = "benchmark"
    STATUS = "status"
    QUERY = "query"
    PLOT = "plot"
    COMPARE_EVALUATIONS = "compare-evaluations"


def _checkpoint_spec(values: list[str]) -> CheckpointSpec:
    """Parse one checkpoint supplied to the benchmark command.

    A path by itself uses the default architecture and distance. Three values
    specify the path, architecture, and distance in that order.

    Args:
        values: A path alone, or a path followed by architecture and distance.

    Returns:
        Typed checkpoint settings with defaults filled when only a path is given.

    Raises:
        ValueError: The group has the wrong length or names an unsupported option.
    """
    match values:
        case [checkpoint]:
            return CheckpointSpec(Path(checkpoint))
        case [checkpoint, architecture, distance]:
            return CheckpointSpec(
                Path(checkpoint), ModelArchitecture(architecture), DistanceMetric(distance)
            )
    raise ValueError("Each --checkpoint requires PATH or PATH ARCHITECTURE DISTANCE.")


def _parser() -> argparse.ArgumentParser:
    """Build parsers for processing commands and saved-result inspection.

    Returns:
        A parser requiring one command and its paths. ``main`` validates batch
        sizes and grouped checkpoint settings after argparse converts them.
    """
    parser = argparse.ArgumentParser(
        description="Extract embeddings and evaluate person retrieval on Market-1501."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser(
        Command.EXTRACT, help="Save query and gallery embeddings for one checkpoint."
    )
    extract.set_defaults(command=Command.EXTRACT)

    # Input paths and output location.
    extract.add_argument("--dataset-root", type=Path, required=True)
    extract.add_argument("--checkpoint", type=Path, required=True)
    extract.add_argument(
        "--architecture",
        type=ModelArchitecture,
        choices=list(ModelArchitecture),
        default=ModelArchitecture.OSNET_X1_0,
    )
    extract.add_argument(
        "--output", type=Path, required=True, help="New output directory."
    )

    # Runtime choices apply to both splits.
    extract.add_argument(
        "--device", type=DeviceName, choices=list(DeviceName), default=DeviceName.AUTO
    )
    extract.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)

    evaluation = commands.add_parser(
        Command.EVALUATE, help="Score embeddings from a saved extraction."
    )
    evaluation.set_defaults(command=Command.EVALUATE)
    evaluation.add_argument(
        "--extraction", type=Path, required=True, help="Directory written by extract."
    )
    evaluation.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New result directory; must not already exist.",
    )
    evaluation.add_argument(
        "--batch-size", type=int, default=DEFAULT_BATCH_SIZE,
        help=(
            "Queries per scoring block (default: %(default)s). "
            "Contextual re-ranking builds its full distance matrices before scoring."
        ),
    )
    evaluation.add_argument(
        "--distance",
        type=DistanceMetric,
        choices=list(DistanceMetric),
        default=DistanceMetric.SQUARED_EUCLIDEAN,
        help="Distance for direct ranking and as input to re-ranking (default: %(default)s).",
    )
    evaluation.add_argument(
        "--rerank", type=RerankingMethod, choices=list(RerankingMethod),
        default=RerankingMethod.NONE, help="Contextual ranking; defaults to direct retrieval.",
    )
    evaluation.add_argument(
        "--k1", type=int, help="k-reciprocal neighborhood size (default: 20)."
    )
    evaluation.add_argument(
        "--k2", type=int, help="k-reciprocal query-expansion size (default: 6)."
    )
    evaluation.add_argument(
        "--lambda-value", type=float,
        help=(
            "Weight in [0, 1] for normalized input distance (default: 0.3). "
            "The remaining weight goes to Jaccard distance."
        ),
    )
    camera_defaults = CameraAwareSettings()
    components = evaluation.add_argument_group(
        "CA-Jaccard components",
        "Requires --rerank ca_jaccard. Choose one option per component. "
        "Omitted components use camera-aware sizes "
        f"{camera_defaults.k1_intra}/{camera_defaults.k1_inter} for neighborhoods and "
        f"{camera_defaults.k2_intra}/{camera_defaults.k2_inter} for expansion.",
    )
    neighbors = components.add_mutually_exclusive_group()
    neighbors.add_argument(
        "--global-neighbors", type=int, metavar="K",
        help="Select reciprocal neighbors across all cameras.",
    )
    neighbors.add_argument(
        "--camera-neighbors", type=int, nargs=2, metavar=("SAME", "OTHER"),
        help="Select separate reciprocal neighborhoods for same-camera and other-camera images.",
    )
    expansion = components.add_mutually_exclusive_group()
    expansion.add_argument(
        "--global-expansion", type=int, metavar="K",
        help="Expand queries using neighbors across all cameras.",
    )
    expansion.add_argument(
        "--camera-expansion", type=int, nargs=2, metavar=("SAME", "OTHER"),
        help="Expand queries using separate same-camera and other-camera neighbor counts.",
    )

    benchmark_parser = commands.add_parser(
        Command.BENCHMARK,
        help="Extract and evaluate one or more checkpoints.",
    )
    benchmark_parser.set_defaults(command=Command.BENCHMARK)
    benchmark_parser.add_argument("--dataset-root", type=Path, required=True)
    benchmark_parser.add_argument(
        "--checkpoint",
        action="append",
        nargs="+",
        required=True,
        metavar="CHECKPOINT",
        help=(
            "PATH, or PATH ARCHITECTURE DISTANCE; repeat to benchmark "
            "additional checkpoints."
        ),
    )
    benchmark_parser.add_argument(
        "--output", type=Path, required=True, help="New benchmark directory."
    )
    benchmark_parser.add_argument(
        "--device", type=DeviceName, choices=list(DeviceName), default=DeviceName.AUTO
    )
    benchmark_parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)

    status = commands.add_parser(
        Command.STATUS, help="Inspect checkpoint outcomes and verify completed results."
    )
    status.set_defaults(command=Command.STATUS)
    status.add_argument("--run", type=Path, required=True, help="Benchmark or checkpoint directory.")

    query = commands.add_parser(
        Command.QUERY, help="Save retrieval matches for one query as a PNG."
    )
    query.set_defaults(command=Command.QUERY)
    query.add_argument(
        "--run", type=Path, required=True,
        help="Completed direct-retrieval checkpoint directory from benchmark.",
    )
    query.add_argument("--query", required=True, help="Exact query filename, including extension.")
    query.add_argument("--output", type=Path, required=True, help="New PNG file.")

    plot = commands.add_parser(Command.PLOT, help="Plot CMC curves from saved evaluations.")
    plot.set_defaults(command=Command.PLOT)
    plot.add_argument(
        "--run", type=Path, action="append", required=True,
        help="Benchmark or evaluation directory; repeat to compare saved runs.",
    )
    plot.add_argument(
        "--label", action="append",
        help="Legend label. Repeat once per curve, in order after expanding benchmark directories.",
    )
    plot.add_argument("--output", type=Path, required=True, help="New figure directory.")

    analysis_defaults = BootstrapSettings()
    analysis = commands.add_parser(
        Command.COMPARE_EVALUATIONS,
        help="Compare two saved evaluations with paired identity-bootstrap intervals.",
        description=(
            "Compare two saved evaluations with paired identity-bootstrap intervals. "
            "Differences are candidate minus reference. Intervals are pointwise. "
            "The command checks that query filenames, identities, cameras, and skip status match. "
            "Verify that both evaluations used the same gallery and scoring protocol."
        ),
    )
    analysis.set_defaults(command=Command.COMPARE_EVALUATIONS)
    analysis.add_argument(
        "--reference", type=Path, required=True,
        help="Saved reference evaluation directory.",
    )
    analysis.add_argument(
        "--candidate", type=Path, required=True,
        help="Saved candidate evaluation directory.",
    )
    analysis.add_argument(
        "--output", type=Path, required=True,
        help="New analysis directory; must not already exist.",
    )
    analysis.add_argument(
        "--resamples", type=int, default=analysis_defaults.resamples,
        help="Number of bootstrap resamples (default: %(default)s).",
    )
    analysis.add_argument(
        "--confidence-level", type=float, default=analysis_defaults.confidence_level,
        help="Confidence level as a fraction; 0.95 means 95%% (default: %(default)s).",
    )
    analysis.add_argument(
        "--seed", type=int, default=analysis_defaults.seed,
        help="Random seed for bootstrap resampling (default: %(default)s).",
    )

    return parser


def _reranking_settings(args: argparse.Namespace) -> RerankingSettings:
    """Resolve evaluation flags into the settings used for scoring and saved results."""
    method = args.rerank
    components = (
        args.global_neighbors, args.camera_neighbors, args.global_expansion, args.camera_expansion
    )
    if method is not RerankingMethod.CA_JACCARD and any(value is not None for value in components):
        raise ValueError("CA-Jaccard component options require --rerank ca_jaccard.")
    if method is not RerankingMethod.K_RECIPROCAL and (args.k1 is not None or args.k2 is not None):
        raise ValueError("--k1 and --k2 require --rerank k_reciprocal.")
    if method is RerankingMethod.NONE and args.lambda_value is not None:
        raise ValueError("--lambda-value requires --rerank k_reciprocal or ca_jaccard.")

    defaults = RerankingSettings()
    k1, k2 = args.k1, args.k2
    camera = None
    if method is RerankingMethod.CA_JACCARD:
        k1, k2 = args.global_neighbors, args.global_expansion
        camera_defaults = CameraAwareSettings()
        k1_intra, k1_inter = args.camera_neighbors or (
            camera_defaults.k1_intra, camera_defaults.k1_inter
        )
        k2_intra, k2_inter = args.camera_expansion or (
            camera_defaults.k2_intra, camera_defaults.k2_inter
        )
        camera = CameraAwareSettings(
            neighbors=NeighborMode.GLOBAL if k1 is not None else camera_defaults.neighbors,
            expansion=NeighborMode.GLOBAL if k2 is not None else camera_defaults.expansion,
            k1_intra=k1_intra,
            k1_inter=k1_inter,
            k2_intra=k2_intra,
            k2_inter=k2_inter,
        )
    return RerankingSettings(
        method=method,
        k1=defaults.k1 if k1 is None else k1,
        k2=defaults.k2 if k2 is None else k2,
        lambda_value=defaults.lambda_value if args.lambda_value is None else args.lambda_value,
        camera_aware=camera,
    )


def main(argv: list[str] | None = None) -> int:
    """Parse a command, run it, and report errors to stderr.

    Args:
        argv: Arguments without the program name; None reads sys.argv.

    Returns:
        Zero on success, 2 for input/runtime errors, and 130 when interrupted.

    Raises:
        SystemExit: argparse handles help and invalid command arguments.
    """
    parser = _parser()
    args = parser.parse_args(argv)
    command = Command(args.command)
    if command in {Command.EXTRACT, Command.EVALUATE, Command.BENCHMARK} and args.batch_size < 1:
        parser.error("--batch-size must be a positive integer")

    try:
        match command:
            case Command.EXTRACT:
                extract(
                    ExtractionOptions(
                        dataset_root=args.dataset_root,
                        checkpoint=args.checkpoint,
                        output=args.output,
                        architecture=args.architecture,
                        device=args.device,
                        batch_size=args.batch_size,
                    )
                )
                return 0
            case Command.EVALUATE:
                try:
                    reranking = _reranking_settings(args)
                except ValueError as error:
                    parser.error(str(error))
                evaluate_extraction(
                    EmbeddingEvaluationOptions(
                        extraction=args.extraction,
                        output=args.output,
                        batch_size=args.batch_size,
                        distance=args.distance,
                        reranking=reranking,
                    )
                )
                return 0
            case Command.BENCHMARK:
                try:
                    checkpoints = tuple(
                        _checkpoint_spec(values) for values in args.checkpoint
                    )
                except ValueError as exc:
                    parser.error(str(exc))

                benchmark(
                    BenchmarkOptions(
                        dataset_root=args.dataset_root,
                        checkpoints=checkpoints,
                        output=args.output,
                        device=args.device,
                        batch_size=args.batch_size,
                    )
                )
                return 0
            case Command.STATUS:
                report = inspect_status(args.run)
                print(json.dumps(asdict(report), indent=2))
                match report.state:
                    case InspectionState.INCONSISTENT:
                        return 2
                    case (
                        ExecutionState.PENDING
                        | ExecutionState.RUNNING
                        | ExecutionState.COMPLETED
                        | ExecutionState.FAILED
                        | ExecutionState.CANCELLED
                        | InspectionState.INCOMPLETE
                        | InspectionState.UNFINISHED
                    ):
                        return 0
                assert_never(report.state)
            case Command.QUERY:
                save_query_figure(args.run, args.query, args.output)
                return 0
            case Command.PLOT:
                save_cmc_plots(args.run, args.output, args.label)
                return 0
            case Command.COMPARE_EVALUATIONS:
                save_paired_analysis(
                    args.reference, args.candidate, args.output,
                    BootstrapSettings(
                        resamples=args.resamples,
                        confidence_level=args.confidence_level,
                        seed=args.seed,
                    ),
                )
                return 0
        assert_never(command)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(
            "Interrupted. Partial output may remain; retry with a new output directory.",
            file=sys.stderr,
        )
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
