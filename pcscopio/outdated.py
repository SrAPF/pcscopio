"""Outdated: installed programs, and the system itself, that no longer get security fixes, from a list included in the
program. It only reads: the registry on Windows, /etc/os-release and a version number on Linux."""
import calendar
import datetime
import functools
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import _apps
from .console import bold, mark, paragraph
from .monitor import WINDOWS
from .texts import DATA, number, t
from .versions import series

if WINDOWS:
    import winreg

CACHE = 600  # seconds: programs and systems change rarely
SOON = 183   # days: an end this close is worth a warning
ROLLING = ("arch", "manjaro", "endeavouros", "opensuse-tumbleweed", "gentoo", "void", "artix", "garuda")
# Where a distribution keeps its own programs: those get fixes from the distribution, not from their makers.
SYSTEM_PLACES = ("/usr/bin/", "/bin/", "/usr/sbin/", "/sbin/", "/usr/lib/", "/snap/")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def facts():
    return json.loads((DATA / "outdated.json").read_text("utf-8"))


@functools.lru_cache(None)
def _runtime_ends():
    return json.loads((DATA / "versions.json").read_text("utf-8"))


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        data = _cache["data"]
    return dict(data, checked=time.time())


def _finding(rule_id, name, version, end, kind, **more):
    finding = {"id": rule_id, "name": name, "version": version, "end": end, "kind": kind, "latest": False, "to": "",
               "runtime": "", "paid": "", "pro": False, "esu": ""}
    finding.update(more)
    return finding


def match(programs):
    """The programs [{name, version}] that a rule of the list describes, each once."""
    data, found, seen = facts(), [], set()
    for p in programs:
        for rule in data["programs"]:
            m = re.search(rule["match"], p["name"], re.I)
            if not m:
                continue
            avoid = data["not"].get(rule.get("not", ""), rule.get("not", ""))
            if avoid and re.search(avoid, p["name"], re.I):
                continue
            if rule.get("version") and not re.search(rule["version"], p.get("version", "")):
                continue
            end = rule.get("end")
            if rule.get("runtime"):
                version = p.get("version", "") if rule.get("from") == "version" else m.groupdict().get("v", "")
                end = _runtime_ends().get(rule["runtime"], {}).get(series(rule["runtime"], version))
            if not end or (rule["id"], p["name"].lower()) in seen:
                continue
            seen.add((rule["id"], p["name"].lower()))
            found.append(_finding(rule["id"], p["name"], p.get("version", ""), end, rule.get("kind", "runtime"),
                                  latest=bool(rule.get("latest")), to=rule.get("to", ""),
                                  runtime=rule.get("runtime", "")))
            break
    return found


# ---------- Windows ----------

def _windows():
    programs = [p for p in _apps.installed() if not p["steam"]]
    system, name, note = windows_system(_windows_values())
    return {"system": "windows", "os": system, "os_name": name, "os_note": note, "findings": match(programs),
            "count": sum(1 for p in programs if not p["part"])}


def _windows_values():
    values = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion") as key:
            for name in ("CurrentBuildNumber", "EditionID", "InstallationType", "DisplayVersion"):
                try:
                    values[name] = str(winreg.QueryValueEx(key, name)[0])
                except OSError:
                    pass
    except OSError:
        pass
    return values


def windows_system(values):
    """(finding or None, a name for it, a note or "") from the values Windows keeps about itself."""
    build = int(values["CurrentBuildNumber"]) if values.get("CurrentBuildNumber", "").isdigit() else 0
    edition = values.get("EditionID", "")
    name = "Windows 11" if build >= 22000 else "Windows 10" if build >= 10240 else "Windows"
    if not build:
        return None, name, "unknown"
    if values.get("InstallationType", "").lower() == "server" or edition.lower().startswith("server"):
        return None, "Windows Server", "server"
    if build >= 10240 and edition.endswith(("S", "SN", "SK")):  # LTSC: its own, longer dates
        return None, name, "ltsc"
    rule = next((r for r in facts()["windows"] if r["builds"][0] <= build <= r["builds"][1]), None)
    if not rule:
        return None, name, ""
    if build < 10240 or edition.startswith(("Core", "Professional")):
        audience = "home"
    elif edition in ("Enterprise", "EnterpriseN", "Education", "EducationN"):
        audience = "business"
    else:
        return None, name, "edition"
    shown = rule["name"] + (" " + (values.get("DisplayVersion") or rule.get("version", "")) if build >= 10240 else "")
    paid = "windows" if rule.get("paid") == audience else ""
    return _finding("windows", shown.strip(), "", rule[audience], "system", latest=bool(rule.get("latest")),
                    paid=paid, esu=rule.get("esu", "") if audience == "home" else "",
                    to="windows11" if build >= 22000 else ""), rule["name"], ""


# ---------- Linux ----------

def _linux(root="/"):
    release = os_release(root)
    system, note = linux_system(release, _has_esm(root))
    runtimes = _runtimes()
    return {"system": "linux", "os": system, "os_name": release.get("PRETTY_NAME") or release.get("NAME") or "Linux",
            "os_note": note, "findings": match(runtimes), "count": len(runtimes)}


def os_release(root="/"):
    for path in ("etc/os-release", "usr/lib/os-release"):
        try:
            with open(os.path.join(root, path), encoding="utf-8", errors="replace") as f:
                pairs = (line.strip().split("=", 1) for line in f if "=" in line and not line.startswith("#"))
                return {k: v.strip().strip("\"'") for k, v in pairs}
        except OSError:
            continue
    return {}


def _has_esm(root):
    """Ubuntu Pro adds its own sources for the extra years of fixes."""
    return bool(glob.glob(os.path.join(root, "etc/apt/sources.list.d/*esm*")))


def _numbers(text):
    return tuple(int(n) for n in re.findall(r"\d+", text))


def linux_system(release, esm=False):
    """(finding or None, note) for the distribution named in os-release."""
    distro, version = release.get("ID", "").lower(), release.get("VERSION_ID", "")
    if not distro:
        return None, "no_release"
    if distro in ROLLING:
        return None, "rolling"
    if distro == "centos" and "stream" in release.get("NAME", "").lower():
        distro = "centos-stream"
    rules = facts()["linux"]
    rule = rules.get(distro)
    if not rule or not version or "lmde" in release.get("NAME", "").lower():
        return None, "distro_unknown"
    key = version if rule["series"] == "full" else version.split(".")[0]
    end, latest = rule["ends"].get(key), False
    if not end and rule.get("older") and _numbers(key):
        oldest = min(rule["ends"], key=_numbers)
        if _numbers(key) < _numbers(oldest):
            end, latest = rule["ends"][oldest], True
    if not end:
        return None, ""
    name = release.get("PRETTY_NAME") or f"{release.get('NAME', distro)} {version}"
    pro = esm and key in rule.get("pro", [])
    return _finding(distro, name, version, end, "system", latest=latest, pro=pro,
                    paid="rhel" if rule.get("paid") else "", to="ubuntu_lts" if key in rule.get("pro", []) else ""), ""


def _runtimes():
    """Python and Node.js on the PATH that the distribution didn't install, with their version."""
    found = []
    for command, label in (("python3", "Python"), ("python2", "Python"), ("node", "Node.js")):
        path = shutil.which(command)
        if not path or os.path.realpath(path).startswith(SYSTEM_PLACES) and path.startswith(SYSTEM_PLACES):
            continue
        version = _version(path)
        if version:
            found.append({"name": f"{label} {version}", "version": version})
    return found


def _version(path):
    try:
        done = subprocess.run([path, "--version"], capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"(\d+\.\d+(\.\d+)?)", (done.stdout + done.stderr).decode("utf-8", "replace"))
    return m.group(1) if m else ""


# ---------- in words ----------

def last_day(end):
    """The last day that still had fixes: '2025-10' means until the end of October."""
    parts = [int(n) for n in end.split("-")]
    if len(parts) == 3:
        return datetime.date(*parts)
    if len(parts) == 2:
        return datetime.date(parts[0], parts[1], calendar.monthrange(parts[0], parts[1])[1])
    return datetime.date(parts[0], 12, 31)


def when(end, lang):
    parts = [int(n) for n in end.split("-")]
    month = t(lang, f"outdated.month.{parts[1]}") if len(parts) > 1 else ""
    precision = ("year", "month", "day")[len(parts) - 1]
    return precision, t(lang, "outdated.date." + precision, year=parts[0], month=month,
                        day=parts[2] if len(parts) == 3 else "")


def _row(f, lang, today):
    left = (last_day(f["end"]) - today).days
    if left > SOON:
        return None
    precision, date = when(f["end"], lang)
    ended = left < 0
    title = f["name"] + (f" ({f['version']})" if f["version"] and not re.search(r"\d", f["name"]) else "")
    if ended:
        detail = [t(lang, "outdated.since.latest" if f["latest"] else "outdated.since", date=date)]
    else:
        detail = [t(lang, "outdated.ends." + precision, date=date)]
    detail.append(t(lang, "outdated.why." + f["kind"]))
    if f["esu"] and today > last_day(f["esu"]):
        detail.append(t(lang, "outdated.why.esu", date=when(f["esu"], lang)[1]))
    if f["paid"]:
        detail.append(t(lang, "outdated.why.paid." + f["paid"]))
    if f["pro"]:
        detail.append(t(lang, "outdated.why.pro"))
    if f["kind"] == "system":
        tip = t(lang, "outdated.do." + (f["to"] or ("windows" if f["id"] == "windows" else "linux")))
        links = []
    elif f["runtime"]:
        tip, links = t(lang, "outdated.do.runtime"), ["versions", "unused"]
    else:
        tip = t(lang, "outdated.do.replace", to=f["to"]) if f["to"] else t(lang, "outdated.do.uninstall")
        links = ["unused"]
    sure = ended and not f["paid"] and not f["pro"]
    return {"level": "critical" if sure else "warning", "sure": sure, "title": title, "detail": " ".join(detail),
            "tip": tip, "links": links, "end": f["end"],
            "system": f["kind"] == "system"}


def tell(data, lang, today=None):
    today = today or datetime.date.today()
    rows = [r for r in (_row(f, lang, today) for f in ([data["os"]] if data["os"] else []) + data["findings"]) if r]
    rows.sort(key=lambda r: (not r["sure"], not r["system"], r["end"]))
    sure = [r for r in rows if r["sure"]]
    if len(sure) == 1:
        headline = t(lang, "outdated.headline.one", name=sure[0]["title"])
    elif sure:
        headline = t(lang, "outdated.headline.many", n=len(sure))
    elif rows:
        headline = t(lang, "outdated.headline.check")
    else:
        headline = t(lang, "outdated.headline.none")
    known = len(facts()["programs"]) + len(facts()["windows"]) + len(facts()["linux"])
    which = data["system"] if data["count"] or data["system"] == "windows" else "linux_none"
    summary = t(lang, "outdated.summary." + which, n=number(data["count"], lang), system=data["os_name"], known=known)
    notes = [t(lang, "outdated.note." + data["system"])]
    if data["os_note"]:
        notes.append(t(lang, "outdated.note." + data["os_note"], system=data["os_name"]))
    notes.append(t(lang, "outdated.note.list"))
    return {"headline": headline, "summary": summary,
            "rows": [{k: r[k] for k in ("level", "title", "detail", "tip", "links")} for r in rows], "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for row in told["rows"]:
        print()
        print(f"{mark(row['level'])}  {bold(row['title'])}")
        paragraph(row["detail"], 4)
        paragraph(row["tip"], 4)
    print()
    for note in told["notes"] if everything else told["notes"][:1]:
        paragraph(note)
