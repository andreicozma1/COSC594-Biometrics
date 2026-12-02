"""Regenerate the recorded statistical comparisons from saved query outcomes."""

import argparse
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import sys

from reid_baseline.analysis import BootstrapSettings, save_paired_analysis

RECORD_DIRECTORY = Path(__file__).resolve().parent
REPOSITORY = RECORD_DIRECTORY.parents[2]


def _check_metrics(actual, expected) -> None:
    for observed, recorded in zip(actual, expected, strict=True):
        if observed.metric != recorded["metric"]:
            raise ValueError("Replayed metric names differ from the saved record.")
        for name in ("reference", "candidate", "difference"):
            interval = getattr(observed, name)
            target = recorded[name]
            if interval.status != target["status"]:
                raise ValueError(f"Replayed interval status differs: {observed.metric}/{name}.")
            for bound in ("estimate", "lower", "upper"):
                value, expected_value = getattr(interval, bound), target[bound]
                if value is None or expected_value is None:
                    agrees = value is expected_value
                else:
                    agrees = math.isclose(value, expected_value, rel_tol=0, abs_tol=1e-12)
                if not agrees:
                    raise ValueError(f"Replayed value differs: {observed.metric}/{name}/{bound}.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New comparison directory.")
    args = parser.parse_args()
    try:
        output = args.output.expanduser().absolute()
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}. Choose a new directory.")
        record = json.loads((RECORD_DIRECTORY / "comparisons.json").read_text())
        if record["bootstrap"]["method"] != "BCa" or record["bootstrap"]["paired"] is not True:
            raise ValueError("This record requires paired BCa identity resampling.")
        settings = BootstrapSettings(**record["bootstrap"]["settings"])
        sources = {}
        for name, source in record["sources"].items():
            directory = (REPOSITORY / source["directory"]).resolve()
            if not directory.is_relative_to(REPOSITORY):
                raise ValueError("Saved inputs must remain inside the repository.")
            for filename, key in (("metrics.json", "metrics_sha256"),
                                  ("per-query.json", "per_query_sha256")):
                digest = hashlib.sha256((directory / filename).read_bytes()).hexdigest()
                if digest != source[key]:
                    raise ValueError(f"Input changed: {directory / filename}.")
            sources[name] = directory
        output.mkdir(parents=True, exist_ok=False)
        for item in record["comparisons"]:
            analysis = save_paired_analysis(sources[item["reference"]], sources[item["candidate"]],
                                           output / item["name"], settings)
            _check_metrics(analysis.metrics, item["metrics"])
            if (asdict(analysis.ap_changes) != item["ap_changes"]
                or asdict(analysis.first_match_changes) != item["first_match_changes"]):
                raise ValueError(f"Replayed query-change summary differs: {item['name']}.")
        print(f"Verified all {len(record['comparisons'])} recorded comparisons.")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
