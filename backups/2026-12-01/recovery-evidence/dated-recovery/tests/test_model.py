"""Weight compatibility, reference preprocessing, and embedding contracts."""

import numpy as np
from PIL import Image
import pytest
import torch

from reid_baseline.data import ImageRecord, load_market1501
from reid_baseline.configuration import ModelArchitecture, PREPROCESSING
from reid_baseline.model import build_transform, extract_embeddings, load_model
from torchreid.models import build_model, osnet


def test_preprocessing_dimensions_and_normalization():
    tensor = build_transform()(Image.new("RGB", (30, 40), (255, 0, 128)))
    assert isinstance(tensor, torch.Tensor)
    assert tensor.shape == (3, 256, 128)
    assert tensor.dtype == torch.float32
    expected = (torch.tensor([1., 0., 128 / 255]) - torch.tensor(PREPROCESSING.mean)) / torch.tensor(PREPROCESSING.std)
    torch.testing.assert_close(tensor[:, 0, 0], expected)


def test_checkpoint_loading_never_downloads(checkpoint, monkeypatch, dataset_root):
    def fail(*_args, **_kwargs):
        raise AssertionError("Pretrained download helper was called")
    monkeypatch.setattr(osnet, "init_pretrained_weights", fail)
    model = load_model(checkpoint, torch.device("cpu"))
    dataset = load_market1501(dataset_root)
    features = extract_embeddings(model, dataset.root, dataset.queries, torch.device("cpu"), batch_size=2)
    assert features.shape == (3, 512)
    assert features.dtype == np.float32
    assert np.isfinite(features).all()
    assert not model.training


def test_classifier_can_be_omitted_and_module_prefix_accepted(checkpoint, tmp_path):
    state = torch.load(checkpoint, weights_only=True)
    state = {"module." + key: value for key, value in state.items() if not key.startswith("classifier.")}
    path = tmp_path / "wrapped.pth"
    torch.save({"state_dict": state}, path)
    model = load_model(path, torch.device("cpu"))
    torch.testing.assert_close(model.state_dict()["conv1.conv.weight"], state["module.conv1.conv.weight"])


@pytest.mark.parametrize("score_type", [np.float32, np.float64])
def test_numpy_metadata_in_legacy_checkpoint_is_accepted(checkpoint, tmp_path, score_type):
    state = torch.load(checkpoint, weights_only=True)
    path = tmp_path / "legacy.pth.tar"
    torch.save({"state_dict": state, "rank1": score_type(0.5)}, path)

    model = load_model(path, torch.device("cpu"))

    assert model.feature_dim == 512


def test_model_architecture_is_selected_explicitly(tmp_path):
    path = tmp_path / "ain.pth"
    source = build_model("osnet_ain_x1_0", num_classes=3, pretrained=False)
    torch.save(source.state_dict(), path)

    model = load_model(
        path,
        torch.device("cpu"),
        ModelArchitecture.OSNET_AIN_X1_0,
    )

    assert model.feature_dim == 512
    torch.testing.assert_close(
        model.state_dict()["conv2.0.IN.weight"],
        source.state_dict()["conv2.0.IN.weight"],
    )


@pytest.mark.parametrize("problem", ["missing", "shape", "extra", "nonfinite", "dtype"])
def test_incompatible_embedding_network_is_rejected(checkpoint, tmp_path, problem):
    state = torch.load(checkpoint, weights_only=True)
    key = "conv1.conv.weight"
    if problem == "missing":
        del state[key]
    elif problem == "shape":
        state[key] = state[key][:1]
    elif problem == "extra":
        state["unexpected.weight"] = torch.zeros(1)
    elif problem == "dtype":
        state[key] = state[key].to(torch.complex64)
    else:
        state[key][0, 0, 0, 0] = float("nan")
    path = tmp_path / "bad.pth"
    torch.save(state, path)
    with pytest.raises(ValueError, match="Incompatible|Nonfinite"):
        load_model(path, torch.device("cpu"))


def test_missing_image_error_contains_path(checkpoint, tmp_path):
    with pytest.raises(ValueError, match="missing.jpg"):
        extract_embeddings(load_model(checkpoint, torch.device("cpu")), tmp_path,
                           [ImageRecord("missing.jpg", 1, 1)], torch.device("cpu"))


@pytest.mark.parametrize("problem", ["dimensions", "nonfinite"])
def test_invalid_model_outputs_are_rejected(dataset_root, problem):
    class InvalidModel(torch.nn.Module):
        def forward(self, images):
            if problem == "dimensions":
                return torch.zeros((len(images), 256))
            return torch.full((len(images), 512), float("nan"))

    dataset = load_market1501(dataset_root)
    with pytest.raises(ValueError, match="Invalid embeddings"):
        extract_embeddings(InvalidModel(), dataset.root, dataset.queries, torch.device("cpu"))
