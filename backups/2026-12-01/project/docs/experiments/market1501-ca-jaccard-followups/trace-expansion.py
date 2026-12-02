"""Trace query contexts in OSNet full CA-Jaccard versus camera-aware expansion."""

from dataclasses import replace
import argparse
import hashlib
import inspect
import json
from pathlib import Path
import sys

import numpy as np
from scipy.sparse import csr_matrix

from reid_baseline.analysis import AP_CHANGE_TOLERANCE, _read_scores
from reid_baseline.ca_jaccard import camera_aware_distances
from reid_baseline.configuration import (
    CameraAwareSettings, DistanceMetric, NeighborMode, RerankingMethod, RerankingSettings,
)
from reid_baseline.evaluation import QueryResult, average_precision, pairwise_distances, rank_gallery
from reid_baseline.results import load_extraction

REFERENCE = Path("docs/experiments/market1501-osnet-ca-jaccard")
DISTANCE = DistanceMetric.SQUARED_EUCLIDEAN
EMBEDDING_SHA256 = "42d8c22a9c3daf894822d99a356824b7296234eb828afbb08d1aa92ea5e94b07"
RANKING_SOURCE_SHA256 = "eac45c38e897c46bb873a991c1ff08a7fcf1412b78e7442c38ed818c0765b428"
MARKERS = {"reciprocal": "input_rows = original[:query_count].copy()",
           "expanded": "del global_rank, intra_rank, inter_rank"}


def capture(matrices: tuple[np.ndarray, np.ndarray, np.ndarray], cameras, settings, queries, gallery):
    """Collect sparse query rows at verified boundaries in unchanged ranking code."""
    lines, start = inspect.getsourcelines(camera_aware_distances)
    hooks = {}
    for stage, marker in MARKERS.items():
        positions = [start + offset for offset, line in enumerate(lines) if line.strip() == marker]
        if len(positions) != 1:
            raise RuntimeError(f"Cannot uniquely identify trace boundary {stage}.")
        hooks[positions[0]] = stage
    contexts = {}

    def trace_line(frame, event, _arg):
        if event == "line" and frame.f_lineno in hooks:
            stage = hooks[frame.f_lineno]
            assert stage not in contexts
            contexts[stage] = csr_matrix(frame.f_locals["encoding"][:len(queries)])
        return trace_line

    def trace_call(frame, _event, _arg):
        return trace_line if frame.f_code is camera_aware_distances.__code__ else None

    previous_trace = sys.gettrace()
    sys.settrace(trace_call)
    try:
        distances = camera_aware_distances(*matrices, cameras, settings)
    finally:
        sys.settrace(previous_trace)
    assert set(contexts) == set(MARKERS)
    for matrix in contexts.values():
        np.testing.assert_allclose(matrix.sum(axis=1), 1.0, rtol=0, atol=5e-7)
    gallery_pids = np.array([record.pid for record in gallery])
    outcomes, ranks = [], []
    for query, row in zip(queries, distances, strict=True):
        order = rank_gallery(query, gallery, row)
        positions = np.flatnonzero(gallery_pids[order] == query.pid)
        positive_ranks = positions + 1
        ranks.append(dict(zip(order[positions].tolist(), positive_ranks.tolist(), strict=True)))
        outcomes.append(QueryResult(
            query.filename, query.pid, query.camera, average_precision(positive_ranks),
            int(positive_ranks[0]) if len(positive_ranks) else None,
        ))
    return contexts, tuple(outcomes), ranks


def changes(index, before, after, pids, cameras):
    a, b = before.getrow(index), after.getrow(index)
    retained = np.intersect1d(a.indices, b.indices)
    added = np.setdiff1d(b.indices, a.indices)
    removed = np.setdiff1d(a.indices, b.indices)
    added, removed = added[added != index], removed[removed != index]
    same_id = pids == pids[index]
    cross_camera_match = same_id & (cameras != cameras[index])
    return {
        "added_cross_camera_matches": int(cross_camera_match[added].sum()),
        "removed_cross_camera_matches": int(cross_camera_match[removed].sum()),
        "added_other_id": int((~same_id[added]).sum()),
        "removed_other_id": int((~same_id[removed]).sum()),
        "retained_nonself": int((retained != index).sum()),
        "cross_camera_match_weight_delta": (
            float(b.data[cross_camera_match[b.indices]].sum(dtype=np.float64))
            - float(a.data[cross_camera_match[a.indices]].sum(dtype=np.float64))
        ),
    }


def named_changes(index, before, after, records):
    query = records[index]
    previous = dict(zip(before.getrow(index).indices.tolist(), before.getrow(index).data.tolist(), strict=True))
    current = dict(zip(after.getrow(index).indices.tolist(), after.getrow(index).data.tolist(), strict=True))
    result = {}
    for direction, changed, weights in (
        ("added", current.keys() - previous.keys(), current),
        ("removed", previous.keys() - current.keys(), previous),
    ):
        ordered = sorted(changed, key=lambda item: (-weights[item], item))
        matches = [i for i in ordered if records[i].pid == query.pid and records[i].camera != query.camera]
        other_ids = [i for i in ordered if records[i].pid != query.pid][:3]
        result[direction] = {
            name: [{"path": records[i].path, "pid": records[i].pid,
                    "camera": records[i].camera, "weight": weights[i]} for i in indices]
            for name, indices in (("cross_camera_matches", matches), ("top_other_id_neighbors", other_ids))
        }
    return result


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extraction", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="New trace JSON file.")
    args = parser.parse_args()
    output = args.output.expanduser()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    if not __debug__:
        parser.error("Run with Python assertions enabled to validate the replay.")
    extraction_dir = args.extraction.expanduser()
    input_hashes = {
        name: sha256(extraction_dir / name)
        for name in ("embeddings.npz", "images.json", "settings.json")
    }
    if input_hashes["embeddings.npz"] != EMBEDDING_SHA256:
        parser.error("Embedding hash differs from the recorded Market-trained OSNet extraction.")
    ranking_source = Path(inspect.getfile(camera_aware_distances))
    if sha256(ranking_source) != RANKING_SOURCE_SHA256:
        parser.error("CA-Jaccard ranking source differs from the recorded trace revision.")
    extraction = load_extraction(extraction_dir)
    queries, gallery = extraction.queries, extraction.gallery
    records = [*queries, *gallery]
    cameras = np.array([record.camera for record in records])
    pids = np.array([record.pid for record in records])
    q, g = extraction.query_features, extraction.gallery_features
    matrices = (
        pairwise_distances(q, g, DISTANCE),
        pairwise_distances(q, q, DISTANCE),
        pairwise_distances(g, g, DISTANCE),
    )
    full_camera = CameraAwareSettings(
        neighbors=NeighborMode.CAMERA_AWARE,
        expansion=NeighborMode.CAMERA_AWARE,
        k1_intra=5,
        k1_inter=20,
        k2_intra=2,
        k2_inter=4,
    )
    contexts, outcomes, sources, ranks = {}, {}, {}, {}
    for label, condition, camera in (
        ("expansion", "expansion", replace(full_camera, neighbors=NeighborMode.GLOBAL)),
        ("full", "both", full_camera),
    ):
        print(f"Tracing {label}", flush=True)
        settings = RerankingSettings(
            method=RerankingMethod.CA_JACCARD,
            k1=20,
            k2=6,
            lambda_value=0.3,
            camera_aware=camera,
        )
        contexts[label], outcomes[label], ranks[label] = capture(matrices, cameras, settings, queries, gallery)
        saved, source = _read_scores(REFERENCE / condition)
        assert outcomes[label] == saved, f"{label} scoring differs from saved outcomes"
        sources[label] = source.per_query.sha256
        print(f"Verified {len(saved)} traced outcomes against {label} reference", flush=True)
    rows = []
    for i, (before, after) in enumerate(zip(outcomes["expansion"], outcomes["full"], strict=True)):
        assert before.ap is not None and after.ap is not None
        rows.append({
            "filename": before.filename, "pid": before.pid, "camera": before.camera,
            "ap_delta": after.ap - before.ap, "before_rank": before.first_match_rank,
            "after_rank": after.first_match_rank,
            **{stage: changes(i, contexts["expansion"][stage], contexts["full"][stage], pids, cameras)
               for stage in MARKERS},
        })
    summary = {}
    for name, select in (
        ("ap_gain", lambda r: r["ap_delta"] > AP_CHANGE_TOLERANCE),
        ("ap_loss", lambda r: r["ap_delta"] < -AP_CHANGE_TOLERANCE),
        ("ap_gain_same_first_rank", lambda r: r["ap_delta"] > AP_CHANGE_TOLERANCE
         and r["before_rank"] == r["after_rank"]),
        ("ap_loss_same_first_rank", lambda r: r["ap_delta"] < -AP_CHANGE_TOLERANCE
         and r["before_rank"] == r["after_rank"]),
    ):
        group = [r for r in rows if select(r)]
        if not group:
            raise ValueError(f"Empty diagnostic group: {name}")
        summary[name] = {"queries": len(group), "identities": len({r["pid"] for r in group})}
        for stage in MARKERS:
            summary[name][stage] = {
                key: float(np.mean([r[stage][key] for r in group])) for key in group[0][stage]
            }
    unchanged_rank = [(i, row) for i, row in enumerate(rows) if row["before_rank"] == row["after_rank"]]
    cases = {}
    for name, multiplier in (("ap_gain", 1), ("ap_loss", -1)):
        ordered = sorted(
            ((i, r) for i, r in unchanged_rank if multiplier * r["ap_delta"] > AP_CHANGE_TOLERANCE),
            key=lambda item: (-multiplier * item[1]["ap_delta"], item[1]["filename"]),
        )
        cases[name] = [{
            **r,
            "eligible_gallery_matches": [
                {"path": gallery[j].path, "camera": gallery[j].camera,
                 "expansion_rank": rank, "full_rank": ranks["full"][i][j]}
                for j, rank in ranks["expansion"][i].items()
            ],
            "neighbors": {
                stage: named_changes(i, contexts["expansion"][stage], contexts["full"][stage], records)
                for stage in MARKERS
            },
        } for i, r in ordered[:5]]
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as handle:
        json.dump({
            "contrast": "full CA-Jaccard minus camera-aware query expansion alone",
            "graph_scope": "query encoding rows; neighbors may belong to either split",
            "camera_ids": "true", "distance": DISTANCE, "verified_reference_hashes": sources,
            "input_sha256": input_hashes,
            "groups": summary, "per_query": rows,
            "largest_ap_changes_at_same_first_rank": cases,
        }, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
