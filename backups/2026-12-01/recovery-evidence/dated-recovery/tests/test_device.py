"""Device selection without requiring every accelerator on the test machine."""

import pytest
import torch

from reid_baseline.model import select_device


@pytest.mark.parametrize("backend", [None, "cuda", "mps", "xpu"])
def test_auto_uses_available_accelerator(monkeypatch, backend):
    def detect(*, check_available):
        assert check_available is True
        return torch.device(backend) if backend else None

    monkeypatch.setattr(torch.accelerator, "current_accelerator", detect)
    assert select_device("auto") == torch.device(backend or "cpu")


@pytest.mark.parametrize("backend", ["cuda", "mps"])
@pytest.mark.parametrize("available", [True, False])
def test_explicit_accelerator_requires_availability(monkeypatch, backend, available):
    monkeypatch.setattr(torch.get_device_module(backend), "is_available", lambda: available)
    if available:
        assert select_device(backend) == torch.device(backend)
    else:
        with pytest.raises(ValueError, match=f"{backend.upper()} is unavailable"):
            select_device(backend)


def test_cpu_does_not_check_accelerators(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("Explicit CPU selection should not probe accelerators")

    monkeypatch.setattr(torch.accelerator, "current_accelerator", unexpected)
    monkeypatch.setattr(torch, "get_device_module", unexpected)
    assert select_device("cpu") == torch.device("cpu")


def test_unknown_device_is_rejected():
    with pytest.raises(ValueError, match="Unsupported device"):
        select_device("invalid")
