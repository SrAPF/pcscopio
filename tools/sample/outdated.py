"""Made-up findings for the screenshots, with the shape of pcscopio.outdated.look()."""
import time

from pcscopio.outdated import _finding


def look():
    return {
        "system": "windows", "os_name": "Windows 10", "os_note": "", "count": 87, "checked": time.time(),
        "os": _finding("windows", "Windows 10 22H2", "", "2025-10-14", "system", latest=True, esu="2026-10-13"),
        "findings": [
            _finding("office2016", "Microsoft Office Home and Student 2016 - en-us", "16.0.4266.1001", "2025-10-14",
                     "office", to="Microsoft 365, Office 2024"),
            _finding("flash", "Adobe Flash Player 32 NPAPI", "32.0.0.465", "2020-12-31", "plugin"),
            _finding("python", "Python 3.9.13 (64-bit)", "3.9.13150.0", "2025-10", "runtime", runtime="python"),
            _finding("quicktime", "QuickTime 7", "7.79.80.95", "2016", "plugin"),
        ],
    }
