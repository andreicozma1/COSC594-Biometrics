"""Estimate how a paired retrieval effect differs between two conditions."""

import argparse
from dataclasses import asdict
from pathlib import Path

import numpy as np

from reid_baseline.analysis import (
    BootstrapSettings,
    RetrievalMetric,
    _intervals,
    _read_scores,
    _score_matrix,
)
from reid_baseline.artifacts import write_json

SETTINGS = BootstrapSettings(resamples=10_000, confidence_level=0.95, seed=0)
ARMS = ("reference_a", "candidate_a", "reference_b", "candidate_b")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Estimate (candidate B − reference B) − (candidate A − reference A) "
            "with paired identity-bootstrap intervals. All four evaluations must "
            "share the same queries, gallery, and scoring protocol."
        )
    )
    for arm in ARMS:
        parser.add_argument(
            "--" + arm.replace("_", "-"), type=Path, required=True,
            help=f"Saved evaluation directory for {arm.replace('_', ' ')}.",
        )
    parser.add_argument("--output", type=Path, required=True, help="New JSON file.")
    args = parser.parse_args()

    try:
        output = args.output.expanduser()
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        sources, scores = {}, {}
        population = None
        for arm in ARMS:
            directory = getattr(args, arm).expanduser()
            queries, source = _read_scores(directory)
            ordered = sorted(queries, key=lambda query: query.filename)
            rows = [(q.filename, q.pid, q.camera, q.ap is None) for q in ordered]
            if population is None:
                population = rows
            elif population != rows:
                raise ValueError(
                    f"{arm} differs from reference_a in query filenames, "
                    "identities, cameras, or skip status."
                )
            sources[arm] = asdict(source)
            scores[arm] = _score_matrix([q for q in ordered if q.ap is not None])

        assert population is not None
        pids = [pid for _, pid, _, skipped in population if not skipped]
        identities, index, counts = np.unique(pids, return_inverse=True, return_counts=True)
        if len(identities) < 2:
            raise ValueError("At least two evaluated identities are required.")

        effect_a = scores["candidate_a"] - scores["reference_a"]
        effect_b = scores["candidate_b"] - scores["reference_b"]
        metrics = list(RetrievalMetric)
        totals = np.zeros((len(identities), len(metrics)), dtype=np.float64)
        np.add.at(totals, index, effect_b - effect_a)
        intervals = _intervals(totals, counts, SETTINGS)
        payload = {
            "contrast": "(candidate_b - reference_b) - (candidate_a - reference_a)",
            "interval_method": "BCa",
            "score_units": "fractions",
            "scope": (
                "Pointwise intervals conditional on fixed inputs and ranking graphs. "
                "Query alignment is checked. The caller must verify the gallery and scoring protocol."
            ),
            "settings": asdict(SETTINGS),
            "total_queries": len(population),
            "valid_queries": len(pids),
            "identities": len(identities),
            "sources": sources,
            "metrics": {
                metric: asdict(interval)
                for metric, interval in zip(metrics, intervals, strict=True)
            },
        }
        output.parent.mkdir(parents=True, exist_ok=True)
        write_json(output, payload)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
