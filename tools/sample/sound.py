"""Made-up sound devices and programs for the screenshots, with the shape of pcscopio.sound.look()."""

SPEAKERS = "{0.0.0.00000000}.{6b1f2c1e-0a51-4d1e-9c55-2f6d1a3b7c01}"
MIC = "{0.0.1.00000000}.{0c9a5e33-8f2b-4b7a-a1d4-73c2e5f0b9a2}"


def _device(guid, flow, name, adapter, kind, state, volume=None, muted=None):
    prefix = "{0.0.0.00000000}." if flow == "output" else "{0.0.1.00000000}."
    return {"id": prefix + guid, "flow": flow, "name": name, "adapter": adapter, "kind": kind, "state": state,
            "volume": volume, "muted": muted}


def _program(pid, executable, description, open_, playing, volume=100, muted=False, device=SPEAKERS):
    return {"pid": pid, "device": device, "open": open_, "playing": playing, "volume": volume, "muted": muted,
            "executable": executable, "description": description}


def look():
    return {
        "system": "windows", "service": "running", "read": True,
        "devices": [
            _device("{0c9a5e33-8f2b-4b7a-a1d4-73c2e5f0b9a2}", "input", "Microphone Array", "Realtek(R) Audio",
                    "microphone", "active", 72, False),
            _device("{4d2b8e10-3c6f-4e0a-9b1d-5a7c2e9f1b33}", "input", "Headset", "WH-1000XM4 Hands-Free",
                    "bluetooth", "unplugged"),
            _device("{6b1f2c1e-0a51-4d1e-9c55-2f6d1a3b7c01}", "output", "Speakers", "Realtek(R) Audio", "speakers",
                    "active", 64, False),
            _device("{9e3c7a21-5b4d-4f8e-8c2a-1d6b3e7f0a44}", "output", "LG TV", "NVIDIA High Definition Audio",
                    "screen", "active", 100, False),
            _device("{2a8f4c6e-7d1b-4c3a-b5e9-0f2d8a6c4e55}", "output", "Headphones", "Realtek(R) Audio",
                    "headphones", "unplugged"),
            _device("{5c7e1a93-2f4d-4b6a-9e8c-3a1f5d7b2c66}", "output", "Headphones", "WH-1000XM4", "bluetooth",
                    "unplugged"),
        ],
        "defaults": {"output_main": SPEAKERS, "output_calls": SPEAKERS, "input_main": MIC, "input_calls": MIC},
        "programs": [
            _program(4120, "Spotify.exe", "Spotify", True, True),
            _program(5332, "Discord.exe", "Discord", True, False, muted=True),
            _program(6788, "firefox.exe", "Firefox", False, False),
        ],
    }
