"""What did each update bring? Installed Windows updates grouped by kind, the ones that failed, and whether a restart
is waiting; on Linux, when packages were last updated. It only reads the history: it never looks for, downloads or
installs anything."""
import glob
import gzip
import json
import os
import pathlib
import re
import sys
import threading
import time

from . import _devices
from . import _security as sec
from .console import bold, mark, paragraph
from .texts import duration, number, t

WINDOWS = sys.platform == "win32"
CACHE = 600            # seconds: the history changes a few times a day, and reading it takes a few seconds
LEVELS = ("critical", "warning", "unknown", "ok")
LATE, OLD = 45, 90     # days without Windows' monthly update, as the Protection screen counts them
SHOWN = 12             # updates shown in each group; the rest are counted
KINDS = ("windows", "feature", "security", "dotnet", "security_app", "msrt", "definitions", "driver", "store", "office",
         "other_kb", "hotfix", "other")
# Updates that always have the same KB number, whatever the language of Windows.
FIXED = {"2267602": "definitions", "915597": "definitions", "2461484": "definitions", "4052623": "security_app",
         "5007651": "security_app", "890830": "msrt"}
SUCCEEDED, FAILED = (2, 3), (4, 5)  # ResultCode: 2 done, 3 done with errors, 4 failed, 5 cancelled
RESTART_KEYS = ("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired",
                "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending")
# Read-only: the history of what was installed. Nothing is searched for, downloaded or installed.
SCRIPT = r"""
$epoch = [datetime]'1970-01-01'
$q = @(Get-CimInstance -Query 'SELECT HotFixID, Description, InstalledOn FROM Win32_QuickFixEngineering' |
 ForEach-Object {
  $d = $_.InstalledOn
  if ($d -is [string]) {
    try { $d = [datetime]::Parse($d, [Globalization.CultureInfo]::InvariantCulture) } catch { $d = $null } }
  $on = $null; if ($d -is [datetime]) { $on = [int64](($d.ToUniversalTime() - $epoch).TotalSeconds) }
  [pscustomobject]@{ kb = [string]$_.HotFixID; description = [string]$_.Description; on = $on } })
$h = $null
try {
  $s = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
  $n = [Math]::Min($s.GetTotalHistoryCount(), 1000)
  if ($n -gt 0) { $h = @($s.QueryHistory(0, $n) | ForEach-Object { [pscustomobject]@{
    title = [string]$_.Title; on = [int64](($_.Date - $epoch).TotalSeconds); result = [int]$_.ResultCode
    operation = [int]$_.Operation; code = [int64]$_.HResult
    products = @($_.Categories | ForEach-Object { [string]$_.Name }) } }) }
  else { $h = @() }
} catch {}
@{ installed = $q; history = $h } | ConvertTo-Json -Depth 3
"""

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look(root="/"):
    with _lock:
        if _cache["data"] is None or time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux(pathlib.Path(root))
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))


# ---------- Windows ----------

def _windows():
    found = sec.powershell(SCRIPT, timeout=90) or {}
    current = sec.values("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion")
    build = str(current.get("CurrentBuildNumber") or "")
    pause = str(sec.values("SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings").get("PauseUpdatesExpiryTime") or "")
    history = found.get("history")
    return {"system": "windows", "build": int(build) if build.isdigit() else None, "revision": current.get("UBR"),
            "version": str(current.get("DisplayVersion") or current.get("ReleaseId") or ""),
            "restart": any(sec.exists(key) for key in RESTART_KEYS),
            "paused": pause[:10] if re.match(r"\d{4}-\d\d-\d\d", pause) else "",
            "history_read": history is not None,
            "installed": [_installed(q) for q in sec.as_list(found.get("installed")) if isinstance(q, dict)],
            "history": [_entry(h) for h in sec.as_list(history) if isinstance(h, dict) and h.get("operation") == 1]}


def _installed(q):
    kb = re.search(r"(\d{5,8})", str(q.get("kb") or ""))
    return {"kb": kb.group(1) if kb else "", "description": str(q.get("description") or ""), "on": q.get("on")}


def _entry(h):
    title = str(h.get("title") or "")
    kb = re.search(r"KB(\d{5,8})", title)
    return {"title": title, "kb": kb.group(1) if kb else "", "on": h.get("on"), "result": h.get("result"),
            "code": (h.get("code") or 0) & 0xFFFFFFFF, "products": [str(p) for p in sec.as_list(h.get("products"))]}


def kind(entry):
    """The kind of an update, from what doesn't change with the language: KB numbers, product names, the Store's
    product ids, and the build or version written in the title."""
    title, kb = entry["title"], entry["kb"]
    if kb in FIXED:
        return FIXED[kb]
    if re.match(r"[0-9A-Z]{12}-", title):
        return "store"
    if re.search(r"\(\d{5}\.\d+\)", title):
        return "windows"
    if ".NET" in title:
        return "dotnet"
    if any("office" in p.lower() or "365" in p for p in entry["products"]):
        return "office"
    if any("defender" in p.lower() for p in entry["products"]):
        return "definitions" if not kb else "security_app"
    if not kb and re.search(r"\b\d\dH\d\b", title):
        return "feature"
    if not kb and re.search(r"(\(\d+(\.\d+)+\)| - \S.* - \d+(\.\d+)+)\s*$", title):
        return "driver"  # drivers are named by their maker, with their version at the end and no KB
    return "other_kb" if kb else "other"


def _same(entry):
    """What makes two tries the same update: its KB, its Store id, or its title without the version."""
    if entry["kb"] in FIXED:
        return FIXED[entry["kb"]]
    store = re.match(r"[0-9A-Z]{12}-", entry["title"])
    return entry["kb"] or (store.group(0) if store else re.sub(r"\s*\([^)]*\)\s*$", "", entry["title"]))


# ---------- Linux ----------

def _linux(root):
    from . import server_review
    runs, tool = _apt_runs(root), "apt"
    if not runs and (root / "var/log/pacman.log").exists():
        runs, tool = _pacman_runs(root / "var/log/pacman.log"), "pacman"
    if not runs:
        runs, tool = _rpm_runs(), "rpm"
    if not runs:
        tool = ""
    pending = {"total": None, "security": None, "days": None, "tool": ""}
    if (root / "var/lib/dpkg").exists() or (root / "etc/dnf").exists():
        check = server_review._updates(root)[0]
        pending.update({k: check["values"].get(k) for k in ("total", "security", "days", "tool")})
    elif tool == "pacman":
        answer = server_review._run("pacman", "-Qu")
        if answer and answer[0] in (0, 1):  # 1: nothing to update
            pending.update(total=len([line for line in answer[1].splitlines() if line.strip()]), tool="pacman")
        stamp = _newest(root / "var/lib/pacman/sync")
        pending["days"] = int((time.time() - stamp) // 86400) if stamp else None
    reboot = server_review._reboot(root)
    return {"system": "linux" if sys.platform.startswith("linux") else "other", "tool": tool,
            "runs": sorted(runs, key=lambda r: -r["on"])[:10], "pending": pending,
            "reboot": {"level": reboot["level"], "packages": reboot["values"].get("packages", [])}}


def _newest(folder):
    try:
        return max((p.stat().st_mtime for p in folder.iterdir()), default=None)
    except OSError:
        return None


def _apt_runs(root):
    """Each apt run that installed or upgraded packages: when, and how many. The log can be read without sudo."""
    runs = []
    for path in sorted(glob.glob(str(root / "var/log/apt/history.log*")))[:3]:
        try:
            opener = gzip.open if path.endswith(".gz") else open
            with opener(path, "rt", encoding="utf-8", errors="replace") as file:
                text = file.read()
        except OSError:
            continue
        runs += parse_apt(text)
    return runs


def parse_apt(text):
    runs = []
    for block in re.split(r"\n\s*\n", text):
        start = re.search(r"^Start-Date:\s*(\d{4}-\d\d-\d\d)\s+(\d\d:\d\d:\d\d)", block, re.M)
        count = sum(len(re.findall(r"[^\s,]+ \([^)]*\)", line.split(":", 1)[1]))
                    for line in block.splitlines() if line.startswith(("Install:", "Upgrade:")))
        if start and count:
            runs.append({"on": _local(start.group(1) + " " + start.group(2)), "count": count})
    return runs


def _pacman_runs(path):
    try:
        text = path.read_text("utf-8", "replace")
    except OSError:
        return []
    return parse_pacman(text)


def parse_pacman(text):
    runs, current = [], None
    for line in text.splitlines():
        moment = re.match(r"\[(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)", line)
        if not moment:
            continue
        if "[ALPM] transaction started" in line:
            current = {"on": _local(moment.group(1) + " " + moment.group(2) + ":00"), "count": 0}
        elif current and re.search(r"\[ALPM\] (upgraded|installed) ", line):
            current["count"] += 1
        elif current and "[ALPM] transaction completed" in line:
            if current["count"]:
                runs.append(current)
            current = None
    return runs


def _rpm_runs():
    """Fedora, RHEL, openSUSE: when each package was installed, grouped into runs ten minutes apart."""
    from . import server_review
    answer = server_review._run("rpm", "-qa", "--qf", "%{INSTALLTIME}\n", timeout=30)
    if not answer or answer[0]:
        return []
    moments = sorted(int(x) for x in answer[1].split() if x.isdigit())
    runs = []
    for moment in moments:
        if runs and moment - runs[-1]["last"] <= 600:
            runs[-1].update(last=moment, count=runs[-1]["count"] + 1)
        else:
            runs.append({"on": moment, "last": moment, "count": 1})
    return [{"on": r["on"], "count": r["count"]} for r in runs[1:]]  # the first is the installation itself


def _local(text):
    try:
        return int(time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S")))
    except (ValueError, OverflowError):
        return 0


# ---------- in words ----------

def tell(data, lang, now=None):
    now = now or time.time()
    if data["system"] == "windows":
        return _tell_windows(data, lang, now)
    if data["system"] == "linux":
        return _tell_linux(data, lang, now)
    return {"level": "unknown", "headline": t(lang, "updates.other"), "facts": [], "rows": [], "groups": [],
            "notes": []}


def _months(lang):
    return t(lang, "updates.months").split()


def _ago(moment, lang, now):
    return t(lang, "updates.ago", time=duration(max(now - moment, 60), lang)) if moment else t(lang, "updates.never")


def _tell_windows(data, lang, now):
    months = _months(lang)
    entries = [dict(e, kind=kind(e)) for e in data["history"]]
    done = [e for e in entries if e["result"] in SUCCEEDED]
    by_kb = {e["kb"]: e["kind"] for e in done if e["kb"]}
    for q in data["installed"]:  # in the installed list but not in the history: Windows' own setup put them there
        if q["kb"] and q["kb"] not in by_kb:
            q_kind = "security" if q["description"] == "Security Update" else \
                "hotfix" if q["description"] == "Hotfix" else "other_kb"
            done.append({"title": "KB" + q["kb"], "kb": q["kb"], "on": q["on"], "kind": q_kind, "products": []})
            by_kb[q["kb"]] = q_kind
    groups = []
    for k in KINDS:
        items = sorted((e for e in done if e["kind"] == k), key=lambda e: -(e["on"] or 0))
        if not items:
            continue
        groups.append({"kind": k, "title": t(lang, "updates.kind." + k), "explain": t(lang, f"updates.kind.{k}.detail"),
                       "count": len(items), "count_text": number(len(items), lang),
                       "last": _devices.day(items[0]["on"], months),
                       "items": [_item(e, months) for e in items[:SHOWN]],
                       "more": t(lang, "updates.more", n=len(items) - SHOWN) if len(items) > SHOWN else ""})
    # Windows' own updates first, the antivirus's daily ones last, the rest by the newest.
    groups.sort(key=lambda g: (g["kind"] == "definitions", g["kind"] not in ("windows", "feature", "security"),
                               -max(e["on"] or 0 for e in done if e["kind"] == g["kind"])))

    rows = []
    windows = [e["on"] for e in done if e["kind"] in ("windows", "feature", "security") and e["on"]]
    last = max(windows, default=None)
    days = (now - last) / 86400 if last else None
    level = "unknown" if days is None else "critical" if days > OLD else "warning" if days > LATE else "ok"
    rows.append({"level": level, "title": t(lang, "updates.last." + ("none" if last is None else "seen"),
                                            when=_ago(last, lang, now)),
                 "detail": t(lang, "updates.last.detail." + level), "items": []})
    if data["restart"]:
        rows.append({"level": "warning", "title": t(lang, "updates.restart"),
                     "detail": t(lang, "updates.restart.detail"),
                     "items": []})
    if data["paused"] and data["paused"] >= time.strftime("%Y-%m-%d", time.localtime(now)):
        rows.append({"level": "warning", "title": t(lang, "updates.paused", date=data["paused"]),
                     "detail": t(lang, "updates.paused.detail"), "items": []})
    failed = _failed(entries, months, lang, now)
    if failed:
        rows.append({"level": "warning", "title": t(lang, "updates.failed", n=len(failed)),
                     "detail": t(lang, "updates.failed.detail"), "items": failed})

    version = ("Windows 11" if (data["build"] or 0) >= 22000 else "Windows 10") if data["build"] else "Windows"
    build = f"{data['build']}.{data['revision']}" if data["build"] and data["revision"] is not None else \
        str(data["build"] or "?")
    facts = [[t(lang, "updates.fact.version"), f"{version} {data['version']}".strip()],
             [t(lang, "updates.fact.build"), build],
             [t(lang, "updates.fact.restart"), t(lang, "updates.yes" if data["restart"] else "updates.no")]]
    notes = [t(lang, "updates.note.read"), t(lang, "updates.note.links")]
    if not data["history_read"]:
        notes.insert(0, t(lang, "updates.note.no_history"))
    worst = min((r["level"] for r in rows), key=LEVELS.index)
    first = next(r for r in rows if r["level"] == worst)
    return {"level": worst, "headline": first["title"], "facts": facts, "rows": rows, "groups": groups, "notes": notes}


def _item(e, months):
    link = f"https://support.microsoft.com/help/{e['kb']}" if e["kb"] and e["kind"] not in ("definitions",) else ""
    return {"date": _devices.day(e["on"], months), "title": e["title"], "kb": "KB" + e["kb"] if e["kb"] else "",
            "link": link}


def _failed(entries, months, lang, now):
    """Failures of the last months that no later try of the same update fixed, newest first. Store apps are left out:
    the Store updates them by itself too, and that doesn't show in this history."""
    newest_done = {}
    for e in entries:
        if e["result"] in SUCCEEDED:
            key = _same(e)
            newest_done[key] = max(newest_done.get(key, 0), e["on"] or 0)
    failed, seen = [], set()
    from . import error
    for e in sorted(entries, key=lambda x: -(x["on"] or 0)):
        key = _same(e)
        if e["result"] not in FAILED or key in seen or newest_done.get(key, -1) >= (e["on"] or 0) or \
                e["kind"] == "store" or (e["on"] or 0) < now - OLD * 86400:
            continue
        seen.add(key)
        code = f"0x{e['code']:08X}" if e["code"] else ""
        why = ""
        if code:
            finding = (error.tell(error.look(code), lang).get("findings") or [{}])[0]
            why = finding.get("title", "") if finding.get("known") else ""
        failed.append(dict(_item(e, months), code=code, why=why))
    return failed[:SHOWN]


def _tell_linux(data, lang, now):
    months = _months(lang)
    rows = []
    last = data["runs"][0] if data["runs"] else None
    if last:
        days = (now - last["on"]) / 86400
        level = "critical" if days > OLD else "warning" if days > LATE else "ok"
        rows.append({"level": level, "title": t(lang, "updates.linux.last", when=_ago(last["on"], lang, now)),
                     "detail": t(lang, "updates.linux.last.detail" + (".one" if last["count"] == 1 else ""),
                                   n=number(last["count"], lang)), "items": []})
    else:
        rows.append({"level": "unknown", "title": t(lang, "updates.linux.none"),
                     "detail": t(lang, "updates.linux.none.detail"), "items": []})
    pending = data["pending"]
    if pending["total"] is not None:
        level = "critical" if pending["security"] else "warning" if pending["total"] else "ok"
        key = "updates.linux.pending" if pending["total"] else "updates.linux.pending.none"
        detail = t(lang, "updates.linux.fresh", days=pending["days"]) if pending["days"] is not None else \
            t(lang, "updates.linux.fresh.unknown")
        if pending["security"]:
            detail = t(lang, "updates.linux.security", n=pending["security"]) + " " + detail
        rows.append({"level": level if pending["total"] or (pending["days"] or 0) <= 7 else "unknown",
                     "title": t(lang, key, n=pending["total"]), "detail": detail, "items": []})
    if data["reboot"]["level"] == "warning":
        packages = ", ".join(data["reboot"]["packages"])
        rows.append({"level": "warning", "title": t(lang, "updates.restart"),
                     "detail": t(lang, "updates.linux.restart", packages=packages or "?"), "items": []})
    runs = [{"date": _devices.day(r["on"], months, hour=True),
             "title": t(lang, "updates.linux.run" + (".one" if r["count"] == 1 else ""), n=number(r["count"], lang)),
             "kb": "", "link": ""} for r in data["runs"]]
    groups = [{"kind": "runs", "title": t(lang, "updates.linux.runs"), "explain": t(lang, "updates.linux.runs.detail"),
               "count": len(runs), "count_text": number(len(runs), lang), "last": runs[0]["date"], "items": runs,
               "more": ""}] if runs else []
    restart = data["reboot"]["level"]
    facts = [[t(lang, "updates.fact.tool"), data["tool"] or "?"],
             [t(lang, "updates.fact.restart"), t(lang, "updates.yes" if restart == "warning" else
                                                  "updates.no" if restart == "ok" else "updates.unknown")]]
    worst = min((r["level"] for r in rows), key=LEVELS.index)
    first = next(r for r in rows if r["level"] == worst)
    return {"level": worst, "headline": first["title"], "facts": facts, "rows": rows, "groups": groups,
            "notes": [t(lang, "updates.linux.note")]}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    print()
    for label, value in told["facts"]:
        print(f"  {label}: {value}")
    for row in told["rows"]:
        print()
        print(f"{mark(row['level']) if row['level'] != 'unknown' else ' ?'}  {bold(row['title'])}")
        paragraph(row["detail"], 4)
        for item in row["items"]:
            why = f"  ({item['code']}{': ' + item['why'] if item['why'] else ''})" if item.get("code") else ""
            paragraph(f"{item['date']}  {item['title']}{why}", 6)
    for group in told["groups"]:
        print()
        print(bold(f"{group['title']} ({group['count_text']}, {t(lang, 'updates.latest')} {group['last']})"))
        paragraph(group["explain"], 4)
        for item in group["items"] if everything else group["items"][:3]:
            link = f"  {item['link']}" if item["link"] and everything else ""
            paragraph(f"{item['date']}  {item['title']}{link}", 6)
        if everything and group["more"]:
            paragraph(group["more"], 6)
    for note in told["notes"]:
        print()
        paragraph(note)
