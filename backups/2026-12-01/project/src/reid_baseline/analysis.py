"""Compare saved query outcomes using paired identity-cluster resampling.

Intervals are conditional on the recorded gallery and ranking graph. Resampling
identities preserves their query groups; it does not rebuild neighborhoods or
represent training variance. Scores and interval endpoints are fractions.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
import hashlib
import json
import math
from pathlib import Path
import platform
import warnings

import numpy as np
from numpy.typing import NDArray
import scipy
from scipy.stats import bootstrap, DegenerateDataWarning

from .artifacts import (
    ANALYSIS_FILE,
    FileInfo,
    QUERY_CHANGES_FILE,
    write_json,
)
from .evaluation import QueryResult
from .results import read_saved_scores

AP_CHANGE_TOLERANCE = 1e-12
_BATCH_SIZE = 128
_CONSTANT_TOLERANCE = 1e-14


class RetrievalMetric(StrEnum):
    """Name the query-weighted retrieval measures included in comparisons."""

    MAP = "mAP"
    RANK1 = "rank1"
    RANK2 = "rank2"
    RANK3 = "rank3"
    RANK5 = "rank5"
    RANK10 = "rank10"


class IntervalStatus(StrEnum):
    """Distinguish estimated intervals from constant or undefined statistics."""

    ESTIMATED = "estimated"
    CONSTANT = "constant_across_observed_identities"
    UNDEFINED = "undefined_bca"


@dataclass(frozen=True)
class BootstrapSettings:
    """Set the resample count, two-sided coverage, and reproducible sampling seed.

    BCa intervals use identity-level jackknife corrections and common identity
    draws for both runs and their differences. Coverage is pointwise.
    """

    resamples: int = 10_000
    confidence_level: float = 0.95
    seed: int = 0

    def __post_init__(self) -> None:
        if type(self.resamples) is not int or self.resamples < 2:
            raise ValueError("--resamples must be an integer of at least 2.")
        if type(self.seed) is not int or self.seed < 0:
            raise ValueError("--seed must be a nonnegative integer.")
        if (
            isinstance(self.confidence_level, bool)
            or not isinstance(self.confidence_level, (float, int))
            or not math.isfinite(self.confidence_level)
            or not 0 < self.confidence_level < 1
        ):
            raise ValueError("--confidence-level must be strictly between 0 and 1.")


@dataclass(frozen=True)
class ScoreInterval:
    """Pair an observed score with BCa bounds and their availability status.

    Constant bounds describe the empirical point mass, not certainty about a
    population. Undefined BCa bounds remain None; no other method is substituted.
    """

    estimate: float
    lower: float | None
    upper: float | None
    status: IntervalStatus


@dataclass(frozen=True)
class MetricComparison:
    """Describe both scores and the paired candidate-minus-reference difference."""

    metric: RetrievalMetric
    reference: ScoreInterval
    candidate: ScoreInterval
    difference: ScoreInterval


@dataclass(frozen=True)
class ChangeQuantiles:
    """Summarize the distribution of per-query AP changes in fractions."""

    minimum: float
    p05: float
    p25: float
    median: float
    p75: float
    p95: float
    maximum: float


@dataclass(frozen=True)
class APChanges:
    """Count AP changes and decompose their contribution to the mean difference.

    Changes within AP_CHANGE_TOLERANCE count as unchanged. Signed contributions
    use every numerical delta, including those tiny differences, so they sum
    to mean_delta. Their denominator is the number of evaluated queries.
    """

    improved: int
    regressed: int
    unchanged: int
    mean_delta: float
    positive_contribution: float
    negative_contribution: float
    quantiles: ChangeQuantiles


@dataclass(frozen=True)
class FirstMatchChanges:
    """Count changes in first correct rank and transitions into or out of Rank-1."""

    improved: int
    regressed: int
    unchanged: int
    rank1_gained: int
    rank1_lost: int


@dataclass(frozen=True)
class GroupChanges:
    """Describe AP and Rank-1 changes for one camera or identity, without intervals."""

    group: int
    queries: int
    ap_improved: int
    ap_regressed: int
    ap_unchanged: int
    mean_ap_delta: float
    rank1_gained: int
    rank1_lost: int


@dataclass(frozen=True)
class QueryChange:
    """Preserve paired outcomes in reference order, including matching skipped rows."""

    filename: str
    pid: int
    camera: int
    reference_ap: float | None
    candidate_ap: float | None
    ap_delta: float | None
    reference_first_match_rank: int | None
    candidate_first_match_rank: int | None


@dataclass(frozen=True)
class PairedAnalysis:
    """Collect pointwise intervals, descriptive changes, and the paired population."""

    settings: BootstrapSettings
    total_queries: int
    valid_queries: int
    skipped_queries: int
    identities: int
    metrics: tuple[MetricComparison, ...]
    ap_changes: APChanges
    first_match_changes: FirstMatchChanges
    cameras: tuple[GroupChanges, ...]
    identity_changes: tuple[GroupChanges, ...]
    queries: tuple[QueryChange, ...]


def _validate_queries(queries: Sequence[QueryResult]) -> None:
    if not queries:
        raise ValueError("Saved queries must be nonempty.")
    for q in queries:
        if (
            not isinstance(q.filename, str)
            or not q.filename.strip()
            or type(q.pid) is not int
            or q.pid < 0
            or type(q.camera) is not int
            or q.camera < 0
        ):
            raise ValueError("Query filenames, identities, and camera IDs are invalid.")
        if q.first_match_rank is None:
            if q.ap is not None:
                raise ValueError(
                    "Skipped queries require null AP and first-match rank."
                )
        elif (
            type(q.first_match_rank) is not int
            or q.first_match_rank < 1
            or isinstance(q.ap, bool)
            or not isinstance(q.ap, (float, int))
            or not math.isfinite(q.ap)
            or not 0 <= q.ap <= 1
        ):
            raise ValueError(f"Invalid AP or first-match rank for {q.filename}.")
    if len({q.filename for q in queries}) != len(queries):
        raise ValueError("Saved query filenames must be unique.")


def _score_matrix(queries: Sequence[QueryResult]) -> NDArray[np.float64]:
    rows = []
    for query in queries:
        rank = query.first_match_rank
        assert rank is not None and query.ap is not None
        rows.append([query.ap, *(rank <= k for k in (1, 2, 3, 5, 10))])
    return np.array(rows, dtype=np.float64)


def _intervals(
    totals: NDArray[np.float64],
    counts: NDArray[np.int64],
    settings: BootstrapSettings,
) -> list[ScoreInterval]:
    """Resample identity sums and counts; jackknifing also removes whole identities."""
    estimates = totals.sum(axis=0) / counts.sum()
    constant = np.all(
        np.abs(totals - counts[:, None] * estimates) <= _CONSTANT_TOLERANCE, axis=0
    )
    active = totals[:, ~constant]
    intervals = [
        ScoreInterval(float(v), float(v), float(v), IntervalStatus.CONSTANT)
        for v in estimates
    ]
    if not active.shape[1]:
        return intervals

    def statistic(indices: np.ndarray, axis: int) -> np.ndarray:
        # SciPy keeps resample/jackknife draws before the final identity axis.
        numerators = active[indices].sum(axis=-2)
        denominators = counts[indices].sum(axis=axis)
        return np.moveaxis(numerators / denominators[..., None], -1, 0)

    with warnings.catch_warnings(), np.errstate(invalid="ignore", divide="ignore"):
        warnings.simplefilter("ignore", DegenerateDataWarning)
        result = bootstrap(
            (np.arange(len(counts)),),
            statistic,
            vectorized=True,
            paired=True,
            axis=-1,
            n_resamples=settings.resamples,
            batch=_BATCH_SIZE,
            confidence_level=settings.confidence_level,
            method="BCa",
            rng=np.random.default_rng(settings.seed),
        )
    for index, lower, upper in zip(
        np.flatnonzero(~constant),
        np.atleast_1d(result.confidence_interval.low),
        np.atleast_1d(result.confidence_interval.high),
        strict=True,
    ):
        if np.isfinite(lower) and np.isfinite(upper):
            intervals[index] = ScoreInterval(
                float(estimates[index]),
                float(lower),
                float(upper),
                IntervalStatus.ESTIMATED,
            )
        else:
            intervals[index] = ScoreInterval(
                float(estimates[index]), None, None, IntervalStatus.UNDEFINED
            )
    return intervals


def _group_changes(
    groups: np.ndarray, delta: np.ndarray, before: np.ndarray, after: np.ndarray
) -> tuple[GroupChanges, ...]:
    results = []
    for group in np.unique(groups):
        selected = groups == group
        d, a, b = delta[selected], before[selected], after[selected]
        improved, regressed = (
            int((d > AP_CHANGE_TOLERANCE).sum()),
            int((d < -AP_CHANGE_TOLERANCE).sum()),
        )
        results.append(
            GroupChanges(
                int(group),
                len(d),
                improved,
                regressed,
                len(d) - improved - regressed,
                float(d.mean()),
                int(((a > 1) & (b == 1)).sum()),
                int(((a == 1) & (b > 1)).sum()),
            )
        )
    return tuple(results)


def analyze_pairs(
    reference: Sequence[QueryResult],
    candidate: Sequence[QueryResult],
    settings: BootstrapSettings = BootstrapSettings(),
) -> PairedAnalysis:
    """Calculate paired identity-bootstrap intervals and AP-change summaries.

    Candidate rows are aligned by filename. Identities, cameras, and skip status
    must match exactly; skipped rows remain in the output but not the metrics.
    At least two evaluated identities are required. Scores stay query-weighted
    even when identities have different query counts. Inputs are not modified.

    The caller must establish compatible gallery and scoring contracts; query
    records alone cannot verify those. Intervals do not rebuild a ranking graph.
    """
    _validate_queries(reference)
    _validate_queries(candidate)
    by_name = {q.filename: q for q in candidate}
    if {q.filename for q in reference} != set(by_name):
        raise ValueError("Paired comparisons require the same query population.")
    aligned = [by_name[q.filename] for q in reference]
    changes = []
    valid_reference, valid_candidate = [], []
    for a, b in zip(reference, aligned, strict=True):
        if (a.pid, a.camera, a.ap is None) != (b.pid, b.camera, b.ap is None):
            raise ValueError(
                "Paired query identities, cameras, and skipped status must match."
            )
        delta = float(b.ap - a.ap) if a.ap is not None and b.ap is not None else None
        changes.append(
            QueryChange(
                a.filename,
                a.pid,
                a.camera,
                a.ap,
                b.ap,
                delta,
                a.first_match_rank,
                b.first_match_rank,
            )
        )
        if a.ap is not None:
            valid_reference.append(a)
            valid_candidate.append(b)
    pids = np.array([q.pid for q in valid_reference])
    identities, indices, counts = np.unique(
        pids, return_inverse=True, return_counts=True
    )
    if len(identities) < 2:
        raise ValueError(
            "Identity bootstrap requires at least two evaluated identities."
        )
    a, b = _score_matrix(valid_reference), _score_matrix(valid_candidate)
    a_sums = np.zeros((len(identities), len(RetrievalMetric)), dtype=np.float64)
    b_sums = np.zeros_like(a_sums)
    np.add.at(a_sums, indices, a)
    np.add.at(b_sums, indices, b)
    intervals = _intervals(
        np.concatenate((a_sums, b_sums, b_sums - a_sums), axis=1), counts, settings
    )
    width = len(RetrievalMetric)
    metrics = tuple(
        MetricComparison(
            name, intervals[i], intervals[i + width], intervals[i + 2 * width]
        )
        for i, name in enumerate(RetrievalMetric)
    )
    delta = b[:, 0] - a[:, 0]
    before = np.array([q.first_match_rank for q in valid_reference])
    after = np.array([q.first_match_rank for q in valid_candidate])
    improved, regressed = (
        int((delta > AP_CHANGE_TOLERANCE).sum()),
        int((delta < -AP_CHANGE_TOLERANCE).sum()),
    )
    ap_changes = APChanges(
        improved,
        regressed,
        len(delta) - improved - regressed,
        float(delta.mean()),
        float(delta[delta > 0].sum() / len(delta)),
        float(delta[delta < 0].sum() / len(delta)),
        ChangeQuantiles(
            *map(float, np.quantile(delta, [0, 0.05, 0.25, 0.5, 0.75, 0.95, 1]))
        ),
    )
    first = FirstMatchChanges(
        int((after < before).sum()),
        int((after > before).sum()),
        int((after == before).sum()),
        int(((before > 1) & (after == 1)).sum()),
        int(((before == 1) & (after > 1)).sum()),
    )
    cameras = np.array([q.camera for q in valid_reference])
    return PairedAnalysis(
        settings,
        len(reference),
        len(delta),
        len(reference) - len(delta),
        len(identities),
        metrics,
        ap_changes,
        first,
        _group_changes(cameras, delta, before, after),
        _group_changes(pids, delta, before, after),
        tuple(changes),
    )


@dataclass(frozen=True)
class AnalysisSource:
    """Identify the exact saved input bytes consumed by one comparison."""

    directory: str
    metrics: FileInfo
    per_query: FileInfo
    gallery_sha256: str | None
    gallery_status: str


def _read_scores(directory: Path) -> tuple[tuple[QueryResult, ...], AnalysisSource]:
    try:
        saved = read_saved_scores(directory)
        metrics_bytes, query_bytes = saved.metrics_bytes, saved.query_bytes
        queries = saved.queries
        return queries, AnalysisSource(
            str(directory),
            FileInfo(len(metrics_bytes), hashlib.sha256(metrics_bytes).hexdigest()),
            FileInfo(len(query_bytes), hashlib.sha256(query_bytes).hexdigest()),
            saved.gallery_sha256,
            saved.gallery_status,
        )
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise ValueError(
            f"Cannot read paired-analysis inputs in {directory}: {error}"
        ) from error


def save_paired_analysis(
    reference: Path,
    candidate: Path,
    output: Path,
    settings: BootstrapSettings = BootstrapSettings(),
) -> PairedAnalysis:
    """Read saved scores, write a new analysis directory, and print paired changes.

    Requires metrics.json and per-query.json in both input directories. Validates
    aggregates and available manifests, and rejects known gallery disagreement.
    Legacy outputs without gallery identity remain usable with an explicit warning.
    No inputs, original metrics, or manifests are changed.

    Raises:
        ValueError: Inputs, settings, counts, or paired populations disagree.
        OSError: Output exists or cannot be written. I/O failure may leave partial output.
    """
    output = output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(
            f"Output already exists: {output}. Choose a new directory."
        )
    a, a_source = _read_scores(reference.expanduser().resolve())
    b, b_source = _read_scores(candidate.expanduser().resolve())
    if a_source.gallery_sha256 and b_source.gallery_sha256:
        if a_source.gallery_sha256 != b_source.gallery_sha256:
            raise ValueError("Paired analysis requires the same ordered gallery.")
    if (
        a_source.gallery_status != "verified"
        or b_source.gallery_status != "verified"
    ):
        warnings.warn(
            "Gallery compatibility is unverified for at least one legacy result or metadata-only output.",
            stacklevel=2,
        )
    result = analyze_pairs(a, b, settings)
    record = asdict(result)
    queries = record.pop("queries")
    scope = (
        f"Approximate {settings.confidence_level * 100:g}% pointwise paired identity-bootstrap intervals; "
        "conditional on the fixed gallery, checkpoint, settings and ranking graph. "
        "Query identity/camera/skip and available gallery records are checked; legacy gallery "
        "identity may be unverified. Scoring compatibility depends on recorded settings. "
        "No training-seed or cross-identity graph uncertainty."
    )
    payload = {
        "scope": scope,
        "interval_method": "BCa",
        "score_units": "fractions",
        "ap_change_tolerance": AP_CHANGE_TOLERANCE,
        "reference": asdict(a_source),
        "candidate": asdict(b_source),
        "gallery_verification": {
            "status": (
                "verified match"
                if a_source.gallery_sha256 and b_source.gallery_sha256
                and a_source.gallery_status == b_source.gallery_status == "verified"
                else "unverified"
            ),
            "reference": a_source.gallery_status,
            "candidate": b_source.gallery_status,
        },
        "software": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": scipy.__version__,
        },
        "analysis": record,
    }
    # Serialize both records before creating a destination that could be left empty.
    json.dumps((payload, queries), allow_nan=False)
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / ANALYSIS_FILE, payload)
    write_json(output / QUERY_CHANGES_FILE, queries)
    print(
        f"Paired comparison: {result.valid_queries} queries / {result.identities} identities; "
        f"{result.skipped_queries} skipped."
    )
    print(
        f"{'Metric':<9} {'Reference':>10} {'Candidate':>10} {'Delta (pp)':>11}  "
        f"{settings.confidence_level * 100:g}% BCa interval (pp)"
    )
    for item in result.metrics:
        interval = item.difference
        bounds = (
            f"[{interval.lower * 100:+.3f}, {interval.upper * 100:+.3f}]"
            if interval.lower is not None and interval.upper is not None
            else "unavailable"
        )
        print(
            f"{item.metric:<9} {item.reference.estimate:>9.3%} {item.candidate.estimate:>9.3%} "
            f"{interval.estimate * 100:>+11.3f}  {bounds} ({interval.status})"
        )
    changes = result.ap_changes
    print(
        f"AP: {changes.improved} improved | {changes.regressed} regressed | {changes.unchanged} unchanged"
    )
    print("Intervals use saved rankings; scoring settings were not recomputed.")
    print(f"Saved analysis: {output}")
    return result
