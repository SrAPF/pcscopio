"""Opens with: which program opens each common kind of file and link. It only reads, and never changes a choice.

Windows: it asks Windows itself (AssocQueryString), which already follows the person's choice, and reads the choice
from the registry only to tell whether the person made it. Linux: the mimeapps.list files, as xdg-mime reads them.
"""
import ctypes
import ntpath
import os
import sys
import threading
import time

from . import windows
from .catalog import catalog
from .console import bold, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CACHE = 60  # seconds
# group, what, MIME type on Linux, shown only if something on the computer handles it
KINDS = (
    ("web", "https", "x-scheme-handler/https", False), ("web", "http", "x-scheme-handler/http", False),
    ("email", "mailto", "x-scheme-handler/mailto", False),
    ("pdf", ".pdf", "application/pdf", False),
    ("photos", ".jpg", "image/jpeg", False), ("photos", ".png", "image/png", False),
    ("photos", ".heic", "image/heic", False), ("photos", ".webp", "image/webp", False),
    ("music", ".mp3", "audio/mpeg", False), ("music", ".flac", "audio/flac", False),
    ("music", ".m4a", "audio/mp4", False),
    ("video", ".mp4", "video/mp4", False), ("video", ".mkv", "video/x-matroska", False),
    ("video", ".mov", "video/quicktime", False),
    ("documents", ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", False),
    ("documents", ".odt", "application/vnd.oasis.opendocument.text", False),
    ("documents", ".txt", "text/plain", False),
    ("sheets", ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", False),
    ("sheets", ".ods", "application/vnd.oasis.opendocument.spreadsheet", False),
    ("sheets", ".csv", "text/csv", False),
    ("compressed", ".zip", "application/zip", False), ("compressed", ".7z", "application/x-7z-compressed", False),
    ("compressed", ".rar", "application/vnd.rar", False),
    ("calls", "tel", "x-scheme-handler/tel", True), ("calls", "msteams", "x-scheme-handler/msteams", True),
    ("calls", "zoommtg", "x-scheme-handler/zoommtg", True),
)
GROUPS = ("web", "email", "pdf", "photos", "music", "video", "documents", "sheets", "compressed", "calls")
# choice: "user" (the person chose), "system" (nobody chose: the computer picks), "ask" (it asks each time),
# "gone" (the chosen program is no longer installed), "none" (nothing opens it), "unknown"

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _read():
    data = {"system": "windows" if WINDOWS else "linux", "kinds": []}
    try:
        data["kinds"] = _windows() if WINDOWS else _linux()
    except (OSError, ValueError, AttributeError):
        pass  # report what we have: an empty list says "I couldn't read"
    return data


def kind(group, what, choice, program="", path="", store=False, browser=False):
    return {"group": group, "what": what, "choice": choice, "program": program, "path": path, "store": store,
            "browser": browser}


# ---------- Windows ----------

FILE_EXTS = "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\"
URLS = "Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\"
ASSOCF_NOTRUNCATE, ASSOCF_IS_PROTOCOL = 0x20, 0x1000
ASSOCSTR_EXECUTABLE, ASSOCSTR_FRIENDLYAPPNAME, ASSOCSTR_PROGID = 2, 4, 20


def _assoc(what, field, protocol):
    """What Windows itself would use, or "" if it has nothing."""
    api = ctypes.windll.shlwapi
    api.AssocQueryStringW.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                      ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint)]
    api.AssocQueryStringW.restype = ctypes.c_long
    size = ctypes.c_uint(2048)
    text = ctypes.create_unicode_buffer(size.value)
    flags = ASSOCF_NOTRUNCATE | (ASSOCF_IS_PROTOCOL if protocol else 0)
    return text.value if api.AssocQueryStringW(flags, field, what, None, text, ctypes.byref(size)) == 0 else ""


def _value(root, path, name=""):
    try:
        with winreg.OpenKey(root, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _exists(path):
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, path))
        return True
    except OSError:
        return False


def _user_choice(what):
    """The program the person chose, as Windows keeps it. Newer Windows 11 writes UserChoiceLatest first."""
    base = (URLS if not what.startswith(".") else FILE_EXTS) + what + "\\"
    for place in ("UserChoiceLatest\\ProgId", "UserChoice"):
        progid = _value(winreg.HKEY_CURRENT_USER, base + place, "ProgId")
        if isinstance(progid, str) and progid:
            return progid
    return ""


def _windows():
    found = []
    for group, what, _, optional in KINDS:
        protocol = not what.startswith(".")
        if optional and _value(winreg.HKEY_CLASSES_ROOT, what, "URL Protocol") is None:
            continue  # nothing installed handles these links
        found.append(windows_kind(group, what, _user_choice(what), _assoc(what, ASSOCSTR_PROGID, protocol),
                                  _assoc(what, ASSOCSTR_EXECUTABLE, protocol),
                                  _assoc(what, ASSOCSTR_FRIENDLYAPPNAME, protocol), _exists))
    return found


def windows_kind(group, what, chosen, progid, executable, friendly, exists):
    """One kind, from what the registry and Windows say. `exists(progid)` tells whether a ProgId is installed."""
    if chosen and not exists(chosen):
        return kind(group, what, "gone")
    if progid == "Undecided" or ntpath.basename(executable).lower() == "openwith.exe":
        return kind(group, what, "ask")
    path = executable if ntpath.isabs(executable) or os.path.isabs(executable) else ""
    if not friendly and not path:
        registered = progid or not what.startswith(".") or exists(what)
        return kind(group, what, "unknown" if registered else "none")
    if path and not os.path.isfile(path):
        return kind(group, what, "gone", friendly, path)
    entry = catalog().find(ntpath.basename(path)) if path else None
    name = friendly or (windows.exe_details(path)[0] if path else "") or ntpath.basename(path)
    return kind(group, what, "user" if chosen else "system", name, path,
                store=progid.startswith("AppX"), browser=bool(entry and entry.get("category") == "browser"))


# ---------- Linux ----------

def _dirs(variable, default):
    return [d for d in (os.environ.get(variable) or default).split(":") if d]


def _places():
    """(mimeapps files in the order xdg-mime reads them, folders with .desktop files)."""
    home = os.path.expanduser("~")
    config = [os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")] + \
        _dirs("XDG_CONFIG_DIRS", "/etc/xdg")
    data = [os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")] + \
        _dirs("XDG_DATA_DIRS", "/usr/local/share:/usr/share")
    if not os.environ.get("XDG_DATA_DIRS"):  # Flatpak and Snap apps, when the session didn't list them
        data += [os.path.join(home, ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share",
                 "/var/lib/snapd/desktop"]
    desktops = [d.lower() for d in _dirs("XDG_CURRENT_DESKTOP", "")]
    names = [d + "-mimeapps.list" for d in desktops] + ["mimeapps.list"]
    files = [os.path.join(c, n) for c in config for n in names]
    files += [os.path.join(d, "applications", n) for d in data for n in names]
    files += [os.path.join(d, "applications", "defaults.list") for d in data]  # the older name
    return files, [os.path.join(d, "applications") for d in data]


def ini(path):
    """{section: {key: value}} of a .desktop or mimeapps.list file; {} if it can't be read."""
    found, section = {}, None
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            for line in file:
                line = line.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = found.setdefault(line[1:-1], {})
                elif section is not None and "=" in line and not line.startswith("#"):
                    key, _, value = line.partition("=")
                    section.setdefault(key.strip(), value.strip())
    except OSError:
        pass
    return found


def desktop_file(name, folders):
    """The .desktop file of an id such as org.gnome.Evince.desktop; kde-foo.desktop may live in kde/foo.desktop."""
    for folder in folders:
        for candidate in (name, name.replace("-", "/", 1)):
            path = os.path.join(folder, candidate)
            if os.path.isfile(path):
                return path
    return ""


def _linux():
    files, folders = _places()
    home = os.path.expanduser("~") + os.sep
    lists = [(f.startswith(home), ini(f).get("Default Applications", {})) for f in files]
    known = set()  # every type some installed program says it opens
    for folder in folders:
        known.update(ini(os.path.join(folder, "mimeinfo.cache")).get("MIME Cache", {}))
    found = []
    for group, what, mime, optional in KINDS:
        path, mine, missing = "", False, False
        for own, entries in lists:  # the first listed program that is installed wins, as in xdg-mime
            for name in (d.strip() for d in entries.get(mime, "").split(";") if d.strip()):
                path = desktop_file(name, folders)
                missing = missing or (own and not path)
                if path:
                    mine = own
                    break
            if path:
                break
        if not path:
            if not optional:
                opens = mime in known or not known  # no cache at all: I can't tell, so the desktop picks
                found.append(kind(group, what, "gone" if missing else "system" if opens else "none"))
            continue
        entry = ini(path).get("Desktop Entry", {})
        name = {"en": entry.get("Name", ""), "es": entry.get("Name[es]") or entry.get("Name", "")}
        found.append(kind(group, what, "user" if mine else "system", name, path,
                          browser="WebBrowser" in entry.get("Categories", "").split(";")))
    return found


# ---------- in words ----------

def _program(k, lang):
    if isinstance(k["program"], dict):
        return k["program"].get(lang) or k["program"].get("en") or os.path.basename(k["path"])
    entry = catalog().find(os.path.basename(k["path"])) if k["path"] else None
    return entry["name"][lang] if entry else k["program"]


def tell(data, lang):
    system, kinds = data["system"], data["kinds"]
    by = {g: [k for k in kinds if k["group"] == g] for g in GROUPS}
    gone = [k["what"] for k in kinds if k["choice"] == "gone"]
    web = next((k for k in by["web"] if k["program"]), None)
    if not kinds:
        headline = t(lang, "defaults.headline.unreadable")
    elif gone:
        headline = t(lang, "defaults.headline.gone" if len(gone) > 1 else "defaults.headline.gone_one", n=len(gone))
    elif web:
        headline = t(lang, "defaults.headline.web", program=_program(web, lang))
    else:
        headline = t(lang, "defaults.headline.question")
    findings = []
    if gone:
        findings.append(t(lang, f"defaults.finding.gone.{system}", kinds=", ".join(gone)))
    pdf = next((k for k in by["pdf"] if k["browser"]), None)
    if pdf:
        findings.append(t(lang, "defaults.finding.pdf_browser", program=_program(pdf, lang)))
    asks = [k["what"] for k in kinds if k["choice"] == "ask"]
    if asks:
        findings.append(t(lang, "defaults.finding.ask", kinds=", ".join(asks)))
    sections = []
    for g in GROUPS:
        if not by[g]:
            continue
        rows = []
        for k in by[g]:
            program = _program(k, lang) if k["program"] else ""
            state = t(lang, f"defaults.choice.{system}.{k['choice']}") if k["choice"] in ("user", "system") \
                else t(lang, f"defaults.choice.{k['choice']}")
            rows.append({"what": k["what"], "program": program or state, "state": state if program else "",
                         "path": k["path"], "warn": k["choice"] == "gone"})
        sections.append({"id": g, "title": t(lang, f"defaults.group.{g}"), "rows": rows})
    notes = [t(lang, f"defaults.change.{system}"), t(lang, "defaults.note.never")] if kinds else \
        [t(lang, f"defaults.change.{system}")]
    return {"headline": headline, "summary": t(lang, f"defaults.summary.{system}") if kinds else "",
            "findings": findings, "sections": sections, "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for f in told["findings"]:
        print()
        paragraph(f)
    for s in told["sections"]:
        print("\n" + bold(s["title"]))
        for r in s["rows"]:
            print(f"  {r['what']}: {r['program']}" + (f" ({r['state']})" if r["state"] else ""))
            if everything and r["path"]:
                print(f"    {r['path']}")
    for note in told["notes"]:
        print()
        paragraph(note)
