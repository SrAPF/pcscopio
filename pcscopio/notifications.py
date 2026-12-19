"""Notifications: which programs and websites may send them, and how to silence each. It only reads.

It never reads what a notification says: from the Windows notifications database only how many each app left, and
from browsers only the addresses of the sites allowed to notify.
"""
import configparser
import ctypes
import os
import pathlib
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import threading
import time
import uuid

from . import _browsers, defaults
from .catalog import catalog
from .console import bold, paragraph
from .texts import duration, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CACHE, NAMES_CACHE = 60, 600  # seconds
CURRENT = "Software\\Microsoft\\Windows\\CurrentVersion\\"
PACKAGES = "Software\\Classes\\Local Settings\\" + CURRENT + "AppModel\\Repository\\Packages"
TRAY = "NotifyIconGeneratedAumid_"
# System.AppUserModel.ID inside a shortcut: the id Windows uses to know which app a notification is from
AUMID_FORMAT = uuid.UUID("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3").bytes_le
NOISE = {"com", "org", "net", "app", "apps", "electron", "beta", "desktop", "squirrel", "inc"}

_cache = {"at": -CACHE, "data": None}
_names = {"at": -NAMES_CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _read():
    data = {"system": "windows" if WINDOWS else "linux", "readable": False, "toasts": None, "lock_screen": None,
            "apps": [], "kept_read": False, "desktop": "", "sites": [], "browsers": 0}
    try:
        (_windows if WINDOWS else _linux)(data)
    except (OSError, ValueError, AttributeError):
        pass  # say what we have
    try:
        _sites(data)
    except (OSError, ValueError, AttributeError):
        pass
    return data


def app(app_id, name, kind="app", on=True, center=None, last=None, kept=None, guessed=False):
    return {"id": app_id, "name": name, "kind": kind, "on": on, "center": center, "last": last, "kept": kept,
            "guessed": guessed}


# ---------- Windows ----------

def _values(root, path):
    found = {}
    try:
        with winreg.OpenKey(root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                found[name] = value
    except OSError:
        pass
    return found


def _subkeys(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def _windows(data):
    user = winreg.HKEY_CURRENT_USER
    push = _values(user, CURRENT + "PushNotifications")
    data["toasts"] = push.get("ToastEnabled") != 0  # missing means the default: on
    data["lock_screen"] = push.get("LockScreenToastEnabled") != 0
    settings = CURRENT + "Notifications\\Settings"
    ids = _subkeys(user, settings)
    data["readable"] = bool(ids) or bool(push)
    names = _windows_names()
    kept = _kept()
    data["kept_read"] = kept is not None
    kept = kept or {}
    for app_id in ids:
        values = _values(user, settings + "\\" + app_id)
        data["apps"].append(windows_app(app_id, values, names, kept.pop(app_id.lower(), None)))
    for app_id, count in kept.items():  # left notifications but has no settings of its own: the default, on
        data["apps"].append(windows_app(app_id, {}, names, count))


def windows_app(app_id, values, names, kept=None):
    """One app of the Notifications\\Settings key. Enabled=0 is off; a missing value is the default, on."""
    lower = app_id.lower()
    kind = "tray" if app_id.startswith(TRAY) else "windows" if lower.startswith("windows.") else \
        "store" if "!" in app_id else "app"
    name = names.get(lower) or names.get(lower.split("!")[0]) or ""
    guessed = not name
    if guessed and kind != "tray":
        name = guess_name(app_id)
    last = values.get("LastNotificationAddedTime")
    last = (last / 10**7 - 11644473600) if isinstance(last, int) and last > 0 else None  # FILETIME to seconds
    center = values.get("ShowInActionCenter")
    return app(app_id, name, kind, on=values.get("Enabled") != 0, center=None if center is None else center != 0,
               last=last, kept=kept, guessed=guessed)


def guess_name(app_id):
    """A readable name from an id such as com.squirrel.Discord.Discord or Contoso.PhotoEditor_8wekyb!App."""
    family = app_id.split("!")[0].split("_")[0]
    parts = [p for p in family.split(".") if p and p.lower() not in NOISE]
    word = parts[-1] if parts else family
    entry = catalog().find(word + ".exe")
    if entry:
        return entry["name"]
    inner = app_id.partition("!")[2].split(".")[-1]
    if inner and inner.lower() != "app":  # one package, several apps: family!...mail, family!...calendar
        word = inner[:1].upper() + inner[1:]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", word).replace("-", " ")


def _indirect(text):
    """Windows' own text for names such as @%SystemRoot%\\x.dll,-12 or @{Package?ms-resource://...}."""
    if not isinstance(text, str) or not text.startswith("@"):
        return text if isinstance(text, str) else ""
    out = ctypes.create_unicode_buffer(512)
    try:
        if ctypes.windll.shlwapi.SHLoadIndirectString(text, out, 512, None) == 0:
            return out.value
    except OSError:
        pass
    return ""


def _windows_names():
    """{lowercase id or package family: name}, from the places where Windows and programs name themselves."""
    if time.monotonic() - _names["at"] < NAMES_CACHE:
        return _names["data"]
    names = {}
    for full in _subkeys(winreg.HKEY_CURRENT_USER, PACKAGES):  # Store apps: name_version_arch_resource_publisher
        parts = full.split("_")
        family = f"{parts[0]}_{parts[-1]}".lower()
        if family in names or len(parts) != 5 or parts[3]:  # skip the packages that only carry translations
            continue
        name = _values(winreg.HKEY_CURRENT_USER, PACKAGES + "\\" + full).get("DisplayName")
        if isinstance(name, str) and name.startswith("ms-resource:"):  # the name in Windows' language
            key = name[len("ms-resource:"):]
            name = f"@{{{full}?ms-resource://{parts[0]}/{key if '/' in key else 'Resources/' + key}}}"
        name = _indirect(name)
        if name and "ms-resource:" not in name:
            names[family] = name
    for folder in (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")):
        if folder:
            names.update(shortcut_names(pathlib.Path(folder, "Microsoft", "Windows", "Start Menu", "Programs")))
    for root in (winreg.HKEY_CLASSES_ROOT,):
        for app_id in _subkeys(root, "AppUserModelId"):
            name = _indirect(_values(root, "AppUserModelId\\" + app_id).get("DisplayName"))
            if name:
                names[app_id.lower()] = name
    _names.update(at=time.monotonic(), data=names)
    return names


def shortcut_names(folder):
    found = {}
    try:
        shortcuts = sorted(folder.rglob("*.lnk"))[:2000]
    except OSError:
        return found
    for file in shortcuts:
        try:
            app_id = shortcut_aumid(file.read_bytes())
        except (OSError, struct.error):
            continue
        if app_id:
            found.setdefault(app_id.lower(), file.stem)
    return found


def shortcut_aumid(data):
    """The app id kept in a shortcut's property store (MS-SHLLINK and MS-PROPSTORE), or ""."""
    at = data.find(AUMID_FORMAT)
    while at >= 0:
        pos = at + 16
        while pos + 17 <= len(data):
            size, pid = struct.unpack_from("<II", data, pos)
            if size < 9:
                break
            if pid == 5 and struct.unpack_from("<H", data, pos + 9)[0] == 0x1F:  # VT_LPWSTR
                length = struct.unpack_from("<I", data, pos + 13)[0]
                return data[pos + 17:pos + 17 + 2 * length].decode("utf-16-le", "replace").rstrip("\0")
            pos += size
        at = data.find(AUMID_FORMAT, at + 16)
    return ""


def _kept():
    """{lowercase app id: notifications kept in the notification centre}, or None if the database can't be read.

    Only counts: the notifications' text is never selected. Read-only, so Windows keeps writing to it as usual."""
    path = pathlib.Path(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Notifications",
                        "wpndatabase.db")
    if not path.is_file():
        return None
    try:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return None
    try:
        rows = db.execute("SELECT h.PrimaryId, COUNT(*) FROM Notification n JOIN NotificationHandler h "
                          "ON h.RecordId = n.HandlerId GROUP BY h.PrimaryId").fetchall()
        return {str(app_id).lower(): count for app_id, count in rows if app_id}
    except sqlite3.Error:
        return None
    finally:
        db.close()


# ---------- Linux ----------

def _linux(data):
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    data["desktop"] = "gnome" if "gnome" in desktop else "kde" if "kde" in desktop else ""
    if data["desktop"] == "kde":
        return kde(data, os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                                      "plasmanotifyrc"))
    if data["desktop"] != "gnome":
        return  # other desktops keep their own settings, which I can't read
    dconf = shutil.which("dconf")
    out = _run([dconf, "dump", "/org/gnome/desktop/notifications/"]) if dconf else None
    if out is not None:
        return gnome(data, out)
    gsettings = shutil.which("gsettings")
    out = _run([gsettings, "get", "org.gnome.desktop.notifications", "show-banners"]) if gsettings else None
    if out is not None:
        data["readable"], data["toasts"] = True, out.strip() != "false"


def gnome(data, dump):
    """What `dconf dump` prints: only the settings someone changed, plus one section per app that notified."""
    data["readable"], folders = True, defaults._places()[1]
    sections = _sections(dump)
    data["toasts"] = sections.get("/", {}).get("show-banners") != "false"
    for section, values in sections.items():
        if not section.startswith("application/"):
            continue
        app_id = values.get("application-id", "").strip("'") or section.split("/", 1)[1]
        path = defaults.desktop_file(app_id, folders)
        name = defaults.ini(path).get("Desktop Entry", {}).get("Name", "") if path else ""
        data["apps"].append(app(app_id, name or guess_name(app_id.replace(".desktop", "")),
                                on=values.get("enable") != "false", guessed=not name))


def _sections(text):
    found, section = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = found.setdefault(line[1:-1], {})
        elif section is not None and "=" in line:
            key, _, value = line.partition("=")
            section[key.strip()] = value.strip()
    return found


def kde(data, path):
    """plasmanotifyrc keeps [Applications][id] and [Services][id] with ShowPopups=false for silenced ones."""
    ini = configparser.RawConfigParser(strict=False)
    try:
        ini.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        return
    data["readable"] = True
    for section in ini.sections():
        m = re.fullmatch(r"(?:Applications|Services)\]\[(.+)", section)
        if m:
            data["apps"].append(app(m.group(1), guess_name(m.group(1)),
                                    on=ini[section].get("ShowPopups", "true").lower() != "false",
                                    center=ini[section].get("ShowInHistory", "true").lower() != "false",
                                    guessed=True))


def _run(arguments):
    try:
        r = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                           timeout=5, env=dict(os.environ, LC_ALL="C"))
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


# ---------- browsers ----------

def _sites(data):
    for p in _browsers.profiles():
        data["browsers"] += 1
        origins = chromium_sites(p["path"]) if p["engine"] == "chromium" else firefox_sites(p["path"])
        for origin in sorted(set(origins)):
            data["sites"].append({"browser": p["browser"], "name": p["name"], "profile": p["profile"],
                                  "origin": origin})


def chromium_sites(path):
    exceptions = _browsers.dig(_browsers.read_json(os.path.join(path, "Preferences")), "profile",
                               "content_settings", "exceptions", "notifications", default={})
    found = []
    for pattern, value in exceptions.items() if isinstance(exceptions, dict) else ():
        if isinstance(value, dict) and value.get("setting") == 1:  # 1 allow, 2 block
            found.append(re.sub(r"^(https://[^/,]+):443(?=,|$)|^(http://[^/,]+):80(?=,|$)",
                                lambda m: m.group(1) or m.group(2), pattern).split(",")[0])
    return found


def firefox_sites(path):
    file = pathlib.Path(path, "permissions.sqlite")
    if not file.is_file():
        return []
    for mode in ("mode=ro", "immutable=1"):  # immutable when Firefox holds a lock: it never writes either way
        try:
            db = sqlite3.connect(file.as_uri() + "?" + mode, uri=True, timeout=1)
            try:
                return [r[0] for r in db.execute("SELECT origin FROM moz_perms WHERE type = 'desktop-notification' "
                                                 "AND permission = 1") if r[0]]
            finally:
                db.close()
        except sqlite3.Error:
            continue
    return []


# ---------- in words ----------

def _name(a, lang):
    name = a["name"]
    return name.get(lang) or name.get("en", "") if isinstance(name, dict) else name


def _app_row(a, lang, now, twin=False):
    details, when = [], ""
    if a["last"] and a["last"] <= now:
        when = t(lang, "notifications.last", when=duration(now - a["last"], lang))
    if a["kept"]:
        details.append(t(lang, "notifications.kept", n=a["kept"]))
    if a["center"] is False:
        details.append(t(lang, "notifications.no_center"))
    return {"name": _name(a, lang), "id": a["id"] if a["guessed"] or twin else "", "when": when,
            "details": ", ".join(details),
            "on": a["on"]}


def tell(data, lang):
    system, now = data["system"], time.time()
    apps = sorted((a for a in data["apps"] if a["kind"] != "tray"), key=lambda a: -(a["last"] or 0))
    groups = {"on": [a for a in apps if a["on"] and a["kind"] != "windows"],
              "off": [a for a in apps if not a["on"]],
              "windows": [a for a in apps if a["on"] and a["kind"] == "windows"]}
    tray = sum(1 for a in data["apps"] if a["kind"] == "tray")
    seen = {}
    for a in apps:
        seen[_name(a, lang)] = seen.get(_name(a, lang), 0) + 1
    sites = data["sites"]
    if data["toasts"] is False:
        headline = t(lang, "notifications.headline.off")
    elif not data["readable"] and not sites:
        headline = t(lang, "notifications.headline.unreadable")
    else:
        n = len(groups["on"])
        if not n and not sites:
            headline = t(lang, "notifications.headline.none")
        elif sites:
            headline = t(lang, "notifications.headline.apps_sites",
                         programs=t(lang, "notifications.programs" + ("_one" if n == 1 else ""), n=n),
                         sites=t(lang, "notifications.sites" + ("_one" if len(sites) == 1 else ""), n=len(sites)))
        else:
            headline = t(lang, "notifications.headline.apps" + ("_one" if n == 1 else ""), n=n)
    findings = []
    if sites:
        findings.append(t(lang, "notifications.finding.sites"))
    if groups["off"]:
        findings.append(t(lang, "notifications.finding.off", n=len(groups["off"])))
    if system == "windows" and data["lock_screen"] and data["toasts"] is not False:
        findings.append(t(lang, "notifications.finding.lock_screen"))
    sections = []
    for g in ("on", "off", "windows"):
        if groups[g]:
            sections.append({"id": g, "title": t(lang, f"notifications.group.{g}", n=len(groups[g])),
                             "note": t(lang, f"notifications.why.{g}.{system}" if g == "on" else
                                       f"notifications.why.{g}"),
                             "apps": [_app_row(a, lang, now, seen[_name(a, lang)] > 1) for a in groups[g]]})
    if tray:
        sections.append({"id": "tray", "title": t(lang, "notifications.group.tray", n=tray),
                         "note": t(lang, "notifications.why.tray"), "apps": []})
    browsers = []
    for s in sites:
        label = s["name"] + (f" ({s['profile']})" if s["profile"] else "")
        if not browsers or browsers[-1]["label"] != label:
            browsers.append({"label": label, "browser": s["browser"], "sites": []})
        browsers[-1]["sites"].append(s["origin"])
    for b in browsers:
        b["how"] = t(lang, "notifications.remove.firefox" if b["browser"] == "firefox" else
                     "notifications.remove.chromium", scheme=b["browser"] if b["browser"] in
                     ("chrome", "edge", "brave", "vivaldi", "opera") else "chrome")
    if system == "linux":
        how = t(lang, f"notifications.how.{data['desktop'] or 'other'}")
    else:
        how = t(lang, "notifications.how.windows")
    notes = [how]
    if system == "windows":
        notes.append(t(lang, "notifications.note.focus"))
        if not data["kept_read"]:
            notes.append(t(lang, "notifications.note.no_kept"))
    if not data["browsers"]:
        notes.append(t(lang, "notifications.note.no_browsers"))
    notes.append(t(lang, "notifications.note.never"))
    summary = t(lang, "notifications.summary") if data["readable"] or sites else ""
    return {"headline": headline, "summary": summary, "findings": findings, "sections": sections,
            "browsers": browsers, "sites_title": t(lang, "notifications.sites.title", n=len(sites)),
            "sites_none": t(lang, "notifications.sites.none") if data["browsers"] and not sites else "",
            "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for f in told["findings"]:
        print()
        paragraph(f)
    for s in told["sections"]:
        print("\n" + bold(s["title"]))
        if s["id"] == "windows" and not everything:
            print("  " + t(lang, "notifications.cli.more"))
            continue
        paragraph(s["note"], 2)
        for a in s["apps"]:
            more = ", ".join(x for x in (a["when"], a["details"]) if x)
            print(f"  {a['name']}" + (f" ({more})" if more else ""))
    if told["browsers"]:
        print("\n" + bold(told["sites_title"]))
        for b in told["browsers"]:
            print("  " + b["label"] + ": " + ", ".join(b["sites"]))
            paragraph(b["how"], 4)
    elif told["sites_none"]:
        print()
        paragraph(told["sites_none"])
    for note in told["notes"]:
        print()
        paragraph(note)
