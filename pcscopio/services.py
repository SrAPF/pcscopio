"""What are all these services running in the background, and do I need them? It only reads: it never starts,
stops or changes a service, it explains how the person can."""
import ctypes
import fnmatch
import functools
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

from . import _eventlog, windows
from ._listening import cached, is_admin
from .catalog import catalog
from .console import bold, mark, paragraph
from .startup import _from_elsewhere, _full_path, _missing, _name, _part_of_windows, _values, split_command
from .texts import DATA, t, texts

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

DAYS = 7  # how far back the failures are counted
CONFIG = 300  # seconds: what each service is and where its program lives changes rarely
STATES = {1: "stopped", 2: "starting", 3: "stopping", 4: "running", 5: "starting", 6: "stopping", 7: "paused"}
STARTS = {0: "boot", 1: "boot", 2: "auto", 3: "manual", 4: "disabled"}
# Service Control Manager: could not start, timed out, hung, closed unexpectedly, stopped with an error.
FAILURES = (7000, 7001, 7009, 7011, 7022, 7023, 7024, 7031, 7034)
GROUPS = ("system", "programs", "unknown")
LEVELS = ("warning", "unknown", "ok")
UNIT_FOLDERS = ("/etc/systemd/system", "/run/systemd/system", "/usr/local/lib/systemd/system",
                "/usr/lib/systemd/system", "/lib/systemd/system")
LINUX_STARTS = {"enabled": "auto", "enabled-runtime": "auto", "linked": "auto", "linked-runtime": "auto",
                "masked": "disabled", "masked-runtime": "disabled", "disabled": "manual"}


@functools.lru_cache(None)
def known():
    """The explanations in data/services.json, with their names in lower case."""
    entries = json.loads((DATA / "services.json").read_text("utf-8"))
    for entry in entries:
        entry["match"] = [n.lower() for n in entry["names"]]
    return entries


def explain(name, system):
    """The entry of data/services.json for a service or unit name, or None."""
    name = name.lower()
    if name.endswith(".service"):
        name = name[:-len(".service")]
    base = re.sub(r"_[0-9a-f]{4,8}$", "", name)  # the copy of a service that Windows makes for each person
    base = re.sub(r"@.*$", "@", base)  # getty@tty1 -> getty@
    for entry in known():
        if entry["system"] in (system, "any") and any(
                fnmatch.fnmatchcase(n, pattern) for n in (name, base) for pattern in entry["match"]):
            return entry
    return None


def look():
    if WINDOWS:
        services, failed = _windows()
    else:
        services, failed = _linux()
    return {"windows": WINDOWS, "admin": is_admin(), "failed": failed, "days": DAYS, "services": services}


def _service(name, title, state, start, program, missing, group, errors=0, error_code=0, on_demand=False,
             description="", company="", user=False):
    return {"name": name, "title": title or name, "state": state, "start": start, "on_demand": on_demand,
            "program": program, "missing": missing, "group": group, "errors": errors, "error_code": error_code,
            "description": description, "company": company, "user": user}


# ---------- Windows ----------

class _Status(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulong) for n in ("type", "state", "controls", "exit_code", "own_exit_code",
                                              "checkpoint", "wait", "pid", "flags")]


class _Entry(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar_p), ("title", ctypes.c_wchar_p), ("status", _Status)]


def _enumerate():
    """[(name, title, type, state, exit code)] straight from the Service Control Manager, without administrator."""
    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.OpenSCManagerW.restype = ctypes.c_void_p
    api.OpenSCManagerW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_ulong]
    api.EnumServicesStatusExW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                                          ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
                                          ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                                          ctypes.c_wchar_p]
    api.CloseServiceHandle.argtypes = [ctypes.c_void_p]
    manager = api.OpenSCManagerW(None, None, 0x0004)  # SC_MANAGER_ENUMERATE_SERVICE
    if not manager:
        raise OSError("OpenSCManager")
    try:
        size, count, resume = ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0)
        api.EnumServicesStatusExW(manager, 0, 0x30, 3, None, 0, ctypes.byref(size), ctypes.byref(count),
                                  ctypes.byref(resume), None)
        found = []
        while True:
            buffer = ctypes.create_string_buffer(size.value + 4096)
            done = api.EnumServicesStatusExW(manager, 0, 0x30, 3, buffer, len(buffer), ctypes.byref(size),
                                             ctypes.byref(count), ctypes.byref(resume), None)
            entries = ctypes.cast(buffer, ctypes.POINTER(_Entry))
            for i in range(count.value):
                e = entries[i]
                found.append((e.name, e.title, e.status.type, e.status.state, e.status.exit_code))
            if done:
                return found
            if ctypes.get_last_error() != 234:  # ERROR_MORE_DATA: new services may have appeared meanwhile
                raise OSError("EnumServicesStatusEx")
    finally:
        api.CloseServiceHandle(manager)


def _windows():
    try:
        listed = _enumerate()
    except (OSError, AttributeError):
        return [], True
    failures = _failures()
    result = []
    for name, title, kind, state, exit_code in listed:
        if kind & 0x40 and not kind & 0x80:
            continue  # the model Windows copies for each person who signs in; the copies are listed
        config = cached(("services", name), CONFIG, lambda: _config(name))
        if config is None:
            continue
        errors, code = failures.get(name.lower(), (0, 0))
        if not code and STATES.get(state) == "stopped" and exit_code not in (0, 1077):  # 1077: never started
            code = exit_code
        result.append(_service(name, title, STATES.get(state, "stopped"), config["start"], config["program"],
                               config["missing"], config["group"], errors, code, config["on_demand"],
                               config["description"], config["company"], bool(kind & 0x80)))
    return result, False


def _config(name):
    """How it starts and which file does the work, from the registry, which anyone may read."""
    key = f"SYSTEM\\CurrentControlSet\\Services\\{name}"
    values = _values(winreg.HKEY_LOCAL_MACHINE, key)
    command = values.get("ImagePath")
    if not isinstance(command, str) or not command.strip():
        return None
    program, _ = split_command(command)
    if _name(program) == "svchost.exe":
        # svchost only lends its body: the service itself is a library.
        library = _values(winreg.HKEY_LOCAL_MACHINE, key + "\\Parameters").get("ServiceDll") or \
            values.get("ServiceDll")
        if isinstance(library, str) and library.strip():
            program = _full_path(os.path.expandvars(library))
    start = STARTS.get(values.get("Start"), "manual")
    if start == "auto" and values.get("DelayedAutostart") == 1:
        start = "delayed"
    description, company = windows.exe_details(program)
    entry = explain(name, "windows")
    if _part_of_windows(program) or entry and entry["kind"] == "windows" and company.startswith("Microsoft"):
        group = "system"
    else:
        group = "programs" if entry or catalog().find(_name(program)) else "unknown"
    return {"start": start, "program": program, "missing": _missing(program), "group": group,
            "on_demand": _has_key(key + "\\TriggerInfo"), "description": description, "company": company}


def _has_key(path):
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path))
        return True
    except OSError:
        return False


def _failures():
    """{service name: (times it failed in the last days, last error code)} from the system log."""
    events = _eventlog.windows_events(
        "System", "Provider[@Name='Service Control Manager'] and (" +
        " or ".join(f"EventID={n}" for n in FAILURES) + ")", days=DAYS)
    found = {}
    for event in events:  # newest first
        name = _binary_name(event["data"].get("Binary", ""))
        if not name:
            continue
        code = 0
        for value in event["values"][1:3]:
            m = re.fullmatch(r"%%(\d+)", value)
            if m:
                code = int(m.group(1))
                break
        times, last = found.get(name.lower(), (0, 0))
        found[name.lower()] = (times + 1, last or code)
    return found


def _binary_name(text):
    """The service's own name, which the log keeps in UTF-16 inside the event's binary data."""
    try:
        return bytes.fromhex(text).decode("utf-16-le").split("\0")[0].strip()
    except (ValueError, UnicodeError):
        return ""


# ---------- Linux ----------

def _systemctl(*arguments):
    program = shutil.which("systemctl")
    if not program:
        return None
    try:
        done = subprocess.run([program, *arguments, "--no-legend", "--no-pager", "--plain"], capture_output=True,
                              timeout=15, stdin=subprocess.DEVNULL, env=dict(os.environ, LC_ALL="C"))
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "replace") if done.returncode in (0, 1) or done.stdout else None


def _linux():
    units = _systemctl("list-units", "--type=service", "--all")
    files = _systemctl("list-unit-files", "--type=service")
    if units is None or files is None:
        return [], True
    return read_units(units, files), False


def read_units(units, files, root="/"):
    """The text of `systemctl list-units --all` and `list-unit-files` (with LC_ALL=C) -> services."""
    states = {}
    for line in files.splitlines():
        words = line.split()
        if len(words) >= 2 and words[0].endswith(".service"):
            states[words[0]] = words[1]
    loaded = {}
    for line in units.splitlines():
        words = line.split(None, 4)
        if len(words) >= 4 and words[0].endswith(".service"):
            loaded[words[0]] = (words[1], words[2], words[3], words[4] if len(words) > 4 else "")
    result = []
    for unit in sorted(set(states) | set(loaded)):
        if unit.endswith("@.service") or states.get(unit) == "alias":
            continue  # a model for copies, or another name of one already listed
        load, active, sub, title = loaded.get(unit, ("loaded", "inactive", "dead", ""))
        if load == "not-found" and unit not in states:
            continue  # only mentioned by another unit, never installed
        file = _unit_file(unit, root)
        if not file and (load == "masked" or states.get(unit, "").startswith("masked")):
            continue  # blocked on purpose and without a file of its own: there is nothing that could run
        program = _exec_start(file) if file else ""
        state = "failed" if active == "failed" else "running" if sub == "running" else \
            "starting" if active == "activating" else "stopping" if active == "deactivating" else \
            "done" if active == "active" else "stopped"
        own = states.get(unit) or states.get(re.sub(r"@.+\.service$", "@.service", unit), "static")
        start = LINUX_STARTS.get(own, "manual")
        if load == "masked":
            start = "disabled"
        name = unit[:-len(".service")]
        # Units of the system often wait for a program that may never be installed; only enabled ones count.
        missing = start == "auto" and bool(program) and _missing(program)
        result.append(_service(name, title, state, start, program, missing,
                               _linux_group(name, file, program, root), errors=1 if state == "failed" else 0,
                               on_demand=own in ("static", "indirect", "generated", "transient")))
    return result


def _unit_file(unit, root="/"):
    template = re.sub(r"@.+\.service$", "@.service", unit)
    for folder in UNIT_FOLDERS:
        for name in (unit, template):
            path = pathlib.Path(root, folder.lstrip("/"), name)
            if path.is_file():
                return path
    return None


def _exec_start(file):
    """The program in the unit's first ExecStart line. The signs before it only change how it runs."""
    try:
        lines = file.read_text("utf-8", "replace").replace("\\\n", " ").splitlines()
    except OSError:
        return ""
    for line in lines:
        key, _, value = line.strip().partition("=")
        if key.strip() == "ExecStart" and value.strip():
            word = value.strip().lstrip("@-:+!|").split()
            return word[0] if word else ""
    return ""


def _linux_group(name, file, program, root="/"):
    entry = explain(name, "linux")
    if entry and entry["kind"] == "program":
        return "programs"
    resolved = ""
    if file:
        try:  # where the file really is: units in /etc are often links to the system's own
            resolved = "/" + file.resolve().relative_to(pathlib.Path(root).resolve()).as_posix()
        except ValueError:
            pass
    by_system = resolved.startswith(("/usr/lib/", "/lib/", "/run/systemd/")) and not _from_elsewhere(program)
    if by_system and not name.startswith("snap."):
        return "system"
    if entry or (program and catalog().find(_name(program))):
        return "programs"
    return "unknown"


# ---------- in words ----------

def tell(data, lang):
    windows_, items = data["windows"], [_tell_service(s, data, lang) for s in data["services"]]
    other = [i for i in items if i["group"] != "system"]
    missing = [i for i in items if i["missing"]]
    failing = [i for i in items if i["failing"] and not i["missing"]]
    unknown = [i for i in items if i["group"] == "unknown" and (i["running"] or i["auto"])]
    quiet = [i for i in items if i["auto"] and i["state"] == "stopped" and not i["failing"] and not i["missing"]
             and not i["on_demand"] and not i["delayed"]]
    findings = []
    if missing:
        findings.append(_finding("missing", "warning" if any(i["start"] != "disabled" for i in missing) else "ok",
                                 missing, lang, windows_))
    if failing:
        findings.append(_finding("failing", "warning", failing, lang, windows_, days=data["days"]))
    if unknown:
        findings.append(_finding("unknown", "unknown", unknown, lang, windows_))
    if quiet and windows_:  # on Linux many enabled units run once and stop, or wait for a condition
        findings.append(_finding("quiet", "ok", quiet, lang, windows_))

    suffix = "" if windows_ else "_linux"
    groups = []
    for group in ("unknown", "programs", "system"):  # what needs a look first
        members = sorted((i for i in items if i["group"] == group),
                         key=lambda i: (LEVELS.index(i["level"]), not i["running"], i["title"].lower()))
        if members:
            running = sum(i["running"] for i in members)
            groups.append({"id": group, "items": members,
                           "title": t(lang, f"services.group.{group}{suffix}", n=len(members), running=running),
                           "intro": t(lang, f"services.group.{group}.intro{suffix}")})

    running = [i for i in items if i["running"]]
    counts = {g: sum(1 for i in running if i["group"] == g) for g in GROUPS}
    trouble = [i for i in other if i["missing"] and i["start"] != "disabled" or i["failing"] and not i["missing"]]
    if data["failed"]:
        level, headline = "unknown", t(lang, "services.headline.failed")
    elif trouble:
        level = "warning"
        headline = t(lang, "services.headline.trouble_one", name=trouble[0]["title"]) if len(trouble) == 1 else \
            t(lang, "services.headline.trouble_many", n=len(trouble))
    elif unknown:
        level = "unknown"
        headline = t(lang, "services.headline.unknown_one" if len(unknown) == 1 else "services.headline.unknown_many",
                     n=len(unknown))
    else:
        level, headline = "ok", t(lang, "services.headline.ok" + suffix, n=len(running))
    summary = "" if data["failed"] else t(lang, "services.summary" + suffix, running=len(running),
                                          total=len(items), system=counts["system"], programs=counts["programs"],
                                          unknown=counts["unknown"])
    notes = [t(lang, "services.note.manual" if windows_ else "services.note.manual_linux")]
    if data["failed"]:
        notes.append(t(lang, "services.note.failed" + suffix))
    elif windows_:
        notes.append(t(lang, "services.note.log", days=data["days"]))
    else:
        notes.append(t(lang, "services.note.journal"))
    return {"level": level, "headline": headline, "summary": summary, "findings": findings, "groups": groups,
            "notes": notes}


def _finding(kind, level, items, lang, windows_, **values):
    suffix = "" if windows_ else "_linux"
    n = len(items)
    return {"id": kind, "level": level, "names": [i["title"] for i in items], "ids": [i["name"] for i in items],
            "title": t(lang, f"services.finding.{kind}_{'one' if n == 1 else 'many'}", n=n, name=items[0]["title"]),
            "text": t(lang, f"services.finding.{kind}.text{suffix}", **values),
            "link": "events" if kind == "failing" and windows_ else ""}


def _tell_service(s, data, lang):
    windows_ = data["windows"]
    suffix = "" if windows_ else "_linux"
    entry = explain(s["name"], "windows" if windows_ else "linux")
    program = catalog().find(_name(s["program"])) if s["program"] and s["group"] == "programs" else None
    title = re.sub(r"_[0-9a-f]{4,8}$", "", s["title"]) if s["user"] else s["title"]
    if not windows_ and entry and entry.get("title") and (not title or title == s["name"]):
        title = entry["title"][lang]
    lines = []
    if entry:
        lines.append(entry["what"][lang])
        verdict = entry["verdict"]
        use = entry["use"][lang] if "use" in entry else ""
        verdict_text = t(lang, f"services.verdict.{verdict}{'_program' if entry['kind'] == 'program' else ''}"
                         f"{suffix}", use=use)
    elif program:
        lines.append(program["what"][lang])
        verdict, verdict_text = "program", t(lang, "services.verdict.catalog", name=program["name"][lang])
    elif s["group"] == "system":
        if s["description"] and s["description"].lower() != title.lower():
            lines.append(t(lang, "services.says", description=s["description"]))
        verdict, verdict_text = "system", t(lang, "services.verdict.system" + suffix)
    else:
        if s["description"] and s["description"].lower() != title.lower():
            lines.append(t(lang, "services.says", description=s["description"]))
        lines.append(t(lang, "services.company", company=s["company"]) if s["company"] else
                     t(lang, "services.no_company" if windows_ else "services.no_company_linux"))
        verdict, verdict_text = "unknown", t(lang, "services.verdict.unknown")
    warn = entry["warn"][lang] if entry and "warn" in entry else ""
    if s["missing"]:
        verdict, verdict_text, warn = "missing", "", ""  # a leftover: whether it was needed no longer matters
    problems = []
    failing = bool(s["errors"] or s["error_code"])
    if s["missing"]:
        off = s["start"] == "disabled" and not failing  # switched off, and nothing has tried to start it
        problems.append(t(lang, "services.problem.missing" + ("_off" if off else ""),
                          program=s["program"]))
    if failing:
        reason = _reason(s["error_code"], lang) if s["error_code"] and not s["missing"] else ""
        if s["errors"]:
            problems.append(t(lang, "services.problem.failed" + ("_one" if s["errors"] == 1 else "") + suffix,
                              n=s["errors"], days=data["days"]) + reason)
        else:
            problems.append(t(lang, "services.problem.stopped_error") + reason)
        if s["group"] == "system":
            problems.append(t(lang, "services.problem.windows" + suffix))
    level = "warning" if (s["missing"] and s["start"] != "disabled") or failing else \
        "unknown" if s["group"] == "unknown" else "ok"
    start = s["start"]
    if start in ("auto", "delayed") and s["on_demand"] and windows_:
        start = "trigger"
    state = s["state"]
    return {"name": s["name"], "title": title, "group": s["group"], "level": level, "running": state == "running",
            "state": state, "start": s["start"], "auto": s["start"] in ("auto", "delayed"),
            "delayed": s["start"] == "delayed", "on_demand": s["on_demand"], "missing": s["missing"],
            "failing": failing, "status": t(lang, "services.state." + state) + " · " +
            t(lang, f"services.start.{start}{suffix}"),
            "lines": lines, "verdict": verdict, "verdict_text": verdict_text, "warn": warn, "problems": problems,
            "how": _how(s, verdict, failing, title, lang, windows_), "program": s["program"],
            "company": s["company"], "link": (entry or {}).get("link", "")}


def _reason(code, lang):
    key = f"services.code.{code}"
    meaning = t(lang, key) if key in texts(lang) else ""
    return t(lang, "services.problem.code", code=code if code < 0x10000 else f"0x{code:08X}") + \
        (" " + meaning if meaning else "")


def _how(s, verdict, failing, title, lang, windows_):
    if windows_:
        if s["missing"]:
            return t(lang, "services.how.missing", title=title, name=s["name"])
        changeable = verdict in ("optional", "if_used", "unknown", "program") and s["start"] in ("auto", "delayed")
        if changeable or failing and s["group"] != "system":
            return t(lang, "services.how.windows", title=title)
        return ""
    unit = s["name"] + ".service"
    if failing or s["missing"]:
        return t(lang, "services.how.failed_linux", unit=unit)
    if verdict in ("optional", "if_used", "unknown", "program") and s["start"] == "auto":
        return t(lang, "services.how.linux", unit=unit)
    return ""


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for f in told["findings"]:
        print()
        print(f"{mark(f['level']) if f['level'] != 'unknown' else ' ?'}  {bold(f['title'])}")
        paragraph(f["text"], 4)
        paragraph(", ".join(f["names"]), 4)
    for group in told["groups"]:
        shown = [i for i in group["items"] if everything or i["level"] != "ok"]
        print("\n" + bold(group["title"]))
        if not shown:
            paragraph(t(lang, "services.cli.more"), 4)
        for i in shown:
            print(f"\n{mark(i['level']) if i['level'] != 'unknown' else ' ?'}  {bold(i['title'])}  ({i['status']})")
            for line in i["lines"] + [i["verdict_text"], i["warn"]] + i["problems"]:
                if line:
                    paragraph(line, 4)
            if i["how"]:
                paragraph("> " + i["how"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
