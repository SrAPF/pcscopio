"""What fills the physical memory, split into pieces that add up to the whole."""
import ctypes
import glob

import psutil

from .console import bold, mark, paragraph
from .explain import BACKGROUND, MEMORY, name_of
from .monitor import WINDOWS, Monitor
from .texts import percent, size, t

SQUARES = 384   # the page draws 8 chips of 48
BIGGEST = 5     # programs with a piece of their own
SWAP_IDLE, SWAP_HEAVY = 0.05, 0.25  # page file in use, compared with the physical memory


def look(monitor=None):
    groups = (monitor or Monitor()).programs()["groups"]
    memory = psutil.virtual_memory()
    details = _windows() if WINDOWS else _linux()
    try:
        swap = psutil.swap_memory()
        swap = {"total": swap.total, "used": swap.used}
    except (RuntimeError, OSError, psutil.Error):
        swap = None  # Windows with its performance counters turned off
    fields = ("id", "entry", "description", "executables", "memory")
    return {
        "system": "windows" if WINDOWS else "linux",
        "total": memory.total, "available": memory.available, "percent": memory.percent,
        "free": details["free"],              # None if it can't be told apart from the cache
        "kernel": details["kernel"],
        "compressed": details["compressed"],  # on Windows it is a process, so it arrives in the groups
        "reserved": max(details["installed"] - memory.total, 0),
        "swap": swap,
        "groups": [{f: g[f] for f in fields} for g in groups.values()],
    }


def _windows():
    class Performance(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong)] + [(name, ctypes.c_size_t) for name in (
            "commit", "commit_limit", "commit_peak", "total", "available", "cache", "kernel", "paged", "nonpaged",
            "page")] + [(name, ctypes.c_ulong) for name in ("handles", "processes", "threads")]

    info = Performance()
    info.cb = ctypes.sizeof(info)
    known = ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.cb)
    # Class 80 is the list of pages by state; the first two numbers are the pages with nothing in them.
    pages = (ctypes.c_size_t * 22)()
    failed = ctypes.windll.ntdll.NtQuerySystemInformation(80, pages, ctypes.sizeof(pages), None)
    installed = ctypes.c_ulonglong()  # in KB; stays at 0 if the computer doesn't say
    ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(installed))
    return {"free": None if failed or not known else (pages[0] + pages[1]) * info.page,
            "kernel": info.kernel * info.page, "compressed": 0, "installed": installed.value * 1024}


def _linux(meminfo="/proc/meminfo"):
    values = {}
    try:
        with open(meminfo, encoding="ascii") as file:
            for line in file:
                name, _, rest = line.partition(":")
                values[name] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    compressed = values.get("Zswap", 0)
    for file in glob.glob("/sys/block/zram*/mm_stat"):
        try:
            with open(file, encoding="ascii") as stat:
                compressed += int(stat.read().split()[2])
        except (OSError, ValueError, IndexError):
            continue
    return {"free": values.get("MemFree"), "compressed": compressed, "installed": 0,
            "kernel": sum(values.get(name, 0) for name in ("SUnreclaim", "KernelStack", "PageTables", "Percpu"))}


# ---------- in words ----------

def tell(data, lang):
    total, available, system = data["total"], data["available"], data["system"]
    compressed = data["compressed"] + sum(g["memory"] for g in data["groups"] if g["id"] == "memcompression")
    groups = sorted((g for g in data["groups"] if g["id"] != "memcompression"), key=lambda g: -g["memory"])
    background = [g for g in groups if g["entry"] and g["entry"]["category"] in BACKGROUND]
    yours = [g for g in groups if not (g["entry"] and g["entry"]["category"] in BACKGROUND)]

    pieces = []

    def add(key, amount):
        pieces.append({"id": key, "color": key, "bytes": amount, "name": t(lang, f"memory.{key}"),
                       "what": t(lang, f"memory.{key}.what"), "verdict": t(lang, f"memory.{key}.verdict"),
                       "program": ""})

    for i, g in enumerate(yours[:BIGGEST]):
        entry = g["entry"]
        pieces.append({"id": "/" + g["id"], "color": f"program{i}", "bytes": g["memory"], "name": name_of(g, lang),
                       "what": entry["what"][lang] if entry else t(lang, "program.unknown"),
                       "verdict": t(lang, f"memory.{'program' if entry else 'unknown'}.verdict"),
                       "program": g["id"]})
    add("others", sum(g["memory"] for g in yours[BIGGEST:]))
    add("background", sum(g["memory"] for g in background))
    in_use = total - available
    rest = in_use - compressed - sum(p["bytes"] for p in pieces)
    # Programs keep moving while they are measured, so their sum can come out slightly above what is in use.
    for p in reversed(pieces):
        cut = min(max(-rest, 0), p["bytes"])
        p["bytes"] -= cut
        rest += cut
    programs = sum(p["bytes"] for p in pieces if p["id"] != "background") * 100 / total
    kernel = min(data["kernel"], max(rest, 0))
    add("kernel", kernel)
    add("shared", max(rest, 0) - kernel)
    add("compressed", min(compressed, in_use))
    if data["free"] is None:
        add("available", available)
    else:
        free = min(data["free"], available)
        add("cache", available - free)
        add("free", free)

    for p, squares in zip(pieces, _squares([p["bytes"] for p in pieces])):
        part = p["bytes"] * 100 / total
        p.update(squares=squares, size_text=size(p["bytes"], lang), percent_text=percent(part, lang, int(part < 1)))
    level = "critical" if data["percent"] >= MEMORY[1] else "warning" if data["percent"] >= MEMORY[0] else "ok"
    notes = [t(lang, "memory.in_use", used=size(in_use, lang), total=size(total, lang))]
    if data["reserved"] >= 2**26:
        notes.append(t(lang, "memory.reserved", installed=size(total + data["reserved"], lang),
                       reserved=size(data["reserved"], lang)))
    return {
        "level": level,
        "headline": t(lang, "memory.headline_" + level, programs=percent(programs, lang, int(programs < 1)),
                      available=percent(available * 100 / total, lang), used=percent(in_use * 100 / total, lang)),
        "note": " ".join(notes),
        "square": t(lang, "memory.square", size=size(total / SQUARES, lang)),
        "pieces": [p for p in pieces if p["bytes"] >= 2**20],
        "swap": _swap(data["swap"], total, data["percent"], system, lang),
        "questions": [{"title": t(lang, f"memory.{q}"), "text": t(lang, f"memory.{q}.answer")}
                      for q in ("why_not_free", "or_disk", "adds_up")],
    }


def _squares(amounts):
    """Shares the squares out so that they add up exactly: what is left over goes to the largest remainders."""
    whole = sum(amounts) or 1
    exact = [a * SQUARES / whole for a in amounts]
    result = [int(e) for e in exact]
    order = sorted(range(len(exact)), key=lambda i: result[i] - exact[i])
    for i in order[:SQUARES - sum(result)]:
        result[i] += 1
    return result


def _swap(swap, total, used_percent, system, lang):
    if swap is None:
        return None
    level = "ok"
    if not swap["total"]:
        key = "none"
    elif swap["used"] < total * SWAP_IDLE:
        key = "idle"
    elif swap["used"] >= total * SWAP_HEAVY and used_percent >= MEMORY[0]:
        key, level = "heavy", "warning"
    else:
        key = "some"
    name = t(lang, "memory.swap_" + system)
    return {"level": level, "title": t(lang, "memory.swap_" + key, name=name),
            "detail": t(lang, f"memory.swap_{key}.detail", used=size(swap["used"], lang)),
            "what": t(lang, "memory.swap_what", name=name)}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["note"])
    print()
    for p in told["pieces"]:
        bar = "#" * max(round(p["squares"] * 40 / SQUARES), 1)
        print(f"{p['size_text']:>8}  {p['percent_text']:>5}  {bold(p['name'])}  {bar}")
        paragraph(p["what"], 17)
        paragraph(t(lang, "memory.verdict") + " " + p["verdict"], 17)
    if told["swap"]:
        print(f"\n{mark(told['swap']['level'])}  {told['swap']['title']}")
        paragraph(told["swap"]["detail"] + " " + told["swap"]["what"], 4)
    for q in told["questions"]:
        print("\n" + bold(q["title"]))
        paragraph(q["text"])
