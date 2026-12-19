"""Why won't it sleep? The power plan, what asks to stay awake and what can wake it. It never changes any of it."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid

import psutil

from . import _audio, _eventlog
from .console import bold, mark, paragraph
from .texts import duration, t

WINDOWS = sys.platform == "win32"
LEVELS = ("critical", "warning", "ok")
SLOW_CACHE = 600  # seconds: what can wake the computer hardly ever changes
# Programs whose whole job is to keep the computer awake.
KEEPERS = {"powertoys.awake.exe": "PowerToys Awake", "caffeine.exe": "Caffeine", "caffeine32.exe": "Caffeine",
           "caffeine64.exe": "Caffeine", "dontsleep.exe": "Don't Sleep", "dontsleep_x64.exe": "Don't Sleep",
           "mousejiggler.exe": "Mouse Jiggler", "move mouse.exe": "Move Mouse", "nosleep.exe": "NoSleep",
           "insomnia.exe": "Insomnia", "keepawake.exe": "KeepAwake", "caffeine": "Caffeine",
           "caffeine-ng": "Caffeine", "caffeine-indicator": "Caffeine"}
POWER = {"sleep": ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "29f6c1db-86da-48c5-9fdb-f2b67b1f44da"),
         "hibernate": ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "9d7815a6-7ee4-497e-8888-515a05f02364"),
         "wake_timers": ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "bd3b718a-0680-4d9d-8ab2-e1d2b4ac806d"),
         "screen": ("7516b95f-f776-4464-8c53-06167f40cc99", "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e")}

_cache = {"at": -SLOW_CACHE, "devices": None}
_lock = threading.Lock()


def look():
    data = {"system": "windows" if WINDOWS else "linux", "admin": _is_admin(), "awake": None, "playing": [],
            "keepers": _keepers(), "plan": None, "battery": _has_battery(), "can_sleep": None, "modern": None,
            "wake_devices": None, "last": None, "inhibitors": None}
    if WINDOWS:
        data.update(_windows())
    else:
        data.update(_linux())
    return data


def _is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin()) if WINDOWS else os.geteuid() == 0
    except (AttributeError, OSError):
        return False


def _has_battery():
    try:
        return psutil.sensors_battery() is not None
    except (RuntimeError, OSError, psutil.Error, AttributeError):
        return False


def _keepers():
    found = {}
    for p in psutil.process_iter(["name"]):
        name = (p.info["name"] or "").lower()
        if name in KEEPERS:
            found[KEEPERS[name]] = p.info["name"]
    return [{"name": name, "executable": executable} for name, executable in sorted(found.items())]


# ---------- Windows ----------

def _windows():
    data = {}
    power = ctypes.WinDLL("powrprof")
    state = ctypes.c_ulong()
    if power.CallNtPowerInformation(16, None, 0, ctypes.byref(state), 4) == 0:  # SystemExecutionState
        data["awake"] = {"system": bool(state.value & 1), "display": bool(state.value & 2),
                         "away": bool(state.value & 0x40)}
    abilities = ctypes.create_string_buffer(76)
    if power.CallNtPowerInformation(4, None, 0, abilities, 76) == 0:  # SYSTEM_POWER_CAPABILITIES
        raw = abilities.raw
        data["modern"] = bool(raw[20])  # "Modern Standby": the computer sleeps like a phone
        data["can_sleep"] = bool(raw[3] or raw[4] or raw[5] or raw[20])
    data["plan"] = _plan(power)
    audio = _audio.look()
    data["playing"] = [{"executable": p["executable"], "description": p["description"]}
                       for p in audio["programs"] if p["open"] and p["executable"]]
    with _lock:
        if time.monotonic() - _cache["at"] >= SLOW_CACHE:
            _cache["devices"] = _wake_devices()
            _cache["at"] = time.monotonic()
        data["wake_devices"] = _cache["devices"]
    data["last"] = _last_wake()
    return data


def _plan(power):
    from ctypes import wintypes as w
    scheme = ctypes.c_void_p()
    if power.PowerGetActiveScheme(None, ctypes.byref(scheme)) != 0 or not scheme.value:
        return None
    try:
        guid = ctypes.string_at(scheme.value, 16)
        power.PowerReadACValueIndex.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                                ctypes.POINTER(w.DWORD)]
        power.PowerReadDCValueIndex.argtypes = power.PowerReadACValueIndex.argtypes
        plan = {}
        for key, (group, setting) in POWER.items():
            values = []
            for read in (power.PowerReadACValueIndex, power.PowerReadDCValueIndex):
                value = w.DWORD()
                ok = read(None, guid, uuid.UUID(group).bytes_le, uuid.UUID(setting).bytes_le, ctypes.byref(value)) == 0
                values.append(value.value if ok else None)
            plan[key] = values
        name, size = ctypes.create_unicode_buffer(256), w.DWORD(512)
        ok = power.PowerReadFriendlyName(None, guid, None, None, name, ctypes.byref(size)) == 0
        plan["name"] = name.value if ok else ""
        return plan
    finally:
        ctypes.windll.kernel32.LocalFree(scheme)


def _wake_devices():
    """The devices allowed to wake the computer. powercfg says it without administrator rights."""
    armed, every = _powercfg("wake_armed"), _powercfg("all_devices")
    if armed is None or every is None:
        return None
    # When there are none, powercfg writes a word such as "NONE" in the language of Windows: it is no device.
    known = set(every)
    return [name for name in armed if name in known]


def _powercfg(query):
    program = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "powercfg.exe")
    try:
        answer = subprocess.run([program, "/devicequery", query], capture_output=True, timeout=10,
                                stdin=subprocess.DEVNULL, creationflags=0x08000000)  # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError):
        return None
    if answer.returncode:
        return None
    text = answer.stdout.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", "replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _last_wake():
    events = _eventlog.windows_events("System", "Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1",
                                      days=30, limit=40)
    for e in events:
        d = e["data"]
        # TargetState 6 is "shut down" with fast startup: not a sleep the person chose.
        if d.get("TargetState") == "6":
            continue
        return {"slept": _eventlog.to_seconds(d.get("SleepTime", "")), "woke": _eventlog.to_seconds(d.get("WakeTime", "")),
                "source": d.get("WakeSourceText") or "", "timer": d.get("WakeTimerOwner") or "",
                "state": "hibernate" if d.get("EffectiveState") == "5" else "sleep"}
    return None


# ---------- Linux: logind and GNOME ----------

def _linux():
    data = {"can_sleep": None}
    try:
        with open("/sys/power/state", encoding="ascii") as file:
            data["can_sleep"] = "mem" in file.read().split() or None
    except OSError:
        pass
    data["inhibitors"] = _inhibitors()
    data["plan"] = _gnome_plan()
    return data


def _run(*args):
    if not shutil.which(args[0]):
        return None
    try:
        answer = subprocess.run([shutil.which(args[0]), *args[1:]], capture_output=True, timeout=5,
                                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.decode("utf-8", "replace").strip() if answer.returncode == 0 else None


def _inhibitors():
    text = _run("busctl", "--json=short", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                "org.freedesktop.login1.Manager", "ListInhibitors")
    try:
        rows = json.loads(text)["data"][0] if text else None
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    return [{"what": r[0], "who": r[1], "why": r[2], "mode": r[3], "pid": r[5]} for r in rows or []
            if isinstance(r, list) and len(r) >= 6]


def _gnome_plan():
    def number(schema, key):
        text = _run("gsettings", "get", schema, key)
        last = text.split()[-1].strip("'") if text else ""
        return int(last) if last.isdigit() else last or None
    power = "org.gnome.settings-daemon.plugins.power"
    if not shutil.which("gsettings") or number(power, "sleep-inactive-ac-timeout") is None:
        return None
    plan = {"name": "GNOME", "hibernate": [None, None], "wake_timers": [None, None]}
    plan["sleep"] = [0 if number(power, f"sleep-inactive-{s}-type") == "nothing" else number(power,
                     f"sleep-inactive-{s}-timeout") for s in ("ac", "battery")]
    screen = number("org.gnome.desktop.session", "idle-delay")
    plan["screen"] = [screen, screen]
    return plan


# ---------- in words ----------

def tell(data, lang, now=None):
    now = now or time.time()
    checks = []
    plan, power = data["plan"], 1 if data["battery"] else 0  # on battery, what matters is both
    if data["can_sleep"] is False:
        checks.append(_check("critical", "cannot", lang))
    if plan:
        for what in ("sleep", "screen"):
            values = [v for v in plan[what][:power + 1] if v is not None]
            if values and min(values) == 0:
                key = what + ("_never" if all(v == 0 for v in values) or not power else "_never_plugged")
                checks.append(_check("warning", key, lang))
            elif values:
                checks.append(_check("ok", what + "_after", lang, time=duration(plan[what][0] or values[0], lang)))
    for k in data["keepers"]:
        checks.append(_check("warning", "keeper", lang, program=k["name"]))
    playing = sorted({_audio.name_of(p, lang) for p in data["playing"]})
    awake = data["awake"]
    if awake and awake["system"]:
        key = "awake_playing" if playing else "awake_admin" if data["admin"] else "awake"
        checks.append(_check("warning", key, lang, programs=", ".join(playing)))
    elif awake:
        checks.append(_check("ok", "nothing", lang))
    if awake and awake["display"]:
        checks.append(_check("warning", "display", lang))
    for i in data["inhibitors"] or []:
        if i["mode"] == "block" and any(w in i["what"] for w in ("sleep", "idle")):
            checks.append(_check("warning", "inhibitor", lang, program=i["who"], why=i["why"] or "-"))
    if data["wake_devices"]:
        checks.append(_check("ok", "wake_devices", lang, devices=", ".join(data["wake_devices"])))
    if plan and plan["wake_timers"][0]:
        checks.append(_check("ok", "wake_timers", lang))
    last = data["last"]
    if last and last["woke"]:
        cause = last["source"] or last["timer"]
        checks.append(_check("ok", "last" if cause else "last_unknown", lang, cause=cause,
                             ago=duration(max(now - last["woke"], 60), lang)))
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    level = checks[0]["level"] if checks else "ok"
    if level != "ok":
        headline = checks[0]["title"]
    elif plan and plan["sleep"][0]:
        headline = t(lang, "sleep.headline_ok", time=duration(plan["sleep"][0], lang))
    else:
        headline = t(lang, "sleep.headline_unknown")
    notes = []
    if data["system"] == "windows" and not data["admin"]:
        notes.append(t(lang, "sleep.admin"))
    if data["system"] == "linux":
        notes.append(t(lang, "sleep.linux" if data["inhibitors"] is not None else "sleep.linux_busctl"))
        if not plan:
            notes.append(t(lang, "sleep.linux_plan"))
    facts = []
    if plan:
        for what in ("sleep", "screen", "hibernate"):
            for i, place in enumerate(("plugged", "battery")[:power + 1]):
                value = plan[what][i]
                if value is not None:
                    facts.append([t(lang, f"sleep.fact.{what}.{place}"),
                                  t(lang, "sleep.never") if value == 0 else duration(value, lang)])
        if plan["name"]:
            facts.insert(0, [t(lang, "sleep.fact.plan"), plan["name"]])
    return {"level": level, "headline": headline, "checks": checks, "facts": facts, "notes": notes,
            "system": data["system"]}


def _check(level, key, lang, **values):
    return {"level": level, "title": t(lang, f"sleep.check.{key}", **values),
            "detail": t(lang, f"sleep.check.{key}.detail", **values)}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for c in told["checks"]:
        print()
        print(f"{mark(c['level'])}  {c['title']}")
        paragraph(c["detail"], 4)
    if told["facts"]:
        print()
        for label, value in told["facts"]:
            print(f"    {label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
