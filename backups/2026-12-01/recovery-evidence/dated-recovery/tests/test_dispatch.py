"""Exhaustive dispatch and unchanged public defaults and exit-code behavior."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from reid_baseline.cli import _checkpoint_spec, main
from reid_baseline.configuration import DistanceMetric, FeatureLayer, ModelArchitecture
from reid_baseline.execution import CheckpointMetadata, Execution, ExecutionState
from reid_baseline.status import InspectionState


@pytest.mark.parametrize('attribute', ['embedding_dimensions', 'feature_layer'])
def test_unhandled_architecture_cannot_inherit_osnet_settings(attribute):
    descriptor = getattr(ModelArchitecture, attribute)
    with pytest.raises(AssertionError):
        descriptor.fget('unsupported_architecture')


@pytest.mark.parametrize(('architecture', 'dimensions', 'layer'), [
    (ModelArchitecture.OSNET_X1_0, 512, FeatureLayer.EMBEDDING),
    (ModelArchitecture.OSNET_IBN_X1_0, 512, FeatureLayer.EMBEDDING),
    (ModelArchitecture.OSNET_AIN_X1_0, 512, FeatureLayer.EMBEDDING),
    (ModelArchitecture.BOT_RESNET50, 2048, FeatureLayer.BNNECK),
])
def test_each_supported_architecture_keeps_its_output(architecture, dimensions, layer):
    assert architecture.embedding_dimensions == dimensions
    assert architecture.feature_layer is layer


def test_checkpoint_forms_preserve_explicit_defaults():
    default = _checkpoint_spec(['model.pth'])
    assert default.path == Path('model.pth')
    assert default.architecture is ModelArchitecture.OSNET_X1_0
    assert default.distance is DistanceMetric.SQUARED_EUCLIDEAN
    bot = _checkpoint_spec(['model.pth', 'bot_resnet50', 'cosine'])
    assert bot.architecture is ModelArchitecture.BOT_RESNET50
    assert bot.distance is DistanceMetric.COSINE


@pytest.mark.parametrize('values', [[], ['a', 'b'], ['a', 'b', 'c', 'd']])
def test_checkpoint_wrong_arity_is_rejected(values):
    with pytest.raises(ValueError, match='Each --checkpoint requires'):
        _checkpoint_spec(values)


@pytest.mark.parametrize('terminal', [ExecutionState.COMPLETED, ExecutionState.FAILED,
                                      ExecutionState.CANCELLED])
def test_terminal_execution_cannot_be_updated(tmp_path, terminal):
    execution = Execution(tmp_path, CheckpointMetadata('fixture', '/weights.pth'))
    execution.update(state=ExecutionState.RUNNING)
    execution.update(state=terminal)
    before = execution.path.read_bytes()
    with pytest.raises(ValueError, match='Invalid execution transition'):
        execution.update(state=ExecutionState.RUNNING)
    assert execution.path.read_bytes() == before
    assert execution.record['state'] == terminal


@pytest.mark.parametrize('state', [*ExecutionState, *InspectionState])
def test_status_keeps_existing_exit_code_policy(monkeypatch, state, capsys):
    @dataclass
    class Report:
        state: ExecutionState | InspectionState

    monkeypatch.setattr('reid_baseline.cli.inspect_status', lambda _: Report(state))
    assert main(['status', '--run', '/unused']) == (2 if state is InspectionState.INCONSISTENT else 0)
    assert state.value in capsys.readouterr().out
