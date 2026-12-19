"""Time spent: which programs the person has had in front the longest, from what Windows already records about each
program it opens (UserAssist). On Linux, the usage scores GNOME or KDE keep, if any. It only reads."""
import codecs
import ctypes
import os
import pathlib
import re
import sqlite3
import struct
import threading
import time
from xml.etree import ElementTree

from . import unused, usage
from .catalog import catalog
from .console import bold, paragraph
from .monitor import WINDOWS
from .startup import _ini
from .texts import number, t
from .windows import exe_details

if WINDOWS:
    import winreg

CACHE = 300  # seconds: the record changes slowly and reading the Start menu shortcuts takes a moment
SHOWN = 20
PROGRAMS = "{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}"  # programs opened; the other record (shortcuts) has no time
TRACKING = "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced"
PACKAGES = ("Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\CurrentVersion\\AppModel\\Repository\\"
            "Packages")
WINDOWS_APPS = {"microsoft.windows.explorer": "explorer", "microsoft.windows.shell.rundialog": "run",
                "microsoft.windows.controlpanel": "control", "windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft"
                ".windows.immersivecontrolpanel": "settings"}

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return dict(_cache["data"], checked=time.time())


def _program(name, **facts):
    """None means unknown. `focus` is in seconds, `last` in seconds since 1970."""
    program = {"name": name, "app": "", "path": "", "focus": None, "runs": None, "score": None, "last": None}
    program.update(facts)
    return program


# ---------- Windows ----------

def _windows():
    records = read_records(_count_values())
    shortcuts = unused._shortcuts() if records else []
    packages = _packages() if records else {}
    merged = {}
    for r in records:
        name, app, path = _name_of(r["what"], shortcuts, packages)
        key = (path or name).lower()
        p = merged.setdefault(key, _program(name, app=app, path=path, focus=0, runs=0))
        p["focus"] += r["focus"]
        p["runs"] += r["runs"]
        p["last"] = max(p["last"] or 0, r["last"] or 0) or None
    programs = sorted(merged.values(), key=lambda p: (-p["focus"], -p["runs"], p["name"].lower()))
    last = [r["last"] for r in records if r["last"]]
    return {"system": "windows", "source": "userassist" if records else None, "programs": programs,
            "oldest": min(last) if last else None, "tracking": _tracking()}


def _count_values():
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{unused.USERASSIST}\\{PROGRAMS}\\Count") as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                found.append((name, value))
    except OSError:
        pass
    return found


def read_records(values):
    """[(rot13 name, data)] -> [{what, runs, focus, last}], for the 72-byte records of Windows 7 and later."""
    records = []
    for name, value in values:
        if not isinstance(value, bytes) or len(value) < 68:
            continue
        what = codecs.decode(name, "rot13")
        if what.startswith("UEME_"):
            continue  # Windows' own bookkeeping
        runs, _, focus_ms = struct.unpack_from("<III", value, 4)
        filetime = struct.unpack_from("<Q", value, 60)[0]
        last = filetime / 10**7 - unused.EPOCH if filetime else None
        if not runs and not focus_ms:
            continue
        records.append({"what": unused._resolve(what), "runs": runs, "focus": focus_ms / 1000,
                        "last": last if last and last > 0 else None})
    return records


def _tracking():
    """False if "Let Windows track app launches" is off: then nothing new is recorded."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TRACKING) as key:
            return winreg.QueryValueEx(key, "Start_TrackProgs")[0] != 0
    except OSError:
        return True  # not set: Windows records by default


def _packages():
    """{family: full name} of the Store apps of this person."""
    found = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PACKAGES) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                full = winreg.EnumKey(key, i)
                found[unused._family(full).lower()] = full
    except OSError:
        pass
    return found


def _name_of(what, shortcuts, packages):
    """(name, app id, program path) of what a record stands for."""
    if os.path.isabs(what) or re.match(r"\{[0-9A-Fa-f-]{36}\}", what):
        return _file_name(what), "", what
    known = WINDOWS_APPS.get(what.lower())
    if known:
        return f"windows:{known}", what, ""
    if "!" in what:
        family = what.split("!")[0]
        name = _store_name(packages[family.lower()]) if family.lower() in packages else ""
        return name or _readable(family.split("_")[0]), what, ""
    shortcut = _shortcut_of(what, shortcuts)
    if shortcut:
        return shortcut["name"], what, shortcut["target"]
    if "._crx_" in what:
        return "webapp:" + what.split(".")[0], what, ""
    return _readable(what), what, ""


def _shortcut_of(app, shortcuts):
    """The Start menu shortcut that carries exactly this app id, which it keeps with its length before it."""
    wide = app.encode("utf-16-le")
    exact = struct.pack("<I", len(app) + 1) + wide + b"\0\0"
    return next((s for s in shortcuts if exact in s["data"]), None)


def _file_name(path):
    executable = os.path.basename(path)
    entry = catalog().find(executable)
    if entry:
        return f"catalog:{entry['id']}"
    description = exe_details(path)[0] if os.path.isfile(path) else ""
    return description or os.path.splitext(executable)[0] or path


def _readable(app):
    """An app id without its maker: 'Company.SomeApp.Client' -> 'Some App Client', 'electron.app.Thing' -> 'Thing'."""
    parts = [p for p in re.sub(r"^electron\.app\.", "", app, flags=re.I).split(".") if p]
    words = " ".join(parts[1:] if len(parts) > 1 else parts) or app
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", words)


def _store_name(full):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{PACKAGES}\\{full}") as key:
            name = str(winreg.QueryValueEx(key, "DisplayName")[0])
    except OSError:
        return ""
    if name.startswith("ms-resource:"):
        resource = name[len("ms-resource:"):]
        package = full.split("_")[0]
        if not resource.startswith("//"):
            resource = f"//{package}/Resources/{resource.lstrip('/')}"
        name = _indirect(f"@{{{full}?ms-resource:{resource}}}")
    return "" if name.startswith(("ms-resource:", "@{")) else name


def _indirect(text):
    """Windows' translation of a Store app's name, in the language of Windows."""
    found = ctypes.create_unicode_buffer(512)
    if ctypes.windll.shlwapi.SHLoadIndirectString(text, found, 512, None) != 0:
        return ""
    return found.value


# ---------- Linux: the scores the desktop keeps to sort its apps ----------

def _linux(home=None):
    home = home or os.path.expanduser("~")
    for source, read in (("gnome", _gnome), ("kde", _kde)):
        programs = read(home)
        if programs is not None:
            for p in programs:
                p["name"] = _desktop_name(p["app"], home) or p["app"].removesuffix(".desktop")
            programs.sort(key=lambda p: (-p["score"], p["name"].lower()))
            return {"system": "linux", "source": source, "programs": programs,
                    "oldest": None, "tracking": True}
    return {"system": "linux", "source": None, "programs": [], "oldest": None, "tracking": True}


def _gnome(home):
    path = os.path.join(home, ".local/share/gnome-shell/application_state")
    try:
        tree = ElementTree.parse(path)
    except (OSError, ElementTree.ParseError):
        return None
    found = {}
    for a in tree.iter("application"):
        app, score = a.get("id", ""), _float(a.get("score"))
        if not app or not score:
            continue
        p = found.setdefault(app, _program(app, app=app, score=0))
        p["score"] += score
        last = _float(a.get("last-seen"))
        p["last"] = max(p["last"] or 0, last) or None
    return list(found.values())


def _kde(home):
    path = os.path.join(home, ".local/share/kactivitymanagerd/resources/database")
    if not os.path.isfile(path):
        return None
    rows = None
    for mode in ("ro", "ro&immutable=1"):  # immutable reads even while KDE holds the file open
        try:
            db = sqlite3.connect(f"file:{path}?mode={mode}", uri=True, timeout=1)
            try:
                rows = db.execute("SELECT targettedResource, cachedScore, lastUpdate FROM ResourceScoreCache "
                                  "WHERE targettedResource LIKE 'applications:%'").fetchall()
            finally:
                db.close()
            break
        except sqlite3.Error:
            continue
    if rows is None:
        return None
    found = {}
    for resource, score, last in rows:
        app = str(resource).split(":", 1)[1]
        p = found.setdefault(app, _program(app, app=app, score=0))
        p["score"] += _float(score)
        p["last"] = max(p["last"] or 0, _float(last)) or None
    return [p for p in found.values() if p["score"]]


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _desktop_name(app, home):
    folders = [os.path.join(home, ".local/share/applications"), "/usr/local/share/applications",
               "/usr/share/applications", "/var/lib/flatpak/exports/share/applications",
               os.path.join(home, ".local/share/flatpak/exports/share/applications"), "/var/lib/snapd/desktop/applications"]
    for folder in folders:
        values = _ini(pathlib.Path(folder, app)).get("Desktop Entry", {})
        if values.get("Name"):
            return values["Name"]
    return ""


# ---------- in words ----------

def name(p, lang):
    """Names the catalogue or PCscopio knows are kept as ids until the language is known."""
    if p["name"].startswith("catalog:"):
        entry = catalog().entries.get(p["name"][len("catalog:"):])
        return entry["name"][lang] if entry else p["name"]
    if p["name"].startswith("windows:"):
        return t(lang, "timespent.app." + p["name"][len("windows:"):])
    if p["name"].startswith("webapp:"):
        return t(lang, "timespent.app.webapp", browser=p["name"][len("webapp:"):])
    return p["name"]


def tell(data, lang):
    now = data["checked"]
    programs = data["programs"]
    windows_ = data["system"] == "windows"
    measure = "focus" if windows_ else "score"
    top = max((p[measure] or 0 for p in programs), default=0)
    rows = []
    for p in programs:
        value = p[measure] or 0
        if windows_:
            amount = usage._hours(value / 60, lang) if value >= 60 else t(lang, "timespent.under_minute")
        else:
            amount = number(value, lang)
        details = []
        if p["runs"]:
            details.append(t(lang, "timespent.runs.one" if p["runs"] == 1 else "timespent.runs", n=number(p["runs"], lang)))
        if p["last"]:
            details.append(t(lang, "timespent.last", ago=unused._ago(p["last"], now, lang)))
        rows.append({"name": name(p, lang), "path": p["path"], "amount": amount,
                     "share": round(value / top, 3) if top else 0, "details": ", ".join(details)})
    facts, notes = [], []
    if windows_ and programs:
        total = sum(p["focus"] for p in programs)
        facts = [[t(lang, "timespent.fact.total"), usage._hours(total / 60, lang)],
                 [t(lang, "timespent.fact.programs"), number(len(programs), lang)]]
        if data["oldest"]:
            facts.append([t(lang, "timespent.fact.oldest"), _date(data["oldest"], lang)])
    if not programs:
        headline = t(lang, f"timespent.headline.none.{data['system']}")
    elif windows_ and not programs[0]["focus"]:
        headline = t(lang, "timespent.headline.no_time")
    else:
        headline = t(lang, f"timespent.headline.{data['system']}", name=rows[0]["name"], amount=rows[0]["amount"])
    if windows_:
        notes.append(t(lang, "timespent.note.what"))
        notes.append(t(lang, "timespent.note.since"))
        if not data["tracking"]:
            notes.append(t(lang, "timespent.note.off"))
        notes.append(t(lang, "timespent.note.privacy"))
    else:
        notes.append(t(lang, f"timespent.note.linux.{data['source'] or 'none'}"))
    return {"headline": headline, "intro": t(lang, f"timespent.intro.{data['system']}"), "programs": rows[:SHOWN],
            "more": max(len(rows) - SHOWN, 0), "facts": facts, "notes": notes, "system": data["system"]}


def _date(seconds, lang):
    local = time.localtime(seconds)
    return t(lang, "timespent.date", day=local.tm_mday, month=t(lang, f"usage.month.{local.tm_mon}"),
             year=local.tm_year)


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["intro"])
    print()
    for p in told["programs"][:None if everything else 10]:
        bar = "#" * max(round(p["share"] * 20), 1 if p["share"] else 0)
        print(f"  {p['amount']:>14}  {bar:<20}  {bold(p['name'])}")
        if everything and p["details"]:
            paragraph(p["details"], 40)
    if told["more"] and everything:
        paragraph(t(lang, "timespent.more", n=told["more"]), 2)
    if told["facts"]:
        print()
        for label, value in told["facts"]:
            print(f"{label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
