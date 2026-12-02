"""Inspect saved checkpoint outcomes without rerunning extraction or evaluation.

Completed checkpoints must pass their manifest checks. Running states describe
the last recorded update and do not establish whether a process is still alive.
"""

import json
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .artifacts import (
    COMPARISON_FILE,
    EXECUTION_FILE,
    MANIFEST_FILE,
    SCHEMA_VERSION,
    SETTINGS_FILE,
    verify_manifest,
)
from .execution import ExecutionState, Failure, Progress, Stage
from .results import EVALUATION_FILES


class InspectionState(StrEnum):
    """Describe conditions that cannot be represented by one execution record.

    Inconsistent results failed inspection. Incomplete benchmarks lack their
    final comparison; unfinished benchmarks contain a mixture of saved states.
    """

    INCONSISTENT = "inconsistent"
    INCOMPLETE = "incomplete"
    UNFINISHED = "unfinished"


@dataclass(frozen=True)
class CheckpointStatus:
    """Expose the recorded outcome and diagnostic details for one checkpoint.

    Timings are seconds spent in completed stages. Progress and error retain
    the last saved extraction counts and failure details, when present.
    """

    state: ExecutionState
    stage: Stage | None
    progress: Progress | None
    timings_seconds: dict[str, float]
    updated_utc: str
    error: Failure | None


@dataclass(frozen=True)
class InvalidStatus:
    """Explain why a checkpoint or benchmark could not be inspected.

    The command reports this state with a nonzero exit code.
    """

    error: str
    state: InspectionState = InspectionState.INCONSISTENT


@dataclass(frozen=True)
class BenchmarkStatus:
    """Group checkpoint reports under the overall recorded benchmark outcome.

    Comparison order is preserved when the summary exists. Interrupted
    benchmarks use checkpoint directory order instead.
    """

    state: ExecutionState | InspectionState
    checkpoints: dict[str, CheckpointStatus | InvalidStatus]


type StatusReport = CheckpointStatus | BenchmarkStatus | InvalidStatus


def _checkpoint_status(directory: Path) -> CheckpointStatus:
    """Decode one execution record and verify outputs marked complete.

    JSON keys are handled here so reporting can use typed fields. Missing,
    malformed, or altered files propagate to the inspection error handler.
    """
    record = json.loads((directory / EXECUTION_FILE).read_text())
    if record["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported execution schema version.")

    state = ExecutionState(record["state"])
    stage, progress, error = record["stage"], record["progress"], record["error"]
    report = CheckpointStatus(
        state=state,
        stage=Stage(stage) if stage is not None else None,
        progress=Progress(**progress) if progress is not None else None,
        timings_seconds=record["timings_seconds"],
        updated_utc=record["updated_utc"],
        error=Failure(**error) if error is not None else None,
    )
    if state is ExecutionState.COMPLETED:
        verify_manifest(directory, EVALUATION_FILES)
    return report


def _benchmark_status(directory: Path) -> BenchmarkStatus:
    """Inspect listed checkpoints, or discover records from an unfinished run.

    A final comparison identifies missing checkpoint directories. Before that
    file exists, only checkpoint directories still on disk can be discovered.
    """
    comparison = directory / COMPARISON_FILE
    if comparison.exists():
        rows = json.loads(comparison.read_text())["results"]
        # Inspection needs directory references; metric fields may grow independently.
        names = [row["directory"] for row in rows]
        if len(names) != len(set(names)):
            raise ValueError("Comparison lists a checkpoint directory more than once.")
        if any(Path(name).name != name or name in {".", ".."} for name in names):
            raise ValueError("Comparison checkpoint names must identify direct subdirectories.")
    else:
        # The benchmark creates every pending record before evaluating its first model.
        markers = (EXECUTION_FILE, SETTINGS_FILE, MANIFEST_FILE)
        names = sorted(
            child.name for child in directory.iterdir()
            if child.is_dir() and any((child / name).exists() for name in markers)
        )
    if not names:
        raise ValueError("No checkpoint execution records found in this benchmark directory.")

    checkpoints: dict[str, CheckpointStatus | InvalidStatus] = {}
    for name in names:
        report = inspect_status(directory / name)
        if isinstance(report, BenchmarkStatus):
            raise ValueError("Expected checkpoint directories, found a nested benchmark.")
        checkpoints[name] = report
    states = {item.state for item in checkpoints.values()}
    state: ExecutionState | InspectionState = InspectionState.UNFINISHED
    # Damage takes precedence so a failed sibling cannot hide changed completed results.
    for candidate in (
        InspectionState.INCONSISTENT, ExecutionState.FAILED,
        ExecutionState.CANCELLED, ExecutionState.RUNNING,
    ):
        if candidate in states:
            state = candidate
            break
    if states == {ExecutionState.PENDING}:
        state = ExecutionState.PENDING
    elif states == {ExecutionState.COMPLETED}:
        state = ExecutionState.COMPLETED if comparison.exists() else InspectionState.INCOMPLETE
    return BenchmarkStatus(state, checkpoints)


def inspect_status(directory: Path) -> StatusReport:
    """Inspect a checkpoint or benchmark and return a serializable report.

    This operation reads records and hashes completed outputs. It does not load
    image files, model weights, or embedding arrays, and never changes the run.
    """
    directory = directory.expanduser().resolve()
    try:
        if any((directory / name).exists() for name in (EXECUTION_FILE, SETTINGS_FILE, MANIFEST_FILE)):
            return _checkpoint_status(directory)
        return _benchmark_status(directory)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return InvalidStatus(f"Cannot inspect {directory}: {error}")
