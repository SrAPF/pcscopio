"""Devices with problems: what Device Manager marks with a warning, explained. On Linux, devices without a driver."""
import functools
import glob
import json
import os
import re

from . import _devices
from ._devices import WINDOWS, read
from .console import bold, mark, paragraph
from .texts import DATA, t

# PCI parts that usually need no driver of their own: bridges, system peripherals and processors.
QUIET = ("0x06", "0x0880", "0x0b")
FIRMWARE = re.compile(r"firmware.*(fail|error|not found)|direct firmware load .* failed", re.I)


@functools.lru_cache(None)
def codes():
    return json.loads((DATA / "problems.json").read_text("utf-8"))["codes"]


def look():
    return _windows() if WINDOWS else _linux()


def _windows():
    found = []
    for d in _devices.devices():
        if not d["present"] or not d["problem"] or d["problem"] == _devices.NOT_THERE:
            continue
        found.append({"id": d["id"], "name": d["name"] or d["told"] or "", "code": d["problem"],
                      "cls": d["cls"] or "", "hardware": (d["hardware"] or [d["id"]])[0], "bus": ""})
    return {"system": "windows", "devices": found, "firmware": [], "log": None}


def _linux(pci="/sys/bus/pci/devices", usb="/sys/bus/usb/devices", log="/dev/kmsg"):
    found = []
    names = _devices.linux_names("pci")
    for folder in sorted(glob.glob(pci + "/*")):
        kind = read(folder + "/class") or ""
        if os.path.exists(folder + "/driver") or kind.startswith(QUIET):
            continue
        vid, did = (read(folder + "/vendor") or "")[2:], (read(folder + "/device") or "")[2:]
        name = " ".join(filter(None, (names.get(vid), names.get(f"{vid}:{did}"))))
        found.append({"id": os.path.basename(folder), "name": name, "code": None, "cls": kind,
                      "hardware": f"PCI {vid}:{did}", "bus": "pci"})
    for d in _devices.linux_usb(usb):
        loose = [p for p in d["parts"] if not p["driver"] and p["class"] != "09"]
        if loose:
            found.append({"id": d["id"], "name": d["product"] or _devices.vendor(d["vid"]) or "", "code": None,
                          "cls": loose[0]["class"], "hardware": f"USB {d['vid']}:{d['pid']}", "bus": "usb"})
    firmware, state = _kernel_log(log)
    return {"system": "linux", "devices": found, "firmware": firmware, "log": state}


def _kernel_log(path):
    """Firmware the kernel couldn't load, from its own log. Many systems only let administrators read it."""
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except PermissionError:
        return [], "denied"
    except OSError:
        return [], "missing"
    lines = []
    try:
        for _ in range(20000):
            try:
                record = os.read(handle, 8192).decode("utf-8", "replace")
            except BlockingIOError:
                break  # nothing more to read
            except PermissionError:
                return [], "denied"
            except OSError:
                continue  # an entry overwritten while reading
            if not record:
                break
            message = record.split(";", 1)[-1].splitlines()[0].strip()
            if FIRMWARE.search(message) and message not in lines:
                lines.append(message)
    finally:
        os.close(handle)
    return lines[-10:], "read"


# ---------- in words ----------

def tell(data, lang):
    items = [_tell(d, data["system"], lang) for d in data["devices"]]
    items.sort(key=lambda x: (x["level"] != "critical", x["name"].lower()))
    broken = [x for x in items if x["level"] == "critical"]
    if len(broken) == 1:
        headline = t(lang, "problems.headline_one", name=broken[0]["name"])
    elif broken:
        headline = t(lang, "problems.headline", n=len(broken))
    elif items:
        headline = t(lang, f"problems.headline_{'off' if data['system'] == 'windows' else 'linux'}", n=len(items))
    else:
        headline = t(lang, "problems.headline_none_" + data["system"])
    notes = []
    if data["system"] == "windows":
        notes.append(t(lang, "problems.how_windows"))
    else:
        notes.append(t(lang, "problems.how_linux"))
        if data["log"] == "denied":
            notes.append(t(lang, "problems.log_denied"))
    return {"level": "critical" if broken else "unknown" if items else "ok", "headline": headline,
            "intro": t(lang, "problems.intro_" + data["system"]), "devices": items,
            "firmware": data["firmware"], "firmware_title": t(lang, "problems.firmware"), "notes": notes}


def _tell(d, system, lang):
    if system == "linux":
        title, advice = t(lang, "problems.linux.title"), t(lang, "problems.linux.do_" + d["bus"])
    else:
        title, advice = codes().get(str(d["code"]), {}).get(lang) or (t(lang, "problems.unknown_code"),
                                                                      t(lang, "problems.unknown_do"))
    name = d["name"] or t(lang, "problems.unnamed")
    technical = [[t(lang, "problems.fact.id"), d["hardware"]]]
    if d["cls"]:
        technical.append([t(lang, "problems.fact.cls"), d["cls"]])
    if d["code"]:
        technical.append([t(lang, "problems.fact.code"), str(d["code"])])
    if d["id"].upper().startswith(("ROOT\\", "SWD\\")):
        advice += " " + t(lang, "problems.virtual")
    return {"id": d["id"], "name": name, "code": d["code"], "title": title, "advice": advice,
            "level": "unknown" if system == "linux" or d["code"] == _devices.DISABLED else "critical",
            "technical": technical}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for x in told["devices"]:
        print()
        print(f"{mark(x['level']) if x['level'] != 'unknown' else ' ?'}  {bold(x['name'])}")
        paragraph(x["title"] + ". " + x["advice"], 4)
        if everything:
            for label, value in x["technical"]:
                print(f"    {label}: {value}")
    if told["firmware"]:
        print("\n" + bold(told["firmware_title"]))
        for line in told["firmware"]:
            paragraph(line, 4)
    for note in told["notes"]:
        print()
        paragraph(note)
