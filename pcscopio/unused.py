"""Programs you don't use: installed programs and when they were last opened, from what the system already keeps."""
import codecs
import glob
import gzip
import json
import os
import re
import shutil
import struct
import subprocess
import threading
import time

import psutil

from . import _knownfolders as known
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import number, size, t

if WINDOWS:
    import winreg

CACHE = 600          # seconds: programs are installed and opened rarely
OLD = 90 * 86400     # not opened in this long: "not used"
NEW = 30 * 86400     # installed less than this long ago: too soon to say
# Pieces other programs or devices need. Nobody opens them, so they would always look unused.
PARTS = re.compile(r"redistributable|runtime|tiempo de ejecuci|\bdriver|controlador|\.net\b|\bsdk\b|visual c\+\+|"
                   r"directx|physx|webview2|framework|update health|hotfix|service pack|language pack|"
                   r"paquete de idioma|\bplug-?in|\bcodec|\bextension\b|\bextensi[oó]n\b|helper|database engine|motor de base|"
                   r"development kit|compatibility|gameinput|xbox service|online services|virtual audio|\bprinter\b|"
                   r"impresora|\bapi\b|\bcli\b|steamworks|proton|steam linux runtime|^lib|-dev$|-common$|-data$", re.I)
UNINSTALL = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
USERASSIST = "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\UserAssist"
# Programs opened from a folder or the desktop, and those opened from a shortcut.
RECORDS = ("{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}", "{F4E57C4B-2036-45F0-A9AB-443BCFE33D9F}")
MICROSOFT = ("8wekyb3d8bbwe", "cw5n1h2txyewy")  # the publisher codes of the apps that come with Windows
EPOCH = 11644473600  # seconds from 1601 (Windows) to 1970

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        data = _cache["data"]
    running = _running()
    programs = [dict(p, now=any(_inside(r, f) for f in p["folders"] for r in running)) for p in data["programs"]]
    return dict(data, programs=programs, checked=time.time())


def _program(kind, name, **known_facts):
    """One installed program. None means unknown. Times are seconds since 1970."""
    program = {"kind": kind, "name": name, "publisher": "", "size": None, "installed": None, "last_used": None,
               "untouched_since": None, "folders": [], "package": "", "now": False}
    program.update(known_facts)
    return program


def _running():
    paths = set()
    for p in psutil.process_iter(["exe"]):
        if p.info["exe"]:
            paths.add(p.info["exe"])
    return paths


def _inside(path, folder):
    path, folder = os.path.normcase(path), os.path.normcase(folder).rstrip("\\/")
    return bool(folder) and path.startswith(folder + os.sep)


def plain(name):
    """'Oracle VirtualBox 7.2.24 (64-bit)' -> 'oracle virtualbox'"""
    name = re.sub(r"\(.*?\)|\[.*?\]|\bv?\d+(\.\d+)+\w*|\b(x64|x86|64-bit|32-bit|version)\b", " ", name.lower())
    return " ".join(re.sub(r"[^\w+]+", " ", name).split())


def _same_name(a, b):
    a, b = plain(a), plain(b)
    if not a or not b:
        return False
    short, long = sorted((a, b), key=len)
    return a == b or len(short) >= 4 and long.startswith(short + " ")


# ---------- Windows ----------

def _windows():
    records, since = _records()
    shortcuts = _shortcuts()
    records = [_explain(r, shortcuts) for r in records]
    programs, parts = _installed()
    programs += _store()
    steam, steam_parts = _steam()
    programs = [p for p in programs if not p.pop("steam", None) or not steam] + steam
    for p in programs:
        p["folders"] = list(dict.fromkeys(p["folders"] + [os.path.dirname(s["target"]) for s in shortcuts if (
            s["target"] and _same_name(s["name"], p["name"]) and not _system(s["target"]))]))
        for record in records:
            if _belongs(record, p):
                p["last_used"] = max(p["last_used"] or 0, record["when"]) or None
    return {"system": "windows", "programs": programs, "parts": parts + steam_parts, "since": since,
            "store": True, "manager": None}


def _records():
    """What Explorer remembers about each program it opened: ([{what, when}], the oldest date)."""
    found = []
    for guid in RECORDS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{USERASSIST}\\{guid}\\Count") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    name, value, _ = winreg.EnumValue(key, i)
                    if not isinstance(value, bytes) or len(value) < 68:
                        continue
                    filetime = struct.unpack_from("<Q", value, 60)[0]
                    when = filetime / 10**7 - EPOCH if filetime else 0
                    if when > 0:
                        found.append({"what": _resolve(codecs.decode(name, "rot13")), "when": when})
        except OSError:
            continue
    when = [r["when"] for r in found]
    return found, min(when) if when else None


def _resolve(path):
    """'{GUID}\\VideoLAN\\VLC\\vlc.exe' -> 'C:\\Program Files\\VideoLAN\\VLC\\vlc.exe'"""
    m = re.match(r"(\{[0-9A-Fa-f-]{36}\})(.*)", path)
    if m:
        folder = known.known_folder(m.group(1))
        return folder + m.group(2) if folder else path
    return path


def _shortcuts():
    """The shortcuts of the Start menu: name, the program they open, and their bytes to find app names in."""
    found = []
    from .startup import read_shortcut
    for variable in ("APPDATA", "PROGRAMDATA"):
        base = os.path.join(os.environ.get(variable, ""), "Microsoft\\Windows\\Start Menu\\Programs")
        for path in glob.glob(os.path.join(glob.escape(base), "**", "*.lnk"), recursive=True)[:2000]:
            try:
                with open(path, "rb") as file:
                    data = file.read(65536)
                target = read_shortcut(data)[0]
            except (OSError, struct.error, UnicodeError, ValueError, IndexError):
                continue
            found.append({"name": os.path.splitext(os.path.basename(path))[0], "path": path,
                          "target": os.path.expandvars(target) if target else "", "data": data})
    return found


def _explain(record, shortcuts):
    """Adds to a record the programs and names it stands for, so each program is matched quickly."""
    what = record["what"]
    record["paths"], record["names"] = [], []
    if what.lower().endswith(".lnk"):
        target = next((s["target"] for s in shortcuts if os.path.normcase(s["path"]) == os.path.normcase(what)), "")
        record["paths"] = [target] if target else []
        record["names"] = [os.path.splitext(os.path.basename(what))[0]]
    elif os.path.isabs(what):
        record["paths"] = [what]
    elif "!" not in what and "://" not in what:
        # An app name such as "Brave": the Start menu shortcut that carries it says which program it is.
        wide = what.encode("utf-16-le")
        for s in shortcuts:
            if wide in s["data"]:
                record["paths"] += [s["target"]] if s["target"] else []
                record["names"].append(s["name"])
    return record


def _belongs(record, program):
    what = record["what"].lower()
    if program["kind"] == "store":
        family = program["package"].lower()
        return what.startswith(family + "!") or "\\windowsapps\\" in what and (
            _family(what.split("\\windowsapps\\")[1].split("\\")[0]) == family)
    if program["kind"] == "steam" and what == f"steam://rungameid/{program['package']}":
        return True
    return any(_inside(path, f) for path in record["paths"] for f in program["folders"]) or any(
        _same_name(name, program["name"]) for name in record["names"])


def _family(full):
    """'name_version_architecture_resource_publisher' -> 'name_publisher'"""
    parts = full.split("_")
    return f"{parts[0]}_{parts[-1]}" if len(parts) > 1 else full


def _system(path):
    path = os.path.normcase(path)
    roots = [os.environ.get("SystemRoot", "C:\\Windows"), os.path.join(os.environ.get("ProgramData", ""), "Package Cache"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Package Cache")]
    return any(path.startswith(os.path.normcase(r) + os.sep) for r in roots if r) or "\\installer\\" in path


def _broad(folder):
    """Folders that hold many programs, such as Program Files: they say nothing about one of them."""
    folder = os.path.normcase(folder.rstrip("\\/"))
    roots = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA",
                                              "LOCALAPPDATA", "SystemRoot", "SystemDrive", "USERPROFILE")]
    roots.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"))
    return not folder or len(folder) <= 3 or folder in {os.path.normcase(r.rstrip("\\/")) for r in roots if r}


def _folder_of(value):
    """The folder of the program in a registry value such as '"C:\\a\\b.exe",0'."""
    value = os.path.expandvars((value or "").strip())
    m = re.match(r'"([^"]+)"|(.+?\.(?:exe|ico|dll))\b', value, re.I)
    path = (m.group(1) or m.group(2)) if m else value
    path = path.split(",")[0].strip()
    if not os.path.isabs(path) or _system(path):
        return ""
    folder = path if not os.path.splitext(path)[1] else os.path.dirname(path)
    return "" if _broad(folder) else os.path.normpath(folder)


def _installed():
    programs, parts, seen = [], 0, set()
    budget = time.monotonic() + 1.5  # seconds to add up folders of programs that don't say their size
    places = [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
              (winreg.HKEY_CURRENT_USER, 0)]
    for root, view in places:
        try:
            key = winreg.OpenKey(root, UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    name = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, name) as entry:
                        values = {}
                        for j in range(winreg.QueryInfoKey(entry)[1]):
                            value_name, value, _ = winreg.EnumValue(entry, j)
                            values[value_name] = value
                        changed = winreg.QueryInfoKey(entry)[2] / 10**7 - EPOCH
                except OSError:
                    continue
                shown = str(values.get("DisplayName") or "").strip()
                if (not shown or values.get("SystemComponent") == 1 or values.get("ParentKeyName")
                        or not values.get("UninstallString") or str(values.get("ReleaseType", "")).lower() in (
                            "update", "hotfix", "security update") or (shown.lower(), view) in seen):
                    continue
                seen.add((shown.lower(), view))
                if PARTS.search(shown):
                    parts += 1
                    continue
                location = _folder_of(values.get("InstallLocation"))
                folders = [f for f in (location, _folder_of(values.get("DisplayIcon")),
                                       _folder_of(values.get("UninstallString"))) if f]
                estimated = values.get("EstimatedSize")
                if not (isinstance(estimated, int) and estimated > 0) and location and time.monotonic() < budget and \
                        not name.startswith("Steam App "):
                    measured = _folder_size(location)  # the program didn't say: add up its own folder
                    estimated = measured // 1024 if measured else None
                programs.append(_program(
                    "desktop", shown, publisher=str(values.get("Publisher") or "").strip(),
                    size=estimated * 1024 if isinstance(estimated, int) and estimated > 0 else None,
                    installed=_date(values.get("InstallDate")) or changed, folders=list(dict.fromkeys(folders)),
                    steam=name.startswith("Steam App ")))
    return programs, parts


def _date(text):
    try:
        return time.mktime(time.strptime(str(text), "%Y%m%d"))
    except (ValueError, OverflowError):
        return None


def _store():
    """Apps from the Microsoft Store, except those that come with Windows."""
    shell = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32\\WindowsPowerShell\\v1.0\\powershell.exe")
    command = ("Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.IsResourcePackage -and "
               "-not $_.NonRemovable -and $_.SignatureKind -eq 'Store' } | "
               "Select-Object Name,PackageFullName,PackageFamilyName,InstallLocation | ConvertTo-Json -Compress")
    try:
        answer = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True,
                                timeout=30, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        found = json.loads(answer.stdout or b"[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    programs = []
    for app in [found] if isinstance(found, dict) else found:
        family, folder = app.get("PackageFamilyName") or "", app.get("InstallLocation") or ""
        if not family or family.endswith(MICROSOFT) or not os.path.isdir(folder) or not _has_window(folder):
            continue
        try:
            installed = os.stat(folder).st_ctime
        except OSError:
            installed = None
        programs.append(_program("store", _store_name(app), size=_folder_size(folder), installed=installed,
                                 folders=[folder], package=family))
    return programs


def _has_window(folder):
    """Whether the app shows up in the Start menu, according to its manifest."""
    try:
        with open(os.path.join(folder, "AppxManifest.xml"), encoding="utf-8", errors="replace") as file:
            manifest = file.read()
    except OSError:
        return False
    return "<Application " in manifest and 'AppListEntry="none"' not in manifest


def _store_name(app):
    key = ("Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\CurrentVersion\\AppModel\\Repository\\"
           "Packages\\" + app.get("PackageFullName", ""))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as entry:
            name = str(winreg.QueryValueEx(entry, "DisplayName")[0])
    except OSError:
        name = ""
    if name and not name.startswith(("ms-resource:", "@{")):
        return name
    # Without its own name: "Company.SomeApp" -> "Some App"
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", app.get("Name", "?").split(".")[-1])


def _folder_size(folder, limit=5000):
    total = count = 0
    for root, folders, files in os.walk(folder):
        for name in files:
            try:
                total += os.stat(os.path.join(root, name), follow_symlinks=False).st_size
            except OSError:
                pass
            count += 1
        if count > limit:
            return None  # too big to add up quickly
    return total


# ---------- Steam games: Steam itself writes when each one was last played ----------

def _steam_folders():
    if WINDOWS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Valve\\Steam") as key:
                return [os.path.normpath(winreg.QueryValueEx(key, "SteamPath")[0])]
        except OSError:
            return []
    home = os.path.expanduser("~")
    return [f for f in (os.path.join(home, ".local/share/Steam"), os.path.join(home, ".steam/steam"))
            if os.path.isdir(f)][:1]


def read_vdf(text):
    """Steam's text files: '"key" "value"' pairs and '"key" { ... }' blocks, into dictionaries."""
    stack = [{}]
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"\s*(?:"((?:[^"\\]|\\.)*)"|(\{))|(\})', text):
        if m.group(4):
            if len(stack) > 1:
                stack.pop()
        elif m.group(3):
            stack[-1][m.group(1)] = block = {}
            stack.append(block)
        else:
            stack[-1][m.group(1)] = m.group(2).replace("\\\\", "\\")
    return stack[0]


def _steam():
    programs, parts, seen = [], 0, set()
    for steam in _steam_folders():
        try:
            with open(os.path.join(steam, "steamapps", "libraryfolders.vdf"), encoding="utf-8", errors="replace") as f:
                libraries = [v.get("path", "") for v in read_vdf(f.read()).get("libraryfolders", {}).values()
                             if isinstance(v, dict)]
        except OSError:
            libraries = []
        for library in dict.fromkeys(libraries + [steam]):
            for manifest in glob.glob(os.path.join(glob.escape(library), "steamapps", "appmanifest_*.acf")):
                try:
                    with open(manifest, encoding="utf-8", errors="replace") as f:
                        app = read_vdf(f.read()).get("AppState", {})
                except OSError:
                    continue
                appid, name = app.get("appid", ""), app.get("name", "")
                if not appid or appid in seen:
                    continue
                seen.add(appid)
                if appid == "228980" or PARTS.search(name):
                    parts += 1
                    continue
                played = int(app.get("LastPlayed") or 0)
                folder = os.path.join(library, "steamapps", "common", app.get("installdir", ""))
                programs.append(_program("steam", name or appid, size=int(app.get("SizeOnDisk") or 0) or None,
                                         installed=None, last_used=played or None, package=appid,
                                         folders=[folder] if app.get("installdir") else [],
                                         untouched_since=None if played else _mtime(manifest)))
    return programs, parts


def _mtime(path):
    try:
        return os.stat(path).st_mtime
    except OSError:
        return None


# ---------- Linux: the package manager's own records ----------

BINARIES = ("usr/bin/", "usr/sbin/", "bin/", "sbin/", "usr/games/")


def _linux(root="/"):
    manager = next((m for m, f in (("apt", "var/lib/dpkg/status"), ("pacman", "var/lib/pacman/local"))
                    if os.path.exists(os.path.join(root, f))), "dnf" if shutil.which("rpm") else None)
    read = {"apt": _dpkg, "pacman": _pacman, "dnf": _rpm}.get(manager)
    programs, parts = read(root) if read else ([], 0)
    atime = _atime_works(os.path.join(root, "usr/bin"))
    for p in programs:
        files = p.pop("files")
        if atime:
            p["last_used"], p["untouched_since"] = _last_access(root, files)
    steam, steam_parts = _steam()
    return {"system": "linux", "programs": programs + steam, "parts": parts + steam_parts, "since": None,
            "store": False, "manager": manager, "atime": atime}


def _is_program(files):
    """It has something to open: a command or an entry in the applications menu."""
    return any(f.startswith(BINARIES) and not f.endswith("/") or f.startswith("usr/share/applications/") and
               f.endswith(".desktop") for f in files)


def _dpkg(root):
    auto, initial = set(), set()
    try:
        with open(os.path.join(root, "var/lib/apt/extended_states"), encoding="utf-8", errors="replace") as f:
            for block in f.read().split("\n\n"):
                fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
                if fields.get("Auto-Installed") == "1":
                    auto.add(fields.get("Package"))
    except OSError:
        pass
    try:  # what came with the system when it was installed
        with gzip.open(os.path.join(root, "var/log/installer/initial-status.gz"), "rt", errors="replace") as f:
            initial = set(re.findall(r"^Package: (\S+)", f.read(), re.M))
    except (OSError, EOFError):
        pass
    programs, parts = [], 0
    try:
        with open(os.path.join(root, "var/lib/dpkg/status"), encoding="utf-8", errors="replace") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return [], 0
    for block in blocks:
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line[0].isspace())
        name = fields.get("Package", "")
        if not name or not fields.get("Status", "").endswith(" installed") or name in auto or name in initial:
            continue
        if fields.get("Priority") in ("required", "important", "standard") or fields.get("Essential") == "yes":
            continue
        files = _list(root, name, fields.get("Architecture", ""))
        if not _is_program(files) or PARTS.search(name) or fields.get("Section", "").endswith(("libs", "kernel")):
            parts += 1
            continue
        size_kb = fields.get("Installed-Size", "")
        programs.append(_program("package", name, package=name, files=files,
                                 size=int(size_kb) * 1024 if size_kb.isdigit() else None,
                                 installed=_mtime(os.path.join(root, f"var/lib/dpkg/info/{name}.list"))))
    return programs, parts


def _list(root, name, architecture):
    for file in (f"{name}.list", f"{name}:{architecture}.list"):
        try:
            with open(os.path.join(root, "var/lib/dpkg/info", file), encoding="utf-8", errors="replace") as f:
                return [line.strip().lstrip("/") for line in f if line.strip() not in ("", "/.")]
        except OSError:
            continue
    return []


def _pacman(root):
    programs, parts = [], 0
    for folder in glob.glob(os.path.join(glob.escape(root), "var/lib/pacman/local/*/")):
        try:
            with open(os.path.join(folder, "desc"), encoding="utf-8", errors="replace") as f:
                desc = dict(re.findall(r"%(\w+)%\n([^\n]*)", f.read()))
            with open(os.path.join(folder, "files"), encoding="utf-8", errors="replace") as f:
                files = [line.strip() for line in f if line.strip() and not line.startswith("%")]
        except OSError:
            continue
        if desc.get("REASON") == "1":  # installed only because another package needs it
            continue
        name = desc.get("NAME", "")
        if not _is_program(files) or PARTS.search(name):
            parts += 1
            continue
        programs.append(_program("package", name, package=name, files=files,
                                 size=int(desc["SIZE"]) if desc.get("SIZE", "").isdigit() else None,
                                 installed=int(desc["INSTALLDATE"]) if desc.get("INSTALLDATE", "").isdigit() else None))
    return programs, parts


def _rpm(root):
    """rpm doesn't say who asked for a package: those installed after the system itself are the person's."""
    try:
        answer = subprocess.run([shutil.which("rpm"), "-qa", "--qf", "%{NAME}\t%{SIZE}\t%{INSTALLTIME}\t[%{FILENAMES},]\n"],
                                capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError, TypeError):
        return [], 0
    rows = [line.split("\t") for line in answer.stdout.decode("utf-8", "replace").splitlines()]
    rows = [r for r in rows if len(r) == 4 and r[2].isdigit()]
    if not rows:
        return [], 0
    first = min(int(r[2]) for r in rows)
    programs, parts = [], 0
    for name, length, installed, files in rows:
        if int(installed) < first + 86400:
            continue
        files = [f.lstrip("/") for f in files.split(",") if f]
        if not _is_program(files) or PARTS.search(name):
            parts += 1
            continue
        programs.append(_program("package", name, package=name, files=files, installed=int(installed),
                                 size=int(length) if length.isdigit() else None))
    return programs, parts


def _atime_works(folder):
    """Linux writes when a file was last read, unless the disk is mounted with "noatime"."""
    best, options = "", ""
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) > 3 and folder.startswith(parts[1].rstrip("/") + "/") and len(parts[1]) >= len(best):
                    best, options = parts[1], parts[3]
    except OSError:
        return False
    return "noatime" not in options.split(",")


def _last_access(root, files):
    """(last use, or None) and (unused since installed or updated, or None), from its commands."""
    used = untouched = None
    for f in files:
        if not f.startswith(BINARIES):
            continue
        try:
            s = os.stat(os.path.join(root, f))
        except OSError:
            continue
        if not os.path.isfile(os.path.join(root, f)):
            continue
        if s.st_atime > s.st_ctime + 60:
            used = max(used or 0, s.st_atime)
        else:
            untouched = max(untouched or 0, s.st_ctime)
    return used, None if used else untouched


# ---------- in words ----------

def _ago(seconds, now, lang):
    days = max(int((now - seconds) // 86400), 0)
    if days < 1:
        return t(lang, "unused.ago.today")
    if days < 60:
        return t(lang, "unused.ago.day" if days == 1 else "unused.ago.days", n=days)
    if days < 730:
        return t(lang, "unused.ago.months", n=days // 30)
    return t(lang, "unused.ago.years", n=number(days / 365, lang, 1 if days < 3650 else 0))


def tell(data, lang):
    now = data["checked"]
    sections = {"unused": [], "unknown": [], "used": []}
    for p in data["programs"]:
        last, untouched = p["last_used"], p["untouched_since"]
        if p["now"]:
            group, when = "used", t(lang, "unused.when.now")
        elif last:
            group = "unused" if now - last > OLD else "used"
            when = t(lang, "unused.when.last", ago=_ago(last, now, lang))
        elif untouched:
            group = "unused" if now - untouched > OLD else "used"
            when = t(lang, "unused.when.untouched", ago=_ago(untouched, now, lang))
        elif p["installed"] and now - p["installed"] < NEW:
            group, when = "used", t(lang, "unused.when.new", ago=_ago(p["installed"], now, lang))
        else:
            group, when = "unknown", t(lang, "unused.when.unknown")
        kind = p["kind"] if p["kind"] != "package" else "package." + (data["manager"] or "apt")
        sections[group].append({
            "id": f"{p['kind']}:{p['package'] or p['name']}", "name": p["name"], "publisher": p["publisher"],
            "size": p["size"] or 0, "size_text": size(p["size"], lang) if p["size"] else t(lang, "unused.no_size"),
            "when": when, "installed_text": t(lang, "unused.installed", ago=_ago(p["installed"], now, lang))
            if p["installed"] and not p["last_used"] else "",
            "how": t(lang, "unused.how." + kind, name=p["name"], package=p["package"])})
    for programs in sections.values():
        programs.sort(key=lambda p: (-p["size"], p["name"].lower()))
    unused = sections["unused"]
    freed = sum(p["size"] for p in unused)
    if unused:
        key = "unused.headline.one" if len(unused) == 1 else "unused.headline.many"
        headline = t(lang, key, n=len(unused), size=size(freed, lang))
    elif not data["programs"]:
        headline = t(lang, "unused.headline.empty")
    elif sections["unknown"]:
        headline = t(lang, "unused.headline.unknown")
    else:
        headline = t(lang, "unused.headline.none")
    notes = [t(lang, "unused.note." + data["system"])]
    if data["system"] == "windows":
        if data["since"]:
            notes.append(t(lang, "unused.note.since", date=time.strftime(
                "%d/%m/%Y" if lang == "es" else "%Y-%m-%d", time.localtime(data["since"]))))
        notes.append(t(lang, "unused.note.admin"))
    elif not data["manager"]:
        notes.append(t(lang, "unused.note.no_manager"))
    elif not data.get("atime"):
        notes.append(t(lang, "unused.note.noatime"))
    if data["parts"]:
        notes.append(t(lang, "unused.note.parts", n=number(data["parts"], lang)))
    summary = t(lang, "unused.summary", n=number(len(data["programs"]), lang)) if data["programs"] else ""
    return {"headline": headline, "summary": summary,
            "sections": [{"id": s, "title": t(lang, "unused.section." + s), "note": t(lang, f"unused.section.{s}.note"),
                          "programs": sections[s]} for s in ("unused", "unknown", "used") if sections[s]],
            "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for section in told["sections"]:
        print("\n" + bold(section["title"]))
        paragraph(section["note"], 2)
        if section["id"] == "used" and not everything:
            paragraph(", ".join(p["name"] for p in section["programs"]), 2)
            continue
        for p in section["programs"]:
            print(f"  {p['size_text']:>8}  {bold(p['name'])}")
            paragraph(p["when"] + (" " + p["installed_text"] if p["installed_text"] else ""), 12)
            if everything:
                paragraph(p["how"], 12)
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything:
        paragraph(t(lang, "unused.cli.more"))
