"""A made-up laptop with two graphics cards, with the shape of pcscopio.graphics.look()."""
import calendar

from pcscopio.catalog import catalog
from pcscopio.graphics import _card

GB = 2**30


def _program(executable, use, description=""):
    return {"entry": catalog().find(executable), "description": description, "executables": [executable], "use": use}


def look():
    return {"system": "windows", "measured": True, "tools": [], "cards": [
        _card(id="0x00000000_0x0001A2F4", name="NVIDIA GeForce RTX 4060 Laptop GPU", vendor="NVIDIA", role="dedicated",
              memory=8 * GB, driver="32.0.15.6614", date=calendar.timegm((2026, 9, 24, 0, 0, 0)),
              programs=[_program("steam.exe", 2.4), _program("Discord.exe", 0.0)]),
        _card(id="0x00000000_0x0001A1C8", name="Intel(R) UHD Graphics", vendor="Intel", role="integrated",
              driver="31.0.101.5594", date=calendar.timegm((2026, 6, 12, 0, 0, 0)),
              programs=[_program("firefox.exe", 6.3), _program("dwm.exe", 3.1), _program("Spotify.exe", 1.2),
                        _program("explorer.exe", 0.0)])],
        "choices": [
            {"entry": None, "description": "Blender", "executables": ["blender.exe"],
             "path": "C:\\Program Files\\Blender Foundation\\Blender 4.2\\blender.exe", "preference": 2},
            {"entry": catalog().find("firefox.exe"), "description": "", "executables": ["firefox.exe"],
             "path": "C:\\Program Files\\Mozilla Firefox\\firefox.exe", "preference": 1}]}
