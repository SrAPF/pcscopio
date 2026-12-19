"""How healthy are the disks and the battery? It asks the disks themselves, without administrator rights."""
import ctypes
import glob
import json
import os
import shutil
import struct
import subprocess
import threading
import time
import uuid

import psutil

from .console import bold, mark, paragraph
from .monitor import WINDOWS, disks as volumes
from .texts import number, percent, size, t

CACHE = 300          # seconds: disks change slowly, and asking them often is pointless
HOT = {"hdd": 55, "ssd": 70, "nvme": 70}
WORN, OLD = 80, 60   # battery: % of its original capacity
LEVELS = ("critical", "warning", "unknown", "ok")

_cache = {"at": -CACHE, "disks": []}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            found = _windows_disks() if WINDOWS else _linux_disks()
            _cache["disks"] = sorted(found, key=lambda d: (not d["letters"], d["letters"], d["id"]))
            _cache["at"] = time.monotonic()
        disks = [dict(d) for d in _cache["disks"]]
    return {"system": "windows" if WINDOWS else "linux", "disks": disks, "battery": _battery()}


def _disk(**known):
    """A physical disk. None means the disk didn't say."""
    fields = ("id", "model", "kind", "usb", "size", "letters", "failing", "warning", "temperature", "hours",
              "used", "spare", "spare_limit", "reallocated", "pending", "uncorrectable", "media_errors",
              "cable_errors", "written", "read", "denied")
    disk = dict.fromkeys(fields)
    disk.update(letters=[], read=False, denied=False)
    disk.update(known)
    return disk


# ---------- Windows: each disk answers through its driver ----------

QUERY, PREDICT, EXTENTS = 0x2D1400, 0x2D1100, 0x560000
SATA_LIFE = (231, 233, 177, 202)  # attributes whose value is the life left, depending on the maker


def _windows_disks():
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    kernel.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
                                       ctypes.POINTER(w.DWORD), w.LPVOID]
    kernel.CloseHandle.argtypes = [w.HANDLE]

    def ask(path, code, data=b"", length=4096):
        # Access 0: enough to ask the disk about itself, and it needs no administrator rights.
        handle = kernel.CreateFileW(path, 0, 3, None, 3, 0, None)
        if handle in (None, w.HANDLE(-1).value):
            return None
        try:
            out, got = ctypes.create_string_buffer(length), w.DWORD()
            ok = kernel.DeviceIoControl(handle, code, data or None, len(data), out, length, ctypes.byref(got), None)
            return out.raw[:got.value] if ok else ctypes.get_last_error()
        finally:
            kernel.CloseHandle(handle)

    letters = {}
    for v in volumes():
        answer = ask("\\\\.\\" + v["name"], EXTENTS)
        if isinstance(answer, bytes) and len(answer) >= 12:
            count = struct.unpack_from("<I", answer)[0]
            for i in range(count):
                letters.setdefault(struct.unpack_from("<I", answer, 8 + i * 24)[0], []).append(v["name"])
    found = []
    for n in range(32):
        path = f"\\\\.\\PhysicalDrive{n}"
        about = ask(path, QUERY, struct.pack("<III", 0, 0, 0))
        if not isinstance(about, bytes) or len(about) < 36:
            continue
        disk = _disk(id=str(n), letters=sorted(letters.get(n, [])), **_describe(about))
        seek = ask(path, QUERY, struct.pack("<III", 7, 0, 0))
        geometry = ask(path, 0x700A0)
        if isinstance(geometry, bytes) and len(geometry) >= 32:
            disk["size"] = struct.unpack_from("<q", geometry, 24)[0]
        if disk["kind"] != "nvme" and isinstance(seek, bytes) and len(seek) >= 9:
            disk["kind"] = "hdd" if seek[8] else "ssd"
        if disk["kind"] == "nvme":
            _nvme(disk, ask(path, QUERY, struct.pack("<II", 50, 0) + struct.pack("<8I", 3, 2, 2, 0, 40, 512, 0, 0)
                            + bytes(512)))
        predict = ask(path, PREDICT, length=516)
        if isinstance(predict, bytes) and len(predict) >= 4:
            disk["failing"] = bool(struct.unpack_from("<I", predict)[0]) or bool(disk["failing"])
            disk["read"] = True
            if disk["kind"] != "nvme":
                _sata(disk, {a[0]: (a[3], int.from_bytes(a[5:11], "little"))
                             for a in (predict[6 + i * 12:18 + i * 12] for i in range(30)) if len(a) == 12 and a[0]})
        elif predict == 5:
            disk["denied"] = True
        found.append(disk)
    return found


BUSES = {7: "usb", 17: "nvme"}


def _describe(about):
    """STORAGE_DEVICE_DESCRIPTOR: names are stored as offsets into the same answer."""
    def text(at):
        offset = struct.unpack_from("<I", about, at)[0]
        return about[offset:about.find(b"\0", offset)].decode("ascii", "replace").strip() if offset else ""
    vendor, product = text(12), text(16)
    model = product if not vendor or product.startswith(vendor) else f"{vendor} {product}"
    bus = struct.unpack_from("<I", about, 28)[0]
    kind = "nvme" if bus == 17 else "virtual" if "virtual" in model.lower() else "unknown"
    return {"model": model, "kind": kind, "usb": bus == 7 or bool(about[10])}


def _nvme(disk, answer):
    """The health page every NVMe disk keeps, as the standard describes it."""
    if not isinstance(answer, bytes) or len(answer) < 40:
        return
    offset = struct.unpack_from("<I", answer, 24)[0]
    page = answer[8 + offset:8 + offset + 512]
    if len(page) < 192:
        return
    def value(start, end):
        return int.from_bytes(page[start:end], "little")
    disk.update(read=True, warning=page[0], temperature=value(1, 3) - 273 if value(1, 3) else None,
                spare=page[3], spare_limit=page[4], used=page[5], written=value(48, 64) * 512000,
                hours=value(128, 144), media_errors=value(160, 176))


def _sata(disk, attributes):
    """attributes: {number: (value from 1 to 100 or so, raw count)}"""
    def raw(number, mask=None):
        if number not in attributes:
            return None
        return attributes[number][1] & mask if mask else attributes[number][1]
    disk.update(reallocated=raw(5), pending=raw(197), uncorrectable=raw(198), cable_errors=raw(199),
                hours=raw(9, 0xFFFFFFFF), temperature=raw(194, 0xFF) or raw(190, 0xFF))
    if disk["kind"] == "ssd":
        life = next((attributes[n][0] for n in SATA_LIFE if n in attributes and 0 < attributes[n][0] <= 100), None)
        disk["used"] = None if life is None else 100 - life


# ---------- Linux: what /sys says, and smartctl if it is allowed to ----------

def _linux_disks(root="/sys/block"):
    parents = {}
    for p in psutil.disk_partitions(all=False):
        name = os.path.basename(os.path.realpath(p.device))
        parent = os.path.basename(os.path.dirname(os.path.realpath(f"/sys/class/block/{name}")))
        parents.setdefault(parent if parent != "block" else name, []).append(p.mountpoint)
    found = []
    for folder in sorted(glob.glob(root + "/*")):
        name = os.path.basename(folder)
        if name.startswith(("loop", "ram", "zram", "sr", "fd", "dm-", "md", "nbd")):
            continue
        model = (_read(folder + "/device/model") or "").strip()
        kind = "nvme" if name.startswith("nvme") else "hdd" if _read(folder + "/queue/rotational") == "1" else "ssd"
        if "virtual" in model.lower():
            if not parents.get(name):
                continue  # pieces of WSL or of a virtual machine that hold nothing of the person's
            kind = "virtual"
        sectors = _read(folder + "/size")
        disk = _disk(id=name, model=model, kind=kind, size=int(sectors) * 512 if sectors and sectors.isdigit() else None,
                     usb="/usb" in os.path.realpath(folder), letters=sorted(parents.get(name, [])))
        for sensor in glob.glob(folder + "/device/hwmon*/temp1_input") + glob.glob(folder + "/device/hwmon/*/temp1_input"):
            value = _read(sensor)
            if value and value.lstrip("-").isdigit():
                disk["temperature"] = int(value) // 1000
                break
        _smartctl(disk)
        found.append(disk)
    return found


def _read(path):
    try:
        with open(path, encoding="ascii", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return None


def _smartctl(disk):
    program = shutil.which("smartctl")
    if not program:
        return
    try:
        answer = subprocess.run([program, "-j", "-a", "/dev/" + disk["id"]], capture_output=True, timeout=15,
                                stdin=subprocess.DEVNULL)
        data = json.loads(answer.stdout or b"{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return
    if answer.returncode & 2 or "smart_status" not in data:
        disk["denied"] = answer.returncode & 2 and os.geteuid() != 0
        return
    disk.update(read=True, failing=not data["smart_status"].get("passed", True),
                hours=data.get("power_on_time", {}).get("hours"),
                temperature=data.get("temperature", {}).get("current", disk["temperature"]))
    log = data.get("nvme_smart_health_information_log")
    if log:
        disk.update(warning=log.get("critical_warning"), used=log.get("percentage_used"),
                    spare=log.get("available_spare"), spare_limit=log.get("available_spare_threshold"),
                    media_errors=log.get("media_errors"))
        units = log.get("data_units_written")
        disk["written"] = units * 512000 if isinstance(units, int) else None
        return
    table = {a.get("id"): (a.get("value", 0), a.get("raw", {}).get("value", 0))
             for a in data.get("ata_smart_attributes", {}).get("table", []) if isinstance(a, dict)}
    hours = disk["hours"]
    _sata(disk, table)
    disk["hours"] = hours if hours is not None else disk["hours"]
    disk["temperature"] = data.get("temperature", {}).get("current", disk["temperature"])


# ---------- the battery ----------

def _battery():
    try:
        state = psutil.sensors_battery()
    except (RuntimeError, OSError, psutil.Error):
        state = None
    capacity = _windows_battery() if WINDOWS else _linux_battery()
    if not state and not capacity:
        return None
    battery = {"percent": None, "plugged": None, "left": None, "design": None, "full": None, "cycles": None}
    if state:
        left = state.secsleft if isinstance(state.secsleft, int) and state.secsleft > 0 else None
        battery.update(percent=round(state.percent), plugged=state.power_plugged, left=left)
    battery.update(capacity or {})
    return battery


def _windows_battery():
    """IOCTL_BATTERY_QUERY_INFORMATION: the same figures as "powercfg /batteryreport", without writing any file."""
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

    batteries = ctypes.create_string_buffer(uuid.UUID("72631e54-78a4-11d0-bcf7-00aa00b7b32a").bytes_le, 16)
    devices = setup.SetupDiGetClassDevsW(batteries, None, None, 0x12)  # present, with an interface
    if devices in (None, w.HANDLE(-1).value):
        return None
    design = full = cycles = 0
    try:
        for i in range(8):
            interface = Interface(size=ctypes.sizeof(Interface))
            if not setup.SetupDiEnumDeviceInterfaces(devices, None, batteries, i, ctypes.byref(interface)):
                break
            need = w.DWORD()
            setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(interface), None, 0, ctypes.byref(need), None)
            detail = ctypes.create_string_buffer(max(need.value, 8))
            struct.pack_into("<I", detail, 0, 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)
            if not setup.SetupDiGetDeviceInterfaceDetailW(devices, ctypes.byref(interface), detail, need, None, None):
                continue
            handle = kernel.CreateFileW(ctypes.wstring_at(ctypes.addressof(detail) + 4), 0xC0000000, 3, None, 3, 0x80, None)
            if handle in (None, w.HANDLE(-1).value):
                continue
            try:
                tag, got, wait = w.DWORD(), w.DWORD(), w.DWORD(0)
                if not kernel.DeviceIoControl(handle, 0x294040, ctypes.byref(wait), 4, ctypes.byref(tag), 4,
                                              ctypes.byref(got), None) or not tag.value:
                    continue
                query, out = struct.pack("<III", tag.value, 0, 0), ctypes.create_string_buffer(64)
                if kernel.DeviceIoControl(handle, 0x294044, query, len(query), out, 64, ctypes.byref(got), None):
                    _, _, _, _, one_design, one_full, _, _, _, one_cycles = struct.unpack_from("<IB3s4sIIIIII", out.raw)
                    design, full, cycles = design + one_design, full + one_full, max(cycles, one_cycles)
            finally:
                kernel.CloseHandle(handle)
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)
    if not design and not full:
        return None
    return {"design": design or None, "full": full or None, "cycles": cycles or None}


def _linux_battery(root="/sys/class/power_supply"):
    design = full = cycles = 0
    for folder in glob.glob(root + "/BAT*"):
        for unit in ("energy", "charge"):
            one_design, one_full = _read(f"{folder}/{unit}_full_design"), _read(f"{folder}/{unit}_full")
            if one_design and one_full and one_design.isdigit() and one_full.isdigit():
                design, full = design + int(one_design), full + int(one_full)
                break
        count = _read(folder + "/cycle_count")
        if count and count.isdigit():
            cycles = max(cycles, int(count))
    if not design and not full:
        return None
    return {"design": design or None, "full": full or None, "cycles": cycles or None}


# ---------- in words ----------

def tell(data, lang):
    cards = [_tell_disk(d, lang) for d in data["disks"]]
    battery = _tell_battery(data["battery"], lang) if data["battery"] else None
    every = cards + ([battery] if battery else [])
    worst = min(every, key=lambda c: LEVELS.index(c["level"]), default=None)
    if not every:
        headline = t(lang, "health.headline_nothing")
    elif worst["level"] in ("critical", "warning"):
        headline = worst["title"]
    elif worst["level"] == "unknown":
        seen = any(c["level"] == "ok" for c in cards)
        headline = t(lang, "health.headline_partial" if seen else "health.headline_unknown")
    else:
        headline = t(lang, "health.headline_ok" if battery else "health.headline_ok_disks")
    notes = []
    if data["system"] == "linux" and any(not d["read"] and d["kind"] != "virtual" for d in data["disks"]):
        notes.append(t(lang, "health.linux_admin") if shutil.which("smartctl") or not data["disks"]
                     else t(lang, "health.linux_smartctl"))
    elif any(d["denied"] for d in data["disks"]):
        notes.append(t(lang, "health.windows_admin"))
    if not battery:
        notes.append(t(lang, "health.no_battery"))
    return {"level": worst["level"] if worst else "unknown", "headline": headline, "disks": cards,
            "battery": battery, "notes": notes}


def _name(disk, lang):
    if disk["letters"] and disk["letters"][0].endswith(":"):
        return t(lang, "health.disk_on", letters=", ".join(disk["letters"]))
    if disk["id"].isdigit():  # a Windows disk without letters
        return t(lang, "health.disk_alone", model=disk["model"] or "?")
    return t(lang, "health.disk_on", letters=disk["id"])  # Linux calls its disks sda, nvme0n1...


def _tell_disk(d, lang):
    kind = d["kind"] if d["kind"] in ("nvme", "ssd", "hdd", "virtual") else "unknown"
    name = _name(d, lang)
    facts = []
    if d["size"]:
        facts.append([t(lang, "health.fact.size"), size(d["size"], lang)])
    if d["letters"] and not d["letters"][0].endswith(":"):
        facts.append([t(lang, "health.fact.where"), ", ".join(d["letters"])])
    if d["temperature"] is not None:
        facts.append([t(lang, "health.fact.temperature"), f"{d['temperature']} °C"])
    if d["hours"] is not None:
        months = round(d["hours"] / 730)
        when = t(lang, "health.hours_years", years=number(months / 12, lang, 1)) if months >= 24 else t(
            lang, "health.hours_months", months=max(months, 1))
        facts.append([t(lang, "health.fact.hours"), t(lang, "health.hours", n=number(d["hours"], lang), when=when)])
    if d["written"]:
        facts.append([t(lang, "health.fact.written"), size(d["written"], lang)])
    for key in ("reallocated", "pending", "uncorrectable", "media_errors", "cable_errors"):
        if d[key] is not None:
            facts.append([t(lang, "health.fact." + key), number(d[key], lang)])
    level, key, values = _judge(d)
    card = {"id": d["id"], "kind": "disk", "name": name, "model": d["model"], "type": t(lang, "health.kind." + kind),
            "letters": d["letters"], "level": level, "used": d["used"],
            "title": t(lang, "health.disk." + key, name=name, **values),
            "detail": t(lang, f"health.disk.{key}.detail", name=name, **values), "facts": facts}
    if d["used"] is not None:
        card["used_text"] = percent(d["used"], lang)
        card["life"] = t(lang, "health.life", used=d["used"], left=max(100 - d["used"], 0))
    return card


def _judge(d):
    """(level, text key, values for the text), the gravest first."""
    if d["kind"] == "virtual":
        return "unknown", "virtual", {}
    if not d["read"]:
        return "unknown", "usb" if d["usb"] else "unread", {}
    if d["failing"] or d["warning"] and d["warning"] & ~0x02:  # bit 2 (0x02) is only the temperature
        return "critical", "failing", {}
    damaged = sum(d[k] or 0 for k in ("pending", "uncorrectable", "media_errors"))
    if damaged:
        return "critical", "damaged", {"n": damaged}
    if d["spare"] is not None and d["spare_limit"] and d["spare"] <= d["spare_limit"]:
        return "critical", "worn_out", {}
    if d["used"] is not None and d["used"] >= 100:
        return "critical", "worn_out", {}
    if d["reallocated"]:
        return "warning", "reallocated", {"n": d["reallocated"]}
    if d["used"] is not None and d["used"] >= 80:
        return "warning", "wearing", {"used": d["used"]}
    if d["temperature"] is not None and d["temperature"] >= HOT.get(d["kind"], 60) or d["warning"]:
        return "warning", "hot", {"degrees": d["temperature"] if d["temperature"] is not None else "?"}
    if d["cable_errors"]:
        return "warning", "cable", {}
    return "ok", "healthy", {}


def _tell_battery(b, lang):
    health = round(b["full"] * 100 / b["design"]) if b["full"] and b["design"] else None
    facts = []
    if b["percent"] is not None:
        state = "plugged" if b["plugged"] else "unplugged"
        facts.append([t(lang, "health.fact.charge"), t(lang, "health.battery." + state, percent=b["percent"])])
    if b["left"]:
        facts.append([t(lang, "health.fact.left"), t(lang, "health.battery.left", hours=b["left"] // 3600,
                                                       minutes=b["left"] % 3600 // 60)])
    if b["cycles"]:
        facts.append([t(lang, "health.fact.cycles"), number(b["cycles"], lang)])
    if health is None:
        level, key = "unknown", "unknown"
    else:
        level, key = ("ok", "good") if health >= WORN else ("warning", "worn") if health >= OLD else ("critical", "old")
    values = {"health": min(health or 0, 100), "less": max(100 - (health or 100), 0)}
    return {"id": "battery", "kind": "battery", "name": t(lang, "health.battery"), "level": level,
            "health": None if health is None else min(health, 100), "charge": b["percent"], "plugged": b["plugged"],
            "health_text": "" if health is None else percent(min(health, 100), lang),
            "title": t(lang, "health.battery." + key, **values), "detail": t(lang, f"health.battery.{key}.detail", **values),
            "facts": facts}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for card in told["disks"] + ([told["battery"]] if told["battery"] else []):
        print()
        print(f"{mark(card['level']) if card['level'] != 'unknown' else ' ?'}  {bold(card['name'])}" + (f"  ({card['type']}, {card['model']})" if card.get("model") else ""))
        paragraph(card["title"] + ". " + card["detail"], 4)
        if card.get("life"):
            paragraph(card["life"], 4)
        for label, value in card["facts"] if everything or card["level"] != "ok" else card["facts"][:3]:
            print(f"    {label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
