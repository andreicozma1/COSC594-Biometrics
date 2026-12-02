"""Render retrieval results as camera rows with shared score colors.

The query appears in its camera row. Gallery images retain their global ranks;
header metrics use the full ranking even though only five images per camera show.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from matplotlib import colormaps
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.cm import ScalarMappable
from matplotlib.colors import ListedColormap, Normalize
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from PIL import Image

from .data import ImageRecord
from .evaluation import average_precision, eligible_gallery_indices

MATCHES_PER_CAMERA = 5  # Agreed retrieval view; ranks still refer to the full gallery.
# Presentation defaults leave room for portrait crops and their captions.
FIGURE_WIDTH = 11.4
CAMERA_ROW_HEIGHT = 3.4
QUERY_COLOR = "#2056aa"
MATCH_COLOR = "#177b35"
OTHER_COLOR = "#b42318"


@dataclass(frozen=True)
class _RankedMatch:
    """Keep a gallery image's global rank attached to its score.

    Grouping images by camera must not renumber the original gallery ranking.
    """

    image: ImageRecord
    rank: int
    score: float


def _validate_ranking(
    query: ImageRecord,
    gallery: Sequence[ImageRecord],
    matches: Sequence[ImageRecord],
    scores: Sequence[float],
    output: Path,
    higher_is_better: bool,
) -> int:
    """Validate the full ranking before drawing a camera-grouped subset.

    Returns:
        The filtered gallery size used in the header.

    Raises:
        ValueError: Scores are nonfinite, misaligned, unsorted, or the ranking
            does not contain exactly the eligible gallery entries.
        FileExistsError: The destination already exists.
    """
    if len(matches) != len(scores) or not all(math.isfinite(score) for score in scores):
        raise ValueError("Every displayed match requires a finite score.")
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")

    eligible = eligible_gallery_indices(query, gallery)
    if len(matches) != len(eligible) or set(matches) != {gallery[i] for i in eligible}:
        raise ValueError(
            "Plots require the complete eligible gallery ranking, not a truncated top-k list."
        )
    if any((a < b if higher_is_better else a > b) for a, b in zip(scores, scores[1:])):
        raise ValueError("Gallery scores must be ordered from best to worst.")

    return len(eligible)


def _camera_matches(
    cameras: Sequence[int],
    matches: Sequence[ImageRecord],
    scores: Sequence[float],
) -> dict[int, list[_RankedMatch]]:
    """Select the first five matches from each camera.

    Returns:
        Camera rows in the supplied camera order, retaining the original
        one-based gallery ranks and scores.
    """
    rows: dict[int, list[_RankedMatch]] = {camera: [] for camera in cameras}

    for rank, (image, score) in enumerate(zip(matches, scores), start=1):
        row = rows[image.camera]
        if len(row) < MATCHES_PER_CAMERA:
            row.append(_RankedMatch(image, rank, score))

    return rows


def _summary(
    query: ImageRecord,
    matches: Sequence[ImageRecord],
    shown: Sequence[_RankedMatch],
    gallery_size: int,
) -> list[str]:
    """Build the query, gallery, AP, and match-coverage header lines.

    AP uses the full ranking. Coverage divides displayed positive matches by
    all positive matches in that ranking, with N/A for an empty denominator.
    """
    positive_ranks = np.flatnonzero([image.pid == query.pid for image in matches]) + 1
    available = len(positive_ranks)
    correct = sum(match.image.pid == query.pid for match in shown)
    ap = average_precision(positive_ranks)

    ap_label = f"{ap:.1%}" if ap is not None else "N/A"
    coverage = f"{correct}/{available} ({correct / available:.1%})" if available else "N/A"
    return [
        f"Query: ID{query.pid} / C{query.camera} | "
        f"Gallery: {gallery_size:,} images | Same ID: {available}",
        f"AP: {ap_label} | Matches shown: {coverage}",
    ]


def _draw_image(
    axis: Axes,
    root: Path,
    record: ImageRecord,
    query: ImageRecord,
    match: _RankedMatch | None,
    scale: ScalarMappable,
) -> None:
    """Draw a crop with rank, identity, filename, score, and border color.

    The query uses blue text; matching and other identities use green and red.
    The score scale controls gallery borders independently of identity.
    Unreadable source images raise ValueError with the image path.
    """
    path = root / record.path
    try:
        with Image.open(path) as image:
            axis.imshow(image.convert("RGB"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Cannot read image {path}: {exc}") from exc

    # Text identifies the person; border color separately encodes score quality.
    is_query = match is None
    correct = record.pid == query.pid
    color = QUERY_COLOR if is_query else MATCH_COLOR if correct else OTHER_COLOR
    axis.set_axis_on()
    axis.set_xticks([])
    axis.set_yticks([])
    axis.set_title(
        "Query" if match is None else f"#{match.rank}",
        loc="left",
        fontsize=10,
        weight="bold",
        color=color,
    )
    axis.set_title(
        f"ID{record.pid}",
        loc="right",
        fontsize=9,
        weight="bold" if is_query or correct else "normal",
        color=color,
    )
    axis.text(
        0.5, -0.025, record.filename, transform=axis.transAxes, ha="center", va="top", fontsize=6
    )
    axis.set_xlabel("" if match is None else f"Score {match.score:.4g}", fontsize=8, labelpad=17)

    frame_color = "#626b73" if match is None else scale.to_rgba(np.array([match.score]))[0].tolist()
    for spine in axis.spines.values():
        spine.set_linewidth(3.5)
        spine.set_edgecolor(frame_color)


def _score_scale(shown: Sequence[_RankedMatch], higher_is_better: bool) -> ScalarMappable:
    """Map the displayed score range to a shared plasma color scale.

    Returns:
        A scale with yellow at the best score and purple at the worst. Equal
        scores share the palette midpoint instead of an invented range.
    """
    values = [match.score for match in shown] or [0.0]
    low, high = min(values), max(values)
    palette = colormaps["plasma" if higher_is_better else "plasma_r"]

    # Equal scores get one midpoint color, not an artificial best-to-worst range.
    if low == high:
        return ScalarMappable(Normalize(low, high), ListedColormap([palette(0.5)]))
    return ScalarMappable(Normalize(low, high), palette)


def _draw_footer(
    figure: Figure,
    legend_axis: Axes,
    colorbar_axis: Axes,
    scale: ScalarMappable,
    shown: Sequence[_RankedMatch],
    metric_label: str,
    higher_is_better: bool,
) -> None:
    """Draw the identity legend and score scale beneath the camera rows.

    The colorbar shows the range of displayed scores. Empty and constant-score
    rankings use a text label because a gradient would imply nonexistent variation.
    """
    legend_axis.set_axis_off()
    handles = [
        Line2D([], [], color=color, label=label)
        for label, color in (
            ("Query", QUERY_COLOR),
            ("Same ID", MATCH_COLOR),
            ("Other ID", OTHER_COLOR),
        )
    ]
    legend_axis.legend(handles=handles, loc="center", ncol=3, frameon=False, labelcolor="linecolor")
    direction = "higher is better" if higher_is_better else "lower is better"
    metric = f"{metric_label} ({direction})"
    if not shown:
        colorbar_axis.set_axis_off()
        colorbar_axis.text(0.5, 0.5, metric, ha="center", fontsize=9)
        return

    values = [match.score for match in shown]
    low, high = min(values), max(values)
    if low == high:
        colorbar_axis.set_axis_off()
        colorbar_axis.text(
            0.5, 0.5, f"All shown scores: {low:.4g}\n{metric}", ha="center", fontsize=9
        )
        return

    bar = figure.colorbar(scale, cax=colorbar_axis, orientation="horizontal")
    bar.set_label(metric, fontsize=9)
    bar.ax.tick_params(labelsize=8)
    best, worst = (high, low) if higher_is_better else (low, high)
    ticks = np.linspace(best, worst, 5)
    labels = [f"{score:.4g}" for score in ticks]
    labels[0] += "\nBest"
    labels[-1] += "\nWorst"
    bar.set_ticks(ticks.tolist(), labels=labels)
    if higher_is_better:
        bar.ax.invert_xaxis()


def save_match_grid(
    root: Path,
    query: ImageRecord,
    matches: Sequence[ImageRecord],
    scores: Sequence[float],
    output: Path,
    title: str,
    *,
    gallery: Sequence[ImageRecord],
    metric_label: str = "Squared Euclidean",
    higher_is_better: bool = False,
) -> int:
    """Save five matches per camera with global ranks and shared score colors.

    Args:
        root: Dataset root used to resolve original image paths.
        query: Query image and identity/camera labels.
        matches: Complete filtered gallery ranking, ordered best to worst.
        scores: Finite scores aligned with matches.
        output: New PNG path; missing parent directories are created.
        title: Heading identifying the dataset and checkpoint.
        gallery: Full gallery before query-specific filtering.
        metric_label: Score name displayed beside the colorbar.
        higher_is_better: Whether larger scores represent better matches.

    Returns:
        Number of gallery images drawn. AP uses the full ranking; match
        coverage uses only the displayed subset.

    Raises:
        ValueError: Ranking or scores are invalid, or an image cannot be read.
        OSError: The destination exists or cannot be written.
    """
    gallery_size = _validate_ranking(query, gallery, matches, scores, output, higher_is_better)
    # Keep the query camera even when filtering removes all its gallery matches.
    cameras = sorted({query.camera} | {item.camera for item in gallery if item.pid != -1})
    rows = _camera_matches(cameras, matches, scores)
    shown = [match for row in rows.values() for match in row]
    scale = _score_scale(shown, higher_is_better)

    image_columns = 1 + MATCHES_PER_CAMERA  # Query column followed by gallery matches.
    figure = Figure(
        figsize=(FIGURE_WIDTH, CAMERA_ROW_HEIGHT * len(cameras) + 2), layout="constrained"
    )
    FigureCanvasAgg(figure)
    try:
        figure.suptitle(
            "\n".join([title, *_summary(query, matches, shown, gallery_size)]), fontsize=11
        )
        grid = figure.add_gridspec(
            len(cameras) + 2,
            image_columns + 1,
            width_ratios=[0.25] + [1] * image_columns,
            height_ratios=[CAMERA_ROW_HEIGHT] * len(cameras) + [0.25, 0.18],
        )

        # Reserve separate columns for the camera label, query, and gallery crops.
        for row, camera in enumerate(cameras):
            axes = [figure.add_subplot(grid[row, column]) for column in range(image_columns + 1)]
            for axis in axes:
                axis.set_axis_off()
            axes[0].text(
                0,
                0.5,
                f"C{camera}",
                ha="left",
                va="center",
                weight="bold",
                transform=axes[0].transAxes,
            )
            if camera == query.camera:
                _draw_image(axes[1], root, query, query, None, scale)
            for axis, match in zip(axes[2:], rows[camera]):
                _draw_image(axis, root, match.image, query, match, scale)

        _draw_footer(
            figure,
            figure.add_subplot(grid[-2, 1:]),
            figure.add_subplot(grid[-1, 2:-1]),
            scale,
            shown,
            metric_label,
            higher_is_better,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as handle:
            figure.savefig(handle, format="png", dpi=100)
    finally:
        figure.clear()

    return len(shown)
