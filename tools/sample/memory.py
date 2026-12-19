"""Made-up memory figures for the screenshots, with the shape of pcscopio.memory.look()."""
from .computer import MB, Monitor


def look():
    status = Monitor().status()
    memory = status["memory"]
    return {"system": "windows", "total": memory["total"], "available": memory["total"] - memory["used"],
            "percent": memory["percent"], "free": 820 * MB, "kernel": 1260 * MB, "compressed": 0, "reserved": 310 * MB,
            "swap": {"total": 4096 * MB, "used": 160 * MB}, "groups": list(status["groups"].values())}
