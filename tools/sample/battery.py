"""A made-up laptop on battery, with the shape of pcscopio.battery.look()."""
from pcscopio._batteries import _device
from pcscopio.battery import _empty
from pcscopio.catalog import catalog


def _program(executable, cpu):
    return {"entry": catalog().find(executable), "description": "", "executables": [executable], "cpu": cpu}


def look():
    battery = _empty()
    battery.update(percent=64, plugged=False, charging=False, left=3 * 3600 + 20 * 60, design=56000, full=45900,
                   now=29400, rate=-8600, cycles=212, saver=False)
    return {"system": "windows", "battery": battery,
            "mode": {"overlay": "balanced", "plan": "balanced", "profile": None}, "brightness": 80, "cpu": 14.2,
            "programs": [_program("firefox.exe", 6.1), _program("Spotify.exe", 2.3)],
            "dedicated": {"name": "NVIDIA GeForce RTX 4060 Laptop GPU", "awake": None, "programs": [
                {"entry": catalog().find("steam.exe"), "description": "", "executables": ["steam.exe"], "use": 2.4}]},
            "devices": [_device(id="a1b2", name="MX Master 3", kind="mouse", level=15),
                        _device(id="c3d4", name="WH-1000XM4", kind="headphones", level=70)]}
