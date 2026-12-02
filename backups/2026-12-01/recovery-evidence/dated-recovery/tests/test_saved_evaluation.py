"""Evaluate saved vectors without requiring a checkpoint or original images."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from reid_baseline.cli import main
from reid_baseline.configuration import ExtractionSettings
from reid_baseline.data import ImageRecord, Market1501
from reid_baseline.results import save_embeddings


@pytest.fixture
def extraction(tmp_path):
    def record(pid, camera, split):
        return ImageRecord(f"{split}/{pid:04}_c{camera}s1_000001_00.jpg", pid, camera)

    queries = [record(pid, 1, "query") for pid in (1, 2, 3)]
    gallery = [record(pid, camera, "bounding_box_test") for pid, camera in
               ((0, 2), (1, 1), (1, 2), (2, 2), (4, 2))]
    dataset = Market1501(tmp_path / "absent-images", queries, gallery, 3, 5)
    query = np.zeros((3, 512), dtype=np.float32)
    query[:, 0] = [0, 10, 20]
    vectors = np.zeros((5, 512), dtype=np.float32)
    vectors[:, 0] = [2, 0, 1, 10, 30]
    settings = ExtractionSettings("absent-checkpoint.pth", "test", "cpu", 64, 1.0)
    directory = tmp_path / "extraction"
    directory.mkdir()
    save_embeddings(directory, dataset, query, vectors, settings)
    return directory


def command(extraction, output, *options):
    return ["evaluate", "--extraction", str(extraction), "--output", str(output), *options]


def test_saved_evaluation_json_and_skipped_queries(extraction, tmp_path, capsys):
    output = tmp_path / "evaluation"
    before = {p.name: p.read_bytes() for p in extraction.iterdir()}
    assert main(command(extraction, output, "--batch-size", "1")) == 0
    assert {p.name for p in output.iterdir()} == {
        "metrics.json", "per-query.json", "camera-metrics.json",
        "result-provenance.json", "manifest.json",
    }
    metrics = json.loads((output / "metrics.json").read_text())
    assert metrics == dict(
        distance="squared_euclidean",
        mAP=1.0,
        rank1=1.0,
        rank2=1.0,
        rank3=1.0,
        rank5=1.0,
        rank10=1.0,
        total_queries=3,
        valid_queries=2,
        skipped_queries=1,
    )
    rows = json.loads((output / "per-query.json").read_text())
    assert [row["pid"] for row in rows] == [1, 2, 3]
    assert rows[0]["first_match_rank"] == 1
    assert rows[2]["ap"] is None and rows[2]["first_match_rank"] is None
    assert set(rows[0]) == {"filename", "pid", "camera", "ap", "first_match_rank"}
    assert "mAP: 100.00%" in capsys.readouterr().out
    from reid_baseline.plotting import load_cmc_curves
    assert load_cmc_curves([output])[0].gallery_sha256
    assert before == {p.name: p.read_bytes() for p in extraction.iterdir()}
    saved = {p.name: p.read_bytes() for p in output.iterdir()}
    assert main(command(extraction, output)) == 2
    assert saved == {p.name: p.read_bytes() for p in output.iterdir()}


def test_cmc_rejects_tampered_new_result_and_legacy_aggregate(extraction, tmp_path):
    from reid_baseline.plotting import load_cmc_curves

    output = tmp_path / "evaluation"
    assert main(command(extraction, output, "--batch-size", "1")) == 0
    metrics_path = output / "metrics.json"
    metrics = json.loads(metrics_path.read_text())
    metrics["rank1"] = 0.0
    metrics_path.write_text(json.dumps(metrics))
    with pytest.raises(ValueError, match="integrity check"):
        load_cmc_curves([output])

    # Simulate a legacy compact export without its provenance/integrity files.
    (output / "manifest.json").unlink()
    (output / "result-provenance.json").unlink()
    with pytest.raises(ValueError, match="rank1 disagrees"):
        load_cmc_curves([output])


def test_cmc_rejects_different_ordered_galleries(extraction, tmp_path):
    from reid_baseline.plotting import load_cmc_curves

    first = tmp_path / "first"
    assert main(command(extraction, first, "--batch-size", "1")) == 0
    changed_extraction = tmp_path / "changed-extraction"
    shutil.copytree(extraction, changed_extraction)
    image_path = changed_extraction / "images.json"
    image_data = json.loads(image_path.read_text())
    image_data["gallery"][0]["path"] = image_data["gallery"][0]["path"].replace(
        "_000001_00.jpg", "_000002_00.jpg"
    )
    image_path.write_text(json.dumps(image_data))
    second = tmp_path / "second"
    assert main(command(changed_extraction, second, "--batch-size", "1")) == 0
    with pytest.raises(ValueError, match="same ordered gallery"):
        load_cmc_curves([first, second])


@pytest.mark.parametrize("problem", ["missing_settings", "settings", "labels", "order",
                                      "shape", "dtype", "nonfinite"])
def test_invalid_extraction_creates_no_output(extraction, tmp_path, problem):
    if problem == "missing_settings":
        (extraction / "settings.json").unlink()
    elif problem == "settings":
        path = extraction / "settings.json"
        data = json.loads(path.read_text())
        data["feature_normalization"] = True
        path.write_text(json.dumps(data))
    elif problem in {"labels", "order"}:
        path = extraction / "images.json"
        data = json.loads(path.read_text())
        if problem == "labels":
            data["query"][0]["pid"] = 99
        else:
            data["query"].reverse()
        path.write_text(json.dumps(data))
    else:
        path = extraction / "embeddings.npz"
        with np.load(path) as data:
            query, gallery = data["query"], data["gallery"]
        if problem == "shape":
            query = query[:, :1]
        elif problem == "dtype":
            query = query.astype(np.float64)
        else:
            query[0, 0] = np.nan
        np.savez(path, query=query, gallery=gallery)
    output = tmp_path / "evaluation"
    assert main(command(extraction, output)) == 2
    assert not output.exists()


def test_no_positive_queries_create_no_output(extraction, tmp_path):
    path = extraction / "images.json"
    data = json.loads(path.read_text())
    for row in data["query"]:
        row["pid"] += 100
        row["path"] = row["path"].replace(Path(row["path"]).name[:4], f"{row['pid']:04}")
    path.write_text(json.dumps(data))
    output = tmp_path / "evaluation"
    assert main(command(extraction, output)) == 2
    assert not output.exists()


@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_saved_evaluation_rejects_bad_batch_size(value):
    with pytest.raises(SystemExit) as error:
        main(command("unused", "unused-output", "--batch-size", value))
    assert error.value.code == 2
