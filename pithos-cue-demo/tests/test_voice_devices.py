from __future__ import annotations

import pytest

from cuemvp.voice.devices import DeviceNotFoundError, find_device

HOST_APIS = [{"name": "MME"}, {"name": "Windows WASAPI"}]
DEVICES = [
    {"name": "Microphone (Logi C270 HD WebCam", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0},
    {"name": "Microphone Array (Intel Smart ", "hostapi": 0, "max_input_channels": 4, "max_output_channels": 0},
    {"name": "Speakers (2- Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Speakers (2- Realtek(R) Audio)", "hostapi": 1, "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Microphone (Logi C270 HD WebCam)", "hostapi": 1, "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Microphone Array (Intel Smart Sound Technology)", "hostapi": 1, "max_input_channels": 4,
     "max_output_channels": 0},
]


def test_a_named_device_prefers_wasapi() -> None:
    assert find_device("input", "microphone array", DEVICES, HOST_APIS, 0) == 5


def test_the_default_device_is_matched_to_its_wasapi_twin_despite_a_truncated_name() -> None:
    assert find_device("input", None, DEVICES, HOST_APIS, 0) == 4
    assert find_device("output", None, DEVICES, HOST_APIS, 2) == 3


def test_a_name_must_match_a_device_of_the_right_kind() -> None:
    with pytest.raises(DeviceNotFoundError, match="no output device matches 'Microphone'") as error:
        find_device("output", "Microphone", DEVICES, HOST_APIS, 2)

    assert str(error.value).endswith("Output devices: Speakers (2- Realtek(R) Audio)")
