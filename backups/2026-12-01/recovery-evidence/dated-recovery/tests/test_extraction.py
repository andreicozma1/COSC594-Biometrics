"""Keep standalone extraction usable alongside the full evaluation commands."""

import json

import numpy as np
import pytest

from reid_baseline.cli import main
from reid_baseline.configuration import ExtractionSettings
from reid_baseline.data import load_market1501
from reid_baseline.results import save_embeddings


def test_extract_writes_aligned_outputs(dataset_root, checkpoint, tmp_path):
    output = tmp_path / "extraction"
    args = ["extract", "--dataset-root", str(dataset_root),
            "--checkpoint", str(checkpoint), "--output", str(output),
            "--device", "cpu", "--batch-size", "2"]
    assert main(args) == 0
    assert {path.name for path in output.iterdir()} == {
        "embeddings.npz", "images.json", "settings.json"
    }
    metadata = json.loads((output / "images.json").read_text())
    settings = json.loads((output / "settings.json").read_text())
    assert settings["device"] == "cpu"
    assert settings["checkpoint_sha256"]
    with np.load(output / "embeddings.npz") as arrays:
        for split in ("query", "gallery"):
            assert arrays[split].shape == (len(metadata[split]), 512)
            assert arrays[split].dtype == np.float32
            assert np.isfinite(arrays[split]).all()
    before = {path.name: path.read_bytes() for path in output.iterdir()}
    assert main(args) == 2
    assert before == {path.name: path.read_bytes() for path in output.iterdir()}


@pytest.mark.parametrize("problem", ["shape", "dtype", "nonfinite", "settings"])
def test_invalid_extraction_writes_no_files(dataset_root, tmp_path, problem):
    dataset = load_market1501(dataset_root)
    query = np.zeros((len(dataset.queries), 512), dtype=np.float32)
    gallery = np.zeros((len(dataset.gallery), 512), dtype=np.float32)
    if problem == "shape":
        gallery = gallery[:, :1]
    elif problem == "dtype":
        gallery = gallery.astype(np.float64)
    elif problem == "nonfinite":
        gallery[0, 0] = np.nan
    settings = ExtractionSettings(
        checkpoint="weights.pth", checkpoint_sha256="test", device="cpu",
        batch_size=64, extraction_seconds=float("nan") if problem == "settings" else 1.0,
    )
    output = tmp_path / "output"
    output.mkdir()
    with pytest.raises(ValueError):
        save_embeddings(output, dataset, query, gallery, settings)
    assert list(output.iterdir()) == []


@pytest.mark.parametrize("value", ["0", "-1", "invalid"])
def test_extract_rejects_invalid_batch_size(value):
    with pytest.raises(SystemExit) as error:
        main(["extract", "--dataset-root", ".", "--checkpoint", "weights.pth",
              "--output", "unused", "--batch-size", value])
    assert error.value.code == 2
