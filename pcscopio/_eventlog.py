"""Reads the system's event log: on Windows through its own API, on Linux from the journal and wtmp. Only reads.

What comes back never holds translated text: providers, numbers, times and the values the event itself carries.
"""
import ctypes
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ElementTree

WINDOWS = sys.platform == "win32"
CACHE = 300  # seconds: the log grows slowly, and reading it takes a while
NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"

_cache, _lock = {}, threading.Lock()


def cached(key, read):
    """Remembers the result of read() for CACHE seconds, so that slow reads happen once."""
    with _lock:
        at, value = _cache.get(key, (-CACHE, None))
        if time.monotonic() - at >= CACHE:
            value = read()
            _cache[key] = (time.monotonic(), value)
        return value


# ---------- Windows ----------

def windows_events(channel, condition="", days=7, limit=20000):
    """Events of a log ("System", "Application"...), newest first: {provider, id, level, time, data, values}.

    condition: an XPath test on System, such as "(Level=2 or Level=3)". Empty list if the log can't be read.
    """
    since = f"TimeCreated[timediff(@SystemTime) <= {days * 86400000}]"
    query = f"*[System[{'(' + condition + ') and ' if condition else ''}{since}]]"
    return cached(("windows", channel, query, limit), lambda: _query(channel, query, limit))


def oldest(channel):
    """The time of the oldest event the log still keeps: older ones were overwritten."""
    found = cached(("oldest", channel), lambda: _query(channel, "*", 1, newest_first=False))
    return found[0]["time"] if found else None


def last_before(channel, moment):
    """The time of the last event written before `moment` (seconds since 1970), or None."""
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(moment - 1))
    found = cached(("before", channel, int(moment)),
                   lambda: _query(channel, f"*[System[TimeCreated[@SystemTime <= '{stamp}']]]", 1))
    return found[0]["time"] if found else None


def _query(channel, query, limit, newest_first=True):
    from ctypes import wintypes as w
    api = ctypes.WinDLL("wevtapi", use_last_error=True)
    api.EvtQuery.restype = ctypes.c_void_p
    api.EvtQuery.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.LPCWSTR, w.DWORD]
    api.EvtNext.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.POINTER(ctypes.c_void_p), w.DWORD, w.DWORD,
                            ctypes.POINTER(w.DWORD)]
    api.EvtRender.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p,
                              ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    api.EvtClose.argtypes = [ctypes.c_void_p]
    # Newest first, and a log that doesn't exist or can't be read just gives nothing.
    results = api.EvtQuery(None, channel, query, 0x1 | (0x200 if newest_first else 0x100))
    if not results:
        return []
    found, batch = [], (ctypes.c_void_p * 64)()
    buffer = ctypes.create_unicode_buffer(8192)
    try:
        while len(found) < limit:
            got = w.DWORD()
            if not api.EvtNext(results, 64, batch, 2000, 0, ctypes.byref(got)):
                break
            for handle in batch[:got.value]:
                try:
                    used, count = w.DWORD(), w.DWORD()
                    if not api.EvtRender(None, handle, 1, ctypes.sizeof(buffer), buffer, ctypes.byref(used),
                                         ctypes.byref(count)):
                        if ctypes.get_last_error() != 122:  # anything but "the buffer is too small"
                            continue
                        buffer = ctypes.create_unicode_buffer(used.value // 2 + 1)
                        if not api.EvtRender(None, handle, 1, ctypes.sizeof(buffer), buffer, ctypes.byref(used),
                                             ctypes.byref(count)):
                            continue
                    event = parse(buffer.value)
                    if event and len(found) < limit:
                        found.append(event)
                finally:
                    api.EvtClose(handle)
    finally:
        api.EvtClose(results)
    return found


def parse(text):
    """One event in XML -> {provider, id, level, time, data: {name: value}, values: [every value in order]}."""
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return None
    system = root.find(NS + "System")
    if system is None:
        return None
    provider = system.find(NS + "Provider")
    created = system.find(NS + "TimeCreated")
    try:
        event_id = int(system.findtext(NS + "EventID") or "")
        level = int(system.findtext(NS + "Level") or 0)
    except ValueError:
        return None
    data, values = {}, []
    for part in (root.find(NS + "EventData"), root.find(NS + "UserData")):
        if part is None:
            continue
        for item in part.iter():
            if item is part or len(item):
                continue  # only the leaves hold values
            value = (item.text or "").strip()
            values.append(value)
            name = item.get("Name") if item.tag == NS + "Data" else item.tag.rpartition("}")[2]
            if name and name not in data:
                data[name] = value
    return {"provider": provider.get("Name", "") if provider is not None else "", "id": event_id, "level": level,
            "time": to_seconds(created.get("SystemTime", "") if created is not None else ""),
            "data": data, "values": values}


def to_seconds(stamp):
    """'2026-12-18T07:51:09.1234567Z' -> seconds since 1970, or None."""
    import calendar
    try:
        whole, _, fraction = stamp.rstrip("Z").partition(".")
        return calendar.timegm(time.strptime(whole, "%Y-%m-%dT%H:%M:%S")) + float("0." + (fraction or "0"))
    except ValueError:
        return None


# ---------- Linux ----------

BOOT, RUN_LEVEL = 2, 1
WTMP = struct.Struct("<hhi32s4s32s256shhiii16s20s")


def linux_boots(wtmp="/var/log/wtmp", database="/var/lib/wtmpdb/wtmp.db"):
    """[(started, ended or None, clean)], oldest first, from wtmpdb or wtmp. None if neither can be read."""
    return _wtmpdb(database) if os.path.exists(database) else _wtmp(wtmp)


def _wtmp(path):
    try:
        with open(path, "rb") as file:
            content = file.read()
    except OSError:
        return None
    boots = []
    for at in range(0, len(content) - WTMP.size + 1, WTMP.size):
        kind, _, _, _, _, user, *_, seconds, _, _, _ = WTMP.unpack_from(content, at)
        user = user.split(b"\0")[0]
        if kind == BOOT:
            if boots and boots[-1][1] is None:
                boots[-1] = (boots[-1][0], None, False)  # a new start without a shutdown first
            boots.append((seconds, None, None))
        elif kind == RUN_LEVEL and user == b"shutdown" and boots and boots[-1][1] is None:
            boots[-1] = (boots[-1][0], seconds, True)
    return _close_unclean(boots)


def _wtmpdb(path):
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
            rows = db.execute("SELECT Login, Logout FROM wtmp WHERE Type = 2 ORDER BY Login").fetchall()
    except sqlite3.Error:
        return None
    return _close_unclean([(login / 1e6, logout / 1e6 if logout else None, True if logout else None)
                           for login, logout in rows])


def _close_unclean(boots):
    """A start with no end that is followed by another start ended without shutting down."""
    return [(start, end, clean if clean is not None else (False if i < len(boots) - 1 else None))
            for i, (start, end, clean) in enumerate(boots)]


def journal(arguments, days, limit=5000):
    """Entries of `journalctl -o json` (newest first), and whether the system's journal could be read.

    (entries, complete). entries is None when there is no journalctl.
    """
    program = shutil.which("journalctl")
    if not program:
        return None, False
    command = [program, "-o", "json", "--no-pager", "-r", "-n", str(limit), "--since", f"-{days}d", *arguments]

    def read():
        try:
            answer = subprocess.run(command, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        entries = []
        for line in answer.stdout.splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        return entries
    return cached(("journal", tuple(command[2:])), read), _system_journal_readable()


def _system_journal_readable():
    for folder in ("/var/log/journal", "/run/log/journal"):
        try:
            for machine in os.listdir(folder):
                if os.access(os.path.join(folder, machine, "system.journal"), os.R_OK):
                    return True
        except OSError:
            continue
    return hasattr(os, "geteuid") and os.geteuid() == 0


def journal_time(entry):
    try:
        return int(entry["__REALTIME_TIMESTAMP"]) / 1e6
    except (KeyError, ValueError):
        return None


def journal_text(entry, field="MESSAGE"):
    """journalctl writes texts that aren't valid UTF-8 as lists of bytes."""
    value = entry.get(field, "")
    if isinstance(value, list):
        value = bytes(v for v in value if isinstance(v, int) and 0 <= v < 256).decode("utf-8", "replace")
    return value if isinstance(value, str) else ""
