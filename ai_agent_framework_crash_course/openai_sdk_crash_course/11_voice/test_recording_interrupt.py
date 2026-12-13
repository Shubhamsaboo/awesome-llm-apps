import importlib.util
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import numpy as np
import pytest


@pytest.fixture(params=["static", "streamed"])
def audio(request):
    # Isolate physical audio devices; execute the actual utility implementation.
    device = ModuleType("sounddevice")
    device.rec, device.wait, device.stop = Mock(), Mock(), Mock()
    path = Path(__file__).parent / request.param / "util.py"
    spec = importlib.util.spec_from_file_location(f"voice_{request.param}_util", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict("sys.modules", {"sounddevice": device}):
        spec.loader.exec_module(module)
    return module, device


@pytest.mark.parametrize("channels", [1, 2])
def test_interrupted_recording_uses_elapsed_frames_and_keeps_channel_shape(audio, monkeypatch, channels):
    module, device = audio
    buffer = np.arange(20 * channels, dtype=np.int16).reshape(20, channels)
    device.rec.return_value = buffer
    device.wait.side_effect = KeyboardInterrupt
    clock = iter([100.0, 100.75])
    monkeypatch.setattr(module.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(module.time, "time", lambda: 1_800_000_000.0)
    result = module.record_audio(duration=5, sample_rate=4, channels=channels)
    expected = buffer[:3].flatten() if channels == 1 else buffer[:3]
    np.testing.assert_array_equal(result, expected)
    assert result.dtype == np.int16
    device.stop.assert_called_once()


def test_delayed_interrupt_cannot_read_beyond_the_allocated_buffer(audio, monkeypatch):
    module, device = audio
    device.rec.return_value = np.array([[1], [2]], dtype=np.int16)
    device.wait.side_effect = KeyboardInterrupt
    clock = iter([100.0, 110.0])
    monkeypatch.setattr(module.time, "monotonic", lambda: next(clock))
    result = module.record_audio(duration=1, sample_rate=2)
    np.testing.assert_array_equal(result, [1, 2])


def test_completed_recording_still_returns_the_full_mono_buffer(audio, monkeypatch):
    module, device = audio
    device.rec.return_value = np.array([[1], [2], [3]], dtype=np.int16)
    monkeypatch.setattr(module.time, "monotonic", lambda: 100.0)
    result = module.record_audio(duration=1, sample_rate=3)
    np.testing.assert_array_equal(result, [1, 2, 3])
    device.stop.assert_not_called()
