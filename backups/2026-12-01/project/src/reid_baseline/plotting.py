"""Plot CMC curves from saved Market-1501 evaluation results.

Saved result integrity, gallery identity, metric summaries, and per-query scores
are checked. Comparisons require matching queries and ordered galleries.
"""

import json
import math
import re
import warnings
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from textwrap import fill

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import PercentFormatter
from numpy.typing import NDArray

from .artifacts import COMPARISON_FILE, SETTINGS_FILE
from .configuration import CameraAwareSettings, DistanceMetric, ModelArchitecture, RerankingMethod, RerankingSettings
from .evaluation import QueryResult
from .results import read_saved_scores


# Keep the two views comparable; color and line style both distinguish curves.
EARLY_RANK_LIMIT = 50
_COLORS = ("#666666", "#0072B2", "#D55E00", "#009E73", "#8B4B9A")
_LINE_STYLES = ("--", "-", "-", "-.", ":")


@dataclass(frozen=True)
class CmcCurve:
    """Pair a legend label with the query results behind one curve.

    Ranks are one-based. The values method returns fractions over evaluated
    queries; skipped queries remain available for population checks.
    """

    label: str
    distance: DistanceMetric
    queries: tuple[QueryResult, ...]
    model: ModelArchitecture | None = None
    reranking: RerankingMethod = RerankingMethod.NONE
    camera_aware: CameraAwareSettings | None = None
    gallery_sha256: str | None = None
    gallery_status: str = "unavailable (legacy output has no gallery identity)"
    summary: dict[str, object] | None = None

    @property
    def valid_queries(self) -> int:
        """Count queries included in the CMC denominator.

        A missing first-match rank identifies a skipped query.
        """
        return sum(query.first_match_rank is not None for query in self.queries)

    @property
    def skipped_queries(self) -> int:
        """Count saved queries excluded from retrieval averages.

        These queries have no eligible positive gallery image.
        """
        return len(self.queries) - self.valid_queries

    def values(self, max_rank: int) -> NDArray[np.float64]:
        """Calculate Rank-1 through Rank-max_rank using the saved first matches.

        The returned fractions are cumulative and retain ties at their exact
        integer ranks. A positive limit and at least one evaluated query are required.
        """
        if max_rank < 1 or not self.valid_queries:
            raise ValueError("CMC needs a positive rank limit and evaluated queries.")
        first = sorted(q.first_match_rank for q in self.queries if q.first_match_rank is not None)
        return np.searchsorted(first, np.arange(1, max_rank + 1), side="right") / len(first)


def _read_curve(directory: Path, label: str, model: ModelArchitecture | None) -> CmcCurve:
    """Decode one evaluation and verify the CMC inputs against its summary.

    JSON access stays at this boundary. Consumers receive typed query results
    and a distance enum, independent of unrelated summary fields.
    """
    try:
        saved = read_saved_scores(directory)
        gallery_sha256, gallery_status = saved.gallery_sha256, saved.gallery_status
        metrics, queries = saved.metrics, saved.queries
        if model is None and (directory / SETTINGS_FILE).is_file():
            settings = json.loads((directory / SETTINGS_FILE).read_text())
            model = ModelArchitecture(settings["model"])
        reranking = RerankingSettings(**metrics["reranking"]) if "reranking" in metrics else RerankingSettings()
        curve = CmcCurve(
            label, DistanceMetric(metrics["distance"]), queries, model,
            reranking.method, reranking.camera_aware,
            gallery_sha256, gallery_status, metrics,
        )

        return curve
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Cannot read CMC results in {directory}: {error}") from error


def load_cmc_curves(
    runs: Sequence[Path], labels: Sequence[str] | None = None,
) -> list[CmcCurve]:
    """Load evaluations or expand benchmark folders in recorded checkpoint order.

    Args:
        runs: One or more folders containing evaluation files or comparison.json.
        labels: Optional legend labels, one per curve after benchmark expansion.

    Returns:
        Curves with matching query identities, cameras, filenames, and skip status.
        Input errors raise ValueError before any output directory is created.
    """
    curves: list[CmcCurve] = []
    try:
        for run in runs:
            directory = run.expanduser().resolve()
            comparison = directory / COMPARISON_FILE
            if comparison.is_file():
                for row in json.loads(comparison.read_text())["results"]:
                    name = row["directory"]
                    child = directory / name
                    if Path(name).name != name or child.resolve().parent != directory:
                        raise ValueError("Benchmark entries must name direct subdirectories.")
                    model = ModelArchitecture(row["architecture"])
                    label = f"{model} | {Path(row['checkpoint']).stem}"
                    curve = _read_curve(child, label, model)
                    if "distance" in row and DistanceMetric(row["distance"]) is not curve.distance:
                        raise ValueError("Benchmark comparison distance disagrees with its child result.")
                    for name, expected in (curve.summary or {}).items():
                        if name not in row or name not in {
                            "mAP", "rank1", "rank2", "rank3", "rank5", "rank10",
                            "total_queries", "valid_queries", "skipped_queries",
                        }:
                            continue
                        observed = row[name]
                        if name in {"total_queries", "valid_queries", "skipped_queries"}:
                            if type(observed) is not int or observed != expected:
                                raise ValueError(f"Benchmark {name} disagrees with its child result.")
                        elif (
                            isinstance(observed, bool)
                            or not isinstance(observed, (int, float))
                            or not math.isfinite(observed)
                            or not isinstance(expected, (int, float))
                            or abs(observed - expected) > 1e-12
                        ):
                            raise ValueError(f"Benchmark {name} disagrees with its child result.")
                    settings_path = child / SETTINGS_FILE
                    if settings_path.is_file():
                        settings = json.loads(settings_path.read_text())
                        if "model" in settings and ModelArchitecture(settings["model"]) is not model:
                            raise ValueError("Benchmark architecture disagrees with child settings.")
                        if "checkpoint" in settings and Path(settings["checkpoint"]).name != row["checkpoint"]:
                            raise ValueError("Benchmark checkpoint disagrees with child settings.")
                    curves.append(curve)
            else:
                curves.append(_read_curve(directory, directory.name, None))
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Cannot load CMC comparison: {error}") from error

    if not curves:
        raise ValueError("Provide at least one saved evaluation to plot.")
    known_galleries = [curve.gallery_sha256 for curve in curves if curve.gallery_sha256]
    if known_galleries and any(value != known_galleries[0] for value in known_galleries[1:]):
        raise ValueError("CMC comparisons require the same ordered gallery.")
    if len(known_galleries) != len(curves) or any(
        curve.gallery_status != "verified" for curve in curves
    ):
        warnings.warn(
            "Gallery compatibility is unverified for at least one legacy result or metadata-only output.",
            stacklevel=2,
        )
    if labels is not None:
        if len(labels) != len(curves) or any(not label.strip() for label in labels):
            raise ValueError("Provide one nonempty --label per plotted curve.")
        curves = [
            replace(curve, label=label)
            for label, curve in zip(labels, curves, strict=True)
        ]

    # Matching skip status keeps every curve's denominator tied to the same queries.
    def population(curve: CmcCurve) -> set[tuple[str, int, int, bool]]:
        return {(q.filename, q.pid, q.camera, q.first_match_rank is None) for q in curve.queries}

    expected = population(curves[0])
    if any(population(curve) != expected for curve in curves[1:]):
        raise ValueError("CMC comparisons require the same queries and skipped-query status.")
    return curves


def _model_labels(curves: Sequence[CmcCurve]) -> list[str]:
    """Use recorded architectures where available, otherwise use the supplied labels.

    Standalone evaluations need descriptive labels because they do not save
    extraction settings. Model names are never guessed from checkpoint filenames.
    """
    return list(dict.fromkeys(
        curve.model.value.replace("_", "-") if curve.model else curve.label
        for curve in curves
    ))


def _cmc_figure(curves: Sequence[CmcCurve], *, full_range: bool) -> Figure:
    """Build one view with a shared legend and the same percentage scale.

    The lower limit follows the lowest Rank-1 score, rounded down to a decile.
    Thus every curve stays visible, including weaker future checkpoints.
    """
    last_rank = max(
        query.first_match_rank
        for curve in curves
        for query in curve.queries
        if query.first_match_rank is not None
    )
    limit = max(2, last_rank) if full_range else EARLY_RANK_LIMIT
    legend_labels = [
        fill(
            f"{c.label} | {c.distance.value.replace('_', ' ')}"
            + (
                " | " + RerankingSettings(method=c.reranking, camera_aware=c.camera_aware).label
                if c.reranking is not RerankingMethod.NONE else ""
            ),
            62,
        )
        for c in curves
    ]
    height = max(4.8, 3.3 + 0.22 * sum(label.count("\n") + 1 for label in legend_labels))
    if height > 9:
        raise ValueError("The legend is too long. Use shorter --label values or compare fewer curves.")

    figure = Figure(figsize=(6.5, height), dpi=180, layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots()
    for index, (curve, label) in enumerate(zip(curves, legend_labels, strict=True)):
        axes.step(
            np.arange(1, limit + 1), 100 * curve.values(limit), where="post", label=label,
            color=_COLORS[index % len(_COLORS)], linestyle=_LINE_STYLES[index % len(_LINE_STYLES)],
            linewidth=1.9,
        )

    figure.suptitle("Market-1501 CMC curves", fontsize=12)
    models = fill(" / ".join(_model_labels(curves)), 72)
    view = "full rank range" if full_range else f"ranks 1–{EARLY_RANK_LIMIT}"
    axes.set_title(f"{models} | {view}" if models else view, fontsize=9.5)
    axes.set_xlim(1, limit)
    if full_range:
        axes.set_xscale("log")
        ticks = [10 ** power for power in range(int(math.log10(limit)) + 1)]
        axes.set_xticks(ticks, labels=[f"{rank:,}" for rank in ticks])
    else:
        axes.set_xticks([1, 10, 20, 30, 40, 50])
    axes.set_xlabel("Rank k (log scale)" if full_range else "Rank k (top-k gallery images)", fontsize=10)
    axes.set_ylabel("Queries with a correct match", fontsize=10)
    minimum = 10 * math.floor(min(c.values(1)[0] for c in curves) * 10)
    axes.set_ylim(min(90, minimum), 100.5)
    axes.yaxis.set_major_formatter(PercentFormatter(xmax=100))
    axes.tick_params(labelsize=9)
    axes.grid(axis="y", color="#dddddd", linewidth=0.7)
    axes.spines[["top", "right"]].set_visible(False)
    figure.legend(loc="outside lower center", frameon=False, fontsize=8.5)
    return figure


def save_cmc_plots(
    runs: Sequence[Path], output: Path, labels: Sequence[str] | None = None,
) -> tuple[Path, Path]:
    """Write early-rank and logarithmic full-range PNGs to a new directory.

    Inputs are validated before output creation. Original images, embeddings,
    and checkpoints are not needed. Existing output directories are preserved.
    """
    output = output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}. Choose a new directory.")
    curves = load_cmc_curves(runs, labels)
    models = "-and-".join(
        re.sub(r"[^a-z0-9]+", "-", label.casefold()).strip("-")
        for label in _model_labels(curves)
    )
    prefix = f"market1501__{models}__cmc"
    variants = (f"01-ranks-001-{EARLY_RANK_LIMIT:03d}__linear", "02-full-rank-range__log-x")
    paths = tuple(output / f"{prefix}__{variant}.png" for variant in variants)

    # Build both layouts before writing so invalid inputs cannot leave partial figures.
    figures = [_cmc_figure(curves, full_range=full) for full in (False, True)]
    try:
        output.mkdir(parents=True, exist_ok=False)
        for figure, path in zip(figures, paths, strict=True):
            with path.open("xb") as handle:
                figure.savefig(handle, format="png")
    finally:
        for figure in figures:
            figure.clear()

    first = curves[0]
    print(
        f"CMC: {len(curves)} curves; {first.valid_queries} evaluated, "
        f"{first.skipped_queries} skipped queries each."
    )
    for path in paths:
        print(f"Saved CMC figure: {path}")
    return paths[0], paths[1]
