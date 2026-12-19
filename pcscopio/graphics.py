"""Graphics: which graphics cards there are, which one each program is set to use, and which programs use them now.

On Windows it asks DirectX for the cards in the order Windows itself picks them (power saving first, or high
performance first), the registry for the drivers and the per-program choices, and the performance counters for the
programs using each card. On Linux it reads /sys. It never changes any setting.
"""
import ctypes
import glob
import ntpath
import os
import re
import shutil
import sys
import threading
import time
import uuid

import psutil

from . import _devices
from ._devices import read
from .catalog import catalog
from .console import bold, paragraph
from .explain import name_of
from .texts import size, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
CACHE = 300  # seconds: graphics cards and their settings hardly ever change
VENDORS = {0x8086: "Intel", 0x10DE: "NVIDIA", 0x1002: "AMD", 0x1022: "AMD", 0x5143: "Qualcomm", 0x1414: "Microsoft"}
CHOICES = r"Software\Microsoft\DirectX\UserGpuPreferences"
DISPLAY = r"SYSTEM\CurrentControlSet\Control\Class" + "\\"
BUSY = 1.0  # % of a card's time: below it a program has the card open but hardly uses it
NOT_PROGRAMS = {0, 4}  # the idle time and the system itself

_cache = {"at": -CACHE, "cards": None}
_lock = threading.Lock()
_counter = {"query": None, "counter": None}


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["cards"] = _windows_cards() if WINDOWS else _linux_cards()
            _cache["at"] = time.monotonic()
        cards = [dict(c) for c in _cache["cards"]]
    data = {"system": "windows" if WINDOWS else "linux", "cards": cards, "choices": [], "measured": False,
            "tools": []}
    if WINDOWS:
        data["choices"] = _choices()
        use = _use()
        data["measured"] = use is not None
        for card in cards:
            card["programs"] = _programs((use or {}).get(card["id"], {})) if use is not None else None
    else:
        data["tools"] = [name for name in ("prime-run", "switcherooctl", "nvidia-smi") if shutil.which(name)]
    return data


def _card(**known):
    card = dict.fromkeys(("id", "name", "vendor", "role", "memory", "driver", "date", "module", "awake",
                          "programs"))
    card.update(known)
    return card


# ---------- Windows ----------

class _Desc(ctypes.Structure):  # DXGI_ADAPTER_DESC1
    _fields_ = [("name", ctypes.c_wchar * 128), ("vendor", ctypes.c_uint), ("device", ctypes.c_uint),
                ("subsystem", ctypes.c_uint), ("revision", ctypes.c_uint), ("dedicated", ctypes.c_size_t),
                ("system", ctypes.c_size_t), ("shared", ctypes.c_size_t), ("luid_low", ctypes.c_ulong),
                ("luid_high", ctypes.c_long), ("flags", ctypes.c_uint)]


def _guid(text):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _call(thing, index, *types):
    """A method of a COM object, by its place in the object's table of methods."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[index])


def _adapters():
    """{preference: [desc]}: the cards in the order Windows picks them for saving power (1) and for speed (2)."""
    try:
        dxgi = ctypes.WinDLL("dxgi")
    except OSError:
        return {}
    factory, newer, found = ctypes.c_void_p(), ctypes.c_void_p(), {}
    if dxgi.CreateDXGIFactory1(_guid("770aae78-f26f-4dba-a829-253c83d1b387"), ctypes.byref(factory)) or not factory:
        return {}
    try:
        # IDXGIFactory6 (Windows 10 1803 and later) knows the order; older ones only list the cards.
        if _call(factory, 0, ctypes.c_void_p, ctypes.c_void_p)(
                factory, _guid("c1b6694f-ff09-44a9-b03c-77900a0a1d17"), ctypes.byref(newer)) or not newer:
            newer = None
        for preference in (1, 2) if newer else (0,):
            found[preference] = []
            for i in range(16):
                adapter = ctypes.c_void_p()
                if newer:
                    failed = _call(newer, 29, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(
                        newer, i, preference, _guid("29038f61-3839-4626-91fd-086879011a05"), ctypes.byref(adapter))
                else:
                    failed = _call(factory, 12, ctypes.c_uint, ctypes.c_void_p)(factory, i, ctypes.byref(adapter))
                if failed or not adapter:
                    break
                desc = _Desc()
                if not _call(adapter, 10, ctypes.c_void_p)(adapter, ctypes.byref(desc)) and not desc.flags & 2:
                    found[preference].append(desc)  # flag 2: drawn by the processor, not a card
                _call(adapter, 2)(adapter)
    finally:
        if newer:
            _call(newer, 2)(newer)
        _call(factory, 2)(factory)
    return found


def _luid(desc):
    return f"0x{desc.luid_high & 0xFFFFFFFF:08X}_0x{desc.luid_low:08X}"


def _windows_cards():
    order = _adapters()
    listed = order.get(2) or order.get(0) or []
    saving, fast = (order.get(1) or [None])[0], (order.get(2) or [None])[0]
    drivers = _drivers()
    cards = []
    for desc in listed:
        role = None
        if len(listed) > 1 and saving and fast and _luid(saving) != _luid(fast):
            role = "dedicated" if _luid(desc) == _luid(fast) else "integrated" if _luid(desc) == _luid(saving) else None
        driver = drivers.get((desc.vendor, desc.device), {})
        memory = driver.get("memory") or desc.dedicated or None
        cards.append(_card(id=_luid(desc), name=desc.name.strip() or driver.get("name") or "",
                           vendor=VENDORS.get(desc.vendor), role=role,
                           memory=memory if role != "integrated" else None,
                           driver=driver.get("version"), date=driver.get("date")))
    return cards


def _drivers():
    """{(vendor, device): {name, version, date, memory}} from the registry key of each card's driver."""
    found = {}
    try:
        api = ctypes.WinDLL("cfgmgr32")
    except OSError:
        return found
    key = _devices._key("a45c254e-df1c-4efd-8020-67d146a850e0", 11)  # DEVPKEY_Device_Driver
    for d in _devices.devices():
        match = re.match(r"PCI\\VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", d["id"], re.I)
        if not d["present"] or not match or (d["cls"] or "").lower() != "display":
            continue
        node, kind, length = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong(512)
        buffer = ctypes.create_string_buffer(512)
        if api.CM_Locate_DevNodeW(ctypes.byref(node), d["id"], 0) or api.CM_Get_DevNode_PropertyW(
                node, ctypes.byref(key), ctypes.byref(kind), buffer, ctypes.byref(length), 0):
            continue
        values, where = {}, _devices._value(kind.value, buffer.raw[:length.value])
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DISPLAY + where) as k:
                for i in range(winreg.QueryInfoKey(k)[1]):
                    name, value, _ = winreg.EnumValue(k, i)
                    values[name] = value
        except (OSError, TypeError):
            pass
        memory = values.get("HardwareInformation.qwMemorySize") or values.get("HardwareInformation.MemorySize")
        if isinstance(memory, bytes):
            memory = int.from_bytes(memory[:8], "little")
        date = values.get("DriverDateData")
        found[(int(match.group(1), 16), int(match.group(2), 16))] = {
            "name": d["name"], "version": values.get("DriverVersion"),
            "date": _devices.when(int.from_bytes(date[:8], "little")) if isinstance(date, bytes) else None,
            "memory": memory if isinstance(memory, int) and memory > 0 else None}
    return found


def _choices():
    """The programs someone chose a card for in Settings, with that choice: 0 Windows decides, 1 saving, 2 speed."""
    found = []
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHOICES)
    except OSError:
        return found
    with key:
        for i in range(winreg.QueryInfoKey(key)[1]):
            name, value, _ = winreg.EnumValue(key, i)
            if not isinstance(value, str) or not ("\\" in name or "!" in name):
                continue  # DirectXUserGlobalSettings and the like are not programs
            fields = dict(part.split("=", 1) for part in value.split(";") if "=" in part)
            preference = fields.get("GpuPreference")
            preference = int(preference) if preference and preference.isdigit() else 0
            found.append(dict(_program(name), path=name, preference=preference if preference in (0, 1, 2) else None))
    found.sort(key=lambda c: (c["description"] or c["executables"][0]).lower())
    return found


def _program(path):
    """What name_of needs to name a program from its path."""
    if "!" in path and "\\" not in path:  # a Store app: Publisher.Name_id!App
        return {"entry": None, "description": path.split("_")[0].split(".")[-1], "executables": [path]}
    from .windows import exe_details
    executable = ntpath.basename(path)  # a Windows path, also when tested elsewhere
    entry = catalog().find(executable)
    description = exe_details(path)[0] if not entry and os.path.isfile(path) else ""
    return {"entry": entry, "description": description, "executables": [executable]}


class _Value(ctypes.Structure):
    _fields_ = [("status", ctypes.c_ulong), ("pad", ctypes.c_ulong), ("value", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("value", _Value)]


INSTANCE = re.compile(r"pid_(\d+)_luid_(0x[0-9A-F]+_0x[0-9A-F]+)_phys_\d+_eng_\d+_engtype_(.*)$", re.I)


def _use():
    """{card: {pid: % of the card}}, since the last look, as Task Manager counts it. None if it can't be measured.
    The counter is asked by its English name, which works on Windows in any language."""
    with _lock:
        try:
            pdh = ctypes.WinDLL("pdh")
            if _counter["query"] is None:
                query, counter = ctypes.c_void_p(), ctypes.c_void_p()
                if pdh.PdhOpenQueryW(None, None, ctypes.byref(query)):
                    return None
                if pdh.PdhAddEnglishCounterW(query, "\\GPU Engine(*)\\Utilization Percentage", None,
                                             ctypes.byref(counter)):
                    pdh.PdhCloseQuery(query)
                    return None
                pdh.PdhCollectQueryData(query)
                _counter.update(query=query, counter=counter)
                time.sleep(0.5)  # a rate needs two moments
            if pdh.PdhCollectQueryData(_counter["query"]):
                return None
            length, count = ctypes.c_ulong(0), ctypes.c_ulong(0)
            pdh.PdhGetFormattedCounterArrayW(_counter["counter"], 0x200 | 0x1000, ctypes.byref(length),
                                             ctypes.byref(count), None)  # double, no limit at 100
            if not length.value:
                return {}
            buffer = ctypes.create_string_buffer(length.value)
            if pdh.PdhGetFormattedCounterArrayW(_counter["counter"], 0x200 | 0x1000, ctypes.byref(length),
                                                ctypes.byref(count), buffer):
                return None
        except (OSError, AttributeError):
            return None
        items = ctypes.cast(buffer, ctypes.POINTER(_Item))
        engines = {}
        for i in range(count.value):
            match = INSTANCE.match(items[i].name or "")
            if not match:
                continue
            key = (match.group(2).upper().replace("0X", "0x"), int(match.group(1)), match.group(3))
            value = items[i].value.value if items[i].value.status in (0, 1) else 0.0
            engines[key] = engines.get(key, 0.0) + max(value, 0.0)
        use = {}
        for (card, pid, _), value in engines.items():
            programs = use.setdefault(card, {})
            programs[pid] = max(programs.get(pid, 0.0), value)  # a program's busiest kind of work, like Task Manager
        return use


def _programs(by_pid):
    """The programs behind the processes, joined by name, the busiest first."""
    found = {}
    for pid, value in by_pid.items():
        if pid in NOT_PROGRAMS:
            continue
        try:
            process = psutil.Process(pid)
            name = process.name()
            path = "" if catalog().find(name) else process.exe()
        except (psutil.Error, OSError):
            continue
        key = name.lower()
        if key not in found:
            found[key] = dict(_program(path) if path else {"entry": catalog().find(name), "description": "",
                                                            "executables": [name]}, use=0.0)
        program = found[key]
        program["use"] = round(max(program["use"], value), 1)
    return sorted(found.values(), key=lambda p: (-p["use"], p["executables"][0].lower()))


# ---------- Linux ----------

def _linux_cards(root="/sys/class/drm"):
    names = _devices.linux_names("pci")
    cards = []
    for folder in sorted(glob.glob(root + "/card*")):
        if not re.match(r"^card\d+$", os.path.basename(folder)):
            continue  # card0-eDP-1 and the like are its screens' connectors
        device = folder + "/device"
        vendor, model = (read(device + "/vendor") or "").lower(), (read(device + "/device") or "").lower()
        if not vendor.startswith("0x"):
            continue
        number = int(vendor, 16)
        module = os.path.basename(os.path.realpath(device + "/driver")) if os.path.exists(device + "/driver") else None
        name = names.get(f"{vendor[2:]}:{model[2:]}") or ""
        maker = names.get(vendor[2:]) or VENDORS.get(number)
        status = read(device + "/power/runtime_status")
        cards.append(_card(id=os.path.basename(folder), name=name, vendor=VENDORS.get(number) or maker, module=module,
                           awake={"active": True, "suspended": False}.get(status), role=read(device + "/boot_vga")))
    first = [c for c in cards if c["role"] == "1"]
    for card in cards:
        # The card the computer starts with is the built-in one on laptops; an NVIDIA card is never built in.
        if len(cards) == 2 and len(first) == 1 and first[0]["vendor"] != "NVIDIA":
            card["role"] = "integrated" if card is first[0] else "dedicated"
        else:
            card["role"] = None
    return cards


# ---------- in words ----------

def tell(data, lang):
    months = t(lang, "graphics.months").split()
    cards = [_tell_card(c, data, lang, months) for c in data["cards"]]
    two = any(c["role"] == "dedicated" for c in data["cards"])
    if not cards:
        headline = t(lang, "graphics.headline_none")
    elif two:
        dedicated = next(c for c in cards if c["role"] == "dedicated")
        busy = [p for p in dedicated["programs"] or [] if p["busy"]]
        if dedicated["programs"] is None:
            headline = t(lang, "graphics.headline_two")
        elif busy:
            headline = t(lang, "graphics.headline_busy", name=busy[0]["name"])
        elif dedicated["programs"]:
            headline = t(lang, "graphics.headline_open", n=len(dedicated["programs"]))
        else:
            headline = t(lang, "graphics.headline_idle")
    elif len(cards) == 1:
        headline = t(lang, "graphics.headline_one", name=cards[0]["name"])
    else:
        headline = t(lang, "graphics.headline_many", n=len(cards))
    names = {0: "auto", 1: "saving", 2: "fast", None: "other"}
    choices = [{"program": name_of(c, lang), "path": c["path"], "preference": names[c["preference"]],
                "choice": t(lang, "graphics.choice." + names[c["preference"]])} for c in data["choices"]]
    notes = []
    system = data["system"]
    if two:
        notes.append(t(lang, "graphics.why"))
        notes.append(t(lang, "graphics.how_" + system))
        if system == "windows":
            notes.append(t(lang, "graphics.vendor_panels"))
        else:
            tools = data["tools"]
            notes.append(t(lang, "graphics.prime_run" if "prime-run" in tools else "graphics.dri_prime"))
            notes.append(t(lang, "graphics.switcheroo"))
    elif cards and system == "windows":
        notes.append(t(lang, "graphics.one_card"))
    if system == "windows" and not data["measured"] and cards:
        notes.append(t(lang, "graphics.not_measured"))
    if system == "linux" and cards:
        notes.append(t(lang, "graphics.linux_programs_nvidia" if "nvidia-smi" in data["tools"]
                       else "graphics.linux_programs"))
    return {"headline": headline, "cards": cards, "two": two, "choices": choices,
            "choices_title": t(lang, "graphics.choices_title") if choices else "", "notes": notes}


def _tell_card(c, data, lang, months):
    facts = []
    if c["vendor"]:
        facts.append([t(lang, "graphics.fact.maker"), c["vendor"]])
    if c["memory"]:
        facts.append([t(lang, "graphics.fact.memory"), size(c["memory"], lang)])
    elif c["role"] == "integrated":
        facts.append([t(lang, "graphics.fact.memory"), t(lang, "graphics.shared_memory")])
    if c["driver"]:
        facts.append([t(lang, "graphics.fact.driver"), c["driver"]])
    if c["date"]:
        day = time.gmtime(c["date"])  # the driver's date is a day, written as midnight in UTC
        facts.append([t(lang, "graphics.fact.date"), f"{day.tm_mday} {months[day.tm_mon - 1]} {day.tm_year}"])
    if c["module"]:
        facts.append([t(lang, "graphics.fact.module"), c["module"]])
    role = c["role"] if c["role"] in ("integrated", "dedicated") else "card"
    programs = None
    if c["programs"] is not None:
        programs = [{"name": name_of(p, lang), "use": p["use"], "busy": p["use"] >= BUSY,
                     "text": t(lang, "graphics.use", n=round(p["use"])) if p["use"] >= BUSY
                     else t(lang, "graphics.open")} for p in c["programs"]
                    if p["use"] >= BUSY or c["role"] == "dedicated"]  # on the others, nearly every window has it open
    if c["awake"] is True:
        state = t(lang, "graphics.awake")
    elif c["awake"] is False:
        state = t(lang, "graphics.asleep")
    elif programs is None:
        state = ""
    elif not programs:
        state = t(lang, "graphics.nobody_" + role)
    else:
        state = ""
    name = c["name"] or (t(lang, "graphics.unnamed_vendor", vendor=c["vendor"]) if c["vendor"]
                         else t(lang, "graphics.unnamed"))
    return {"id": c["id"], "name": name, "role": c["role"], "kind": t(lang, "graphics.role." + role),
            "what": t(lang, "graphics.what." + role), "state": state, "programs": programs, "facts": facts}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for card in told["cards"]:
        print(f"\n  {bold(card['name'])}  ({card['kind']})")
        paragraph(card["what"], 4)
        if card["state"]:
            paragraph(card["state"], 4)
        for p in (card["programs"] or [])[:None if everything else 8]:
            print(f"    - {p['name']}: {p['text']}")
        if everything:
            for label, value in card["facts"]:
                print(f"    {label}: {value}")
    if told["choices"]:
        print("\n" + bold(told["choices_title"]))
        for c in told["choices"]:
            print(f"  {c['program']}: {c['choice']}")
    for note in told["notes"]:
        print()
        paragraph(note)
