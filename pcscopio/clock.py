"""Why is the time wrong? The time zone, whether the clock sets itself, daylight saving, the clock's battery and a
second system on the same computer. It only reads, and never asks the internet: it never changes or syncs the clock."""
import ctypes
import datetime
import os
import shutil
import subprocess
import sys
import time

import psutil

from . import _devices, _eventlog, _security
from .console import bold, mark, paragraph
from .texts import duration, t

WINDOWS = sys.platform == "win32"
LEVELS = ("critical", "warning", "unknown", "ok")
ZONES = "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Time Zones\\"
ZONE_INFO = "SYSTEM\\CurrentControlSet\\Control\\TimeZoneInformation"
TIME_SERVICE = "SYSTEM\\CurrentControlSet\\Services\\W32Time\\Parameters"
DAYS = 30  # how far back the log is searched for the last sync
SYNCED, FAILED = (35, 37), (36, 47, 134)  # the time service's own event numbers: synced, couldn't sync
DAEMONS = ("chronyd", "systemd-timesyncd", "ntpd", "openntpd", "ntpsec")


def look():
    data = {"system": "windows" if WINDOWS else "linux", "now": time.time(), "offset": _offset(),
            "zone": {"id": "", "name": "", "dst": None, "dst_off": None}, "auto_zone": None,
            "sync": {"on": None, "kind": None, "server": "", "service": None, "start": None, "synced": None,
                     "last_ok": None, "last_fail": None, "daemon": ""},
            "rtc_utc": None}
    if WINDOWS:
        _windows(data)
    else:
        _linux(data)
    return data


def _offset():
    offset = datetime.datetime.now().astimezone().utcoffset()
    return int(offset.total_seconds()) if offset is not None else None


# ---------- Windows ----------

class _SystemTime(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint16) for name in ("year", "month", "weekday", "day", "hour", "minute", "second",
                                                     "ms")]


class _Zone(ctypes.Structure):
    _fields_ = [("bias", ctypes.c_long), ("standard_name", ctypes.c_wchar * 32), ("standard_date", _SystemTime),
                ("standard_bias", ctypes.c_long), ("daylight_name", ctypes.c_wchar * 32),
                ("daylight_date", _SystemTime), ("daylight_bias", ctypes.c_long), ("key", ctypes.c_wchar * 128),
                ("dynamic_off", ctypes.c_ubyte)]


def _windows(data):
    zone = _Zone()
    if ctypes.windll.kernel32.GetDynamicTimeZoneInformation(ctypes.byref(zone)) != 0xFFFFFFFF:
        key = zone.key
        values = _security.values(ZONES + key) if key else {}
        tzi = values.get("TZI")
        # The zone's own rules say whether it has summer time, even when the person switched it off.
        has_dst = tzi[30] + tzi[31] * 256 != 0 if isinstance(tzi, bytes) and len(tzi) >= 44 else None
        data["zone"] = {"id": key, "name": _indirect(values.get("MUI_Display")) or values.get("Display") or key,
                        "dst": has_dst, "dst_off": bool(zone.dynamic_off)}
    start = _security.values("SYSTEM\\CurrentControlSet\\Services\\tzautoupdate").get("Start")
    data["auto_zone"] = {3: True, 4: False}.get(start)
    data["rtc_utc"] = _security.values(ZONE_INFO).get("RealTimeIsUniversal") == 1
    parameters = _security.values(TIME_SERVICE)
    kind = parameters.get("Type")
    sync = data["sync"]
    sync.update(kind=kind if isinstance(kind, str) else None, server=_servers(parameters.get("NtpServer")))
    sync["on"] = None if sync["kind"] is None else sync["kind"].lower() != "nosync"
    try:
        service = psutil.win_service_get("W32Time")
        sync["service"], sync["start"] = service.status(), service.start_type()
    except (psutil.Error, OSError):
        pass
    events = _eventlog.windows_events(
        "System", "Provider[@Name='Microsoft-Windows-Time-Service'] and (" +
        " or ".join(f"EventID={n}" for n in SYNCED + FAILED) + ")", days=DAYS, limit=200)
    sync["last_ok"] = max((e["time"] for e in events if e["id"] in SYNCED and e["time"]), default=None)
    sync["last_fail"] = max((e["time"] for e in events if e["id"] in FAILED and e["time"]), default=None)


def _servers(text):
    """"time.windows.com,0x9 pool.ntp.org,0x1" -> "time.windows.com, pool.ntp.org"."""
    if not isinstance(text, str):
        return ""
    return ", ".join(part.split(",")[0] for part in text.split() if part.split(",")[0])


def _indirect(text):
    if not isinstance(text, str) or not text.startswith("@"):
        return text if isinstance(text, str) else ""
    out = ctypes.create_unicode_buffer(512)
    return out.value if ctypes.windll.shlwapi.SHLoadIndirectString(text, out, 512, None) == 0 else ""


# ---------- Linux ----------

def _linux(data, etc="/etc", run="/run"):
    shown = _timedatectl()
    sync = data["sync"]
    daemon = next((p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"] in DAEMONS), "")
    sync["daemon"] = daemon
    if shown:
        yes = {"yes": True, "no": False}
        data["zone"]["id"] = data["zone"]["name"] = shown.get("Timezone", "")
        data["rtc_utc"] = {"yes": False, "no": True}.get(shown.get("LocalRTC"))
        sync.update(on=yes.get(shown.get("NTP")), synced=yes.get(shown.get("NTPSynchronized")),
                    kind="ntp" if shown.get("CanNTP") == "yes" else None)
        if not sync["on"] and daemon:
            sync.update(on=True, synced=None)  # a sync program timedatectl doesn't manage, such as ntpd
    else:
        zone = (_security.read(etc + "/timezone") or "").strip()
        if not zone and os.path.islink(etc + "/localtime"):
            zone = os.path.realpath(etc + "/localtime").split("zoneinfo/")[-1]
        data["zone"]["id"] = data["zone"]["name"] = zone
        lines = (_security.read(etc + "/adjtime") or "").splitlines()
        data["rtc_utc"] = {"UTC": True, "LOCAL": False}.get(lines[2].strip()) if len(lines) >= 3 else None
        sync["on"] = True if daemon else None
        sync["synced"] = True if os.path.exists(run + "/systemd/timesync/synchronized") else None
    data["zone"]["dst"] = _zone_has_dst()


def _timedatectl():
    """timedatectl's machine-readable answer: key=value, never translated."""
    program = shutil.which("timedatectl")
    if not program:
        return {}
    try:
        done = subprocess.run([program, "show"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return {}
    if done.returncode:
        return {}
    pairs = (line.partition("=") for line in done.stdout.decode("utf-8", "replace").splitlines())
    return {key: value for key, _, value in pairs if key}


def _zone_has_dst():
    """Whether the local zone changes its clocks during the year: January and July differ."""
    year = time.localtime().tm_year
    offsets = {time.localtime(time.mktime((year, month, 1, 12, 0, 0, 0, 0, -1))).tm_isdst for month in (1, 7)}
    return len(offsets) > 1 or 1 in offsets


# ---------- in words ----------

def tell(data, lang):
    checks = _checks(data, lang)
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    first = next((c for c in checks if c["level"] in ("critical", "warning")), None)
    headline = first["title"] if first else t(lang, "clock.headline_none")
    local = time.localtime(data["now"])
    months = t(lang, "clock.months").split()
    return {"level": checks[0]["level"] if checks else "unknown", "headline": headline, "checks": checks,
            "time": t(lang, "clock.time", time=time.strftime("%H:%M", local),
                      day=_devices.day(data["now"], months), offset=_utc(data["offset"])),
            "notes": [t(lang, "clock.note.compare"), t(lang, "clock.note." + data["system"])],
            "system": data["system"]}


def _utc(offset):
    if offset is None:
        return "UTC?"
    sign = "+" if offset >= 0 else "-"
    hours, minutes = divmod(abs(offset) // 60, 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def _check(level, key, lang, **values):
    return {"level": level, "title": t(lang, f"clock.check.{key}", **values),
            "detail": t(lang, f"clock.check.{key}.detail", **values)}


def _ago(moment, now, lang):
    return t(lang, "clock.ago", time=duration(max(now - moment, 60), lang))


def _checks(data, lang):
    system, sync, zone = data["system"], data["sync"], data["zone"]
    checks = []
    if sync["on"] is False:
        checks.append(_check("critical", "sync_off_" + system, lang))
    elif system == "windows" and sync["start"] == "disabled":
        checks.append(_check("critical", "service_off", lang))
    elif sync["on"] and system == "windows":
        checks.extend(_windows_sync(data, lang))
    elif sync["on"]:
        key = {True: "synced_linux", False: "not_synced_linux"}.get(sync["synced"], "sync_on_linux")
        checks.append(_check("ok" if sync["synced"] else "warning" if sync["synced"] is False else "unknown", key,
                             lang, daemon=sync["daemon"] or "?"))
    else:
        checks.append(_check("unknown", "sync_unknown", lang))
    if zone["dst"] and zone["dst_off"]:
        checks.append(_check("warning", "dst_off", lang))
    name = zone["name"] or zone["id"]
    if name:
        key = "zone_auto" if data["auto_zone"] else "zone_" + system
        checks.append(_check("unknown", key, lang, zone=name, offset=_utc(data["offset"])))
    else:
        checks.append(_check("unknown", "zone_unknown", lang, offset=_utc(data["offset"])))
    if data["rtc_utc"] is not None:
        side = "utc" if data["rtc_utc"] else "local"
        checks.append(_check("ok", f"rtc_{side}_{system}", lang))
    checks.append(_check("unknown", "battery", lang))
    return checks


def _windows_sync(data, lang):
    sync, now = data["sync"], data["now"]
    servers = sync["server"] or "?"
    if sync["kind"] and sync["kind"].upper() in ("NT5DS", "ALLSYNC"):
        first = _check("ok", "domain", lang)
    else:
        first = _check("ok", "sync_on", lang, servers=servers)
    found = [first]
    if sync["last_fail"] and (not sync["last_ok"] or sync["last_fail"] > sync["last_ok"]):
        found.append(_check("warning", "failing", lang, when=_ago(sync["last_fail"], now, lang), servers=servers))
    elif sync["last_ok"]:
        found.append(_check("ok", "last_ok", lang, when=_ago(sync["last_ok"], now, lang)))
    else:
        found.append(_check("unknown", "no_record", lang, days=DAYS))
    return found


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    print(told["time"])
    for c in told["checks"]:
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {c['title']}")
        paragraph(c["detail"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
