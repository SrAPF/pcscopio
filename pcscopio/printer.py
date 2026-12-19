"""Why won't it print? The printers, the default one, what they report and the documents waiting. It only looks."""
import calendar
import ctypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import psutil

from .console import bold, mark, paragraph
from .texts import duration, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
    from ctypes import wintypes as w

CACHE = 10       # seconds
PATIENCE = 8     # seconds: a network printer that doesn't answer must not hold the page
STUCK = 10 * 60  # seconds: a document waiting longer than this is stuck
LEVELS = ("critical", "warning", "ok")

# Bits of PRINTER_INFO_2.Status, from the gravest. The words are in the texts.
PROBLEMS = {0x80: "offline", 0x1000: "not_available", 0x400000: "door_open", 0x8: "paper_jam", 0x10: "paper_out",
            0x40: "paper_problem", 0x40000: "no_toner", 0x2: "error", 0x100000: "intervention", 0x800: "bin_full",
            0x200000: "memory", 0x1: "paused", 0x20000: "toner_low"}
SERIOUS = ("offline", "not_available", "door_open", "paper_jam", "paper_out", "paper_problem", "no_toner", "error",
           "intervention", "bin_full", "memory", "paused", "offline_by_user")
JOB_TROUBLE = 0x2 | 0x20 | 0x40 | 0x200 | 0x400  # error, offline, out of paper, blocked, needs someone
VIRTUAL_PORTS = ("portprompt:", "nul:", "shrfax:", "file:", "xpsport:", "\\\\.\\pipe\\")
VIRTUAL_WORDS = ("pdf", "xps", "onenote", "fax", "send to", "snagit", "image writer")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _patiently()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _patiently():
    """Asks in another thread: Windows can wait a long time for a print server that is switched off."""
    box = {}
    worker = threading.Thread(target=lambda: box.update(data=_windows() if WINDOWS else _linux()), daemon=True)
    worker.start()
    worker.join(PATIENCE)
    if "data" in box:
        return box["data"]
    previous = _cache["data"]
    return dict(previous, slow=True) if previous else {**_empty(), "slow": True}


def _empty():
    return {"system": "windows" if WINDOWS else "linux", "service": None, "service_start": None, "printers": [],
            "default": None, "managed": None, "slow": False, "tool": True}


def _printer(name, **known):
    printer = {"name": name, "port": "", "driver": "", "virtual": False, "network": False, "problems": [],
               "jobs": [], "waiting": 0, "default": False}
    printer.update(known)
    return printer


def _job(document, user, submitted, trouble, printing):
    return {"document": document, "user": user, "submitted": submitted, "trouble": trouble, "printing": printing}


# ---------- Windows: the print spooler, through winspool ----------

def _windows():
    data = _empty()
    try:
        service = psutil.win_service_get("Spooler")
        data["service"], data["service_start"] = service.status(), service.start_type()
    except (psutil.Error, OSError):
        pass
    data["managed"] = _managed_default()
    if data["service"] not in (None, "running"):
        return data  # nothing else answers without the spooler
    spool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    data["default"] = _default_printer(spool)
    for p in _enum_printers(spool):
        virtual = _is_virtual(p["port"], p["driver"])
        printer = _printer(p["name"], port=p["port"], driver=p["driver"], virtual=virtual,
                           network=bool(p["attributes"] & 0x10) or p["port"].lower().startswith(("wsd", "ip_", "http")),
                           default=p["name"] == data["default"], waiting=p["jobs"],
                           problems=[word for bit, word in PROBLEMS.items() if p["status"] & bit])
        if p["attributes"] & 0x400:  # "Use printer offline", ticked by someone
            printer["problems"].insert(0, "offline_by_user")
        if p["jobs"]:
            printer["jobs"] = _enum_jobs(spool, p["name"])
        data["printers"].append(printer)
    return data


def _is_virtual(port, driver):
    port, driver = port.lower(), driver.lower()
    return port.startswith(VIRTUAL_PORTS) or any(word in driver for word in VIRTUAL_WORDS)


def _managed_default():
    """Whether Windows changes the default printer to the last one used."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows NT\\CurrentVersion\\Windows") as k:
            return winreg.QueryValueEx(k, "LegacyDefaultPrinterMode")[0] == 0
    except OSError:
        return None


def _default_printer(spool):
    size = w.DWORD(0)
    spool.GetDefaultPrinterW(None, ctypes.byref(size))
    if not size.value:
        return None
    name = ctypes.create_unicode_buffer(size.value)
    return name.value if spool.GetDefaultPrinterW(name, ctypes.byref(size)) else None


def _enum_printers(spool):
    class Info(ctypes.Structure):  # PRINTER_INFO_2W
        _fields_ = ([(n, w.LPWSTR) for n in ("server", "name", "share", "port", "driver", "comment", "location")]
                    + [("devmode", ctypes.c_void_p), ("separator", w.LPWSTR), ("processor", w.LPWSTR),
                       ("datatype", w.LPWSTR), ("parameters", w.LPWSTR), ("security", ctypes.c_void_p)]
                    + [(n, w.DWORD) for n in ("attributes", "priority", "default_priority", "start", "until",
                                              "status", "jobs", "pages_per_minute")])
    need, count = w.DWORD(), w.DWORD()
    flags = 2 | 4  # this computer's printers and those connected from others
    spool.EnumPrintersW(flags, None, 2, None, 0, ctypes.byref(need), ctypes.byref(count))
    if not need.value:
        return []
    buffer = ctypes.create_string_buffer(need.value)
    if not spool.EnumPrintersW(flags, None, 2, buffer, need, ctypes.byref(need), ctypes.byref(count)):
        return []
    items = ctypes.cast(buffer, ctypes.POINTER(Info))
    return [{"name": items[i].name or "", "port": items[i].port or "", "driver": items[i].driver or "",
             "attributes": items[i].attributes, "status": items[i].status, "jobs": items[i].jobs}
            for i in range(count.value)]


def _enum_jobs(spool, name):
    class Job(ctypes.Structure):  # JOB_INFO_1W
        _fields_ = ([("id", w.DWORD)] + [(n, w.LPWSTR) for n in ("printer", "machine", "user", "document",
                                                                  "datatype", "status_text")]
                    + [(n, w.DWORD) for n in ("status", "priority", "position", "pages", "printed")]
                    + [("submitted", w.WORD * 8)])
    handle = w.HANDLE()
    if not spool.OpenPrinterW(name, ctypes.byref(handle), None):  # PRINTER_ACCESS_USE: no administrator needed
        return []
    try:
        need, count = w.DWORD(), w.DWORD()
        spool.EnumJobsW(handle, 0, 255, 1, None, 0, ctypes.byref(need), ctypes.byref(count))
        if not need.value:
            return []
        buffer = ctypes.create_string_buffer(need.value)
        if not spool.EnumJobsW(handle, 0, 255, 1, buffer, need, ctypes.byref(need), ctypes.byref(count)):
            return []
        jobs = ctypes.cast(buffer, ctypes.POINTER(Job))
        found = []
        for i in range(count.value):
            j = jobs[i]
            year, month, _, day, hour, minute, second, _ = j.submitted  # SYSTEMTIME, in UTC
            submitted = calendar.timegm((year, month, day, hour, minute, second)) if year else None
            found.append(_job(j.document or "", j.user or "", submitted, bool(j.status & JOB_TROUBLE),
                              bool(j.status & 0x10)))
        return found
    finally:
        spool.ClosePrinter(handle)


# ---------- Linux: CUPS, through lpstat ----------

def _linux():
    data = _empty()
    data["tool"] = bool(shutil.which("lpstat"))
    if not data["tool"]:
        return data
    running = _lpstat("-r")
    data["service"] = "running" if running and "not running" not in running else "stopped"
    default = re.search(r"system default destination: (\S+)", _lpstat("-d") or "")
    data["default"] = default.group(1) if default else None
    ports = dict(re.findall(r"^device for (\S+): (\S+)", _lpstat("-v") or "", re.M))
    jobs = {}
    for line in (_lpstat("-o") or "").splitlines():
        parts = line.split()
        if len(parts) >= 2 and "-" in parts[0]:
            queue = parts[0].rsplit("-", 1)[0]
            jobs.setdefault(queue, []).append(_job("", parts[1], None, False, False))
    for name, state in _printers_from(_lpstat("-p") or ""):
        port = ports.get(name, "")
        problems = ["paused"] if state == "disabled" else []
        data["printers"].append(_printer(name, port=port, virtual=port.startswith(("cups-pdf", "file:")),
                                         network=port.startswith(("ipp", "http", "socket", "lpd", "dnssd", "smb")),
                                         problems=problems, jobs=jobs.get(name, []), waiting=len(jobs.get(name, [])),
                                         default=name == data["default"]))
    return data


def _printers_from(text):
    """Lines such as "printer HP is idle.  enabled since..." or "printer HP disabled since..."."""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) > 2 and parts[0] == "printer":
            yield parts[1], "disabled" if parts[2] == "disabled" else "enabled"


def _lpstat(*args):
    try:
        answer = subprocess.run([shutil.which("lpstat") or "lpstat", *args], capture_output=True, timeout=5,
                                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.decode("utf-8", "replace")


# ---------- in words ----------

def tell(data, lang, now=None):
    now = now or time.time()
    printers = [_tell_printer(p, data, lang, now) for p in data["printers"]]
    printers.sort(key=lambda p: (not p["default"], p["virtual"], LEVELS.index(p["level"]), p["name"].lower()))
    checks = []
    if data["service"] not in (None, "running"):
        checks.append(_check("critical", "service" if data["system"] == "windows" else "cups", lang))
    elif not data["printers"] and data["tool"]:
        checks.append(_check("warning", "none" if data["system"] == "windows" else "none_linux", lang))
    paper = [p for p in data["printers"] if not p["virtual"]]
    default = next((p for p in data["printers"] if p["default"]), None)
    if default and default["virtual"] and paper:
        checks.append(_check("warning", "default_virtual", lang, printer=default["name"]))
    elif not default and paper:
        checks.append(_check("warning", "no_default", lang))
    if data["managed"] and len(paper) > 1 or data["managed"] and default and default["virtual"] and paper:
        checks.append(_check("ok", "managed", lang))
    for p in printers:
        if p["level"] != "ok" and not p["virtual"]:
            checks.append({"level": p["level"], "title": p["title"], "detail": p["detail"]})
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    if checks and checks[0]["level"] != "ok":
        headline = checks[0]["title"]
    elif default:
        headline = t(lang, "printer.headline_ok", printer=default["name"])
    else:
        headline = t(lang, "printer.headline_unknown")
    notes = []
    if data["slow"]:
        notes.append(t(lang, "printer.slow"))
    if not data["tool"]:
        notes.append(t(lang, "printer.linux_cups"))
    return {"level": checks[0]["level"] if checks else "ok", "headline": headline, "checks": checks,
            "printers": printers, "steps": [t(lang, f"printer.step.{k}") for k in ("restart", "cable",
                                                            "remove" if data["system"] == "windows" else "remove_linux")],
            "notes": notes, "system": data["system"]}


def _check(level, key, lang, **values):
    return {"level": level, "title": t(lang, f"printer.check.{key}", **values),
            "detail": t(lang, f"printer.check.{key}.detail", **values)}


def _tell_printer(p, data, lang, now):
    name = p["name"]
    stuck = [j for j in p["jobs"] if j["trouble"] or not j["printing"] and j["submitted"]
             and now - j["submitted"] > STUCK]
    serious = [x for x in p["problems"] if x in SERIOUS]
    if serious:
        level, key = "critical" if serious[0] not in ("paused", "offline_by_user") else "warning", serious[0]
    elif stuck:
        level, key = "warning", "stuck"
    elif "toner_low" in p["problems"]:
        level, key = "warning", "toner_low"
    else:
        level, key = "ok", "virtual" if p["virtual"] else "ready"
    oldest = min((j["submitted"] for j in stuck if j["submitted"]), default=None)
    values = {"printer": name, "n": len(stuck) or p["waiting"],
              "since": duration(now - oldest, lang) if oldest else "?"}
    if key == "stuck" and values["n"] == 1:
        key = "stuck_one"
    if key == "offline" and p["network"]:
        key = "offline_network"
    jobs = [{"document": j["document"] or t(lang, "printer.untitled"), "user": j["user"],
             "since": duration(max(now - j["submitted"], 60), lang) if j["submitted"] else "",
             "level": "warning" if j in stuck else "ok"} for j in p["jobs"]]
    kind = "virtual" if p["virtual"] else "network" if p["network"] else "local"
    return {"name": name, "default": p["default"], "virtual": p["virtual"], "level": level,
            "kind_text": t(lang, "printer.kind." + kind), "state_text": t(lang, "printer.state." + key),
            "title": t(lang, f"printer.problem.{key}", **values),
            "detail": t(lang, f"printer.problem.{key}.detail", **values),
            "jobs": jobs, "waiting": p["waiting"], "port": p["port"], "driver": p["driver"]}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for c in told["checks"]:
        print()
        print(f"{mark(c['level'])}  {c['title']}")
        paragraph(c["detail"], 4)
    if told["printers"]:
        print("\n" + bold(t(lang, "printer.printers")))
    for p in told["printers"]:
        if p["virtual"] and not everything:
            continue
        star = "* " if p["default"] else "  "
        print(f"  {star}{p['name']}: {p['state_text']} ({p['kind_text']})")
        for j in p["jobs"]:
            print(f"      - {j['document']}" + (f", {j['since']}" if j["since"] else ""))
    if everything:
        print("\n" + bold(t(lang, "printer.still")))
        for step in told["steps"]:
            paragraph("- " + step, 2)
    for note in told["notes"]:
        print()
        paragraph(note)
