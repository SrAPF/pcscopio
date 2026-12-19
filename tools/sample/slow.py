"""Made-up watch for the screenshots: OneDrive syncing while the memory is nearly full."""
import math

from pcscopio.catalog import catalog

from .computer import GB, MB

TICKS = 30


def _wave(low, high, phase=0.0):
    return [round(low + (high - low) * (0.5 + 0.5 * math.sin(i / 2.3 + phase)), 1) for i in range(TICKS)]


# executable, MB of memory, % of processor (low, high), data per second in MB (low, high)
PROGRAMS = [
    ("OneDrive.exe", 310, (6, 14), (28, 46)), ("MsMpEng.exe", 290, (9, 22), (6, 14)),
    ("firefox.exe", 5900, (4, 12), (0.2, 1.5)), ("Code.exe", 2300, (1, 4), (0, 0.3)),
    ("svchost.exe", 980, (1, 3), (0.5, 2)), ("Discord.exe", 520, (0.5, 2), (0, 0.2)),
    ("Spotify.exe", 480, (0.5, 1.5), (0.1, 0.4)), ("SearchIndexer.exe", 140, (1, 5), (0.5, 3)),
    ("explorer.exe", 230, (0.3, 1), (0, 0.1)), ("MemCompression", 1350, (1, 3), (0, 0)),
]


def look():
    groups = []
    for i, (executable, memory, cpu, data) in enumerate(PROGRAMS):
        entry = catalog().find(executable)
        groups.append({"id": entry["id"] if entry else "?" + executable.lower(), "entry": entry, "description": "",
                       "executables": [executable], "memory": memory * MB, "cpu": _wave(*cpu, i),
                       "io": [round(x * MB) for x in _wave(*data, i + 1)], "services": []})
    return {
        "system": "windows", "seconds": TICKS, "stopped": False, "cores": 8,
        "samples": {
            "cpu": _wave(28, 52), "memory": _wave(92, 95, 1), "paging": [x * MB for x in _wave(2, 9, 2)],
            "disk_busy": _wave(86, 100, 1), "disk_read": [x * MB for x in _wave(8, 20)],
            "disk_write": [x * MB for x in _wave(22, 40, 1)], "net_recv": [x * MB for x in _wave(0.2, 0.6)],
            "net_sent": [x * MB for x in _wave(3, 6)], "speed": _wave(96, 112), "temperature": _wave(55, 63),
            "limit": [100.0] * TICKS},
        "hot": None,
        "groups": groups,
        "power": {"plugged": True, "battery_saver": False, "plan": None},
        "uptime": 19 * 86400 + 3600,
        "disks": [{"name": "C:", "total": 476 * GB, "free": 41 * GB},
                  {"name": "D:", "total": 931 * GB, "free": 512 * GB}],
        "denied": 0,
    }
