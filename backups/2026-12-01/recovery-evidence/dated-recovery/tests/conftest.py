"""Small deterministic images and random weights for pipeline tests, not benchmarks."""

from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import torch

from torchreid.models.osnet import osnet_x1_0


@pytest.fixture(scope="session", autouse=True)
def limit_test_threads():
    previous = torch.get_num_threads()
    torch.set_num_threads(2)
    yield
    torch.set_num_threads(previous)


@pytest.fixture
def dataset_root(tmp_path: Path) -> Path:
    root = tmp_path / "market"
    for split in ("query", "bounding_box_test"):
        (root / split).mkdir(parents=True)
    for pid in (1, 2, 3):
        Image.new("RGB", (64, 128), (pid * 70, 40, 100)).save(root / "query" / f"{pid:04}_c1s1_000001_00.jpg")
    for index, pid in enumerate((1, 2, 3, 4, 5, 0, 1, 2, 3, 4, 5, -1)):
        name = f"{pid:04}" if pid >= 0 else "-1"
        Image.new("RGB", (64, 128), ((pid + 1) * 30, index * 15, 90)).save(
            root / "bounding_box_test" / f"{name}_c2s1_{index:06}_00.jpg")
    return root


@pytest.fixture(scope="session")
def checkpoint(tmp_path_factory) -> Path:
    torch.manual_seed(0)
    path = tmp_path_factory.mktemp("weights") / "random-test-model.pth"
    torch.save(osnet_x1_0(num_classes=3, pretrained=False).state_dict(), path)
    return path


@pytest.fixture
def features():
    def make(count: int) -> np.ndarray:
        return np.random.default_rng(count).normal(size=(count, 512)).astype(np.float32)
    return make
