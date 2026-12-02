"""Record progress, timings, and failures for checkpoint evaluations.

Each checkpoint has an execution.json record. Updates replace it atomically,
so interruption or a write failure leaves the last complete record available.
"""

import json
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from time import perf_counter
from typing import Any, TypedDict, Unpack, assert_never

from .artifacts import EXECUTION_FILE, SCHEMA_VERSION, write_json
from .configuration import (
    DEFAULT_ARCHITECTURE,
    DEFAULT_DISTANCE,
    DistanceMetric,
    ModelArchitecture,
)


class ExecutionState(StrEnum):
    """Name the recorded phases of an evaluation's lifetime.

    Completed, failed, and cancelled records are terminal; they cannot be restarted.
    """

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Stage(StrEnum):
    """Identify the work currently being timed inside an evaluation.

    Values are also used as keys in timings_seconds in the saved execution record.
    """

    LOAD = "load_checkpoint"
    EXTRACT = "extract_embeddings"
    EVALUATE = "evaluate"
    SAVE = "save_outputs"
    VALIDATE = "validate_outputs"


@dataclass(frozen=True)
class Progress:
    """Record how much of an image split has been extracted.

    Completed and total count images, including the last batch already copied
    to the output embedding array.
    """

    split: str
    completed: int
    total: int
    unit: str = "images"


@dataclass(frozen=True)
class Failure:
    """Store an exception name and its readable message.

    These fields are serialized into execution.json for later status inspection.
    """

    type: str
    message: str


class ExecutionUpdate(TypedDict, total=False):
    """Describe fields that may change during evaluation.

    Checkpoint identity and schema fields are fixed at record creation.
    """

    state: ExecutionState
    stage: Stage | None
    progress: Progress | None
    error: Failure | None
    device: str
    checkpoint_sha256: str
    timings_seconds: dict[str, float]


def _can_transition(old: ExecutionState, new: ExecutionState) -> bool:
    """Apply the transition policy for every defined execution state."""
    match old:
        case ExecutionState.PENDING:
            return new in {ExecutionState.PENDING, ExecutionState.RUNNING}
        case ExecutionState.RUNNING:
            return new in {
                ExecutionState.RUNNING,
                ExecutionState.COMPLETED,
                ExecutionState.FAILED,
                ExecutionState.CANCELLED,
            }
        case ExecutionState.COMPLETED | ExecutionState.FAILED | ExecutionState.CANCELLED:
            return False
    assert_never(old)


def utc_now() -> str:
    """Create a timestamp for an execution-state change.

    Returns:
        An ISO 8601 timestamp with an explicit UTC offset.
    """
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CheckpointMetadata:
    """Identify the checkpoint whose evaluation is being recorded.

    The checkpoint hash is filled in after the file is opened. The benchmark
    does not infer training data or other provenance from a filename.
    """

    checkpoint_name: str
    checkpoint: str
    checkpoint_sha256: str | None = None
    architecture: ModelArchitecture = DEFAULT_ARCHITECTURE
    distance: DistanceMetric = DEFAULT_DISTANCE


class Execution:
    """Maintain one evaluation's state; terminal records cannot be restarted.

    Each update atomically replaces execution.json in the same directory.
    A hard process exit can leave the last recorded state as running; this
    record does not establish whether that process is still alive.
    """

    def __init__(
        self, directory: Path, metadata: CheckpointMetadata
    ) -> None:
        """Create the initial pending execution record in an existing directory.

        Args:
            directory: Checkpoint output directory; execution.json must be new.
            metadata: Checkpoint identity and model settings for this evaluation.

        Raises:
            OSError: The initial record exists or cannot be written.
        """
        self.path = directory / EXECUTION_FILE
        self.timings: dict[str, float] = {}
        self.record = {
            **asdict(metadata),
            "schema_version": SCHEMA_VERSION,
            "state": ExecutionState.PENDING,
            "stage": None,
            "progress": None,
            "started_utc": None,
            "updated_utc": utc_now(),
            "finished_utc": None,
            "timings_seconds": {},
            "error": None,
        }
        write_json(self.path, self.record)

    def update(self, **changes: Unpack[ExecutionUpdate]) -> None:
        """Apply a valid state transition and atomically persist the change.

        Raises:
            ValueError: The transition is invalid or a value cannot be serialized.
            OSError: Writing or replacing the file fails.

        The previous in-memory and on-disk records survive a failed replacement.
        """
        old = ExecutionState(self.record["state"])
        new = ExecutionState(changes.get("state", old))
        if not _can_transition(old, new):
            raise ValueError(f"Invalid execution transition: {old} -> {new}")

        updates = {
            key: asdict(value) if isinstance(value, (Progress, Failure)) else value
            for key, value in changes.items()
        }
        record = {**self.record, **updates, "updated_utc": utc_now()}
        if new == ExecutionState.RUNNING and old == ExecutionState.PENDING:
            record["started_utc"] = record["updated_utc"]
        if new in {
            ExecutionState.COMPLETED,
            ExecutionState.FAILED,
            ExecutionState.CANCELLED,
        }:
            record["finished_utc"] = record["updated_utc"]

        self._replace_record(record)

    @contextmanager
    def stage(self, stage: Stage) -> Iterator[None]:
        """Record the active stage and measure its successful completion.

        The elapsed duration includes the initial record update. If the body raises,
        the stage name remains recorded and no completed duration is added.
        """
        started = perf_counter()
        self.update(stage=stage, progress=None, timings_seconds=self.timings)
        yield
        # Extraction and metric saving can visit the same stage separately.
        self.timings[stage] = self.timings.get(stage, 0.0) + perf_counter() - started

    def _replace_record(self, record: dict[str, Any]) -> None:
        """Persist a new record before changing the in-memory copy.

        A temporary file in the same directory makes replacement atomic. Temporary
        files are removed after success or failure; write errors propagate.
        """
        contents = json.dumps(record, indent=2, allow_nan=False) + "\n"
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                dir=self.path.parent,
                prefix=".execution-",
                suffix=".tmp",
                delete=False,
            ) as handle:
                temporary = Path(handle.name)
                handle.write(contents)
                handle.flush()
                os.fsync(handle.fileno())
            # Replacing a file in the same directory keeps readers from seeing partial JSON.
            os.replace(temporary, self.path)
            self.record = json.loads(contents)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
