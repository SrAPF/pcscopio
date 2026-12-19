"""Which programs used the camera, the microphone and the location, and when. It only reads what Windows remembers."""
import ctypes
import glob
import os
import re
import sys
import time

import psutil

from . import windows
from .catalog import catalog
from .console import bold, paragraph
from .texts import duration, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CAPABILITIES = ("webcam", "microphone", "location")
STORE = "Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\"
PACKAGES = ("Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\CurrentVersion\\AppModel\\"
            "Repository\\Packages")
POLICY = {"webcam": "LetAppsAccessCamera", "microphone": "LetAppsAccessMicrophone",
          "location": "LetAppsAccessLocation"}
EPOCH = 116444736000000000  # 1970 in Windows time, which counts tenths of a microsecond since 1601


def look():
    data = _windows() if WINDOWS else _linux()
    return {"system": "windows" if WINDOWS else "linux", "capabilities": data}


# ---------- Windows ----------

def _windows():
    names = _package_names()
    running = None
    found = []
    for capability in CAPABILITIES:
        person, computer = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
        switches = {"device": _value(computer, STORE + capability), "apps": _value(person, STORE + capability),
                    "desktop": _value(person, STORE + capability + "\\NonPackaged"),
                    "policy": _values(computer, "SOFTWARE\\Policies\\Microsoft\\Windows\\AppPrivacy").get(
                        POLICY[capability])}
        apps = []
        for root, scope in ((person, "user"), (computer, "system")):
            for key in _subkeys(root, STORE + capability):
                if key == "NonPackaged":
                    for program in _subkeys(root, STORE + capability + "\\NonPackaged"):
                        values = _values(root, STORE + capability + "\\NonPackaged\\" + program)
                        path = program.replace("#", "\\")
                        apps.append(_use("desktop" if scope == "user" else "system", path, path, values))
                else:
                    values = _values(root, STORE + capability + "\\" + key)
                    apps.append(_use("store", key, names.get(key.lower(), ""), values))
        for app in apps:
            if app["now"]:
                running = running if running is not None else _running()
                app["now"] = _still_open(app, running)
        found.append({"id": capability, "switches": switches, "apps": apps})
    return found


def _use(kind, key, path, values):
    start, stop = _time(values.get("LastUsedTimeStart")), _time(values.get("LastUsedTimeStop"))
    permission = values.get("Value")
    description, company = windows.exe_details(path) if kind != "store" else ("", "")
    return {"id": key, "kind": kind, "path": path if kind != "store" else "", "name": path if kind == "store" else "",
            "description": description, "company": company,
            "permission": permission.lower() if isinstance(permission, str) else None,
            "start": start, "stop": stop, "now": bool(start) and not stop}


def _time(value):
    if not isinstance(value, int) or value <= EPOCH:
        return None
    return round((value - EPOCH) / 10**7)


def _running():
    """Paths of the programs open now, in lower case."""
    paths = set()
    for p in psutil.process_iter(["exe"]):
        if p.info.get("exe"):
            paths.add(os.path.normcase(p.info["exe"]))
    return paths


def _still_open(app, running):
    """Windows leaves "in use" behind when a program closes badly: it only counts if the program is open."""
    if app["kind"] != "store":
        return os.path.normcase(app["path"]) in running
    family = app["id"].split("_")[0].lower()
    return any("\\windowsapps\\" + family in p for p in running)


def _package_names():
    """{package family: the name the app shows}, as the Start menu would write it."""
    names = {}
    for full in _subkeys(winreg.HKEY_CURRENT_USER, PACKAGES):
        parts = full.split("_")
        if len(parts) < 5:
            continue
        family = f"{parts[0]}_{parts[-1]}".lower()
        if family in names and names[family]:
            continue
        shown = _values(winreg.HKEY_CURRENT_USER, PACKAGES + "\\" + full).get("DisplayName", "")
        names[family] = _resource(shown, full, parts[0]) if isinstance(shown, str) else ""
    return names


def _resource(text, full, package):
    """Store apps often keep their name as a reference to their own translations."""
    if text.startswith("ms-resource:"):
        rest = text[len("ms-resource:"):].lstrip("/")
        text = f"@{{{full}?ms-resource://{package}/{rest if '/' in rest else 'Resources/' + rest}}}"
    if not text.startswith("@"):
        return text
    out = ctypes.create_unicode_buffer(512)
    if ctypes.windll.shlwapi.SHLoadIndirectString(text, out, 512, None) == 0 and not out.value.startswith(
            ("@", "ms-resource:")):
        return out.value
    return ""


def _value(root, path):
    value = _values(root, path).get("Value")
    return value.lower() if isinstance(value, str) else None


def _values(root, path):
    result = {}
    try:
        with winreg.OpenKey(root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                result[name] = value
    except OSError:
        pass
    return result


def _subkeys(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


# ---------- Linux: only who has the camera or the microphone open right now ----------

DEVICES = {"webcam": re.compile(r"^/dev/video\d+$"), "microphone": re.compile(r"^/dev/snd/pcmC\d+D\d+c$")}


def _linux(proc="/proc"):
    holders = {"webcam": {}, "microphone": {}}
    for folder in glob.glob(proc + "/[0-9]*"):
        try:
            links = [os.readlink(f) for f in glob.glob(folder + "/fd/*")]
        except OSError:
            continue
        if not links:
            continue  # not ours: Linux doesn't let us look
        for capability, pattern in DEVICES.items():
            if any(pattern.match(link) for link in links):
                name, path = _read(folder + "/comm") or "?", ""
                try:
                    path = os.readlink(folder + "/exe")
                except OSError:
                    pass
                holders[capability].setdefault(path or name, {"name": name, "path": path})
    found = []
    for capability in CAPABILITIES:
        apps = [{"id": key, "kind": "desktop", "path": h["path"], "name": h["name"], "description": "", "company": "",
                 "permission": None, "start": None, "stop": None, "now": True}
                for key, h in holders.get(capability, {}).items()]
        found.append({"id": capability, "switches": {"device": None, "apps": None, "desktop": None, "policy": None},
                      "apps": apps})
    return found


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return ""


# ---------- in words ----------

ORDER = {"allow": 0, "prompt": 1, None: 2, "deny": 3}


def tell(data, lang):
    sections = [_tell_capability(c, data["system"], lang) for c in data["capabilities"]]
    by_id = {s["id"]: s for s in sections}
    now = {s["id"]: [a["name"] for a in s["apps"] if a["now"]] for s in sections}
    if now["webcam"] or now["microphone"]:
        which = "both" if now["webcam"] and now["microphone"] else "webcam" if now["webcam"] else "microphone"
        users = list(dict.fromkeys(now["webcam"] + now["microphone"]))
        headline = t(lang, f"privacy.headline.now.{which}", names=_names(users, lang))
    elif now["location"]:
        headline = t(lang, "privacy.headline.location", names=_names(now["location"], lang))
    else:
        headline = t(lang, "privacy.headline.none")
    lines = []
    for capability in ("webcam", "microphone"):
        last = next((a for a in by_id[capability]["apps"] if a["used"] and not a["now"]), None)
        if last and data["system"] == "windows":
            lines.append(t(lang, f"privacy.last.{capability}", name=last["name"], when=last["when"]))
    notes = [t(lang, "privacy.note.windows" if data["system"] == "windows" else "privacy.note.linux")]
    if data["system"] == "linux":
        notes.append(t(lang, "privacy.note.pipewire"))
    return {"headline": headline, "summary": " ".join(lines), "sections": sections, "notes": notes,
            "system": data["system"]}


def _names(names, lang):
    return names[0] if len(names) == 1 else t(lang, "privacy.and", first=", ".join(names[:-1]), last=names[-1])


def _tell_capability(c, system, lang):
    s = c["switches"]
    switches = []
    if s["policy"] in (1, 2):
        switches.append(("critical" if s["policy"] == 2 else "ok", t(lang, f"privacy.policy.{s['policy']}")))
    if s["device"] == "deny":
        switches.append(("critical", t(lang, "privacy.switch.device_off")))
    else:
        if s["apps"] == "deny":
            switches.append(("warning", t(lang, "privacy.switch.apps_off")))
        if s["desktop"] == "deny":
            switches.append(("warning", t(lang, "privacy.switch.desktop_off")))
    if system == "windows" and not switches:
        switches.append(("ok", t(lang, "privacy.switch.on")))
    apps = []
    for a in c["apps"]:
        if a["kind"] == "store" and not a["start"] and a["permission"] is None:
            continue
        apps.append(_tell_app(a, c["id"], lang))
    apps.sort(key=lambda a: (not a["now"], -(a["start"] or 0), ORDER.get(a["permission"], 2), a["name"].lower()))
    for a in apps:
        del a["start"]
    empty = "linux_location" if system == "linux" and c["id"] == "location" else system
    return {"id": c["id"], "title": t(lang, "privacy.title." + c["id"]), "switches": [
        {"level": level, "text": text} for level, text in switches],
        "apps": apps, "empty": t(lang, "privacy.empty." + empty),
        "how": t(lang, f"privacy.how.{c['id']}") if system == "windows" else ""}


def _tell_app(a, capability, lang):
    base = re.split(r"[\\/]", a["path"])[-1] if a["path"] else ""
    entry = catalog().find(base) if base else None
    if entry:
        name = entry["name"][lang]
    elif a["kind"] == "store":
        name = a["name"] or _camel(a["id"])
    else:
        name = a["description"] or a["name"] or base or a["id"]
    used = bool(a["start"])
    if a["now"]:
        when = t(lang, "privacy.now")
    elif used:
        when = t(lang, "privacy.ago", time=duration(max(time.time() - (a["stop"] or a["start"]), 60), lang))
    else:
        when = t(lang, "privacy.never")
    details = []
    if a["kind"] == "store" and a["permission"]:
        details.append(t(lang, "privacy.permission." + a["permission"]))
    elif a["kind"] == "system":
        details.append(t(lang, "privacy.system"))
    if used and a["stop"] and a["start"] and not a["now"]:
        details.append(t(lang, "privacy.lasted", time=duration(max(a["stop"] - a["start"], 60), lang)))
    if a["path"]:
        details.append(a["path"])
    return {"id": a["id"], "name": name, "now": a["now"], "used": used, "when": when, "details": details,
            "start": a["start"], "permission": a["permission"], "known": bool(entry)}


def _camel(family):
    """5319275A.WhatsAppDesktop_cv1g1gvanyjgm -> WhatsApp Desktop"""
    word = family.split("_")[0].split(".")[-1]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", word)


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for section in told["sections"]:
        print("\n" + bold(section["title"]))
        for s in section["switches"]:
            paragraph(("!! " if s["level"] != "ok" else "") + s["text"], 2)
        if not section["apps"]:
            paragraph(section["empty"], 2)
        shown = section["apps"] if everything else [a for a in section["apps"] if a["used"] or a["now"]][:10]
        for a in shown:
            print(f"  {a['when']:>16}  {a['name']}")
            if everything:
                for d in a["details"]:
                    paragraph(d, 20)
        if len(shown) < len(section["apps"]):
            print("  " + t(lang, "privacy.more", n=len(section["apps"]) - len(shown)))
    print()
    for note in told["notes"]:
        paragraph(note)
