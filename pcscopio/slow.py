"""Why is it slow? Watches the computer for a while and points at what was holding it back."""
import ctypes
import mmap
import os
import struct
import time
import uuid

import psutil

from . import windows
from .console import bold, mark, paragraph
from .explain import BACKGROUND, DISK_FREE, UPTIME_DAYS, name_of
from .monitor import LINUX, WINDOWS, Monitor, disks, own_memory
from .texts import duration, number, percent, size, t

SECONDS = 30
EVERY = 1.0
# Busy: (warning, critical) averages over the watch, in %
CPU, DISK, MEMORY = (60, 85), (60, 85), (85, 92)
PAGING = 2 * 2**20        # bytes per second read from the disk because memory was full
HEAVY_IO = 20 * 2**20     # a program moving this much per second is worth a mention on its own
NETWORK = 2 * 2**20
CULPRIT_CPU, CULPRIT_IO = 10, 2**20   # below this a program is not a culprit
SLOWED = {"windows": 70, "linux": 60}  # % of its speed: Windows counts from the base speed, Linux from the top one
HOT = 90                  # °C: worth a word, though not a problem unless the processor slows down
SHOWN = 8
KINDS = {"windows-update": "update", "linux-updates": "update", "snapd": "update", "windows-search": "index",
         "tracker": "index", "defender": "antivirus", "malwarebytes": "antivirus", "avast": "antivirus",
         "onedrive": "sync", "gdrive": "sync", "dropbox": "sync", "steam": "games", "epic": "games",
         "battlenet": "games", "telemetry": "telemetry", "torrent": "torrent"}
# Windows power settings that slow the processor down on purpose
SAVER_PLANS = {"a1841308-3541-4fab-bc81-f71556f20b4a": "saver", "961cc777-2547-4f9d-8174-7d86181b8a7a": "efficiency"}


# ---------- watching ----------

def look(seconds=SECONDS, every=EVERY):
    """Watches for a while. Ctrl+C in the console stops it early and keeps what was seen."""
    counters = _Counters() if WINDOWS else None
    series = {k: [] for k in ("cpu", "memory", "paging", "disk_busy", "disk_read", "disk_write", "net_recv",
                              "net_sent", "speed", "temperature", "limit")}
    groups, busiest, denied, owners = {}, {}, set(), {}
    before = _system(counters)
    processes = _processes(denied)
    start = previous = time.monotonic()
    stopped = False
    try:
        for tick in range(1, round(seconds / every) + 1):
            time.sleep(max(start + tick * every - time.monotonic(), 0))
            now = time.monotonic()
            elapsed, previous = now - previous, now
            after, fresh = _system(counters), _processes(denied)
            for key, value in _rates(before, after, elapsed).items():
                series[key].append(value)
            _add(groups, busiest, owners, processes, fresh, elapsed, tick - 1)
            before, processes = after, fresh
    except KeyboardInterrupt:
        if len(series["cpu"]) < 2:
            raise
        stopped = True
    ticks = len(series["cpu"])
    for g in groups.values():  # programs that appeared halfway were idle before
        for key in ("cpu", "io"):
            g[key] += [0.0] * (ticks - len(g[key]))
    return {
        "system": "windows" if WINDOWS else "linux",
        "seconds": round(time.monotonic() - start), "stopped": stopped, "cores": psutil.cpu_count() or 1,
        "samples": {k: (v if any(x is not None for x in v) else None) for k, v in series.items()},
        "hot": _hot_limit(),
        "groups": _finish(groups, busiest),
        "power": _power(),
        "uptime": time.time() - psutil.boot_time(),
        "disks": disks(),
        "denied": len(denied),
    }


def _system(counters):
    """Whole-computer totals at one moment; rates come from comparing two of them."""
    def net():
        nics = psutil.net_io_counters(pernic=True)
        real = [n for name, n in nics.items() if not name.lower().startswith(("lo", "loopback"))]
        return sum(n.bytes_recv for n in real), sum(n.bytes_sent for n in real)

    def disk_total():
        d = psutil.disk_io_counters(perdisk=True) or {}
        real = {name: v for name, v in d.items() if not name.startswith(("loop", "ram", "zram"))}
        return real

    taken = {"cpu": psutil.cpu_percent(None), "memory": psutil.virtual_memory().percent}
    try:
        taken["disks"] = disk_total()
    except (OSError, RuntimeError):
        taken["disks"] = {}
    try:
        taken["net"] = net()
    except OSError:
        taken["net"] = (0, 0)
    if counters:
        taken.update(counters.read())
    else:
        try:
            swap = psutil.swap_memory()
            taken["swapped"] = swap.sin + swap.sout
        except (OSError, RuntimeError):
            taken["swapped"] = None
        taken["speed"] = _linux_speed()
        taken["temperature"], taken["limit"] = _linux_temperature(), None
    return taken


def _rates(before, after, elapsed):
    def per_second(a, b):
        return max(b - a, 0) / elapsed

    disks_before, disks_after = before["disks"], after["disks"]
    shared = [d for d in disks_after if d in disks_before]
    read = sum(per_second(disks_before[d].read_bytes, disks_after[d].read_bytes) for d in shared)
    write = sum(per_second(disks_before[d].write_bytes, disks_after[d].write_bytes) for d in shared)
    if "disk_busy" in after:
        busy = after["disk_busy"]
    elif shared and hasattr(disks_after[shared[0]], "busy_time"):
        busy = max(per_second(disks_before[d].busy_time, disks_after[d].busy_time) / 10 for d in shared)
    else:
        busy = None
    if "paging" in after:
        paging = after["paging"]
    elif after["swapped"] is not None and before["swapped"] is not None:
        paging = per_second(before["swapped"], after["swapped"])
    else:
        paging = None
    return {"cpu": after["cpu"], "memory": after["memory"], "paging": paging,
            "disk_busy": None if busy is None else min(busy, 100.0), "disk_read": read, "disk_write": write,
            "net_recv": per_second(before["net"][0], after["net"][0]),
            "net_sent": per_second(before["net"][1], after["net"][1]),
            "speed": after["speed"], "temperature": after["temperature"], "limit": after["limit"]}


def _processes(denied):
    """{(pid, name): (parent, processor seconds, bytes read and written, memory)}"""
    if WINDOWS:
        found = _windows_processes()
        if found:
            return found
    found = {}
    for p in psutil.process_iter(["name", "ppid", "cpu_times", "io_counters", "memory_info"]):
        info = p.info
        if not info["name"] or info["cpu_times"] is None or p.pid == 0:
            continue
        io = info["io_counters"]
        if io is None:
            denied.add(p.pid)
        memory = own_memory(info["name"], info["memory_info"]) if info["memory_info"] else 0
        found[(p.pid, info["name"])] = (info["ppid"], info["cpu_times"].user + info["cpu_times"].system,
                                        io.read_bytes + io.write_bytes if io else 0, memory)
    return found


def _windows_processes():
    """Every process in one call to Windows, which is far cheaper than asking about each one."""
    if struct.calcsize("P") != 8:
        return {}  # the positions below are those of 64-bit Windows
    size_, code = ctypes.c_ulong(2**20), 0xC0000004
    while code == 0xC0000004:  # not enough room: new processes may have appeared meanwhile
        size_.value += 2**16
        data = ctypes.create_string_buffer(size_.value)
        code = ctypes.windll.ntdll.NtQuerySystemInformation(5, data, size_.value, ctypes.byref(size_)) & 0xFFFFFFFF
    raw, base, at, found = data.raw, ctypes.addressof(data), 0, {}
    while not code:
        # The positions are those of SYSTEM_PROCESS_INFORMATION in 64-bit Windows.
        step, _, private = struct.unpack_from("<IIq", raw, at)
        user, kernel = struct.unpack_from("<qq", raw, at + 0x28)
        length, pointer = struct.unpack_from("<H6xQ", raw, at + 0x38)
        pid, parent = struct.unpack_from("<QQ", raw, at + 0x50)
        reads, writes = struct.unpack_from("<qq", raw, at + 0xE8)
        name = raw[pointer - base:pointer - base + length].decode("utf-16-le", "replace") if pointer else ""
        if pid:
            found[(pid, name)] = (parent, (user + kernel) / 1e7, reads + writes, private)
        if not step:
            break
        at += step
    return found


def _add(groups, busiest, owners, before, after, elapsed, tick):
    cores = psutil.cpu_count() or 1
    me = os.getpid()  # PCscopio itself is not what makes the computer slow
    for key, (parent, cpu, io, memory) in after.items():
        old = before.get(key)
        pid, name = key
        if old is None or pid == me:
            continue
        if key not in owners:
            owners[key] = Monitor._owner({"pid": pid, "parent": parent, "name": name})
        owner, entry = owners[key]
        g = groups.setdefault(owner, {"id": owner, "entry": entry, "executables": set(), "pids": set(),
                                      "cpu": [], "io": [], "memory": 0})
        if len(g["cpu"]) <= tick:
            g["cpu"] += [0.0] * (tick + 1 - len(g["cpu"]))
            g["io"] += [0.0] * (tick + 1 - len(g["io"]))
            g["memory"] = 0
        g["executables"].add(name)
        g["pids"].add(pid)
        used = max(cpu - old[1], 0) / elapsed / cores * 100
        g["cpu"][tick] += used
        g["io"][tick] += max(io - old[2], 0) / elapsed
        g["memory"] += memory
        busiest[pid] = busiest.get(pid, 0) + used


def _finish(groups, busiest):
    """Keeps the programs that did something, plus the biggest ones, with their names."""
    active = [g for g in groups.values() if max(g["cpu"], default=0) >= .5 or max(g["io"], default=0) >= 2**16]
    biggest = sorted(groups.values(), key=lambda g: -g["memory"])[:SHOWN]
    kept = {g["id"]: g for g in active + biggest}.values()
    services = windows.services() if WINDOWS and any(g["id"] == "svchost" for g in kept) else {}
    result = []
    for g in kept:
        busy = max(g["pids"], key=lambda p: busiest.get(p, 0))
        description = ""
        if not g["entry"] and WINDOWS:
            try:
                description = windows.exe_details(psutil.Process(busy).exe())[0]
            except (psutil.Error, OSError):
                pass
        result.append({"id": g["id"], "entry": g["entry"], "description": description,
                       "executables": sorted(g["executables"]), "memory": g["memory"],
                       "cpu": [round(x, 2) for x in g["cpu"]], "io": [round(x) for x in g["io"]],
                       "services": sorted(services.get(busy, []))})
    return result


class _Counters:
    """Windows performance counters, asked for by their English names so that any language works."""
    NAMES = {"paging": r"\Memory\Pages Input/sec", "disk": r"\PhysicalDisk(*)\% Idle Time",
             "speed": r"\Processor Information(_Total)\% Processor Performance",
             "temperature": r"\Thermal Zone Information(*)\Temperature",
             "limit": r"\Thermal Zone Information(*)\% Passive Limit"}

    class _Value(ctypes.Structure):
        _fields_ = [("status", ctypes.c_ulong), ("value", ctypes.c_double)]

    class _Item(ctypes.Structure):
        _fields_ = [("name", ctypes.c_wchar_p), ("value", ctypes.c_byte * 16)]

    def __init__(self):
        self.query, self.counters = ctypes.c_void_p(), {}
        try:
            self.pdh = ctypes.windll.pdh
            if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)):
                return
            for key, name in self.NAMES.items():
                counter = ctypes.c_void_p()
                if not self.pdh.PdhAddEnglishCounterW(self.query, name, None, ctypes.byref(counter)):
                    self.counters[key] = counter
            self.pdh.PdhCollectQueryData(self.query)  # rates need two readings: this is the first
        except (OSError, AttributeError):
            self.counters = {}

    def _values(self, key):
        counter = self.counters.get(key)
        if counter is None:
            return {}
        size_, count = ctypes.c_ulong(0), ctypes.c_ulong(0)
        flags = 0x200 | 0x8000  # a double, and allowed above 100
        self.pdh.PdhGetFormattedCounterArrayW(counter, flags, ctypes.byref(size_), ctypes.byref(count), None)
        if not size_.value:
            return {}
        buffer = ctypes.create_string_buffer(size_.value)
        if self.pdh.PdhGetFormattedCounterArrayW(counter, flags, ctypes.byref(size_), ctypes.byref(count), buffer):
            return {}
        items = ctypes.cast(buffer, ctypes.POINTER(self._Item))
        result = {}
        for i in range(count.value):
            status, value = struct.unpack_from("<I4xd", bytes(items[i].value))
            if status in (0, 1):  # valid, or valid but new
                result[items[i].name or ""] = value
        return result

    def read(self):
        if self.counters:
            self.pdh.PdhCollectQueryData(self.query)
        paging = self._values("paging")
        idle = [v for name, v in self._values("disk").items() if name != "_Total"]
        speed = self._values("speed").get("_Total")
        temperatures = [v - 273.15 for v in self._values("temperature").values() if v > 0]
        limits = list(self._values("limit").values())
        return {"paging": sum(paging.values()) * mmap.PAGESIZE if paging else None,
                "disk_busy": max(min(max(100 - v, 0), 100) for v in idle) if idle else None,
                "speed": speed, "temperature": max(temperatures) if temperatures else None,
                "limit": min(limits) if limits else None}


def _linux_speed():
    try:
        freq = psutil.cpu_freq()
    except (OSError, RuntimeError, NotImplementedError, AttributeError):
        return None
    return freq.current * 100 / freq.max if freq and freq.max else None


def _linux_sensors():
    try:
        sensors = psutil.sensors_temperatures() if hasattr(psutil, "sensors_temperatures") else {}
    except (OSError, RuntimeError):
        return []
    return [s for group in sensors.values() for s in group if s.current and 0 < s.current < 150]


def _linux_temperature():
    readings = _linux_sensors()
    return max(s.current for s in readings) if readings else None


def _hot_limit():
    """The temperature the hottest sensor calls high, if it says."""
    readings = _linux_sensors() if LINUX else []
    if not readings:
        return None
    hottest = max(readings, key=lambda s: s.current)
    return hottest.high or (hottest.critical - 10 if hottest.critical else None)


def _power():
    result = {"plugged": None, "battery_saver": None, "plan": None}
    if WINDOWS:
        class Status(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                        ("saver", ctypes.c_ubyte), ("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]
        status = Status()
        try:
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
                has_battery = status.flag not in (128, 255)
                result["plugged"] = None if not has_battery or status.ac == 255 else status.ac == 1
                result["battery_saver"] = bool(status.saver & 1)
            result["plan"] = _windows_plan()
        except (OSError, AttributeError):
            pass
    else:
        try:
            battery = psutil.sensors_battery()
            result["plugged"] = battery.power_plugged if battery else None
        except (OSError, RuntimeError, AttributeError):
            pass
        try:
            with open("/sys/firmware/acpi/platform_profile", encoding="ascii") as file:
                result["plan"] = "saver" if file.read().strip() in ("low-power", "quiet") else None
        except OSError:
            pass
    return result


def _windows_plan():
    powrprof = ctypes.windll.powrprof
    found = []
    scheme = ctypes.POINTER(ctypes.c_byte * 16)()
    if not powrprof.PowerGetActiveScheme(None, ctypes.byref(scheme)):
        found.append(str(uuid.UUID(bytes_le=bytes(scheme.contents))))
        ctypes.windll.kernel32.LocalFree(scheme)
    overlay = (ctypes.c_byte * 16)()
    # The power mode of Windows 10 and 11 (the slider), laid over the plan.
    if hasattr(powrprof, "PowerGetEffectiveOverlayScheme") and not powrprof.PowerGetEffectiveOverlayScheme(
            ctypes.byref(overlay)):
        found.append(str(uuid.UUID(bytes_le=bytes(overlay))))
    return next((SAVER_PLANS[g] for g in found if g in SAVER_PLANS), None)


# ---------- in words ----------

def _average(values):
    values = [v for v in values or [] if v is not None]
    return sum(values) / len(values) if values else None


def _share(values, limit):
    """How many of the samples were at or above a limit."""
    values = [v for v in values or [] if v is not None]
    return sum(v >= limit for v in values) / len(values) if values else 0


def _level(average, often, limits):
    if average >= limits[1] or often >= .6:
        return "critical"
    return "warning" if average >= limits[0] or often >= .34 else "ok"


def tell(data, lang):
    s, seconds = data["samples"], data["seconds"]
    system = "Windows" if data["system"] == "windows" else "Linux"
    groups = sorted((dict(g, name=name_of(g, lang), cpu_average=_average(g["cpu"]) or 0,
                          io_average=_average(g["io"]) or 0) for g in data["groups"]), key=lambda g: -g["cpu_average"])
    findings = []

    def who(g, text):
        kind = KINDS.get(g["id"])
        parts = [text]
        if kind:
            parts.append(t(lang, f"slow.known.{kind}"))
        if g["services"]:
            parts.append(t(lang, "slow.services", services=", ".join(g["services"][:3])))
        if not g["entry"]:
            parts.append(t(lang, "slow.unknown"))
        return {"program": g["id"], "name": g["name"], "text": " ".join(parts),
                "tip": t(lang, f"slow.known.{kind}.tip") if kind else ""}

    def find(level, key, view="", culprits=(), lane="", **values):
        findings.append({"level": level, "id": key, "title": t(lang, f"slow.{key}", **values),
                         "detail": t(lang, f"slow.{key}.detail", **values), "tip": t(lang, f"slow.{key}.tip", **values),
                         "who": list(culprits), "view": view, "lane": lane})

    # the processor
    cpu, cpu_often = _average(s["cpu"]) or 0, _share(s["cpu"], CPU[1])
    level = _level(cpu, cpu_often, CPU)
    eaters = [g for g in groups if g["cpu_average"] >= CULPRIT_CPU][:3]
    if level != "ok" or eaters and eaters[0]["cpu_average"] >= 40:
        find(level if level != "ok" else "warning", "cpu_" + ("critical" if level == "critical" else "warning"),
             lane="cpu", average=percent(cpu, lang), often=_times(cpu_often, seconds, lang),
             culprits=[who(g, t(lang, "slow.uses_cpu", name=g["name"], amount=percent(g["cpu_average"], lang)))
                       for g in eaters])

    # the disk
    busy = s["disk_busy"]
    disk = _average(busy)
    movers = sorted((g for g in groups if g["io_average"] >= CULPRIT_IO), key=lambda g: -g["io_average"])[:3]
    level = _level(disk, _share(busy, 90), DISK) if disk is not None else "ok"
    if level != "ok" or movers and movers[0]["io_average"] >= HEAVY_IO:
        key = "disk_" + ("critical" if level == "critical" else "warning") if level != "ok" else "data"
        find(level if level != "ok" else "warning", key, lane="disk",
             average=percent(disk or 0, lang), often=_times(_share(busy, 90), seconds, lang),
             culprits=[who(g, t(lang, "slow.moves", name=g["name"], amount=size(g["io_average"], lang)))
                       for g in movers])

    # the memory
    memory, paging = _average(s["memory"]) or 0, _average(s["paging"])
    hungry = [g for g in sorted(groups, key=lambda g: -g["memory"])
              if g["id"] != "memcompression" and not (g["entry"] and g["entry"]["category"] in BACKGROUND)][:1]
    culprits = [who(g, t(lang, "slow.takes", name=g["name"], amount=size(g["memory"], lang))) for g in hungry]
    swapping = paging is not None and paging >= PAGING
    if memory >= MEMORY[1] and swapping or memory >= MEMORY[0] and paging is not None and paging >= 2 * PAGING:
        find("critical" if memory >= MEMORY[1] else "warning", "swapping", "memory", culprits, "memory",
             system=system, amount=size(paging, lang), average=percent(memory, lang))
    elif memory >= MEMORY[1]:
        find("warning", "memory_full", "memory", culprits, "memory", average=percent(memory, lang))

    # the speed of the processor
    busy_speed = [v for v, c in zip(s["speed"] or [], s["cpu"] or []) if v is not None and c >= 30]
    speed = _average(busy_speed) if len(busy_speed) >= 3 else None
    temperature, limit = _peak(s["temperature"]), _least(s["limit"])
    # Laptops run very warm under load on purpose: it only matters when the processor slows down for it.
    over = bool(data["hot"]) and temperature is not None and temperature >= data["hot"]
    hot = limit is not None and limit < 100 or over
    power = data["power"]
    saving = power["battery_saver"] or power["plan"] in ("saver", "efficiency") or power["plugged"] is False
    if speed is not None and speed <= SLOWED[data["system"]]:
        why = "hot" if hot else "saving" if saving else "unknown"
        find("warning", "slowed_" + why, culprits=(), lane="cpu", speed=percent(speed, lang))
    elif hot and temperature is not None:
        find("warning", "hot", temperature=_degrees(temperature, lang))

    findings.sort(key=lambda f: f["level"] != "critical")
    if findings:
        top = findings[0]
        level = top["level"]
        kind = top["id"].split("_")[0]
        headline = t(lang, f"slow.headline.{kind}", name=top["who"][0]["name"]) \
            if top["who"] and kind in ("cpu", "disk", "data") else top["title"]
    else:
        level, headline = "ok", t(lang, "slow.headline_none", seconds=seconds)

    summary = t(lang, "slow.summary_busy" if disk is not None else "slow.summary_moved", seconds=seconds,
                cpu=percent(cpu, lang), memory=percent(memory, lang), disk=percent(disk or 0, lang),
                rate=size(_average(_sums(s["disk_read"], s["disk_write"])) or 0, lang))
    if data["stopped"]:
        summary = t(lang, "slow.stopped", seconds=seconds) + " " + summary
    return {
        "level": level, "headline": headline, "summary": summary, "findings": findings,
        "timeline": _timeline(data, findings, groups, lang),
        "busiest": [{"program": g["id"], "name": g["name"], "known": bool(g["entry"]),
                     "cpu_text": percent(g["cpu_average"], lang, int(g["cpu_average"] < 10)),
                     "io_text": t(lang, "slow.per_second", amount=size(g["io_average"], lang)),
                     "memory_text": size(g["memory"], lang)}
                    for g in sorted(groups, key=lambda g: -(g["cpu_average"] + g["io_average"] / 2**20))
                    if g["cpu_average"] >= .1 or g["io_average"] >= 2**10],
        "hints": _hints(data, findings, lang),
        "notes": _notes(data, lang),
    }


def _times(share, seconds, lang):
    return number(round(share * seconds), lang)


def _sums(a, b):
    return [x + y for x, y in zip(a or [], b or [])]


def _peak(values):
    values = [v for v in values or [] if v is not None]
    return max(values) if values else None


def _least(values):
    values = [v for v in values or [] if v is not None]
    return min(values) if values else None


def _degrees(value, lang):
    return number(value, lang) + " °C"


def _timeline(data, findings, groups, lang):
    s = data["samples"]
    lanes = []

    def lane(key, values, text, culprit=None):
        lanes.append({"id": key, "name": t(lang, f"slow.lane.{key}"), "text": text, "culprit": culprit,
                      "values": [round(min(max(v or 0, 0), 100)) for v in values]})

    def culprit_of(key):
        f = next((f for f in findings if f["lane"] == key and f["who"]), None)
        return f and next((g for g in groups if g["id"] == f["who"][0]["program"]), None)

    cpu = s["cpu"] or []
    g = culprit_of("cpu")
    lane("cpu", cpu, _range(cpu, lambda v: percent(v, lang)),
         g and {"name": g["name"], "values": [round(min(v, 100)) for v in g["cpu"]]})
    moved = _sums(s["disk_read"], s["disk_write"])
    g = culprit_of("disk")
    if s["disk_busy"]:
        total = [max(m, 1) for m in moved]
        share = g and [round(min(io / m * (b or 0), b or 0)) for io, m, b in zip(g["io"], total, s["disk_busy"])]
        lane("disk", s["disk_busy"], _range(s["disk_busy"], lambda v: percent(v, lang)),
             g and {"name": g["name"], "values": share})
    elif moved:
        top = max(max(moved), 1)
        lane("disk", [m * 100 / top for m in moved], _range(moved, lambda v: t(lang, "slow.per_second",
                                                                                amount=size(v, lang))),
             g and {"name": g["name"], "values": [round(min(io * 100 / top, 100)) for io in g["io"]]})
    memory = s["memory"] or []
    lane("memory", memory, _range(memory, lambda v: percent(v, lang)))
    return {"seconds": data["seconds"], "lanes": lanes}


def _range(values, say):
    values = [v for v in values if v is not None]
    if not values:
        return ""
    return say(sum(values) / len(values)) + " · " + say(max(values))


def _hints(data, findings, lang):
    hints = []

    def hint(key, view="", **values):
        hints.append({"id": key, "title": t(lang, f"slow.hint.{key}", **values),
                      "detail": t(lang, f"slow.hint.{key}.detail", **values), "view": view})

    system = data["system"]
    temperature = _peak(data["samples"]["temperature"])
    if temperature is not None and temperature >= HOT and not any(f["id"] in ("hot", "slowed_hot") for f in findings):
        hint("warm", temperature=_degrees(temperature, lang))
    if data["uptime"] > UPTIME_DAYS * 86400:
        hint("restart_" + system, time=duration(data["uptime"], lang))
    for d in data["disks"]:
        if d["total"] and d["free"] * 100 / d["total"] < DISK_FREE[0]:
            hint("disk_full", "disk", disk=d["name"], free=size(d["free"], lang))
    power = data["power"]
    if power["battery_saver"]:
        hint("battery_saver")
    elif power["plan"]:
        hint("power_" + system)
    if power["plugged"] is False and not power["battery_saver"]:
        hint("battery")
    s = data["samples"]
    down, up = _average(s["net_recv"]) or 0, _average(s["net_sent"]) or 0
    if down >= NETWORK or up >= NETWORK / 2:
        hint("network", "network", down=size(down, lang), up=size(up, lang))
    if not findings:
        hint("try_again")
        hint("startup", "startup")
    return hints


def _notes(data, lang):
    s, notes = data["samples"], []
    if s["temperature"] is None:
        notes.append(t(lang, "slow.note.no_temperature_" + data["system"]))
    elif data["system"] == "windows":
        notes.append(t(lang, "slow.note.sensor"))
    if s["disk_busy"] is None:
        notes.append(t(lang, "slow.note.no_disk"))
    if data["system"] == "windows":
        notes.append(t(lang, "slow.note.io_windows"))
    if data["denied"]:
        notes.append(t(lang, "slow.note.denied", n=data["denied"]))
    return notes


# ---------- console ----------

BARS = " ▁▂▃▄▅▆▇█"


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for f in told["findings"]:
        print(f"\n{mark(f['level'])}  {bold(f['title'])}")
        paragraph(f["detail"], 4)
        for w in f["who"]:
            paragraph("- " + w["text"], 4)
        tips = [w["tip"] for w in f["who"] if w["tip"]][:1] or [f["tip"]]
        paragraph("> " + tips[0], 4)
    print()
    for lane in told["timeline"]["lanes"]:
        line = "".join(BARS[min(v * (len(BARS) - 1) // 100 + (v > 0), len(BARS) - 1)] for v in lane["values"])
        print(f"{lane['name']:<12} {line}  {lane['text']}")
    rows = told["busiest"] if everything else told["busiest"][:SHOWN]
    if rows:
        print("\n" + bold(t(lang, "slow.busiest")))
        print(f"{t(lang, 'slow.column.cpu'):>9}  {t(lang, 'slow.column.io'):>12}  {t(lang, 'slow.column.memory'):>9}")
        for r in rows:
            print(f"{r['cpu_text']:>9}  {r['io_text']:>12}  {r['memory_text']:>9}  {r['name']}")
    for h in told["hints"]:
        print(f"\n{bold(h['title'])}")
        paragraph(h["detail"], 2)
    for n in told["notes"]:
        print()
        paragraph(n)
