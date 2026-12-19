"""Made-up screens for the screenshots, with the shape of pcscopio.displays.look()."""
from pcscopio.displays import _monitor


def look():
    return {"system": "windows", "note": None, "monitors": [
        _monitor(id="\\\\.\\DISPLAY1", name="", builtin=True, connection="internal", primary=False, size=[1920, 1080],
                 refresh=60.0, scale=125, hdr="no", native=[1920, 1080], fastest=60, fastest_native=60),
        _monitor(id="\\\\.\\DISPLAY2", name="VG27AQ", connection="displayport", primary=True, size=[1920, 1080],
                 refresh=60.0, scale=100, hdr="off", native=[2560, 1440], fastest=144, fastest_native=165,
                 promised=165),
    ]}
