"""Internet use per program.

Windows keeps 30 days of use per program by itself (the same as Settings, Network, Data usage), and anyone can read
it: that is what this screen shows there. Linux keeps no such record, and without administrator rights it doesn't
say how many bytes each program moves. So there it measures what is honest: the total of the network adapter,
second by second, and which programs talk to the internet meanwhile.
"""
import collections
import ctypes
import functools
import json
import os
import string
import subprocess
import threading
import time

import psutil

from . import _homenet
from .console import bold, paragraph
from .catalog import catalog
from .networks import place
from .texts import duration, percent, size, t
from .windows import exe_details

WINDOWS = _homenet.WINDOWS
RESET = 60            # seconds without being asked: the screen was closed, start again
KEEP = 100            # samples kept, about five minutes at one every three seconds
HISTORY_AGE = 300     # seconds between readings of the Windows history: it takes a few seconds
DAYS = 30
SHOWN = 15            # programs in the main list; the rest are folded

_lock, _history_lock = threading.Lock(), threading.Lock()
_state = {}
_history = {"at": None, "data": None, "running": False}


def look():
    if WINDOWS:
        return {"system": "windows", "live": None, "history": _read_history()}
    return {"system": "linux", "live": _measure(), "history": None}


def _measure():
    with _lock:
        now = time.monotonic()
        adapter = _homenet.active()
        name = adapter["name"] if adapter else None
        if not _state or now - _state["last"] > RESET or _state["adapter"] != name:
            _state.clear()
            _state.update(started=now, adapter=name, wifi=bool(adapter and adapter["wifi"]),
                          samples=collections.deque(maxlen=KEEP), programs={})
        _state["last"] = now
        _sample(name)
        if len(_state["samples"]) == 1:
            time.sleep(1)  # a speed needs two moments; the first look waits for the second
            _sample(name)
        now = time.monotonic()
        _watch_programs(now)
        samples = list(_state["samples"])
        return {"adapter": name, "wifi": _state["wifi"], "seconds": round(now - _state["started"]), "samples": [
                    [round(b[0] - a[0], 2), b[1] - a[1], b[2] - a[2]] for a, b in zip(samples, samples[1:])],
                "programs": [dict(p, ago=round(now - p["last"])) for p in _state["programs"].values()]}
def _sample(name):
    counters = psutil.net_io_counters(pernic=True).get(name) if name else None
    if counters:
        _state["samples"].append((time.monotonic(), counters.bytes_recv, counters.bytes_sent))


def _watch_programs(now):
    """Who has connections to the internet now. Kept for the whole time the screen is open."""
    try:
        connections = psutil.net_connections("inet")
    except (psutil.Error, OSError):
        return
    names, found = _state.setdefault("names", {}), {}
    for c in connections:
        if not c.raddr or not c.pid or c.status != psutil.CONN_ESTABLISHED:
            continue
        kind, company, _ = place(c.raddr.ip)
        if kind != "internet":
            continue
        if c.pid not in names:
            try:
                names[c.pid] = psutil.Process(c.pid).name()
            except (psutil.Error, OSError):
                names[c.pid] = None
        if not names[c.pid]:
            continue
        entry = catalog().find(names[c.pid])
        key = entry["id"] if entry else "?" + names[c.pid].lower()
        talk = found.setdefault(key, {"id": key, "names": entry["name"] if entry else None,
                                      "executable": names[c.pid], "now": 0, "companies": set()})
        talk["now"] += 1
        if company:
            talk["companies"].add(company)
    for p in _state["programs"].values():
        p["now"] = 0
    for key, talk in found.items():
        record = _state["programs"].setdefault(key, dict(talk, most=0, companies=[], last=now))
        record.update(now=talk["now"], last=now, most=max(record["most"], talk["now"]),
                      companies=sorted(set(record["companies"]) | talk["companies"]))




# ---------- the history Windows keeps ----------

HISTORY_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$list = [System.Collections.Generic.IReadOnlyList`1]
$byApp = $as.MakeGenericMethod($list.MakeGenericType([Windows.Networking.Connectivity.AttributedNetworkUsage]))
$byNet = $as.MakeGenericMethod($list.MakeGenericType([Windows.Networking.Connectivity.NetworkUsage]))
$states = New-Object Windows.Networking.Connectivity.NetworkUsageStates
$whole = [Windows.Networking.Connectivity.DataUsageGranularity]::Total
$now = [DateTimeOffset]::Now
$from = $now.AddDays(-DAYS)
$k = 0
# Every question is asked first and answered later: the networks are read at the same time.
$asked = foreach ($p in [Windows.Networking.Connectivity.NetworkInformation]::GetConnectionProfiles()) {
  $k++
  try {
    [pscustomobject]@{ n = $k; a = $byApp.Invoke($null, @($p.GetAttributedNetworkUsageAsync($from, $now, $states)))
                       t = $byNet.Invoke($null, @($p.GetNetworkUsageAsync($from, $now, $whole, $states))) }
  } catch {}
}
$rows = foreach ($x in $asked) {
  try { if ($x.a.Wait(15000)) { foreach ($r in $x.a.Result) {
    [pscustomobject]@{ n = $x.n; i = $r.AttributionId; d = $r.BytesReceived; u = $r.BytesSent } } } } catch {}
  try { if ($x.t.Wait(15000)) { foreach ($r in $x.t.Result) {
    [pscustomobject]@{ n = $x.n; all = 1; d = $r.BytesReceived; u = $r.BytesSent } } } } catch {}
}
ConvertTo-Json -Compress -InputObject @($rows)
""".replace("DAYS", str(DAYS))


def _read_history():
    """The record as last read. The first look waits for it; later ones read it again aside when it is old."""
    with _history_lock:
        stale = _history["at"] is None or time.monotonic() - _history["at"] > HISTORY_AGE
        if stale and not _history["running"]:
            _history["running"] = True
            threading.Thread(target=_fill_history, daemon=True).start()
    while _history["data"] is None and _history["running"]:
        time.sleep(0.1)
    return _history["data"]


def _fill_history():
    try:
        rows = _powershell(HISTORY_SCRIPT)
        if isinstance(rows, dict):
            rows = [rows]
        found = history(rows) if isinstance(rows, list) else {"failed": True, "networks": 0, "programs": [],
                                                              "down": 0, "up": 0}
        found["service"] = _service()
        _history["data"] = found
    finally:
        _history["at"] = time.monotonic()
        _history["running"] = False


def history(rows):
    """Adds up each program over all the networks, the most used first, and what the networks counted in all."""
    totals, networks, whole = {}, set(), [0, 0]
    for r in rows:
        if not isinstance(r, dict):
            continue
        down, up = int(r.get("d") or 0), int(r.get("u") or 0)
        if r.get("all"):
            whole[0] += down
            whole[1] += up
            continue
        if not down + up:
            continue
        total = totals.setdefault(r.get("i") or "", [0, 0])
        total[0] += down
        total[1] += up
        networks.add(r.get("n"))
    programs = sorted(({"id": k, "down": v[0], "up": v[1]} for k, v in totals.items()),
                      key=lambda x: -(x["down"] + x["up"]))
    return {"failed": False, "networks": len(networks), "programs": programs, "down": whole[0], "up": whole[1]}


def _service():
    """The Data Usage service (DusmSvc) counts it all: 'running', 'stopped'... or None if it can't be seen."""
    try:
        return psutil.win_service_get("DusmSvc").status()
    except (psutil.Error, OSError, AttributeError):
        return None


def _powershell(script):
    program = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "WindowsPowerShell", "v1.0",
                           "powershell.exe")
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $ErrorActionPreference = 'Stop'\n" + script
    try:
        done = subprocess.run([program, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                               script], capture_output=True, timeout=120, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(done.stdout.decode("utf-8-sig", "replace") or "null")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


# ---------- readable names ----------

def app_name(attribution, lang):
    """(name, file) for what Windows counts: a program's path, a Store app's family name, or nothing for Windows.

    '\\device\\harddiskvolume3\\program files\\mozilla firefox\\firefox.exe' -> ('Firefox', 'C:\\program files...').
    """
    if not attribution or attribution.lower() == "system":
        return t(lang, "traffic.system"), ""
    if "\\" not in attribution:  # a Store app: "Microsoft.WindowsStore_8wekyb3d8bbwe"
        return _store_names().get(attribution.lower()) or attribution.split("_")[0].split(".")[-1], ""
    path = drive_path(attribution)
    executable = path.rsplit("\\", 1)[-1]
    entry = catalog().find(executable)
    if entry:
        return entry["name"][lang], path
    # The description inside the file names it better than "updater.exe"; the file is shown too, as it can lie.
    return exe_details(path)[0] or executable, path


def drive_path(device_path, drives=None):
    """'\\device\\harddiskvolume3\\x.exe' -> 'C:\\x.exe', as the person knows it. Unchanged if no drive matches."""
    for device, letter in (_drives() if drives is None else drives).items():
        if device_path.lower().startswith(device.lower() + "\\"):
            return letter + device_path[len(device):]
    return device_path


@functools.lru_cache(1)
def _drives():
    """{'\\device\\harddiskvolume3': 'C:'} for every drive letter."""
    found = {}
    if not WINDOWS:
        return found
    for letter in string.ascii_uppercase:
        buffer = ctypes.create_unicode_buffer(512)
        if ctypes.windll.kernel32.QueryDosDeviceW(letter + ":", buffer, 512):
            found.setdefault(buffer.value, letter + ":")
    return found


@functools.lru_cache(1)
def _store_names():
    """{family name: the name Windows shows} for the Store apps of this user, from the registry."""
    names = {}
    if not WINDOWS:
        return names
    import winreg
    where = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, where)
    except OSError:
        return names
    with key:
        index = 0
        while True:
            try:
                full = winreg.EnumKey(key, index)
            except OSError:
                break
            index += 1
            family = (full.split("_")[0] + "_" + full.rsplit("_", 1)[-1]).lower()
            if family in names:
                continue
            try:
                with winreg.OpenKey(key, full) as package:
                    shown = winreg.QueryValueEx(package, "DisplayName")[0]
            except OSError:
                continue
            if isinstance(shown, str):
                shown = _resource(full, shown)
                if shown:
                    names[family] = shown
    return names


def _resource(full, text):
    """A display name may point to a text inside the app ('ms-resource:AppName'): ask Windows for it."""
    if text.startswith("ms-resource:"):
        rest = text[len("ms-resource:"):]
        text = "@{%s?%s}" % (full, "ms-resource:" + rest if rest.startswith("//")
                             else "ms-resource://%s/resources/%s" % (full.split("_")[0], rest))
    if not text.startswith("@"):
        return text
    buffer = ctypes.create_unicode_buffer(512)
    try:
        if ctypes.windll.shlwapi.SHLoadIndirectString(text, buffer, 512, None) == 0:
            return buffer.value
    except OSError:
        pass
    return None


# ---------- in words ----------

def rate(count, seconds, lang):
    return t(lang, "traffic.per_second", size=size(count / seconds if seconds else 0, lang))


def tell(data, lang):
    if data["system"] == "windows":
        return _tell_history(data["history"], lang)
    return _tell_live(data["live"], lang)


def _tell_history(h, lang):
    told = {"headline": "", "summary": "", "live": None, "programs": [], "history": None,
            "notes": [t(lang, "traffic.note.settings")]}
    if not h or h["failed"]:
        told.update(headline=t(lang, "traffic.headline.failed"), summary=t(lang, "traffic.failed"))
        return told
    if not h["programs"]:
        off = h.get("service") not in (None, "running")
        told.update(headline=t(lang, "traffic.headline.off" if off else "traffic.headline.empty"),
                    summary=t(lang, "traffic.off" if off else "traffic.empty"))
        return told
    merged = {}
    for x in h["programs"]:
        name, path = app_name(x["id"], lang)
        row = merged.setdefault((name, path.rsplit("\\", 1)[-1].lower()), {"name": name, "file": path, "down": 0,
                                                                          "up": 0})
        row["down"] += x["down"]
        row["up"] += x["up"]
    rows = sorted(merged.values(), key=lambda r: -(r["down"] + r["up"]))
    down, up = sum(r["down"] for r in rows), sum(r["up"] for r in rows)
    top = rows[0]["down"] + rows[0]["up"]
    told_rows = [{"name": r["name"], "file": r["file"], "total": size(r["down"] + r["up"], lang),
                  "detail": t(lang, "traffic.row", down=size(r["down"], lang), up=size(r["up"], lang)),
                  "bar": round((r["down"] + r["up"]) / top, 3)} for r in rows]
    told.update(
        headline=t(lang, "traffic.headline.top", name=rows[0]["name"], size=size(top, lang),
                   percent=percent(100 * top / (down + up), lang), days=DAYS),
        summary=t(lang, "traffic.summary" if h["networks"] != 1 else "traffic.summary_one", days=DAYS,
                  down=size(down, lang), up=size(up, lang), n=h["networks"], programs=len(rows)),
        history={"rows": told_rows[:SHOWN], "more": told_rows[SHOWN:]})
    unknown = h.get("down", 0) + h.get("up", 0) - down - up
    if unknown > max(100 * 2**20, (down + up) / 20):  # small gaps are only rounding and the last hour
        told["summary"] += " " + t(lang, "traffic.unknown", size=size(unknown, lang))
    told["notes"] += [t(lang, "traffic.note.counts"), t(lang, "traffic.note.windows")]
    return told


def _tell_live(data, lang):
    samples = data["samples"]
    last = samples[-1] if samples else None
    window = samples[-5:]
    down_total, up_total = sum(s[1] for s in samples), sum(s[2] for s in samples)
    if not data["adapter"]:
        headline = t(lang, "traffic.headline.offline")
    elif not last:
        headline = t(lang, "traffic.headline.starting")
    else:
        recent = sum(s[0] for s in window)
        down, up = sum(s[1] for s in window) / recent, sum(s[2] for s in window) / recent
        headline = t(lang, "traffic.headline.quiet") if down + up < 10240 else t(
            lang, "traffic.headline.busy", down=rate(down * recent, recent, lang), up=rate(up * recent, recent, lang))
    live = {"down": [round(s[1] / s[0]) if s[0] else 0 for s in samples],
            "up": [round(s[2] / s[0]) if s[0] else 0 for s in samples],
            "down_now": rate(last[1], last[0], lang) if last else "",
            "up_now": rate(last[2], last[0], lang) if last else "",
            "since": t(lang, "traffic.since", time=duration(data["seconds"], lang),
                       down=size(down_total, lang), up=size(up_total, lang)) if data["seconds"] >= 60 else ""}
    programs = sorted(data["programs"], key=lambda p: (-p["now"], p["ago"], -p["most"]))
    told_programs = [{
        "id": p["id"], "name": p["names"][lang] if p["names"] else p["executable"],
        "when": t(lang, "traffic.talking" if p["now"] > 1 else "traffic.talking_one", n=p["now"]) if p["now"]
        else t(lang, "traffic.talked", time=duration(p["ago"], lang)),
        "now": p["now"] > 0, "companies": ", ".join(p["companies"][:4])} for p in programs]
    notes = [t(lang, "traffic.note.linux"), t(lang, "traffic.note.nethogs")]
    if data["adapter"]:
        notes.append(t(lang, "traffic.note.adapter", adapter=data["adapter"]))
    return {"headline": headline, "summary": t(lang, "traffic.intro"), "live": live, "programs": told_programs,
            "history": None, "notes": notes}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    if told["live"] and told["live"]["since"]:
        paragraph(told["live"]["since"])
    if told["programs"]:
        print("\n" + bold(t(lang, "traffic.programs")))
        for p in told["programs"]:
            print(f"  {p['name']}: {p['when']}" + (f" ({p['companies']})" if p["companies"] else ""))
    h = told["history"]
    if h:
        print("\n" + bold(t(lang, "traffic.history.title", days=DAYS)))
        for r in h["rows"] + (h["more"] if everything else []):
            print(f"  {r['total']:>9}  {r['name']}  ({r['detail']})")
        if h["more"] and not everything:
            print("  " + t(lang, "traffic.history.more", n=len(h["more"])))
    for note in told["notes"]:
        print()
        paragraph(note)
