"""Sources: where the installed programs came from (Store, installers, winget; apt, snap, flatpak, AppImage and the
sources added to the package manager). It only reads lists and folder names, and never contacts the network."""
import contextlib
import glob
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse

from . import _apps
from .console import bold, paragraph
from .monitor import WINDOWS
from .texts import number, t
from .unused import MICROSOFT, _has_window, _store_name

CACHE = 600  # seconds: programs are installed rarely, and the Store list takes a few seconds
FOLD = 12    # a list longer than this starts folded
SNAP_PIECES = re.compile(r"^(core\d*|snapd|bare|gnome-[\d-]+|gtk2?-common-themes|kde-frameworks-.+|mesa-.+|gpu-.+)$")
DISTRO_HOSTS = re.compile(r"(^|\.)(ubuntu\.com|canonical\.com|debian\.org|linuxmint\.com|fedoraproject\.org|"
                          r"redhat\.com|centos\.org|rockylinux\.org|almalinux\.org|opensuse\.org|archlinux\.org)$")
PPA_HOSTS = ("ppa.launchpad.net", "ppa.launchpadcontent.net", "private-ppa.launchpadcontent.net")
MIRROR_PATHS = ("ubuntu", "ubuntu-ports", "debian", "debian-security", "linuxmint", "linuxmint-packages")
LIST_LIMIT = 8 * 2**20  # bytes: a bigger package list is a distribution's own, not an added source

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return dict(_cache["data"], checked=time.time())


def _group(group_id, items=(), count=None, pieces=0):
    """items: [{name, detail}]. count is for groups too big to list, such as the packages of Linux."""
    items = sorted(items, key=lambda i: i["name"].lower())
    return {"id": group_id, "items": items, "count": len(items) if count is None else count, "pieces": pieces}


# ---------- Windows ----------

def _windows():
    programs = _apps.installed()
    store, outside, builtin, store_read = _store()
    winget, winget_state = _winget()
    pick = [p for p in programs if not p["part"]]
    groups = [
        _group("store", store), _group("outside", outside),
        _group("machine", [_item(p) for p in pick if p["scope"] == "machine" and not p["steam"]]),
        _group("user", [_item(p) for p in pick if p["scope"] == "user" and not p["steam"]]),
        _group("steam", [_item(p) for p in pick if p["steam"]]),
        _group("winget", [{"name": n, "detail": ""} for n in winget]),
        _group("scoop", _folder_names(_scoop_folders())),
        _group("chocolatey", _folder_names(_chocolatey_folders(), skip=("chocolatey",))),
    ]
    return {"system": "windows", "groups": groups, "builtin": builtin, "store_read": store_read,
            "winget": winget_state, "parts": sum(1 for p in programs if p["part"]), "repos": [], "remotes": [],
            "manager": ""}


def _item(p):
    return {"name": p["name"], "detail": p["publisher"]}


def _store():
    """(Store apps, app packages from outside the Store, how many came with Windows or are Microsoft's, read?)."""
    from ._security import as_list, powershell
    found = powershell(
        "Get-AppxPackage | Where-Object { -not $_.IsFramework -and -not $_.IsResourcePackage -and -not $_.IsBundle "
        "-and -not $_.NonRemovable } | Select-Object Name,PackageFullName,PackageFamilyName,InstallLocation,"
        "@{n='Kind';e={[string]$_.SignatureKind}} | ConvertTo-Json -Compress", timeout=30)
    if found is None:
        return [], [], 0, False
    store, outside, builtin = [], [], 0
    for app in as_list(found):
        family, kind = app.get("PackageFamilyName") or "", app.get("Kind") or ""
        if not family:
            continue
        if kind == "System" or kind == "Store" and family.endswith(MICROSOFT):
            builtin += 1
            continue
        folder = app.get("InstallLocation") or ""
        if not os.path.isdir(folder) or not _has_window(folder):
            continue  # pieces with no window of their own
        (store if kind == "Store" else outside).append({"name": _store_name(app), "detail": ""})
    return store, outside, builtin, True


def _winget():
    """(names, "read" / "none" / "unreadable"): what winget remembers installing, from its own record on disk."""
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages", "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe",
                        "LocalState")
    files = [p for p in (os.path.join(base, s, "installed.db") for s in ("Microsoft.Winget.Source_8wekyb3d8bbwe",
                                                                       "StoreEdgeFD")) if os.path.isfile(p)]
    if not files:
        return [], "none"
    try:
        import sqlite3
    except ImportError:
        return [], "unreadable"
    names = set()
    for path in files:
        try:
            # Read only, without locking: winget may be writing it.
            with contextlib.closing(sqlite3.connect(
                    "file:" + urllib.parse.quote(path.replace("\\", "/")) + "?mode=ro&immutable=1", uri=True)) as db:
                names.update(r[0] for r in db.execute(
                    "SELECT DISTINCT names.name FROM manifest JOIN names ON manifest.name = names.rowid") if r[0])
        except sqlite3.Error:
            return [], "unreadable"
    return sorted(names), "read"


def _scoop_folders():
    home = os.environ.get("SCOOP") or os.path.join(os.path.expanduser("~"), "scoop")
    shared = os.environ.get("SCOOP_GLOBAL") or os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "scoop")
    return [os.path.join(home, "apps"), os.path.join(shared, "apps")]


def _chocolatey_folders():
    return [os.path.join(os.environ.get("ChocolateyInstall") or
                         os.path.join(os.environ.get("ProgramData", "C:\\ProgramData"), "chocolatey"), "lib")]


def _folder_names(folders, skip=("scoop",)):
    names = set()
    for folder in folders:
        try:
            names.update(e.name for e in os.scandir(folder) if e.is_dir() and e.name.lower() not in skip)
        except OSError:
            continue
    return [{"name": n, "detail": ""} for n in names]


# ---------- Linux ----------

def _linux(root="/", home=None):
    home = home or os.path.expanduser("~")
    manager, installed = packages(root)
    snaps = _snaps(root)
    flat_system, flat_system_pieces = _flatpaks(os.path.join(root, "var/lib/flatpak"))
    flat_user, flat_user_pieces = _flatpaks(os.path.join(home, ".local/share/flatpak"))
    groups = [
        _group("packages", count=len(installed)),
        _group("snap", [s for s in snaps if not SNAP_PIECES.match(s["name"])],
               pieces=sum(1 for s in snaps if SNAP_PIECES.match(s["name"]))),
        _group("flatpak_system", flat_system, pieces=flat_system_pieces),
        _group("flatpak_user", flat_user, pieces=flat_user_pieces),
        _group("appimage", appimages(home)),
    ]
    codename = _codename(root)
    repos = apt_sources(root, codename) + rpm_sources(root)
    for repo in repos:
        if repo["kind"] in ("ppa", "other") and manager == "apt":
            repo["packages"] = sorted(_from_list(root, repo["prefixes"]) & installed)
    remotes = flatpak_remotes(os.path.join(root, "var/lib/flatpak"), "system") + flatpak_remotes(
        os.path.join(home, ".local/share/flatpak"), "user")
    return {"system": "linux", "groups": groups, "builtin": 0, "store_read": True, "winget": "none", "parts": 0,
            "repos": [{k: v for k, v in r.items() if k != "prefixes"} for r in repos], "remotes": remotes,
            "manager": manager}


def packages(root):
    """(package manager, the names of the packages it installed)."""
    try:
        with open(os.path.join(root, "var/lib/dpkg/status"), encoding="utf-8", errors="replace") as f:
            text = f.read()
        return "apt", set(re.findall(r"^Package: (\S+)\n(?:.+\n)*?Status: \S+ ok installed$", text, re.M))
    except OSError:
        pass
    pacman = os.path.join(root, "var/lib/pacman/local")
    if os.path.isdir(pacman):
        return "pacman", {e.name.rsplit("-", 2)[0] for e in os.scandir(pacman) if e.is_dir()}
    rpm = shutil.which("rpm")
    if rpm and root == "/":
        try:
            done = subprocess.run([rpm, "-qa", "--qf", "%{NAME}\\n"], capture_output=True, timeout=60,
                                  stdin=subprocess.DEVNULL)
            return "dnf", set(done.stdout.decode("utf-8", "replace").split())
        except (OSError, subprocess.SubprocessError):
            pass
    return "", set()


def _snaps(root):
    try:
        return [{"name": e.name, "detail": ""} for e in os.scandir(os.path.join(root, "snap"))
                if e.is_dir() and os.path.exists(os.path.join(e.path, "current"))]
    except OSError:
        return []


def _flatpaks(base):
    """(apps, how many runtimes): runtimes are the pieces apps share."""
    try:
        apps = [{"name": e.name, "detail": ""} for e in os.scandir(os.path.join(base, "app")) if e.is_dir()]
    except OSError:
        apps = []
    try:
        pieces = sum(1 for e in os.scandir(os.path.join(base, "runtime")) if e.is_dir())
    except OSError:
        pieces = 0
    return apps, pieces


def flatpak_remotes(base, scope):
    try:
        with open(os.path.join(base, "repo", "config"), encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    found = []
    for name, body in re.findall(r'^\[remote "([^"]+)"\]\n((?:[^\[].*\n?)*)', text, re.M):
        url = re.search(r"^url\s*=\s*(\S+)", body, re.M)
        found.append({"name": name, "host": _host(url.group(1)) if url else "", "scope": scope})
    return found


def appimages(home):
    names = set()
    for folder in (os.path.join(home, "Applications"), _downloads(home)):
        try:
            names.update(e.name for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(".appimage"))
        except OSError:
            continue
    return [{"name": n, "detail": ""} for n in names]


def _downloads(home):
    """The Downloads folder, which has another name in other languages."""
    try:
        with open(os.path.join(home, ".config/user-dirs.dirs"), encoding="utf-8", errors="replace") as f:
            m = re.search(r'^XDG_DOWNLOAD_DIR="(.+)"', f.read(), re.M)
        if m:
            return m.group(1).replace("$HOME", home)
    except OSError:
        pass
    return os.path.join(home, "Downloads")


def _codename(root):
    from .outdated import os_release
    return os_release(root).get("VERSION_CODENAME", "")


def _host(uri):
    try:
        return (urllib.parse.urlsplit(uri).hostname or "").lower()
    except ValueError:
        return ""


def _kind(uri, suite, codename):
    host = _host(uri)
    if not host:
        return "local"
    if host in PPA_HOSTS:
        return "ppa"
    if DISTRO_HOSTS.search(host):
        return "distro"
    path = urllib.parse.urlsplit(uri).path.strip("/").split("/")[-1].lower()
    if path in MIRROR_PATHS and (not codename or suite.split("-")[0].split("/")[0] == codename):
        return "mirror"
    return "other"


def apt_sources(root, codename=""):
    """The places apt installs from, one per host: [{host, kind, label, files, prefixes, packages}]."""
    entries = []  # (uri, suite, file)
    folder = os.path.join(root, "etc/apt/sources.list.d")
    files = [os.path.join(root, "etc/apt/sources.list")]
    files += sorted(glob.glob(os.path.join(glob.escape(folder), "*.list")))
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = re.sub(r"\[[^\]]*\]", " ", line.split("#", 1)[0]).split()
                    if len(line) >= 3 and line[0] == "deb":
                        entries.append((line[1], line[2], os.path.basename(path)))
        except OSError:
            continue
    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.sources"))):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                stanzas = re.split(r"\n\s*\n", f.read())
        except OSError:
            continue
        for stanza in stanzas:
            fields = dict((k.lower(), v.strip()) for k, v in re.findall(r"^([\w-]+):[ \t]*(.*)$", stanza, re.M))
            if "deb" not in fields.get("types", "").split() or fields.get("enabled", "yes").lower() == "no":
                continue
            for uri in fields.get("uris", "").split():
                for suite in fields.get("suites", "").split() or [""]:
                    entries.append((uri, suite, os.path.basename(path)))
    return _by_host([(uri, _kind(uri, suite, codename), file) for uri, suite, file in entries])


def rpm_sources(root):
    """The repositories of dnf, yum and zypper that are switched on."""
    entries = []
    for path in sorted(glob.glob(os.path.join(glob.escape(root), "etc/yum.repos.d/*.repo")) +
                       glob.glob(os.path.join(glob.escape(root), "etc/zypp/repos.d/*.repo"))):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                sections = re.split(r"^\[[^\]]+\]\s*$", f.read(), flags=re.M)[1:]
        except OSError:
            continue
        for body in sections:
            if re.search(r"^enabled\s*=\s*(0|false|no)\s*$", body, re.M | re.I):
                continue
            url = re.search(r"^(?:baseurl|metalink|mirrorlist)\s*=\s*(\S+)", body, re.M)
            if url:
                uri = url.group(1)
                entries.append((uri, "distro" if DISTRO_HOSTS.search(_host(uri)) else "other" if _host(uri) else
                                "local", os.path.basename(path)))
    return _by_host(entries)


def _by_host(entries):
    repos = {}
    for uri, kind, file in entries:
        host = _host(uri)
        label = host or uri
        if kind == "ppa":
            label = "ppa:" + "/".join(urllib.parse.urlsplit(uri).path.strip("/").split("/")[:2])
        repo = repos.setdefault(label, {"host": host, "kind": kind, "label": label, "files": [], "prefixes": [],
                                        "packages": []})
        if file not in repo["files"]:
            repo["files"].append(file)
        split = urllib.parse.urlsplit(uri)
        repo["prefixes"].append((split.netloc + split.path).rstrip("/").replace("/", "_") + "_")
    return list(repos.values())


def _from_list(root, prefixes):
    """The packages an added source offers, from the lists apt downloaded the last time it updated."""
    names = set()
    folder = os.path.join(root, "var/lib/apt/lists")
    try:
        files = [e for e in os.scandir(folder) if e.name.endswith("_Packages") and e.name.startswith(tuple(prefixes))]
    except OSError:
        return names
    for entry in files:
        try:
            if entry.stat().st_size > LIST_LIMIT:
                continue
            with open(entry.path, encoding="utf-8", errors="replace") as f:
                names.update(re.findall(r"^Package: (\S+)$", f.read(), re.M))
        except OSError:
            continue
    return names


# ---------- in words ----------

ORDER = {"windows": ("store", "outside", "machine", "user", "steam", "winget", "scoop", "chocolatey"),
         "linux": ("packages", "snap", "flatpak_system", "flatpak_user", "appimage")}


def tell(data, lang):
    groups = {g["id"]: g for g in data["groups"]}
    sections = []
    for gid in ORDER[data["system"]]:
        g = groups.get(gid)
        if not g or not g["count"]:
            continue
        key = "packages." + (data["manager"] or "apt") if gid == "packages" else gid
        meaning = [t(lang, f"sources.meaning.{key}")]
        if g["pieces"]:
            meaning.append(t(lang, "sources.pieces", n=number(g["pieces"], lang)))
        sections.append({"id": gid, "title": t(lang, f"sources.group.{key}", n=number(g["count"], lang)),
                         "meaning": " ".join(meaning), "items": g["items"], "fold": len(g["items"]) > FOLD})
    repos = [r for r in data["repos"] if r["kind"] in ("ppa", "other")]
    own = [r for r in data["repos"] if r["kind"] not in ("ppa", "other")]
    if repos:
        sections.append({"id": "repos", "title": t(lang, "sources.group.repos", n=number(len(repos), lang)),
                         "meaning": t(lang, "sources.meaning.repos"), "fold": False,
                         "items": [_repo(r, lang) for r in repos]})
    if own:
        sections.append({"id": "own", "title": t(lang, "sources.group.own", n=number(len(own), lang)),
                         "meaning": t(lang, "sources.meaning.own"), "fold": True,
                         "items": [_repo(r, lang) for r in own]})
    if data["remotes"]:
        sections.append({"id": "remotes", "title": t(lang, "sources.group.remotes", n=number(len(data["remotes"]),
                                                                                             lang)),
                         "meaning": t(lang, "sources.meaning.remotes"), "fold": False,
                         "items": [{"name": r["name"], "detail": t(lang, "sources.remote." + r["scope"],
                                                                   host=r["host"] or "?")} for r in data["remotes"]]})
    places = [s for s in sections if s["id"] not in ("winget", "own", "remotes", "repos")]
    total = sum(groups[s["id"]]["count"] for s in places)
    if repos:
        headline = t(lang, "sources.headline.repos" if len(repos) > 1 else "sources.headline.repo",
                     n=number(len(repos), lang))
    elif data["system"] == "linux" and data["repos"]:
        headline = t(lang, "sources.headline.only_distro")
    elif total:
        headline = t(lang, "sources.headline.places" if len(places) > 1 else "sources.headline.place",
                     n=number(total, lang), k=number(len(places), lang))
    else:
        headline = t(lang, "sources.headline.empty")
    return {"headline": headline, "sections": sections, "notes": _notes(data, lang),
            "links": ["outdated", "unused"] if total else []}


def _repo(r, lang):
    if r["packages"]:
        detail = t(lang, "sources.repo.packages", names=", ".join(r["packages"][:8]) +
                   (" …" if len(r["packages"]) > 8 else ""))
    else:
        detail = t(lang, "sources.repo." + r["kind"], files=", ".join(r["files"]))
    return {"name": r["label"], "detail": detail}


def _notes(data, lang):
    notes = [t(lang, "sources.note." + data["system"])]
    if data["system"] == "windows":
        if data["builtin"]:
            notes.append(t(lang, "sources.note.builtin", n=number(data["builtin"], lang)))
        if not data["store_read"]:
            notes.append(t(lang, "sources.note.store_unread"))
        if data["winget"] == "unreadable":
            notes.append(t(lang, "sources.note.winget_unreadable"))
        if data["parts"]:
            notes.append(t(lang, "sources.note.parts", n=number(data["parts"], lang)))
    elif data["manager"] == "apt":
        notes.append(t(lang, "sources.note.apt_policy"))
    return notes


def show(told, lang, everything):
    print(bold(told["headline"]))
    for s in told["sections"]:
        print("\n" + bold(s["title"]))
        paragraph(s["meaning"], 2)
        if s["fold"] and not everything:
            continue
        for item in s["items"]:
            paragraph(item["name"] + (f": {item['detail']}" if item["detail"] else ""), 4)
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything and any(s["fold"] for s in told["sections"]):
        paragraph(t(lang, "sources.cli.more"))
