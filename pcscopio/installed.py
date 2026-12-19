"""Just installed: what arrived in the last 30 days, and what arrived at the same moment as something else, from the
dates the system itself recorded. It only reads."""
import calendar
import glob
import gzip
import json
import os
import pathlib
import re
import socket
import threading
import time

from . import _apps, _browsers, startup, unused
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import LANGUAGES, number, t

if WINDOWS:
    import winreg

CACHE = 600          # seconds: things are installed rarely, and the scheduled tasks take a moment to read
DAYS = 30
TOGETHER = 10 * 60   # installed this close to each other: "at the same time"
PRECISIONS = ("minute", "day", "about")  # a time the system wrote; only a date; a file's or key's last change
EPOCH = unused.EPOCH
SUFFIXES = re.compile(r"\b(corporation|corp|incorporated|inc|ltd|limited|llc|gmbh|s\.?a|s\.?l|co|company|"
                      r"technologies|software|and its affiliates)\b\.?", re.I)

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            since = time.time() - DAYS * 86400
            items = _windows(since) if WINDOWS else _linux(since)
            _cache["data"] = {"system": "windows" if WINDOWS else "linux", "since": since,
                              "items": sorted((i for i in items if i["when"] >= since), key=lambda i: -i["when"]),
                              "admin": startup._is_admin()}
            _cache["at"] = time.monotonic()
        return dict(_cache["data"], checked=time.time())


def _item(kind, name, when, precision, **facts):
    """`when` is in seconds since 1970; `at` is the moment used to find what came together (None: not precise)."""
    item = {"kind": kind, "name": name, "names": {}, "publisher": "", "when": when, "precision": precision,
            "at": when if precision != "day" else None, "part": False, "detail": "", "run": None,
            "dependency": False}
    item.update(facts)
    return item


def _ctime(path):
    """When the file was created on Windows; on Linux, its last change (Linux doesn't keep the creation)."""
    try:
        s = os.stat(path)
    except (OSError, ValueError):
        return None
    return getattr(s, "st_birthtime", None) or (s.st_ctime if WINDOWS else s.st_mtime)


# ---------- Windows ----------

def _windows(since):
    items = _uninstall_entries()
    items += _store(since)
    items += _extensions()
    items += _startup()
    try:
        items += _tasks(since)
    except (OSError, ValueError):
        pass
    return items


def _uninstall_entries():
    items = []
    places = [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "machine"),
              (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "machine"), (winreg.HKEY_CURRENT_USER, 0, "user")]
    seen = set()
    for root, view, scope in places:
        try:
            key = winreg.OpenKey(root, unused.UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, sub) as entry:
                        values = dict(winreg.EnumValue(entry, j)[:2] for j in range(winreg.QueryInfoKey(entry)[1]))
                        changed = winreg.QueryInfoKey(entry)[2] / 10**7 - EPOCH
                except OSError:
                    continue
                program = _apps.entry_of(sub, values, scope)
                if program and (program["name"].lower(), scope) not in seen:
                    seen.add((program["name"].lower(), scope))
                    items.append(uninstall_item(program, values.get("InstallDate"), changed))
    return items


def uninstall_item(program, install_date, changed):
    """The date it was installed, if Windows kept it; else the last change of its entry, which is only "about"."""
    day = unused._date(install_date)
    kind = "part" if program["part"] else "program"
    facts = {"publisher": program["publisher"], "part": program["part"], "detail": program["version"]}
    if day:
        same_day = time.localtime(changed)[:3] == time.localtime(day)[:3]
        return _item(kind, program["name"], day, "day", at=changed if same_day else None, **facts)
    return _item(kind, program["name"], changed, "about", **facts)


def _store(since):
    """Store apps: each one's data folder is created when it is installed for this person and kept when it updates."""
    items = []
    packages = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages")
    for app in unused._store():
        when = _ctime(os.path.join(packages, app["package"]))
        if when and when >= since:
            items.append(_item("store", app["name"], when, "about", publisher=app["package"].split(".")[0]))
    return items


def _extensions():
    items = []
    for p in _browsers.profiles():
        read = _chromium_extensions if p["engine"] == "chromium" else _firefox_extensions
        for item in read(p["path"]):
            item["detail"] = p["name"] + (f" ({p['profile']})" if p.get("profile") else "")
            item["browser"] = p["browser"]
            items.append(item)
    return items


def _chromium_extensions(path):
    found = []
    for eid, s in _browsers.chromium_extensions(path).items():
        if s.get("location") == 10 or s.get("was_installed_by_default"):
            continue  # part of the browser itself
        when = chromium_time(s.get("first_install_time") or s.get("install_time"))
        if not when:
            continue
        manifest, folder = _browsers.chromium_manifest(path, eid, s)
        names = {lang: _browsers.localised(manifest.get("name"), folder, manifest, lang) or eid for lang in LANGUAGES}
        found.append(_item("extension", names[LANGUAGES[0]], when, "minute", names=names,
                           publisher=str((manifest.get("author") or {}).get("email", "") if isinstance(
                               manifest.get("author"), dict) else manifest.get("author") or "")))
    return found


def chromium_time(value):
    """Chromium writes microseconds since 1601, as text."""
    try:
        when = int(value) / 10**6 - EPOCH
    except (TypeError, ValueError):
        return None
    return when if when > 0 else None


def _firefox_extensions(path):
    found = []
    for a in _browsers.firefox_extensions(path):
        when = a.get("installDate")
        if not isinstance(when, (int, float)) or when <= 0:
            continue
        locale = a.get("defaultLocale") if isinstance(a.get("defaultLocale"), dict) else {}
        found.append(_item("extension", locale.get("name") or str(a.get("id", "")), when / 1000, "minute",
                           publisher=str(locale.get("creator") or "")))
    return found


def _startup():
    """Programs told to start with Windows: a shortcut's creation date; for the rest, when their program file
    arrived, which is only a hint (an update also brings a new file)."""
    items = []
    for s in startup._startup_folders():
        files = glob.glob(os.path.join(glob.escape(s["folder"]), glob.escape(s["name"]) + ".*"))
        when = _ctime(files[0]) if files else None
        if when:
            items.append(_item("startup", s["name"], when, "minute", publisher=s["company"], detail=s["program"]))
    for s in startup._registry() + startup._services()[0]:
        when = _ctime(s["program"]) if os.path.isabs(s["program"]) else None
        if when:
            kind = "service" if s["kind"] == "service" else "startup"
            items.append(_item(kind, s["name"], when, "about", publisher=s["company"], detail=s["program"]))
    return items


def _tasks(since):
    """Scheduled tasks say when they were created; the ones that come with Windows are left out, as in Startup."""
    import ctypes
    import subprocess
    from xml.etree import ElementTree
    tool = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "schtasks.exe")
    done = subprocess.run([tool, "/query", "/xml", "ONE"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    output = done.stdout.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", "replace")
    items = []
    for chunk in re.findall(r"<!-- \\.*? -->\s*<Task .*?</Task>", output, re.S):
        m = re.search(r"<Date>(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", chunk)
        when = _local(m.group(1).replace("T", " ")) if m else None
        if not when or when < since:
            continue
        try:
            found = startup.read_tasks(chunk)[0]
        except (ElementTree.ParseError, ValueError):
            continue
        for s in found:
            author = re.search(r"<Author>([^<]*)</Author>", chunk)
            items.append(_item("task", s["name"], when, "minute", publisher=s["company"] or (
                author.group(1).strip() if author and not author.group(1).startswith("$(") else ""),
                detail=s["program"]))
    return items


def _local(text):
    try:
        return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))
    except (ValueError, OverflowError):
        return None


# ---------- Linux ----------

def _linux(since, root="/", home=None):
    root, home = pathlib.Path(root), pathlib.Path(home or os.path.expanduser("~"))
    items = apt_history(root)
    items += dpkg_log(root, {(i["name"], int(i["when"] // 3600)) for i in items})
    items += _snaps()
    items += _flatpaks(root, home)
    items += _autostart(home)
    items += _user_units(home)
    for p in _browsers.profiles(str(home)):
        read = _chromium_extensions if p["engine"] == "chromium" else _firefox_extensions
        for item in read(p["path"]):
            items.append(dict(item, detail=p["name"], browser=p["browser"]))
    return items


def _logs(pattern):
    texts = []
    for path in sorted(glob.glob(pattern))[:4]:
        try:
            opener = gzip.open if path.endswith(".gz") else open
            with opener(path, "rt", encoding="utf-8", errors="replace") as file:
                texts.append(file.read())
        except (OSError, EOFError):
            continue
    return texts


def apt_history(root):
    """Each apt run that installed something: what was asked for, and what came with it ("automatic")."""
    items = []
    for text in _logs(str(root / "var/log/apt/history.log*")):
        items += parse_apt(text)
    return items


def parse_apt(text):
    items = []
    for block in re.split(r"\n\s*\n", text):
        start = re.search(r"^Start-Date:\s*(\d{4}-\d\d-\d\d)\s+(\d\d:\d\d:\d\d)", block, re.M)
        line = re.search(r"^Install:\s*(.+)$", block, re.M)
        if not start or not line:
            continue
        when = _local(start.group(1) + " " + start.group(2))
        if not when:
            continue
        for name, inside in re.findall(r"([^\s,(]+) \(([^)]*)\)", line.group(1)):
            items.append(_item("package", name.split(":")[0], when, "minute", run=f"apt:{int(when)}",
                               dependency="automatic" in inside, detail=inside.split(",")[0].strip()))
    return items


def dpkg_log(root, known):
    """Packages installed with dpkg itself (a .deb file opened directly), which apt's history doesn't show."""
    items = []
    for text in _logs(str(root / "var/log/dpkg.log*")):
        for day, clock, name, version in re.findall(
                r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d) install (\S+) <none> (\S+)$", text, re.M):
            when = _local(f"{day} {clock}")
            name = name.split(":")[0]
            if when and (name, int(when // 3600)) not in known:
                items.append(_item("package", name, when, "minute", detail=version, run=f"dpkg:{int(when // 600)}"))
    return items


def _snaps(path="/run/snapd.socket"):
    """snapd answers on a local socket: its list of changes, without network or administrator."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(b"GET /v2/changes?select=all HTTP/1.0\r\nHost: localhost\r\n\r\n")
            answer = b""
            while len(answer) < 4 * 2**20:
                piece = s.recv(65536)
                if not piece:
                    break
                answer += piece
    except (OSError, AttributeError):
        return []
    return read_snap_changes(answer.partition(b"\r\n\r\n")[2])


def read_snap_changes(body):
    try:
        changes = json.loads(body.decode("utf-8", "replace")).get("result") or []
    except (ValueError, AttributeError):
        return []
    items = []
    for c in changes if isinstance(changes, list) else []:
        if not isinstance(c, dict) or c.get("kind") != "install-snap" or c.get("status") != "Done":
            continue
        when = _iso(c.get("spawn-time", ""))
        for name in (c.get("data") or {}).get("snap-names") or []:
            if when:
                items.append(_item("snap", str(name), when, "minute"))
    return items


def _iso(text):
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?", str(text))
    if not m:
        return None
    try:
        parsed = time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    zone = m.group(2)
    if not zone:
        return time.mktime(parsed)
    offset = 0 if zone == "Z" else (1 if zone[0] == "+" else -1) * (int(zone[1:3]) * 3600 + int(zone[4:6]) * 60)
    return calendar.timegm(parsed) - offset


def _flatpaks(root, home):
    """The folder of a Flatpak app only changes when it is installed (updates go one level deeper)."""
    items = []
    for base in (root / "var/lib/flatpak/app", home / ".local/share/flatpak/app"):
        try:
            folders = [f for f in base.iterdir() if f.is_dir()]
        except OSError:
            continue
        for folder in folders:
            when = _ctime(str(folder))
            if when:
                items.append(_item("flatpak", folder.name, when, "about"))
    return items


def _autostart(home):
    folder = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config", "autostart")
    items = []
    for file in startup._files(folder):
        if file.suffix == ".desktop":
            when = _ctime(str(file))
            name = startup._ini(file).get("Desktop Entry", {}).get("Name", file.stem)
            if when:
                items.append(_item("autostart", name, when, "about", detail=str(file)))
    return items


def _user_units(home):
    items = []
    for file in startup._files(home / ".config/systemd/user"):
        if file.suffix in (".service", ".timer"):
            when = _ctime(str(file))
            if when:
                items.append(_item("unit", file.name, when, "about", detail=str(file)))
    return items


# ---------- what came together ----------

def maker(publisher):
    """'Example Software Inc.' -> 'example', to tell whether two things come from the same maker."""
    words = re.sub(r"[^\w\s]", " ", SUFFIXES.sub(" ", (publisher or "").lower())).split()
    return words[0] if words else ""


def batches(items):
    """Groups of things that arrived together: [{main, others: [items], extras: [items]}], newest first.
    Extras are what came from another maker than the main thing, or that apt brought along."""
    runs, single = {}, []
    for i in items:
        if i["run"]:
            runs.setdefault(i["run"], []).append(i)
        elif i["at"] is not None:
            single.append(i)
    groups = list(runs.values())
    current = []
    for i in sorted(single, key=lambda i: i["at"]):
        if current and i["at"] - current[0]["at"] > TOGETHER:
            groups.append(current)
            current = []
        current.append(i)
    if current:
        groups.append(current)
    grouped = {id(i) for g in groups for i in g}
    groups += [[i] for i in items if id(i) not in grouped]
    found = []
    for group in groups:
        group.sort(key=lambda i: i["when"])
        main = next((i for i in group if i["kind"] in ("program", "package", "snap", "flatpak", "store")
                     and not i["part"] and not i["dependency"]), group[0])
        others = [i for i in group if i is not main]
        if main["kind"] == "package":
            extras = [i for i in others if i["dependency"]]
        else:
            extras = [i for i in others if i["kind"] in ("program", "part", "store", "extension")
                      and maker(i["publisher"]) != maker(main["publisher"])]
        found.append({"main": main, "others": [i for i in others if i not in extras], "extras": extras})
    return sorted(found, key=lambda g: -g["main"]["when"])


# ---------- in words ----------

def _when(i, lang):
    local = time.localtime(i["when"])
    date = t(lang, "installed.date", day=local.tm_mday, month=t(lang, f"usage.month.{local.tm_mon}"))
    hour = time.strftime("%H:%M", local)
    if i["precision"] == "day":
        return t(lang, "installed.when.day", date=date)
    if i["precision"] == "about":
        return t(lang, f"installed.when.about.{i['kind']}" if i["kind"] in ABOUT else "installed.when.about",
                 date=date, time=hour)
    return t(lang, "installed.when.minute", date=date, time=hour)


ABOUT = ("program", "part", "store", "startup", "service", "flatpak")
HOW = {"windows": ("program", "part", "store", "extension", "startup", "service", "task"),
       "linux": ("package", "snap", "flatpak", "extension", "autostart", "unit")}


def _row(i, lang, system):
    page = ""
    if i["kind"] == "extension":
        from .extensions import PAGES
        page = PAGES.get(i.get("browser", ""), "")
    how_key = f"installed.how.{i['kind']}" + (".linux" if i["kind"] == "extension" and system == "linux" else "")
    return {"name": i["names"].get(lang) or i["name"], "kind": t(lang, f"installed.kind.{i['kind']}"),
            "publisher": i["publisher"], "when": _when(i, lang), "detail": i["detail"],
            "how": t(lang, how_key, name=i["name"], page=page or "-"),
            "part": t(lang, "installed.part") if i["part"] else ""}


def tell(data, lang):
    system = data["system"]
    groups = []
    for g in batches(data["items"]):
        groups.append({"main": _row(g["main"], lang, system),
                       "others": [_row(i, lang, system) for i in g["others"]],
                       "extras": [_row(i, lang, system) for i in g["extras"]],
                       "together": t(lang, "installed.together", name=g["main"]["names"].get(lang) or g["main"]["name"]),
                       "extras_note": t(lang, f"installed.extras.{system}" if g["main"]["kind"] != "package"
                                        else "installed.extras.apt") if g["extras"] else ""})
    n = len(data["items"])
    if not n:
        headline = t(lang, "installed.headline.none", days=DAYS)
    else:
        headline = t(lang, "installed.headline.one" if n == 1 else "installed.headline", n=number(n, lang), days=DAYS)
    bundled = sum(1 for g in groups if g["extras"])
    notes = [t(lang, f"installed.note.{system}")]
    if bundled:
        notes.insert(0, t(lang, "installed.note.bundled"))
    if any(i["precision"] == "about" for i in data["items"]):
        notes.append(t(lang, "installed.note.about"))
    if system == "windows" and not data["admin"]:
        notes.append(t(lang, "installed.note.admin"))
    return {"headline": headline, "intro": t(lang, "installed.intro", days=DAYS), "groups": groups, "notes": notes,
            "system": system}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["intro"])
    for g in told["groups"]:
        m = g["main"]
        print()
        print("  " + bold(m["name"]) + f"  ({m['kind']})")
        paragraph(", ".join(x for x in (m["when"], m["publisher"]) if x), 4)
        if m["part"]:
            paragraph(m["part"], 4)
        if everything:
            paragraph(m["how"], 4)
        for label, rows in ((t(lang, "installed.also"), g["others"]), (g["together"], g["extras"])):
            if not rows:
                continue
            paragraph(label, 4)
            for r in rows if everything or len(rows) <= 5 else rows[:5]:
                paragraph(f"- {r['name']} ({r['kind']}{', ' + r['publisher'] if r['publisher'] else ''})", 6)
            if not everything and len(rows) > 5:
                paragraph(t(lang, "installed.more", n=len(rows) - 5), 6)
        if g["extras_note"]:
            paragraph(g["extras_note"], 4)
    print()
    for note in told["notes"]:
        paragraph(note)
        print()
