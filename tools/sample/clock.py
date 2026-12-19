"""Made-up clock settings, with the shape of pcscopio.clock.look(): the last attempts to set the time failed."""
import time

DAY = 86400


def look():
    now = time.time()
    return {
        "system": "windows", "now": now, "offset": 3600,
        "zone": {"id": "Romance Standard Time", "name": "(UTC+01:00) Brussels, Copenhagen, Madrid, Paris",
                 "dst": True, "dst_off": False},
        "auto_zone": False,
        "sync": {"on": True, "kind": "NTP", "server": "time.windows.com", "service": "stopped", "start": "manual",
                 "synced": None, "last_ok": now - 12 * DAY, "last_fail": now - 3 * 3600, "daemon": ""},
        "rtc_utc": False,
    }
