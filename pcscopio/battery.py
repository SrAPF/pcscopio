"""Battery: how long it lasts at the current drain and what is draining it, plus the batteries of wireless devices.

On Windows it asks the battery itself (the same figures as "powercfg /batteryreport", without writing any file) and
the power settings through powrprof. On Linux it reads /sys. It never changes any setting.
"""
import ctypes
import glob
import os
import struct
import sys
import threading
import time
import uuid

import psutil

from . import _batteries, _security, graphics
from ._devices import read
from .console import bold, mark, paragraph
from .explain import name_of
from .monitor import Monitor
from .texts import number, percent, t

WINDOWS = sys.platform == "win32"
BUSY = 2.0       # % of the processor: below it a program hardly weighs on the battery
SHOWN = 5        # programs listed
WORN = 80        # % of the original capacity, as the Health screen counts it
BRIGHT = 70      # % of screen brightness that weighs on the battery
SLOW_CACHE = 120  # seconds, for the screen brightness, which needs PowerShell on Windows
# Power modes (Settings, System, Power & battery) and the classic plans, by their fixed numbers.
OVERLAYS = {"961cc777-2547-4f9d-8174-7d86181b8a7a": "efficiency", "00000000-0000-0000-0000-000000000000": "balanced",
            "ded574b5-45a0-4f42-8737-46345c09c238": "performance"}
PLANS = {"381b4222-f694-41f0-9685-ff5bb260df2e": "balanced", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c": "high",
         "a1841308-3541-4fab-bc81-f71556f20b4a": "saver", "e9a42b02-d5df-448d-aa00-03f14749eb61": "ultimate"}
PROFILES = {"low-power": "efficiency", "quiet": "efficiency", "cool": "efficiency", "balanced": "balanced",
            "balanced-performance": "balanced", "performance": "performance"}

_monitor = None
_slow = {"at": -SLOW_CACHE, "brightness": None}
_lock = threading.Lock()


def look(monitor=None):
    global _monitor
    if monitor is None:
        monitor = _monitor = _monitor or Monitor()
    groups = monitor.programs()["groups"].values()
    me = os.getpid()  # measuring takes some processor too; that is not what drains the battery
    busy = sorted((g for g in groups if g["cpu"] >= BUSY and me not in g["pids"]), key=lambda g: -g["cpu"])[:SHOWN]
    battery = _battery()
    data = {"system": "windows" if WINDOWS else "linux", "battery": battery,
            "mode": _windows_mode() if WINDOWS else _linux_mode(),
            "brightness": _brightness() if battery else None,
            "cpu": round(min(sum(g["cpu"] for g in groups), 100.0), 1),
            "programs": [{"entry": g["entry"], "description": g["description"], "executables": g["executables"],
                          "cpu": round(g["cpu"], 1)} for g in busy],
            "dedicated": _dedicated() if battery else None, "devices": _batteries.devices()}
    return data


def _empty():
    return dict.fromkeys(("percent", "plugged", "charging", "left", "design", "full", "now", "rate", "cycles",
                          "saver"))


def _battery():
    try:
        state = psutil.sensors_battery()
    except (RuntimeError, OSError, psutil.Error, AttributeError):
        state = None
    inside = _windows_battery() if WINDOWS else _linux_battery()
    if not state and not inside:
        return None
    battery = _empty()
    if state:
        left = state.secsleft if isinstance(state.secsleft, int) and state.secsleft > 0 else None
        battery.update(percent=round(state.percent), plugged=state.power_plugged, left=left)
    battery.update({k: v for k, v in (inside or {}).items() if v is not None})
    if battery["plugged"] and battery["left"]:
        battery["left"] = None  # what Windows estimates for a battery that isn't being used
    return battery


# ---------- Windows ----------

def _windows_battery():
    """IOCTL_BATTERY_QUERY_INFORMATION and _STATUS: capacities in mWh and the drain in mW, if the battery tells."""
    from ctypes import wintypes as w
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    setup.SetupDiGetClassDevsW.restype = w.HANDLE
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD]
    setup.SetupDiEnumDeviceInterfaces.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.DWORD,
                                                       ctypes.POINTER(w.DWORD), ctypes.c_void_p]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [w.HANDLE]
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    kernel.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
                                       ctypes.POINTER(w.DWORD), w.LPVOID]
    kernel.CloseHandle.argtypes = [w.HANDLE]

    class Interface(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("guid", ctypes.c_byte * 16), ("flags", w.DWORD), ("reserved", ctypes.c_size_t)]

    kind = ctypes.create_string_buffer(uuid.UUID("72631e54-78a4-11d0-bcf7-00aa00b7b32a").bytes_le, 16)
    devices = setup.SetupDiGetClassDevsW(kind, None, None, 0x12)  # present, with an interface
    if devices in (None, w.HANDLE(-1).value):
        return None
    found = {"design": 0, "full": 0, "now": 0, "rate": 0, "cycles": 0, "charging": None}
    known = {"now": True, "rate": True}
    count = 0
    try:
        for i in range(8):
            interface = Interface(size=ctypes.sizeof(Interface))
            if not setup.SetupDiEnumDeviceInterfaces(devices, None, kind, i, ctypes.byref(interface)):
                break
            need = w.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(interface), None, 0, ctypes.byref(need), None)
            detail = ctypes.create_string_buffer(max(need.value, 8))
            struct.pack_into("<I", detail, 0, 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)
            if not setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(interface), detail, need, None, None):
                continue
            path = ctypes.wstring_at(ctypes.addressof(detail) + 4)
            handle = kernel.CreateFileW(path, 0xC0000000, 3, None, 3, 0x80, None)
            if handle in (None, w.HANDLE(-1).value):
                continue
            try:
                tag, got, wait = w.DWORD(), w.DWORD(), w.DWORD(0)
                if not kernel.DeviceIoControl(handle, 0x294040, ctypes.byref(wait), 4, ctypes.byref(tag), 4,
                                              ctypes.byref(got), None) or not tag.value:
                    continue
                query, out = struct.pack("<III", tag.value, 0, 0), ctypes.create_string_buffer(64)
                if not kernel.DeviceIoControl(handle, 0x294044, query, len(query), out, 64, ctypes.byref(got), None):
                    continue
                capabilities, _, _, _, design, full, _, _, _, cycles = struct.unpack_from("<IB3s4sIIIIII", out.raw)
                if capabilities & 0x40000000:
                    known.update(now=False, rate=False)  # it counts in % instead of mWh: no watts to tell
                    design = full = 0
                count += 1
                found["design"] += design
                found["full"] += full
                found["cycles"] = max(found["cycles"], cycles)
                ask = struct.pack("<IIIII", tag.value, 0, 0, 0, 0)
                status = ctypes.create_string_buffer(16)
                if not kernel.DeviceIoControl(handle, 0x29404C, ask, len(ask), status, 16, ctypes.byref(got), None):
                    known.update(now=False, rate=False)
                    continue
                state, now, _, rate = struct.unpack_from("<IIIi", status.raw)
                if state & 4:
                    found["charging"] = True
                elif found["charging"] is None:
                    found["charging"] = False
                if now == 0xFFFFFFFF:
                    known["now"] = False
                else:
                    found["now"] += now
                if rate == -0x80000000:  # BATTERY_UNKNOWN_RATE
                    known["rate"] = False
                else:
                    found["rate"] += rate
            finally:
                kernel.CloseHandle(handle)
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)
    if not count:
        return None
    for field in ("now", "rate"):
        if not known[field]:
            found[field] = None
    found["saver"] = _saver()
    return {k: (v or None) if k in ("design", "full", "now", "cycles") else v for k, v in found.items()}


def _saver():
    """Whether battery saver is on, from GetSystemPowerStatus."""
    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]

    status = Status()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None
    return bool(status.saver & 1)


def _windows_mode():
    mode = {"overlay": None, "plan": None, "profile": None}
    try:
        power = ctypes.WinDLL("powrprof")
    except OSError:
        return mode
    guid = ctypes.create_string_buffer(16)
    ask = getattr(power, "PowerGetEffectiveOverlayScheme", None)  # Windows 10 1709 and later
    if ask and not ask(guid):
        mode["overlay"] = OVERLAYS.get(str(uuid.UUID(bytes_le=guid.raw)))
    plan = ctypes.c_void_p()
    if not power.PowerGetActiveScheme(None, ctypes.byref(plan)) and plan.value:
        mode["plan"] = PLANS.get(str(uuid.UUID(bytes_le=ctypes.string_at(plan, 16))), "other")
        ctypes.windll.kernel32.LocalFree(plan)
    return mode


def _brightness():
    """The built-in screen's brightness in %, or None (desktop screens don't tell it this way)."""
    with _lock:
        if time.monotonic() - _slow["at"] >= SLOW_CACHE:
            if WINDOWS:
                found = _security.as_list(_security.powershell(
                    "Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness | "
                    "Where-Object Active | ForEach-Object { [int]$_.CurrentBrightness } | ConvertTo-Json", 20))
                _slow["brightness"] = found[0] if found and isinstance(found[0], int) else None
            else:
                _slow["brightness"] = _linux_brightness()
            _slow["at"] = time.monotonic()
        return _slow["brightness"]


def _dedicated():
    """The dedicated graphics card and the programs that have it open, when there are two cards."""
    try:
        data = graphics.look()
    except (OSError, AttributeError, ValueError):
        return None
    card = next((c for c in data["cards"] if c["role"] == "dedicated"), None)
    if not card:
        return None
    return {"name": card["name"], "awake": card["awake"], "programs": card["programs"]}


# ---------- Linux ----------

def _number(path):
    value = read(path) or ""
    return int(value) if value.lstrip("-").isdigit() else None


def _linux_battery(root="/sys/class/power_supply"):
    found, count, charging = _empty(), 0, None
    totals = {"design": 0, "full": 0, "now": 0, "rate": 0}
    known = dict.fromkeys(totals, True)
    for folder in sorted(glob.glob(root + "/BAT*")):
        if read(folder + "/present") == "0":
            continue
        count += 1
        status = read(folder + "/status") or ""
        if status in ("Charging", "Discharging", "Full", "Not charging"):
            charging = bool(charging) or status == "Charging"
        volts = _number(folder + "/voltage_min_design") or _number(folder + "/voltage_now")
        values = {}
        for field, name in (("design", "full_design"), ("full", "full"), ("now", "now")):
            energy, charge = _number(f"{folder}/energy_{name}"), _number(f"{folder}/charge_{name}")
            # µWh, or µAh times µV: both into mWh
            values[field] = energy / 1000 if energy is not None else charge * volts / 1e9 if charge and volts else None
        power, current, now_volts = (_number(folder + f) for f in ("/power_now", "/current_now", "/voltage_now"))
        rate = abs(power) / 1000 if power is not None else abs(current) * now_volts / 1e9 if current and now_volts \
            else 0.0 if current == 0 else None
        if rate is not None and status == "Discharging":
            rate = -rate
        values["rate"] = rate
        for field, value in values.items():
            if value is None:
                known[field] = False
            else:
                totals[field] += value
        cycles = _number(folder + "/cycle_count")
        if cycles and cycles > 0:
            found["cycles"] = max(found["cycles"] or 0, cycles)
    if not count:
        return None
    for field, value in totals.items():
        found[field] = round(value) if known[field] and (value or field == "rate") else None
    found["charging"] = charging
    return {k: v for k, v in found.items() if k not in ("percent", "plugged", "left", "saver")}


def _linux_mode():
    profile = read("/sys/firmware/acpi/platform_profile")
    return {"overlay": PROFILES.get(profile or ""), "plan": None, "profile": profile}


def _linux_brightness(root="/sys/class/backlight"):
    for folder in sorted(glob.glob(root + "/*")):
        now, top = _number(folder + "/brightness"), _number(folder + "/max_brightness")
        if now is not None and top:
            return round(now * 100 / top)
    return None


# ---------- in words ----------

def _hours(seconds, lang):
    minutes = int(seconds // 60)
    return t(lang, "battery.hours", h=minutes // 60, m=minutes % 60) if minutes >= 60 else t(
        lang, "battery.minutes", m=max(minutes, 1))


def tell(data, lang):
    b = data["battery"]
    level, facts, checks, notes = "ok", [], [], []
    health = round(b["full"] * 100 / b["design"]) if b and b["full"] and b["design"] else None
    if not b:
        headline = t(lang, "battery.headline_none")
    elif b["plugged"]:
        key = "charging" if b["charging"] else "full" if (b["percent"] or 0) >= 99 or b["charging"] is None else "held"
        headline = t(lang, "battery.headline_" + key, n=b["percent"] if b["percent"] is not None else "?")
    elif b["left"]:
        headline = t(lang, "battery.headline_left", time=_hours(b["left"], lang), n=b["percent"])
    else:
        headline = t(lang, "battery.headline_on", n=b["percent"] if b["percent"] is not None else "?")
    if b and not b["plugged"] and b["percent"] is not None and b["percent"] <= _batteries.LOW:
        level = "warning"
    if b:
        if b["percent"] is not None:
            facts.append([t(lang, "battery.fact.charge"), percent(b["percent"], lang)])
        if b["rate"] and b["rate"] < 0:
            watts = number(-b["rate"] / 1000, lang, 1)
            facts.append([t(lang, "battery.fact.drain"), t(lang, "battery.watts", w=watts)])
            if b["now"] and not b["plugged"]:
                facts.append([t(lang, "battery.fact.at_rate"), _hours(b["now"] * 3600 / -b["rate"], lang)])
        elif b["rate"] and b["rate"] > 0:
            watts = number(b["rate"] / 1000, lang, 1)
            facts.append([t(lang, "battery.fact.charging"), t(lang, "battery.watts", w=watts)])
        if b["now"]:
            facts.append([t(lang, "battery.fact.now"), t(lang, "battery.wh", wh=number(b["now"] / 1000, lang, 1))])
        if b["full"] and b["design"]:
            facts.append([t(lang, "battery.fact.capacity"), t(lang, "battery.capacity", full=number(
                b["full"] / 1000, lang, 1), design=number(b["design"] / 1000, lang, 1))])
        if b["cycles"]:
            facts.append([t(lang, "battery.fact.cycles"), number(b["cycles"], lang)])
        if b["rate"] is None and not b["plugged"]:
            notes.append(t(lang, "battery.no_rate"))
        if b["plugged"] and b["charging"] is False and (b["percent"] or 0) < 99:
            notes.append(t(lang, "battery.held"))
    wear = None
    if health is not None:
        wear = {"level": "ok" if health >= WORN else "warning",
                "text": t(lang, "battery.wear" if health < 100 else "battery.wear_new", n=min(health, 100))}
    elif b:
        wear = {"level": "unknown", "text": t(lang, "battery.wear_unknown")}
    # What is draining it, the heaviest first.
    for p in data["programs"]:
        checks.append({"level": "warning" if p["cpu"] >= 25 else "ok", "title": name_of(p, lang),
                       "detail": t(lang, "battery.cpu", n=number(p["cpu"], lang))})
    if not data["programs"]:
        checks.append({"level": "ok", "title": t(lang, "battery.quiet"),
                       "detail": t(lang, "battery.quiet.detail", n=number(data["cpu"], lang))})
    d = data["dedicated"]
    if d and d["programs"]:
        names = [name_of(p, lang) for p in d["programs"]]
        checks.append({"level": "warning", "title": t(lang, "battery.gpu_open", name=d["name"]),
                       "detail": t(lang, "battery.gpu_open.detail", names=", ".join(names[:4])), "link": "graphics"})
    elif d and (d["programs"] == [] or d["awake"] is False):
        checks.append({"level": "ok", "title": t(lang, "battery.gpu_rest", name=d["name"]),
                       "detail": t(lang, "battery.gpu_rest.detail"), "link": "graphics"})
    if data["brightness"] is not None:
        bright = data["brightness"] >= BRIGHT
        checks.append({"level": "warning" if bright else "ok",
                       "title": t(lang, "battery.brightness", n=data["brightness"]),
                       "detail": t(lang, "battery.brightness.high" if bright else "battery.brightness.low")
                       + " " + t(lang, "battery.brightness.how_" + data["system"])})
    mode = data["mode"]
    if mode["overlay"]:
        checks.append({"level": "warning" if mode["overlay"] == "performance" else "ok",
                       "title": t(lang, "battery.mode." + mode["overlay"]),
                       "detail": t(lang, "battery.mode.how_" + data["system"])})
    elif data["system"] == "windows" or mode["profile"]:
        checks.append({"level": "unknown", "title": t(lang, "battery.mode.unknown"),
                       "detail": t(lang, "battery.mode.how_" + data["system"])})
    if mode["plan"] in ("high", "ultimate"):
        checks.append({"level": "warning", "title": t(lang, "battery.plan." + mode["plan"]),
                       "detail": t(lang, "battery.plan.detail")})
    if b and b.get("saver"):
        checks.append({"level": "ok", "title": t(lang, "battery.saver"), "detail": t(lang, "battery.saver.detail")})
    if not b:
        checks = []  # without a battery nothing drains; only the devices matter
    devices = []
    for dev in sorted(data["devices"], key=lambda x: x["level"]):
        low = dev["level"] <= _batteries.LOW
        devices.append({"id": dev["id"], "name": dev["name"] or t(lang, "bluetooth.unnamed"),
                        "kind": t(lang, "bluetooth.kind." + (dev["kind"] or "other")), "level": dev["level"],
                        "low": low, "text": t(lang, "battery.device_low" if low else "battery.device", n=dev["level"])})
    if b:
        notes.append(t(lang, "battery.report_" + data["system"]))
    if b and any(dev["low"] for dev in devices) and level == "ok":
        level = "warning"
    return {"level": level, "headline": headline, "has_battery": bool(b), "charge": b["percent"] if b else None,
            "plugged": bool(b and b["plugged"]), "wear": wear, "facts": facts, "checks": checks,
            "checks_title": t(lang, "battery.checks_title") if checks else "", "devices": devices,
            "devices_title": t(lang, "battery.devices_title"),
            "devices_note": t(lang, "battery.devices_note" if devices else "battery.devices_none"), "notes": notes}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["wear"]:
        paragraph(told["wear"]["text"])
    for label, value in told["facts"]:
        print(f"  {label}: {value}")
    if told["checks"]:
        print("\n" + bold(told["checks_title"]))
    for c in told["checks"]:
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {c['title']}")
        if everything or c["level"] != "ok":
            paragraph(c["detail"], 4)
    print("\n" + bold(told["devices_title"]))
    for dev in told["devices"]:
        print(f"{' !' if dev['low'] else '  '} {dev['name']} ({dev['kind']}): {dev['text']}")
    paragraph(told["devices_note"])
    for note in told["notes"]:
        print()
        paragraph(note)
