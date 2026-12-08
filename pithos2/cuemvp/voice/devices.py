from __future__ import annotations

PREFERRED_HOST_API = "Windows WASAPI"


class DeviceNotFoundError(LookupError):
    pass


def channel_key(kind: str) -> str:
    return "max_input_channels" if kind == "input" else "max_output_channels"


def find_device(kind: str, name: str | None, devices: list[dict], host_apis: list[dict],
                default_index: int | None) -> int:
    channels = channel_key(kind)
    usable = [(i, d) for i, d in enumerate(devices) if d[channels] > 0]
    if name:
        wanted = name.lower()
        matches = [(i, d) for i, d in usable if wanted in d["name"].lower()]
    elif default_index is not None and default_index >= 0:
        default_name = devices[default_index]["name"].lower()
        matches = [(i, d) for i, d in usable if d["name"].lower().startswith(default_name)]
    else:
        matches = usable
    if not matches:
        preferred_usable = [d for _, d in usable if host_apis[d["hostapi"]]["name"] == PREFERRED_HOST_API]
        known = sorted({d["name"] for d in preferred_usable or [d for _, d in usable]})
        raise DeviceNotFoundError(f"no {kind} device matches {name!r}. {kind.capitalize()} devices: {'; '.join(known)}")
    preferred = [(i, d) for i, d in matches if host_apis[d["hostapi"]]["name"] == PREFERRED_HOST_API]
    return (preferred or matches)[0][0]


def resolve(kind: str, name: str | None) -> int:
    import sounddevice as sd

    defaults = sd.default.device
    default_index = defaults[0] if kind == "input" else defaults[1]
    return find_device(kind, name, list(sd.query_devices()), list(sd.query_hostapis()), default_index)


def describe() -> str:
    import sounddevice as sd

    host_apis = sd.query_hostapis()
    lines = []
    for index, device in enumerate(sd.query_devices()):
        if host_apis[device["hostapi"]]["name"] != PREFERRED_HOST_API:
            continue
        kinds = [k for k, key in (("in", "max_input_channels"), ("out", "max_output_channels")) if device[key]]
        lines.append(f"{index:3d}  {'/'.join(kinds):6s} {int(device['default_samplerate'])} Hz  {device['name']}")
    return "\n".join(lines)
