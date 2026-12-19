"""Drivers: very old or unsigned drivers of the devices that matter, and devices with only Windows' basic graphics
driver. On Linux, the kernel module of each device, devices without one, modules from outside the kernel and how old
the kernel is."""
import datetime
import glob
import os
import re
import threading
import time

from . import _devices, _security
from ._devices import WINDOWS, read
from .console import bold, mark, paragraph
from .problems import QUIET
from .texts import t, texts

CACHE = 15 * 60  # seconds: asking Windows for every driver takes several seconds
OLD = 5  # years
# Device classes whose driver matters most: graphics, network, Bluetooth, sound, storage controllers and chipset.
IMPORTANT = ("DISPLAY", "NET", "BLUETOOTH", "MEDIA", "HDC", "SCSIADAPTER", "SYSTEM")
# Devices that are a real piece of the computer, not one that Windows or a program makes up.
PHYSICAL = ("PCI\\", "USB\\", "HDAUDIO\\", "ACPI\\", "INTELAUDIO\\", "HID\\", "USBSTOR\\", "SCSI\\", "DISPLAY\\",
            "ACP\\", "SD\\", "BTHENUM\\DEV_")
INBOX_DATE = "2006-06-21"  # Microsoft gives this date on purpose to the drivers that come with Windows
BASIC_DISPLAY = ("display.inf", "basicdisplay.inf")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # the kernel writes them in English, always
# PCI class codes (first digits) and USB interface classes, as Windows names its device classes.
PCI_CLASSES = (("0x0403", "MEDIA"), ("0x0d11", "BLUETOOTH"), ("0x01", "SCSIADAPTER"), ("0x02", "NET"),
               ("0x03", "DISPLAY"), ("0x0c03", "USB"), ("0x06", "SYSTEM"), ("0x0d", "NET"))
USB_CLASSES = {"01": "MEDIA", "03": "HIDCLASS", "07": "PRINTER", "08": "DISKDRIVE", "0e": "CAMERA",
               "e0": "BLUETOOTH", "02": "NET", "0a": "NET", "09": "USB"}

SCRIPT = """$c = [Globalization.CultureInfo]::InvariantCulture
@(Get-CimInstance Win32_PnPSignedDriver | ForEach-Object { [pscustomobject]@{
  id = $_.DeviceID; name = $_.DeviceName; cls = $_.DeviceClass; version = $_.DriverVersion
  date = $(if ($_.DriverDate) { $_.DriverDate.ToString('yyyy-MM-dd', $c) } else { '' })
  provider = $_.DriverProviderName; maker = $_.Manufacturer; signed = $_.IsSigned; inf = $_.InfName } }) |
  ConvertTo-Json -Compress"""

_cache = {"at": -CACHE, "drivers": None}
_lock = threading.Lock()


def look():
    return _windows() if WINDOWS else _linux()


def _windows():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            found = _security.powershell(SCRIPT, timeout=120)
            _cache["drivers"] = None if found is None else [_row(x) for x in _security.as_list(found) if x]
            _cache["at"] = time.monotonic()
        drivers = _cache["drivers"]
    return {"system": "windows", "drivers": None if drivers is None else [dict(d) for d in drivers],
            "kernel": None}


def _row(x):
    return {"id": x.get("id") or "", "name": x.get("name") or "", "cls": (x.get("cls") or "").upper(),
            "version": x.get("version") or "", "date": x.get("date") or "", "provider": x.get("provider") or "",
            "signed": x.get("signed"), "inf": (x.get("inf") or "").lower(), "module": "", "taint": ""}


def _linux(pci="/sys/bus/pci/devices", usb="/sys/bus/usb/devices", modules="/sys/module", version="/proc/version"):
    found = []
    names = _devices.linux_names("pci")
    for folder in sorted(glob.glob(pci + "/*")):
        code = read(folder + "/class") or ""
        if code.startswith(QUIET) and not os.path.exists(folder + "/driver"):
            continue  # bridges and the like often need no driver of their own
        vid, did = (read(folder + "/vendor") or "")[2:], (read(folder + "/device") or "")[2:]
        name = " ".join(filter(None, (names.get(vid), names.get(f"{vid}:{did}")))) or f"PCI {vid}:{did}"
        cls = next((c for prefix, c in PCI_CLASSES if code.startswith(prefix)), "OTHER")
        driver = folder + "/driver"
        found.append(_module(os.path.basename(folder), name, cls, driver if os.path.exists(driver) else "", modules))
    for d in _devices.linux_usb(usb):
        parts = [p for p in d["parts"] if p["class"] != "09"]  # hubs are part of the computer's sockets
        if not parts:
            continue
        name = d["product"] or _devices.vendor(d["vid"]) or f"USB {d['vid']}:{d['pid']}"
        part = next((p for p in parts if p["driver"]), parts[0])
        driver = f"{os.path.dirname(usb)}/drivers/{part['driver']}" if part["driver"] else ""
        found.append(_module(d["id"], name, USB_CLASSES.get(part["class"], "OTHER"), driver, modules))
    return {"system": "linux", "drivers": found, "kernel": _kernel(version)}


def _module(ident, name, cls, driver, modules):
    """A device with the kernel module that runs it; the driver's own name when it is built into the kernel."""
    module = ""
    if driver:
        link = driver + "/module"
        module = os.path.basename(os.path.realpath(link if os.path.exists(link) else driver))
    facts = {key: (read(f"{modules}/{module}/{key}") or "") if module else "" for key in ("version", "taint")}
    return {"id": ident, "name": name, "cls": cls, "version": facts["version"], "date": "", "provider": "",
            "signed": None, "inf": "", "module": module, "taint": facts["taint"]}


def _kernel(path):
    """The kernel's version, and the day it was built if /proc/version says it in the usual way."""
    release = os.uname().release if hasattr(os, "uname") else ""
    text = read(path) or ""
    built = ""
    match = re.search(r"\b(%s) +(\d{1,2}) [\d:]{8} (?:[A-Z]{2,5} )?(\d{4})\s*$" % "|".join(MONTHS), text)
    if match:
        built = "%s-%02d-%02d" % (match.group(3), MONTHS.index(match.group(1)) + 1, int(match.group(2)))
    return {"release": release, "built": built}


# ---------- in words ----------

def _days(date, today):
    try:
        return (today - datetime.date.fromisoformat(date)).days
    except ValueError:
        return None


def _inbox(d):
    """Drivers that come with Windows and are updated with it. Their date says nothing about their age."""
    return d["provider"].lower() == "microsoft" and (d["date"] == INBOX_DATE or d["version"].startswith("10.0."))


def _date(date, lang):
    months = t(lang, "drivers.months").split()
    try:
        day = datetime.date.fromisoformat(date)
    except ValueError:
        return ""
    return f"{day.day} {months[day.month - 1]} {day.year}"


def _plain_class(cls, lang):
    key = "drivers.class." + (cls or "OTHER")
    return t(lang, key if key in texts(lang) else "drivers.class.OTHER")


def tell(data, lang, today=None):
    today = today or datetime.date.today()
    if data["drivers"] is None:
        return {"level": "unknown", "headline": t(lang, "drivers.headline_unread"), "kernel": "", "findings": [],
                "intro": t(lang, "drivers.intro_windows"), "groups": [], "notes": [t(lang, "drivers.unread")],
                "links": ["problems"]}
    told = _tell_windows(data, lang, today) if data["system"] == "windows" else _tell_linux(data, lang, today)
    findings = told["findings"]
    serious = [f for f in findings if f["level"] != "ok"]
    if len(serious) == 1:
        headline = serious[0]["title"]
    elif serious:
        headline = t(lang, "drivers.headline", n=len(serious))
    else:
        headline = t(lang, "drivers.headline_none_" + data["system"])
    told.update(level="warning" if any(f["level"] == "warning" for f in findings) else
                "unknown" if serious else "ok", headline=headline, intro=t(lang, "drivers.intro_" + data["system"]))
    return told


def _groups(items, lang):
    groups, counts = {}, {}
    for d in items:  # the same device with the same driver many times, such as processor cores, goes once
        key = (d["name"], d["facts"], d["flag"])
        counts[key] = counts.get(key, 0) + 1
        if counts[key] == 1:
            groups.setdefault(_plain_class(d["cls"], lang), []).append(d)
    for group in groups.values():
        for d in group:
            n = counts[(d["name"], d["facts"], d["flag"])]
            d["name"] += f" ×{n}" if n > 1 else ""
    return [{"name": name, "items": sorted(groups[name], key=lambda x: x["name"].lower())} for name in sorted(groups)]


def _tell_windows(data, lang, today):
    findings, listed = [], []
    for d in data["drivers"]:
        if not d["inf"]:
            continue  # no driver at all: the Problems screen explains those
        physical = d["id"].upper().startswith(PHYSICAL)
        name = d["name"] or t(lang, "drivers.unnamed")
        age = _days(d["date"], today)
        old = (physical and d["cls"] in IMPORTANT and not _inbox(d) and age is not None and age > OLD * 365.25)
        basic = d["cls"] == "DISPLAY" and d["inf"] in BASIC_DISPLAY and d["id"].upper().startswith("PCI\\")
        flag = ""
        if d["signed"] is False:
            flag = "unsigned"
            findings.append(_finding("warning", t(lang, "drivers.unsigned.title", name=name),
                                     t(lang, "drivers.unsigned.detail", provider=d["provider"] or "?"), d, lang))
        if basic:
            flag = "basic"
            findings.append(_finding("warning", t(lang, "drivers.basic.title", name=name),
                                     t(lang, "drivers.basic.detail"), d, lang, "graphics"))
        elif old:
            flag = flag or "old"
            years = int(age // 365.25)
            findings.append(_finding("unknown", t(lang, "drivers.old.title", name=name, n=years),
                                     t(lang, "drivers.old.detail", provider=d["provider"] or "?"), d, lang))
        if physical:
            listed.append({"name": name, "cls": d["cls"], "flag": flag,
                           "facts": " · ".join(filter(None, (d["provider"], d["version"], _date(d["date"], lang))))})
    notes = [t(lang, "drivers.how_update"), t(lang, "drivers.no_updaters"), t(lang, "drivers.old_caveat"),
             t(lang, "drivers.listed")]
    return {"findings": findings, "groups": _groups(listed, lang), "notes": notes, "kernel": "",
            "links": ["problems", "graphics"]}


def _finding(level, title, detail, d, lang, link=""):
    facts = [d["provider"], d["version"], _date(d["date"], lang), d["inf"]]
    return {"level": level, "title": title, "detail": detail, "facts": " · ".join(filter(None, facts)), "link": link}


def _tell_linux(data, lang, today):
    findings, listed = [], []
    for d in data["drivers"]:
        flag = ""
        if not d["module"] and d["cls"] in IMPORTANT and d["cls"] != "SYSTEM":
            flag = "none"
            findings.append({"level": "unknown", "title": t(lang, "drivers.none.title", name=d["name"]),
                             "detail": t(lang, "drivers.none.detail"), "facts": d["id"], "link": "problems"})
        taint = set(d["taint"]) & {"O", "P"}
        if taint:
            flag = "outside"
            key = "drivers.proprietary" if "P" in taint else "drivers.outside"
            findings.append({"level": "unknown", "title": t(lang, key + ".title", module=d["module"], name=d["name"]),
                             "detail": t(lang, key + ".detail"), "facts": d["module"], "link": ""})
        listed.append({"name": d["name"], "cls": d["cls"], "flag": flag,
                       "facts": d["module"] or t(lang, "drivers.no_module")})
    kernel = data["kernel"] or {"release": "", "built": ""}
    age = _days(kernel["built"], today) if kernel["built"] else None
    if age is not None and age > 365:
        built = datetime.date.fromisoformat(kernel["built"])
        months = (today.year - built.year) * 12 + today.month - built.month - (today.day < built.day)
        findings.append({"level": "warning", "title": t(lang, "drivers.kernel_old.title", n=months),
                         "detail": t(lang, "drivers.kernel_old.detail"), "facts": kernel["release"], "link": ""})
    if kernel["built"]:
        line = t(lang, "drivers.kernel_built", release=kernel["release"], day=_date(kernel["built"], lang))
    else:
        line = t(lang, "drivers.kernel", release=kernel["release"] or "?")
    notes = [t(lang, "drivers.how_linux"), t(lang, "drivers.no_updaters")]
    return {"findings": findings, "groups": _groups(listed, lang), "notes": notes, "kernel": line,
            "links": ["problems"]}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["kernel"]:
        print(told["kernel"])
    for f in told["findings"]:
        print()
        print(f"{mark(f['level']) if f['level'] != 'unknown' else ' ?'}  {bold(f['title'])}")
        paragraph(f["detail"], 4)
        if f["facts"]:
            paragraph(f["facts"], 4)
    if everything:
        for g in told["groups"]:
            print("\n" + bold(g["name"]))
            for x in g["items"]:
                paragraph(f"{x['name']}: {x['facts']}", 4)
    for note in told["notes"]:
        print()
        paragraph(note)
