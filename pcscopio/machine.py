"""About this computer: what it has in plain words, what an upgrade would change most and whether it can move to
Windows 11. It only reads: the firmware's own tables, the registry and files that need no administrator rights."""
import ctypes
import datetime
import functools
import glob
import json
import math
import os
import platform
import re
import struct
import sys
import threading
import time

import psutil

from . import _eventlog, health
from .console import bold, mark, paragraph
from .texts import DATA, size, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CACHE = 600  # seconds: the hardware doesn't change while PCscopio is open
GB = 2**30
LAPTOPS = {8, 9, 10, 14, 30, 31, 32}  # SMBIOS chassis types: portable, laptop, notebook, tablet...
MEMORY_TYPES = {0x12: "DDR", 0x13: "DDR2", 0x18: "DDR3", 0x1A: "DDR4", 0x1B: "LPDDR", 0x1C: "LPDDR2",
                0x1D: "LPDDR3", 0x1E: "LPDDR4", 0x22: "DDR5", 0x23: "LPDDR5"}
WIN11 = ("processor", "tpm", "secure_boot", "uefi", "memory", "storage")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def facts():
    return json.loads((DATA / "machine.json").read_text("utf-8"))


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        data = json.loads(json.dumps(_cache["data"]))
    memory = psutil.virtual_memory()
    data["memory"].update(usable=memory.total, used_percent=round(memory.percent))
    system = os.environ.get("SystemDrive", "C:") + "\\" if WINDOWS else "/"
    try:
        usage = psutil.disk_usage(system)
        data["system_disk_free"] = usage.free
    except OSError:
        data["system_disk_free"] = None
    data["today"] = datetime.date.today().isoformat()
    return data


def _base(system):
    return {"system": system, "processor": {}, "memory": {"total": None, "modules": [], "slots": None, "max": None,
                                                          "low_memory_events": None},
            "graphics": [], "screens": [], "disks": [], "os": {}, "model": {}, "windows11": None}


def _disks():
    found = []
    for d in health.look()["disks"]:
        if d["kind"] == "virtual":
            continue
        letters = d["letters"]
        system = (os.environ.get("SystemDrive", "C:") in letters) if WINDOWS else "/" in letters
        found.append({"model": d["model"], "kind": d["kind"], "size": d["size"], "usb": bool(d["usb"]),
                      "system": system})
    return found


# ---------- the firmware's tables (SMBIOS): model, memory modules, slots ----------

def smbios(raw):
    """{type: [(formatted bytes, [strings])]} from the raw SMBIOS table."""
    tables, at = {}, 0
    while at + 4 <= len(raw):
        kind, length = raw[at], raw[at + 1]
        if length < 4:
            break
        end = raw.find(b"\0\0", at + length)
        if end < 0:
            break
        strings = [s.decode("latin-1").strip() for s in raw[at + length:end].split(b"\0")]
        tables.setdefault(kind, []).append((raw[at:at + length], strings))
        if kind == 127:
            break
        at = end + 2
    return tables


def _string(table, offset):
    formatted, strings = table
    index = formatted[offset] if offset < len(formatted) else 0
    return strings[index - 1] if 0 < index <= len(strings) else ""


def read_smbios(tables, data):
    """Fills the model and the memory modules from the SMBIOS tables. Never reads serial numbers."""
    model = data["model"]
    if 1 in tables:
        model.update(maker=_string(tables[1][0], 4), product=_string(tables[1][0], 5))
        family = _string(tables[1][0], 0x1A)
        if family and len(model["product"]) <= 6 and re.search(r"\d", model["product"]):
            model["product"] = family  # Lenovo calls its models by a code; the family is the name people know
        if model["maker"].isupper() and len(model["maker"]) >= 4:
            model["maker"] = model["maker"].title()  # LENOVO -> Lenovo
    if 0 in tables:
        model["firmware_date"] = _date(_string(tables[0][0], 8))
    if 3 in tables:
        model["chassis"] = tables[3][0][0][5] & 0x7F if len(tables[3][0][0]) > 5 else None
    memory = data["memory"]
    for formatted, _ in tables.get(16, []):
        if len(formatted) >= 0x0F and formatted[5] == 3:  # memory of the system, not of a cache
            most = struct.unpack_from("<I", formatted, 7)[0]
            if most == 0x80000000 and len(formatted) >= 0x17:
                most = struct.unpack_from("<Q", formatted, 0x0F)[0] // 1024
            memory["max"] = (memory["max"] or 0) + most * 1024 if most else memory["max"]
            memory["slots"] = (memory["slots"] or 0) + struct.unpack_from("<H", formatted, 0x0D)[0]
    for table in tables.get(17, []):
        formatted = table[0]
        if len(formatted) < 0x17:
            continue
        amount = struct.unpack_from("<H", formatted, 0x0C)[0]
        if amount == 0x7FFF and len(formatted) >= 0x20:
            amount = struct.unpack_from("<I", formatted, 0x1C)[0] * 2**20
        elif amount != 0xFFFF:
            amount = (amount & 0x7FFF) * (1024 if amount & 0x8000 else 2**20)
        else:
            amount = None
        kind = MEMORY_TYPES.get(formatted[0x12], "")
        form = formatted[0x0E]
        speed = struct.unpack_from("<H", formatted, 0x15)[0]
        memory["modules"].append({
            "size": amount, "type": kind, "speed": speed if 0 < speed < 0xFFFF else None,
            "form": "dimm" if form == 9 else "sodimm" if form == 13 else "soldered" if form in (5, 0x0B) or
            kind.startswith("LP") else "other"})


def _date(text):
    match = re.match(r"(\d{1,2})/(\d{1,2})/(\d{2,4})$", text or "")
    if not match:
        return None
    month, day, year = (int(x) for x in match.groups())
    year += 2000 if year < 100 else 0
    return f"{year:04d}-{month:02d}-{day:02d}" if 1 <= month <= 12 and 1 <= day <= 31 else None


# ---------- Windows ----------

def _windows():
    data = _base("windows")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    length = kernel.GetSystemFirmwareTable(0x52534D42, 0, None, 0)  # "RSMB"
    if length:
        buffer = ctypes.create_string_buffer(length)
        if kernel.GetSystemFirmwareTable(0x52534D42, 0, buffer, length) >= 8:
            read_smbios(smbios(buffer.raw[8:]), data)
    installed = ctypes.c_ulonglong()
    if kernel.GetPhysicallyInstalledSystemMemory(ctypes.byref(installed)):
        data["memory"]["total"] = installed.value * 1024
    cpu = _registry("HARDWARE\\DESCRIPTION\\System\\CentralProcessor\\0", ("ProcessorNameString", "~MHz"))
    data["processor"] = {"name": " ".join((cpu.get("ProcessorNameString") or "").split()),
                         "cores": psutil.cpu_count(False), "threads": psutil.cpu_count(),
                         "mhz": cpu.get("~MHz"), "bits64": platform.machine().endswith("64")}
    data["graphics"] = _windows_graphics()
    data["screens"] = _windows_screens()
    data["disks"] = _disks()
    nt = _registry("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion",
                   ("DisplayVersion", "ReleaseId", "CurrentBuild", "UBR", "EditionID", "InstallDate"))
    build = int(nt["CurrentBuild"]) if str(nt.get("CurrentBuild", "")).isdigit() else 0
    data["os"] = {"family": 11 if build >= 22000 else 10, "version": nt.get("DisplayVersion") or nt.get("ReleaseId"),
                  "build": build, "update": nt.get("UBR"), "edition": nt.get("EditionID") or "",
                  "installed": nt.get("InstallDate")}
    low = _eventlog.windows_events(
        "System", "Provider[@Name='Microsoft-Windows-Resource-Exhaustion-Detector'] and EventID=2004", 14)
    data["memory"]["low_memory_events"] = len(low)
    data["windows11"] = _windows11(kernel)
    return data


def _registry(path, names, root=None):
    values = {}
    try:
        with winreg.OpenKey(root or winreg.HKEY_LOCAL_MACHINE, path) as key:
            for name in names:
                try:
                    values[name] = winreg.QueryValueEx(key, name)[0]
                except OSError:
                    pass
    except OSError:
        pass
    return values


def _windows11(kernel):
    class Tpm(ctypes.Structure):
        _fields_ = [("version", ctypes.c_uint32), ("tpm", ctypes.c_uint32), ("interface", ctypes.c_uint32),
                    ("revision", ctypes.c_uint32)]
    tpm = None
    try:
        info = Tpm(version=1)
        answer = ctypes.WinDLL("tbs").Tbsi_GetDeviceInfo(ctypes.sizeof(info), ctypes.byref(info)) & 0xFFFFFFFF
        tpm = info.tpm if answer == 0 else 0 if answer == 0x8028400F else None  # TBS_E_TPM_NOT_FOUND
    except (OSError, AttributeError):
        pass
    firmware = ctypes.c_uint()
    uefi = firmware.value == 2 if kernel.GetFirmwareType(ctypes.byref(firmware)) else None
    state = _registry("SYSTEM\\CurrentControlSet\\Control\\SecureBoot\\State", ("UEFISecureBootEnabled",))
    secure = bool(state["UEFISecureBootEnabled"]) if "UEFISecureBootEnabled" in state else None
    return {"tpm": tpm, "uefi": uefi, "secure_boot": secure}


def _windows_graphics():
    """The display adapters that are present now, with the memory their driver reports."""
    from ctypes import wintypes as w
    setup = ctypes.WinDLL("setupapi", use_last_error=True)
    setup.SetupDiGetClassDevsW.restype = w.HANDLE
    setup.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD]
    setup.SetupDiEnumDeviceInfo.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p]
    setup.SetupDiGetDeviceRegistryPropertyW.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.c_void_p,
                                                        ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    setup.SetupDiDestroyDeviceInfoList.argtypes = [w.HANDLE]

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("guid", ctypes.c_byte * 16), ("instance", w.DWORD),
                    ("reserved", ctypes.c_size_t)]
    import uuid
    display = ctypes.create_string_buffer(uuid.UUID("4d36e968-e325-11ce-bfc1-08002be10318").bytes_le, 16)
    devices = setup.SetupDiGetClassDevsW(display, None, None, 0x2)  # only those present
    if devices in (None, w.HANDLE(-1).value):
        return []
    found = []
    try:
        for i in range(16):
            info = Info(size=ctypes.sizeof(Info))
            if not setup.SetupDiEnumDeviceInfo(devices, i, ctypes.byref(info)):
                break
            driver = ctypes.create_unicode_buffer(256)
            if not setup.SetupDiGetDeviceRegistryPropertyW(devices, ctypes.byref(info), 9, None, driver,
                                                           ctypes.sizeof(driver), None):
                continue
            values = _registry("SYSTEM\\CurrentControlSet\\Control\\Class\\" + driver.value,
                               ("DriverDesc", "HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"))
            memory = values.get("HardwareInformation.qwMemorySize") or values.get("HardwareInformation.MemorySize")
            if isinstance(memory, bytes):
                memory = int.from_bytes(memory[:8], "little")
            name = values.get("DriverDesc") or ""
            if name and "basic" not in name.lower() and "remote" not in name.lower():
                found.append({"name": name, "memory": memory if isinstance(memory, int) and memory > 0 else None})
    finally:
        setup.SetupDiDestroyDeviceInfoList(devices)
    return found


def _windows_screens():
    from ctypes import wintypes as w

    class Device(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("name", w.WCHAR * 32), ("text", w.WCHAR * 128), ("flags", w.DWORD),
                    ("id", w.WCHAR * 128), ("key", w.WCHAR * 128)]
    user = ctypes.WinDLL("user32")
    user.EnumDisplayDevicesW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p, w.DWORD]
    user.EnumDisplaySettingsW.argtypes = [w.LPCWSTR, w.DWORD, ctypes.c_void_p]
    found = []
    for i in range(16):
        adapter = Device(size=ctypes.sizeof(Device))
        if not user.EnumDisplayDevicesW(None, i, ctypes.byref(adapter), 0):
            break
        if not adapter.flags & 1:  # not part of the desktop
            continue
        mode = ctypes.create_string_buffer(220)
        struct.pack_into("<H", mode, 68, 220)
        if not user.EnumDisplaySettingsW(adapter.name, 0xFFFFFFFF, mode):  # the current settings
            continue
        width, height, _, hz = struct.unpack_from("<IIII", mode.raw, 172)
        screen = {"name": None, "width": width, "height": height, "hz": hz if hz > 1 else None, "inches": None}
        monitor = Device(size=ctypes.sizeof(Device))
        if user.EnumDisplayDevicesW(adapter.name, 0, ctypes.byref(monitor), 1):
            parts = monitor.id.split("#")
            if len(parts) >= 3:
                path = f"SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\{parts[1]}\\{parts[2]}\\Device Parameters"
                screen.update(edid(_registry(path, ("EDID",)).get("EDID")))
        found.append(screen)
    return found


def edid(raw):
    """Name and diagonal from the description every screen gives of itself."""
    if not isinstance(raw, bytes) or len(raw) < 128:
        return {}
    found = {}
    if raw[21] and raw[22]:
        found["inches"] = round(math.hypot(raw[21], raw[22]) / 2.54, 1)
    for at in (54, 72, 90, 108):
        block = raw[at:at + 18]
        if block[:3] == b"\0\0\0" and block[3] == 0xFC:
            name = block[5:18].split(b"\n")[0].decode("latin-1").strip()
            found["name"] = name or None
    return found


# ---------- Linux ----------

def _linux():
    data = _base("linux")
    try:
        with open("/sys/firmware/dmi/tables/DMI", "rb") as file:  # only administrators may read it
            read_smbios(smbios(file.read()), data)
    except OSError:
        data["model"] = {"maker": _read("/sys/class/dmi/id/sys_vendor"),
                         "product": _read("/sys/class/dmi/id/product_name"),
                         "firmware_date": _date(_read("/sys/class/dmi/id/bios_date")),
                         "chassis": int(_read("/sys/class/dmi/id/chassis_type") or 0) or None}
        data["memory"]["modules"] = None
    name = ""
    for line in (_read("/proc/cpuinfo") or "").splitlines():
        if line.lower().startswith("model name"):
            name = line.partition(":")[2].strip()
            break
    data["processor"] = {"name": " ".join(name.split()) or platform.processor(), "cores": psutil.cpu_count(False),
                         "threads": psutil.cpu_count(), "mhz": None, "bits64": platform.machine().endswith("64")}
    data["memory"]["total"] = psutil.virtual_memory().total
    data["graphics"] = _linux_graphics()
    data["screens"] = _linux_screens()
    data["disks"] = _disks()
    release = {}
    for line in (_read("/etc/os-release") or _read("/usr/lib/os-release") or "").splitlines():
        key, _, value = line.partition("=")
        release[key.strip()] = value.strip().strip('"')
    data["os"] = {"family": "linux", "name": release.get("PRETTY_NAME") or release.get("NAME") or "Linux",
                  "id": release.get("ID", ""), "version": release.get("VERSION_ID", ""),
                  "kernel": platform.release(),
                  "desktop": os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or ""}
    return data


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return None


VENDORS = {"0x8086": "Intel", "0x1002": "AMD", "0x10de": "NVIDIA", "0x1af4": "Virtio", "0x15ad": "VMware"}


def _linux_graphics():
    found = []
    for card in sorted(glob.glob("/sys/class/drm/card[0-9]")):
        vendor, device = _read(card + "/device/vendor"), _read(card + "/device/device")
        if not vendor:
            continue
        vram = _read(card + "/device/mem_info_vram_total")
        found.append({"name": _pci_name(vendor, device) or VENDORS.get(vendor, vendor),
                      "memory": int(vram) if vram and vram.isdigit() else None})
    return found


def _pci_name(vendor, device):
    """The name in the list of PCI devices that most Linux systems carry."""
    vendor, device = (vendor or "")[2:].lower(), (device or "")[2:].lower()
    for path in ("/usr/share/hwdata/pci.ids", "/usr/share/misc/pci.ids", "/usr/share/pci.ids"):
        try:
            with open(path, encoding="utf-8", errors="replace") as file:
                maker = None
                for line in file:
                    if not line.startswith("\t"):
                        if maker:
                            return maker
                        if line.startswith(vendor + "  "):
                            maker = line[6:].strip()
                    elif maker and line.startswith("\t" + device + "  "):
                        named = line[7:].strip()
                        return named if "[" not in named else f"{maker.split()[0]} {named[named.find('[') + 1:].rstrip(']')}"
        except OSError:
            continue
    return None


def _linux_screens():
    found = []
    for output in sorted(glob.glob("/sys/class/drm/card*-*")):
        if _read(output + "/status") != "connected":
            continue
        best = (_read(output + "/modes") or "").split("\n")[0]
        width, _, height = best.partition("x")
        screen = {"name": None, "width": int(width) if width.isdigit() else None,
                  "height": int(re.sub(r"\D.*", "", height) or 0) or None, "hz": None, "inches": None}
        try:
            with open(output + "/edid", "rb") as file:
                screen.update(edid(file.read()))
        except OSError:
            pass
        found.append(screen)
    return found


# ---------- the processor in plain words ----------

def processor(name):
    """{tier, year, laptop, windows11} from the processor's name. None where the name doesn't tell."""
    clean = re.sub(r"\((R|TM|tm|r)\)|\bCPU\b|@.*|\bProcessor\b|\d+-Core|with Radeon.*|w/ Radeon.*", " ", name)
    clean = " ".join(clean.split())
    data, found = facts(), {"tier": None, "year": None, "suffix": "", "windows11": None, "brand": None}
    m = re.search(r"Core\s?Ultra\s?(\d)\s+(\d)(\d\d)([A-Z]*)", clean) or re.search(r"Intel Core (\d) (\d)(\d\d)([A-Z]*)",
                                                                                   clean)
    if m:
        found.update(tier=int(m.group(1)), year=data["intel_series"].get(m.group(2)), suffix=m.group(4), brand="intel")
    m = m or re.search(r"Core\s?i([3579])-(\d{3,5})([A-Z]*\d?)", clean)
    if m and found["brand"] is None:
        digits = m.group(2)
        generation = 1 if len(digits) == 3 else int(digits[:2]) if len(digits) == 5 or digits[0] == "1" else int(
            digits[0])
        found.update(tier=int(m.group(1)), year=data["intel_generations"].get(str(generation)), suffix=m.group(3),
                     brand="intel", windows11=generation >= data["windows11"]["intel_core_from"])
    m = None if found["brand"] else re.search(r"Ryzen\s?AI\s?(?:MAX\+?\s?)?(\d)?\s?(?:HX\s?|PRO\s?)*(\d)(\d\d)", clean)
    if m:
        found.update(tier=int(m.group(1) or 9), year=data["amd_ai_series"].get(m.group(2)), brand="amd")
    m = None if found["brand"] else re.search(r"Ryzen\s?(Threadripper\s)?(\d)?\s?(?:PRO\s)?(\d)(\d{3})([A-Z]*\d?)", clean)
    if m:
        tier = 9 if m.group(1) else int(m.group(2) or 5)
        found.update(tier=tier, year=data["amd_series"].get(m.group(3)), suffix=m.group(5), brand="amd",
                     windows11=int(m.group(3)) >= data["windows11"]["amd_ryzen_from"])
    if found["brand"] is None and re.search(r"Celeron|Pentium|Atom|Athlon|\bIntel N\d|\bA\d+-\d|\bE\d-\d|Snapdragon 7c",
                                            clean):
        found["tier"] = 1
    elif found["brand"] is None and re.search(r"Xeon|EPYC|Threadripper", clean):
        found["tier"] = 9
    elif found["brand"] is None and re.search(r"Snapdragon X|Snapdragon\(R\) X", name):
        found.update(tier=7, year=2024)
    rules = data["windows11"]
    for verdict, patterns in ((True, rules["yes"]), (False, rules["no"]), (None, rules["unsure"])):
        if found["windows11"] is None and any(re.search(p, clean) for p in patterns):
            found["windows11"] = verdict
            break
    if re.search("|".join(rules["unsure"][:2]), clean):
        found["windows11"] = None
    s = found["suffix"]
    found["laptop"] = ("light" if re.fullmatch(r"U|P|Y|V|G\d|E|C", s) else "powerful" if re.fullmatch(r"H[SXK]?|HQ|M", s)
                       else "desktop" if s in ("K", "KF", "F", "X", "X3D", "XT", "KS", "G", "GE", "T") else None)
    return found


def dedicated(name):
    return any(re.search(p, name) for p in facts()["dedicated_graphics"])


# ---------- in words ----------

def _when(day, lang):
    """'2026-10-13' -> '13 October 2026', in either language."""
    year, month, date = (int(x) for x in day.split("-"))
    return t(lang, "machine.date", day=date, month=t(lang, f"machine.month.{month}"), year=year)


def tell(data, lang):
    today = datetime.date.fromisoformat(data["today"])
    cpu = processor(data["processor"].get("name") or "")
    memory = data["memory"]
    total = memory["total"] or memory.get("usable") or 0
    graphics = [dict(g, dedicated=dedicated(g["name"])) for g in data["graphics"]]
    system_disk = next((d for d in data["disks"] if d["system"]), None)
    chassis = data["model"].get("chassis")
    kind = "laptop" if chassis in LAPTOPS else "all_in_one" if chassis == 13 else "desktop" if chassis else "computer"
    year = cpu["year"]
    firmware_year = int(data["model"]["firmware_date"][:4]) if data["model"].get("firmware_date") else None

    sheet = [_tell_processor(data["processor"], cpu, lang), _tell_memory(memory, total, lang)]
    if graphics:
        sheet.append({"id": "graphics", "label": t(lang, "machine.graphics"),
                      "value": "; ".join(g["name"] for g in graphics),
                      "detail": " ".join(t(lang, "machine.graphics." + ("dedicated" if g["dedicated"] else "shared"),
                                           name=g["name"], memory=size(g["memory"], lang) if g["memory"] else "?")
                                         for g in graphics)})
    if data["disks"]:
        sheet.append({"id": "disks", "label": t(lang, "machine.disks"),
                      "value": "; ".join(f"{t(lang, 'machine.disk.' + _disk_kind(d))}, {size(d['size'], lang) if d['size'] else '?'}"
                                         for d in data["disks"]),
                      "detail": t(lang, "machine.disks.detail_hdd" if system_disk and system_disk["kind"] == "hdd"
                                  else "machine.disks.detail")})
    if data["screens"]:
        sheet.append({"id": "screens", "label": t(lang, "machine.screens"),
                      "value": "; ".join(_tell_screen(s, lang) for s in data["screens"]),
                      "detail": t(lang, "machine.screens.detail")})
    support = _tell_support(data["os"], today, lang)
    sheet.append({"id": "os", "label": t(lang, "machine.os"), "value": _os_name(data["os"], lang),
                  "detail": _os_detail(data["os"], lang)})
    if year:
        age = max(today.year - year, 0)
        sheet.append({"id": "age", "label": t(lang, "machine.age"),
                      "value": t(lang, "machine.age.value", n=age) if age else t(lang, "machine.age.new"),
                      "detail": t(lang, "machine.age.detail", year=year)})
    elif firmware_year:
        sheet.append({"id": "age", "label": t(lang, "machine.age"),
                      "value": t(lang, "machine.age.at_least", year=firmware_year),
                      "detail": t(lang, "machine.age.firmware")})

    verdict = _verdict(cpu, total, graphics, today, data["processor"].get("cores") or 0)
    model = " ".join(x for x in (data["model"].get("maker"), data["model"].get("product")) if x and
                     not re.search(r"to be filled|system product|default string", x, re.I))
    about = t(lang, f"machine.kind.{kind}" + ("_year" if year else ""), year=year)
    upgrades = _upgrades(data, total, system_disk, cpu, today, lang)
    told = {"headline": t(lang, "machine.verdict." + verdict),
            "subtitle": f"{model}, {about}" if model else about[:1].upper() + about[1:],
            "verdict_detail": t(lang, "machine.verdict.hdd") if system_disk and system_disk["kind"] == "hdd" else "",
            "sheet": sheet, "support": support, "upgrades": upgrades,
            "windows11": _tell_windows11(data, cpu, total, system_disk, lang), "notes": []}
    if data["system"] == "linux" and memory["modules"] is None:
        told["notes"].append(t(lang, "machine.linux_admin"))
    return told


def _one(n):
    return ".one" if n == 1 else ""


def _disk_kind(d):
    return "usb" if d["usb"] else d["kind"] if d["kind"] in ("nvme", "ssd", "hdd") else "unknown"


def _tell_processor(p, cpu, lang):
    tier = {1: "basic", 3: "entry", 5: "mid", 7: "high", 9: "top"}.get(cpu["tier"], "unknown")
    parts = [t(lang, "machine.cores", cores=p.get("cores") or "?", threads=p.get("threads") or "?")]
    parts.append(t(lang, "machine.tier." + tier) + (t(lang, "machine.from_year", year=cpu["year"]) if cpu["year"] else "")
                 + (t(lang, "machine.made_for." + cpu["laptop"]) if cpu["laptop"] else "") + ".")
    return {"id": "processor", "label": t(lang, "machine.processor"), "value": p.get("name") or "?",
            "detail": " ".join(parts)}


def _tell_memory(m, total, lang):
    modules = [x for x in m["modules"] or [] if x["size"]]
    detail = []
    if modules:
        kinds = {x["type"] for x in modules if x["type"]}
        speeds = {x["speed"] for x in modules if x["speed"]}
        detail.append(t(lang, "machine.memory.modules" + _one(len(modules)), n=len(modules),
                        kind=", ".join(sorted(kinds)) or "?", speed=", ".join(f"{s} MT/s" for s in sorted(speeds)) or "?"))
        detail.append(_slots(m, modules, lang))
    elif m["modules"] is None:
        detail.append(t(lang, "machine.memory.unknown_slots"))
    detail.append(t(lang, "machine.memory.now", percent=m.get("used_percent", "?")))
    return {"id": "memory", "label": t(lang, "machine.memory"), "value": size(total, lang) if total else "?",
            "detail": " ".join(d for d in detail if d)}


def _slots(m, modules, lang):
    if all(x["form"] == "soldered" for x in modules):
        return t(lang, "machine.memory.soldered")
    if m["slots"] and m["slots"] > len(m["modules"]) or len(m["modules"]) > len(modules):
        free = max((m["slots"] or 0), len(m["modules"])) - len(modules)
        return t(lang, "machine.memory.free_slots" + _one(free), n=free)
    if m["slots"]:
        return t(lang, "machine.memory.full_slots")
    return ""


def _tell_screen(s, lang):
    parts = []
    if s.get("inches"):
        parts.append(t(lang, "machine.screen.inches", inches=round(s["inches"])))
    if s.get("width"):
        parts.append(f"{s['width']} × {s['height']}")
    if s.get("hz"):
        parts.append(f"{s['hz']} Hz")
    return (s["name"] + ", " if s.get("name") else "") + ", ".join(parts)


EDITIONS = {"Core": "Home", "CoreSingleLanguage": "Home", "CoreN": "Home", "CoreCountrySpecific": "Home",
            "Professional": "Pro", "ProfessionalN": "Pro", "ProfessionalWorkstation": "Pro for Workstations",
            "ProfessionalEducation": "Pro Education", "Education": "Education", "Enterprise": "Enterprise",
            "EnterpriseS": "Enterprise LTSC", "IoTEnterpriseS": "IoT Enterprise LTSC", "IoTEnterprise": "IoT Enterprise"}


def _os_name(o, lang):
    if o.get("family") == "linux":
        return o["name"]
    edition = EDITIONS.get(o.get("edition"), o.get("edition") or "")
    return f"Windows {o['family']} {edition}".strip() + (f" {o['version']}" if o.get("version") else "")


def _os_detail(o, lang):
    if o.get("family") == "linux":
        parts = [t(lang, "machine.os.kernel", kernel=o["kernel"])]
        if o.get("desktop"):
            parts.append(t(lang, "machine.os.desktop", desktop=o["desktop"]))
        return " ".join(parts)
    return t(lang, "machine.os.build", build=f"{o['build']}.{o['update']}" if o.get("update") is not None else o["build"])


def _support_date(o):
    """(date of the end of security updates, expected?) or (None, False) when unknown."""
    data = facts()
    if o.get("family") == "linux":
        entry = next((e for e in data["linux"] if e["id"] == o.get("id") and e["version"] == o.get("version")), None)
        return (entry["end"], False) if entry else (None, False)
    edition = o.get("edition") or ""
    entry = next((e for e in data["windows"] if e["family"] == o["family"] and
                  (e["version"] == o.get("version") or e["build"] == o.get("build"))), None)
    if not entry:
        if o["family"] == 10 and o.get("build", 0) < 19044 and not edition.endswith("S"):
            return data["windows10_old"], False
        return None, False
    if edition.startswith("IoTEnterpriseS"):
        key = "iot"
    elif edition.startswith("EnterpriseS"):
        key = "ltsc"
    elif edition.startswith(("Enterprise", "Education", "IoTEnterprise")):
        key = "business"
    else:
        key = "home"
    return entry.get(key) or entry.get("business"), bool(entry.get("expected"))


def _tell_support(o, today, lang):
    end, expected = _support_date(o)
    name = _os_name(o, lang)
    if not end:
        return {"level": "unknown", "title": t(lang, "machine.support.unknown", name=name),
                "detail": t(lang, "machine.support.unknown.detail" + ("_linux" if o.get("family") == "linux" else ""))}
    days = (datetime.date.fromisoformat(end) - today).days
    when = _when(end, lang)
    if days < 0:
        key = "ended_10" if o.get("family") == 10 else "ended"
        return {"level": "critical", "title": t(lang, "machine.support.ended", name=name, date=when),
                "detail": t(lang, f"machine.support.{key}.detail",
                            paid=_when(facts()["windows10_paid_updates"], lang))}
    level = "warning" if days < 183 else "ok"
    return {"level": level, "title": t(lang, "machine.support." + ("expected" if expected else "until"), name=name,
                                       date=when),
            "detail": t(lang, "machine.support.soon.detail" if level == "warning" else "machine.support.ok.detail"
                        if o.get("family") != "linux" else "machine.support.ok.detail_linux")}


def _verdict(cpu, total, graphics, today, cores):
    score = {1: 0, 3: 1, 5: 2, 7: 3, 9: 3}.get(cpu["tier"], 1)
    if cpu["year"]:
        age = today.year - cpu["year"]
        score -= 2 if age >= 10 else 1 if age >= 7 else 0
    strong = [g for g in graphics if g["dedicated"]]
    if total < 3.5 * GB or score <= 0:
        return "basic"
    if total < 7.5 * GB or score == 1:
        return "office"
    if not strong:
        return "light_games"
    if total >= 31 * GB and score >= 3 and cores >= 8 and any((g["memory"] or 0) >= 8 * GB for g in strong):
        return "heavy"
    return "games"


def _upgrades(data, total, system_disk, cpu, today, lang):
    found = []
    if system_disk and system_disk["kind"] == "hdd":
        found.append({"id": "ssd", "level": "warning", "title": t(lang, "machine.upgrade.ssd"),
                      "detail": t(lang, "machine.upgrade.ssd.detail")})
    m = data["memory"]
    events = m.get("low_memory_events") or 0
    full = (m.get("used_percent") or 0) >= 85
    if total and total < 7.5 * GB or events or full:
        modules = [x for x in m["modules"] or [] if x["size"]]
        how = _slots(m, modules, lang) if modules else ""
        if m.get("max"):
            how += " " + t(lang, "machine.upgrade.memory.max", max=size(m["max"], lang))
        why = (t(lang, "machine.upgrade.memory.events" + _one(events), n=events) if events else
               t(lang, "machine.upgrade.memory.full", percent=m["used_percent"]) if full else
               t(lang, "machine.upgrade.memory.little"))
        found.append({"id": "memory", "level": "warning", "title": t(lang, "machine.upgrade.memory"),
                      "detail": f"{why} {how.strip()}".strip(), "link": "memory"})
    free = data.get("system_disk_free")
    if free is not None and system_disk and system_disk["size"] and (free < 15 * GB or free < system_disk["size"] * .1):
        found.append({"id": "space", "level": "warning", "title": t(lang, "machine.upgrade.space"),
                      "detail": t(lang, "machine.upgrade.space.detail", free=size(free, lang)), "link": "disk"})
    if cpu["year"] and today.year - cpu["year"] >= 9:
        found.append({"id": "old", "level": "unknown", "title": t(lang, "machine.upgrade.old"),
                      "detail": t(lang, "machine.upgrade.old.detail", year=cpu["year"])})
    if not found:
        found.append({"id": "none", "level": "ok", "title": t(lang, "machine.upgrade.none"),
                      "detail": t(lang, "machine.upgrade.none.detail")})
    return found


def _tell_windows11(data, cpu, total, system_disk, lang):
    if data["system"] != "windows":
        return None
    if data["os"].get("family") == 11:
        return {"level": "ok", "title": t(lang, "machine.w11.already"), "detail": t(lang, "machine.w11.already.detail"),
                "checks": []}
    w = data["windows11"] or {}
    p = data["processor"]
    processor_ok = cpu["windows11"] if p.get("bits64") and (p.get("cores") or 2) >= 2 else False
    tpm = None if w.get("tpm") is None else w["tpm"] >= 2
    uefi = w.get("uefi")
    secure = True if uefi and w.get("secure_boot") is not None else False if uefi is False else None
    states = {"processor": processor_ok, "tpm": tpm, "secure_boot": secure, "uefi": uefi,
              "memory": total >= 3.8 * GB if total else None,
              "storage": system_disk["size"] >= 60 * GB if system_disk and system_disk["size"] else None}
    checks = []
    for key in WIN11:
        state = {True: "ok", False: "no", None: "unknown"}[states[key]]
        detail = t(lang, f"machine.w11.{key}.{state}")
        if key == "secure_boot" and state == "ok" and not w.get("secure_boot"):
            detail = t(lang, "machine.w11.secure_boot.off")
        if key == "tpm" and state == "no" and w.get("tpm") == 0 and processor_ok:
            detail = t(lang, "machine.w11.tpm.maybe_off")
        checks.append({"id": key, "state": state, "label": t(lang, "machine.w11." + key), "detail": detail})
    if any(c["state"] == "no" for c in checks):
        level, key = "critical", "no"
    elif any(c["state"] == "unknown" for c in checks):
        level, key = "unknown", "maybe"
    else:
        level, key = "ok", "yes"
    return {"level": level, "title": t(lang, "machine.w11." + key), "detail": t(lang, f"machine.w11.{key}.detail"),
            "checks": checks}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["subtitle"] + (". " + told["verdict_detail"] if told["verdict_detail"] else ""))
    print()
    for row in told["sheet"]:
        print(f"{bold(row['label'])}: {row['value']}")
        if everything:
            paragraph(row["detail"], 4)
    print()
    s = told["support"]
    print(f"{_mark(s['level'])}  {s['title']}")
    paragraph(s["detail"], 4)
    print("\n" + bold(t(lang, "machine.upgrades")))
    for u in told["upgrades"]:
        print(f"{_mark(u['level'])}  {u['title']}")
        paragraph(u["detail"], 4)
    w = told["windows11"]
    if w:
        print(f"\n{_mark(w['level'])}  {bold(w['title'])}")
        paragraph(w["detail"], 4)
        for c in w["checks"]:
            print(f"    {_mark({'ok': 'ok', 'no': 'critical'}.get(c['state'], 'unknown'))}  {c['label']}: {c['detail']}")
    for note in told["notes"]:
        print()
        paragraph(note)


def _mark(level):
    return mark(level) if level in ("ok", "warning", "critical") else " ?"
