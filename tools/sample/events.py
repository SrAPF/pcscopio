"""A made-up week of the event log for the screenshots, with the shape of pcscopio.events.look()."""
import time

from pcscopio.events import DAYS, known

HOUR = 3600
# hours ago, provider, id, subject
EVENTS = [
    (30, "Microsoft-Windows-Kernel-Power", 41, None), (30, "EventLog", 6008, None),
    (52, "Application Error", 1000, "Spotify.exe"), (75, "Application Error", 1000, "Spotify.exe"),
    (20, "Application Hang", 1002, "PhotoSync.exe"),
    (5, "Microsoft-Windows-WindowsUpdateClient", 20, "2026-12 Cumulative Update for Windows 10 (KB5071234)"),
    (29, "Microsoft-Windows-WindowsUpdateClient", 20, "2026-12 Cumulative Update for Windows 10 (KB5071234)"),
    (8, "Display", 4101, None), (100, "Service Control Manager", 7000, "PhotoSync Helper"),
    *((h, "Microsoft-Windows-DistributedCOM", 10016, None) for h in range(2, 160, 9)),
    (14, "Microsoft-Windows-DNS-Client", 1014, None), (61, "Microsoft-Windows-Time-Service", 134, None),
    (11, "IntcAzAudAddService", 257, None), (40, "ACPI", 13, None),
]


def look():
    now, table = time.time(), known()[0]
    events = []
    for hours, provider, number, subject in EVENTS:
        entry = table.get((provider.lower(), number))
        events.append({"source": provider, "id": number, "time": now - hours * HOUR, "group": entry and entry["group"],
                       "subject": subject, "what": entry and entry["what"]})
    return {"system": "windows", "days": DAYS, "now": now, "events": events, "notes": ["security_log"]}
