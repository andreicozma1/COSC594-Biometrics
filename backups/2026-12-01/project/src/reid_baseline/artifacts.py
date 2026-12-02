"""Write JSON records and check the integrity of saved result files.

Manifests record file sizes and SHA-256 hashes after content validation.
Mutable execution records stay outside the inventory.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2

# Shared names keep writers, loaders, and the integrity inventory in agreement.
IMAGES_FILE = "images.json"
SETTINGS_FILE = "settings.json"
EMBEDDINGS_FILE = "embeddings.npz"
METRICS_FILE = "metrics.json"
PER_QUERY_FILE = "per-query.json"
CAMERA_METRICS_FILE = "camera-metrics.json"
COMPARISON_FILE = "comparison.json"
EXECUTION_FILE = "execution.json"
MANIFEST_FILE = "manifest.json"
RESULT_PROVENANCE_FILE = "result-provenance.json"
ANALYSIS_FILE = "analysis.json"
QUERY_CHANGES_FILE = "query-changes.json"


def _canonical_gallery(records: list[Any]) -> list[dict[str, Any]]:
    """Return ordered path and identity fields used to bind rankings to a gallery."""
    return [
        {"path": record["path"], "pid": record["pid"], "camera": record["camera"]}
        if isinstance(record, Mapping)
        else {"path": record.path, "pid": record.pid, "camera": record.camera}
        for record in records
    ]


def gallery_fingerprint(records: list[Any]) -> str:
    """Hash ordered gallery paths and labels using stable JSON encoding."""
    encoded = json.dumps(_canonical_gallery(records), separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def write_result_provenance(
    directory: Path, gallery: list[Any], *, include_gallery: bool = True
) -> None:
    """Bind metric bytes to a gallery, optionally storing its ordered records."""
    payload = {
        "schema_version": 1,
        "gallery_sha256": gallery_fingerprint(gallery),
        "results": {
            name: asdict(FileInfo.read(directory / name))
            for name in (METRICS_FILE, PER_QUERY_FILE)
        },
    }
    if include_gallery:
        payload["gallery"] = _canonical_gallery(gallery)
    write_json(directory / RESULT_PROVENANCE_FILE, payload)


def read_result_provenance(directory: Path) -> tuple[str | None, str]:
    """Validate available integrity data and return gallery fingerprint and status.

    New outputs require a manifest. Legacy directories without provenance remain
    readable, with ordered image metadata used when available.
    """
    manifest = directory / MANIFEST_FILE
    provenance = directory / RESULT_PROVENANCE_FILE
    images = directory / IMAGES_FILE
    try:
        if manifest.is_file():
            required = {METRICS_FILE, PER_QUERY_FILE, CAMERA_METRICS_FILE}
            if provenance.is_file():
                required.add(RESULT_PROVENANCE_FILE)
            if images.is_file():
                required.add(IMAGES_FILE)
            verify_manifest(directory, required)
        elif (directory / EXECUTION_FILE).is_file():
            execution = json.loads((directory / EXECUTION_FILE).read_text())
            if execution.get("state") == "completed":
                raise ValueError("completed result is missing its integrity manifest")
        if provenance.is_file():
            if not manifest.is_file():
                raise ValueError("result provenance is missing its integrity manifest")
            value = json.loads(provenance.read_text())
            if value.get("schema_version") != 1:
                raise ValueError("unsupported result provenance schema")
            recorded_fingerprint = value["gallery_sha256"]
            if "gallery" in value:
                fingerprint = gallery_fingerprint(value["gallery"])
            elif images.is_file():
                fingerprint = gallery_fingerprint(json.loads(images.read_text())["gallery"])
            else:
                raise ValueError("gallery records are missing from provenance and images")
            if fingerprint != recorded_fingerprint:
                raise ValueError("gallery fingerprint does not match its ordered records")
            if set(value["results"]) != {METRICS_FILE, PER_QUERY_FILE}:
                raise ValueError("result provenance must bind metrics and per-query files")
            for name, expected in value["results"].items():
                if name not in {METRICS_FILE, PER_QUERY_FILE} or FileInfo.read(directory / name) != FileInfo(**expected):
                    raise ValueError(f"result provenance does not match {name}")
            return fingerprint, "verified"
        if images.is_file():
            value = json.loads(images.read_text())
            fingerprint = gallery_fingerprint(value["gallery"])
            return fingerprint, "verified" if manifest.is_file() else "legacy metadata only (unverified)"
        return None, "unavailable (legacy output has no gallery identity)"
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Cannot validate result provenance in {directory}: {error}") from error


def write_json(path: Path, value: Any) -> None:
    """Serialize a record and create a new JSON file.

    Nonfinite values raise ValueError before writing. Existing files and file
    access failures raise OSError.
    """
    contents = json.dumps(value, indent=2, allow_nan=False) + "\n"
    with path.open("x") as handle:
        handle.write(contents)


@dataclass(frozen=True)
class FileInfo:
    """Describe the bytes saved for one output file.

    The digest detects content changes even when the file size is unchanged.
    """

    bytes: int
    sha256: str

    @classmethod
    def read(cls, path: Path) -> "FileInfo":
        """Read a file incrementally and return its size and digest.

        File-access errors propagate so callers can report the affected output.
        """
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        return cls(path.stat().st_size, digest)


@dataclass(frozen=True)
class Manifest:
    """Pair a format version with the files protected by an inventory.

    Decoding happens once at the JSON boundary. Verification then works with
    named fields and FileInfo records rather than nested dictionaries.
    """

    schema_version: int
    files: dict[str, FileInfo]

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "Manifest":
        """Decode the root record and its nested file descriptions.

        Missing or unexpected fields raise TypeError or KeyError. Values are
        compared with the current version and actual file contents by verification.
        """
        fields = dict(values)
        files = fields.pop("files")
        if not isinstance(files, Mapping):
            raise TypeError("Manifest files must be a JSON object.")
        return cls(
            files={name: FileInfo(**info) for name, info in files.items()},
            **fields,
        )


def _output_path(directory: Path, name: str) -> Path:
    """Resolve a listed file within its result directory.

    Absolute paths, escaping symlinks, and missing files raise ValueError.
    """
    path = directory / name
    if (
        Path(name).is_absolute()
        or not path.resolve().is_relative_to(directory.resolve())
        or not path.is_file()
    ):
        raise ValueError(f"Missing or invalid saved output: {name}")
    return path


def write_manifest(directory: Path, required: set[str]) -> None:
    """Hash required files and create a new manifest after they all exist.

    The caller validates file contents first. Execution state is mutable, so
    neither execution.json nor the manifest itself can enter the inventory.
    """
    if {EXECUTION_FILE, MANIFEST_FILE} & required:
        raise ValueError("Execution state and the manifest cannot inventory themselves.")
    files = {
        name: FileInfo.read(_output_path(directory, name))
        for name in sorted(required)
    }
    manifest = Manifest(SCHEMA_VERSION, files)
    write_json(directory / MANIFEST_FILE, asdict(manifest))


def verify_manifest(directory: Path, required: set[str]) -> None:
    """Check every inventoried file, including all required outputs.

    Missing or changed files and malformed manifests raise ValueError. Extra
    files outside the inventory, such as inspection notes, are allowed.
    """
    try:
        manifest = Manifest.from_mapping(json.loads((directory / MANIFEST_FILE).read_text()))
        if manifest.schema_version != SCHEMA_VERSION:
            raise ValueError("Unsupported manifest schema version.")
        if not required.issubset(manifest.files):
            raise ValueError("Manifest is missing required outputs.")

        for name, expected in manifest.files.items():
            path = _output_path(directory, name)
            if FileInfo.read(path) != expected:
                raise ValueError(f"Saved output failed integrity check: {name}")
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"Cannot verify manifest in {directory}: {error}") from error
