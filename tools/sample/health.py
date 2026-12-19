"""Made-up disks and battery for the screenshots, with the shape of pcscopio.health.look()."""
from pcscopio.health import _disk



def look():
    return {"system": "windows", "battery": {"percent": 64, "plugged": False, "left": 2 * 3600 + 35 * 60,
                                             "design": 57000, "full": 40470, "cycles": 612},
            "disks": [
                _disk(id="0", model="Samsung SSD 980 500GB", kind="nvme", usb=False, size=512110190592, letters=["C:"],
                      failing=False, warning=0, temperature=41, hours=6210, used=6, spare=100, spare_limit=10,
                      media_errors=0, written=31 * 10**12, read=True),
                _disk(id="1", model="ST1000LM035-1RK172", kind="hdd", usb=False, size=1000204886016, letters=["D:"],
                      failing=False, temperature=38, hours=27140, reallocated=16, pending=0, uncorrectable=0,
                      cable_errors=0, read=True)]}
