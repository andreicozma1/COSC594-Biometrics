"""BoT extraction and saved-vector reuse; random weights do not measure accuracy."""

from dataclasses import replace
import json
from typing import cast

import numpy as np
import pytest
import torch
from torch import nn
from torchvision.models import resnet50

from reid_baseline.cli import main
from reid_baseline.configuration import ExtractionSettings, ModelArchitecture
from reid_baseline.data import load_market1501
from reid_baseline.model import load_model
from reid_baseline.results import load_extraction, save_embeddings


def test_bot_architecture_is_available():
    assert 'bot_resnet50' in {value.value for value in ModelArchitecture}


@pytest.fixture(scope='module')
def bot_checkpoint(tmp_path_factory):
    # The original release uses base.* and bottleneck.* parameter names.
    backbone = resnet50(weights=None)
    backbone.set_submodule('fc', nn.Identity(), strict=True)
    state = {f'base.{key}': value for key, value in backbone.state_dict().items()}
    neck = nn.BatchNorm1d(2048)
    state.update({f'bottleneck.{key}': value for key, value in neck.state_dict().items()})
    state['classifier.weight'] = torch.randn(3, 2048)
    destination = tmp_path_factory.mktemp('bot-weights') / 'model.pth'
    torch.save(state, destination)
    return destination


def test_bot_loads_complete_network_and_rejects_missing_bnneck(bot_checkpoint, tmp_path):
    model = load_model(bot_checkpoint, torch.device('cpu'), ModelArchitecture('bot_resnet50'))
    assert not model.training
    assert cast(nn.Conv2d, model.get_submodule('base.layer4.0.conv2')).stride == (1, 1)
    assert isinstance(model.get_submodule('base.relu'), nn.Identity)
    assert model(torch.zeros(2, 3, 256, 128)).shape == (2, 2048)
    state = torch.load(bot_checkpoint, weights_only=True)
    del state['bottleneck.running_mean']
    broken = tmp_path / 'missing-neck.pth'
    torch.save(state, broken)
    with pytest.raises(ValueError, match='Incompatible'):
        load_model(broken, torch.device('cpu'), ModelArchitecture('bot_resnet50'))


def test_bot_extract_reload_and_evaluate_without_images(dataset_root, bot_checkpoint, tmp_path):
    destination = tmp_path / 'bot-extraction'
    assert main(['extract', '--dataset-root', str(dataset_root), '--checkpoint', str(bot_checkpoint),
                 '--architecture', 'bot_resnet50', '--device', 'cpu', '--batch-size', '2',
                 '--output', str(destination)]) == 0
    extraction = load_extraction(destination)
    settings = json.loads((destination / 'settings.json').read_text())
    assert settings['model'] == 'bot_resnet50'
    assert settings['embedding_dimensions'] == 2048
    assert settings['feature_layer'] == 'bnneck'
    assert settings['feature_normalization'] is False
    assert extraction.query_features.shape == (3, 2048)
    assert extraction.query_features.dtype == np.float32
    assert np.isfinite(extraction.gallery_features).all()
    for image in dataset_root.rglob('*.jpg'):
        image.unlink()
    evaluated = tmp_path / 'evaluation'
    assert main(['evaluate', '--extraction', str(destination), '--distance', 'cosine',
                 '--output', str(evaluated)]) == 0
    metrics = json.loads((evaluated / 'metrics.json').read_text())
    assert metrics['distance'] == 'cosine'
    assert metrics['valid_queries'] == 3


def test_bot_saved_metadata_must_match_architecture(dataset_root, tmp_path):
    from reid_baseline.configuration import FeatureLayer

    dataset = load_market1501(dataset_root)
    query = np.ones((len(dataset.queries), 2048), dtype=np.float32)
    gallery = np.ones((len(dataset.gallery), 2048), dtype=np.float32)
    settings = ExtractionSettings('weights', 'hash', 'cpu', 2, 1.,
        model=ModelArchitecture('bot_resnet50'), embedding_dimensions=2048,
        feature_layer=FeatureLayer.BNNECK)
    for label, changed in [('width', replace(settings, embedding_dimensions=512)),
                           ('layer', replace(settings, feature_layer=FeatureLayer.EMBEDDING))]:
        destination = tmp_path / label
        destination.mkdir()
        with pytest.raises(ValueError):
            save_embeddings(destination, dataset, query, gallery, changed)
        assert list(destination.iterdir()) == []


def test_existing_osnet_settings_remain_readable():
    from dataclasses import asdict
    settings = asdict(ExtractionSettings('weights', 'hash', 'cpu', 2, 1.))
    settings.pop('feature_layer', None)
    decoded = ExtractionSettings.from_mapping(settings)
    assert decoded.embedding_dimensions == 512


def test_bot_benchmark_completion_and_query_reuse(dataset_root, bot_checkpoint, tmp_path):
    from reid_baseline.artifacts import verify_manifest
    from reid_baseline.query import rank_query
    from reid_baseline.configuration import DistanceMetric

    output = tmp_path / 'benchmark'
    assert main(['benchmark', '--dataset-root', str(dataset_root), '--checkpoint',
                 str(bot_checkpoint), 'bot_resnet50', 'cosine', '--output', str(output),
                 '--device', 'cpu', '--batch-size', '2']) == 0
    checkpoint_output = output / bot_checkpoint.stem
    verify_manifest(checkpoint_output, {
        'images.json', 'settings.json', 'embeddings.npz', 'metrics.json',
        'per-query.json', 'camera-metrics.json',
    })
    extraction = load_extraction(checkpoint_output)
    ranking = rank_query(extraction, extraction.queries[0].filename, DistanceMetric.COSINE)
    assert len(ranking.indices) == len(extraction.gallery)
    assert np.isfinite(ranking.distances).all()
    assert main(['status', '--run', str(checkpoint_output)]) == 0
    assert main(['query', '--run', str(checkpoint_output), '--query',
                 extraction.queries[0].filename, '--output', str(tmp_path / 'matches.png')]) == 0
    assert (tmp_path / 'matches.png').is_file()


def test_saved_bot_array_width_is_checked_on_load(dataset_root, tmp_path):
    from reid_baseline.configuration import FeatureLayer

    dataset = load_market1501(dataset_root)
    settings = ExtractionSettings('weights', 'hash', 'cpu', 2, 1.,
        model=ModelArchitecture.BOT_RESNET50, embedding_dimensions=2048,
        feature_layer=FeatureLayer.BNNECK)
    query = np.ones((len(dataset.queries), 2048), dtype=np.float32)
    gallery = np.ones((len(dataset.gallery), 2048), dtype=np.float32)
    save_embeddings(tmp_path, dataset, query, gallery, settings)
    np.savez(tmp_path / 'embeddings.npz', query=query[:, :512], gallery=gallery)
    with pytest.raises(ValueError, match='shape'):
        load_extraction(tmp_path)


def test_existing_osnet_extraction_without_layer_reloads(dataset_root, tmp_path):
    dataset = load_market1501(dataset_root)
    query = np.ones((len(dataset.queries), 512), dtype=np.float32)
    gallery = np.ones((len(dataset.gallery), 512), dtype=np.float32)
    save_embeddings(tmp_path, dataset, query, gallery,
                    ExtractionSettings('weights', 'hash', 'cpu', 2, 1.))
    settings_file = tmp_path / 'settings.json'
    settings = json.loads(settings_file.read_text())
    del settings['feature_layer']
    settings_file.write_text(json.dumps(settings))
    loaded = load_extraction(tmp_path)
    np.testing.assert_array_equal(loaded.query_features, query)
    np.testing.assert_array_equal(loaded.gallery_features, gallery)
