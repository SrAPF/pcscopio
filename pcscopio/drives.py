"""Network drives: folders of other computers or a NAS that appear here as drives, and the ones that no longer answer.
It never connects, disconnects, mounts or unmounts anything, and never reads passwords."""
import glob
import os
import re
import sys
import threading
import time

from . import _security
from .console import bold, mark, paragraph
from .texts import size, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import ctypes
    import winreg
    from ctypes import wintypes as w

LIMIT = 2  # seconds to wait for an answer: a server that is gone can keep a program waiting for 20 or more
CACHE = 60  # seconds an answer is kept, so the page asking often doesn't ask the servers often
NETWORK_TYPES = {"cifs": "smb", "smb3": "smb", "smbfs": "smb", "nfs": "nfs", "nfs4": "nfs", "fuse.sshfs": "sshfs",
                 "sshfs": "sshfs", "davfs": "webdav", "fuse.davfs2": "webdav", "fuse.rclone": "rclone"}
GVFS_KINDS = {"smb-share": "smb", "sftp": "sshfs", "dav": "webdav", "davs": "webdav", "ftp": "ftp", "ftps": "ftp",
              "nfs": "nfs", "afp-volume": "afp"}
PROVIDERS = {0x20000: "smb", 0x2E0000: "webdav", 0x420000: "nfs"}  # WNNC_NET_LANMAN, _DAV, _MS_NFS
PASSWORD = re.compile(r"(://[^/@:\s]+):[^/@\s]*@")

_answers = {}  # path: (when, (answer, free, total))
_busy = set()
_lock = threading.Lock()


def look():
    return _windows() if WINDOWS else _linux()


def _drive(path, letter="", where="", kind="smb", state="connected", user="", credentials="", source="mapped"):
    return {"letter": letter, "path": PASSWORD.sub(r"\1@", path), "where": where, "kind": kind, "state": state,
            "answers": "unchecked", "free": None, "total": None, "user": user, "credentials": credentials,
            "source": source}


def _check(drives, probe):
    """Asks every connected drive at once, each in its own thread, and waits at most LIMIT seconds for all."""
    started, now = [], time.monotonic()
    for d in drives:
        if d["state"] != "connected":
            continue
        target = d["target"]
        with _lock:
            known = _answers.get(target)
            if known and now - known[0] < CACHE:
                d["answers"], d["free"], d["total"] = known[1]
                continue
            if target in _busy:
                d["answers"] = "no"  # the last question hasn't come back yet
                continue
            _busy.add(target)
        box = {}
        thread = threading.Thread(target=_ask, args=(probe, target, box), daemon=True)
        thread.start()
        started.append((d, thread, box))
    deadline = time.monotonic() + LIMIT
    for d, thread, box in started:
        thread.join(max(0, deadline - time.monotonic()))
        answer = box.get("answer", ("no", None, None))
        d["answers"], d["free"], d["total"] = answer
        with _lock:
            _answers[d["target"]] = (time.monotonic(), answer)
    for d in drives:
        d.pop("target", None)
    return drives


def _ask(probe, target, box):
    try:
        box["answer"] = probe(target)
    except Exception:  # noqa: BLE001 - whatever goes wrong, the drive didn't answer
        box["answer"] = ("no", None, None)
    finally:
        with _lock:
            _busy.discard(target)


# ---------- Windows ----------

def _windows():
    drives = {}
    for letter in _security.subkeys("Network", winreg.HKEY_CURRENT_USER):
        v = _security.values("Network\\" + letter, winreg.HKEY_CURRENT_USER)
        path = str(v.get("RemotePath") or "")
        drives[letter.upper() + ":"] = _drive(path, letter.upper() + ":", kind=_kind(path, v.get("ProviderType")),
                                              state="remembered", user=str(v.get("UserName") or ""))
    for local, remote in _within(_connected, 5) or []:
        key = local or remote.lower()
        if key in drives:
            drives[key]["state"] = "connected"
        else:
            drives[key] = _drive(remote, local, kind=_kind(remote), source="mapped" if local else "connection")
    found = sorted(drives.values(), key=lambda d: (d["letter"] or "~", d["path"].lower()))
    for d in found:
        d["target"] = d["letter"] + "\\" if d["letter"] else d["path"].rstrip("\\") + "\\"
    return {"system": "windows", "drives": _check(found, _free), "shortcuts": _shortcuts(), "offline": _offline()}


def _kind(path, provider=None):
    low = path.lower()
    if provider in PROVIDERS:
        return PROVIDERS[provider]
    return "webdav" if low.startswith("http") or "@ssl" in low or "davwwwroot" in low else "smb"


def _within(call, seconds):
    """What `call` returns, or None if it fails or takes longer than `seconds` (it is left to finish alone)."""
    box = {}

    def run():
        try:
            box["result"] = call()
        except OSError:
            pass

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(seconds)
    return box.get("result")


def _connected():
    """(letter or "", remote path) of every network folder connected now, with or without a letter."""

    class Resource(ctypes.Structure):
        _fields_ = [("scope", w.DWORD), ("type", w.DWORD), ("display", w.DWORD), ("usage", w.DWORD),
                    ("local", w.LPWSTR), ("remote", w.LPWSTR), ("comment", w.LPWSTR), ("provider", w.LPWSTR)]

    try:
        mpr = ctypes.WinDLL("mpr")
    except OSError:
        return []
    handle = w.HANDLE()
    if mpr.WNetOpenEnumW(1, 1, 0, None, ctypes.byref(handle)):  # RESOURCE_CONNECTED, RESOURCETYPE_DISK
        return []
    found = []
    try:
        buffer = ctypes.create_string_buffer(16384)
        for _ in range(100):
            count, room = w.DWORD(0xFFFFFFFF), w.DWORD(len(buffer))
            answer = mpr.WNetEnumResourceW(handle, ctypes.byref(count), buffer, ctypes.byref(room))
            if answer == 234:  # ERROR_MORE_DATA: one doesn't fit
                buffer = ctypes.create_string_buffer(room.value)
                continue
            if answer:
                break  # ERROR_NO_MORE_ITEMS, or anything else
            items = ctypes.cast(buffer, ctypes.POINTER(Resource))
            found.extend(((items[i].local or "").upper(), items[i].remote or "") for i in range(count.value))
    finally:
        mpr.WNetCloseEnum(handle)
    return found


def _free(target):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.SetThreadErrorMode(1, None)  # SEM_FAILCRITICALERRORS: never a window asking to insert a disk
    free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
    if kernel.GetDiskFreeSpaceExW(ctypes.c_wchar_p(target), ctypes.byref(free), ctypes.byref(total), None):
        return "yes", free.value, total.value
    return ("denied" if ctypes.get_last_error() == 5 else "no"), None, None


def _shortcuts(root=None):
    """Network locations added in This PC, with where each one points when the shortcut says so plainly."""
    root = root or os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Network Shortcuts")
    found = []
    for folder in sorted(glob.glob(os.path.join(glob.escape(root), "*"))):
        if not os.path.isdir(folder):
            continue
        target = ""
        try:
            with open(os.path.join(folder, "target.lnk"), "rb") as file:
                raw = file.read(65536)
            wide = re.search(rb"(?:\\\x00){2}(?:[^\x00-\x1f]\x00)+|(?:(?:h\x00t\x00t\x00p|f\x00t\x00p)\x00"
                             rb"(?:s\x00)?:\x00/\x00/\x00)(?:[^\x00-\x1f]\x00)+", raw)
            narrow = re.search(rb"\\\\[\x21-\x7e][\x20-\x7e]+|(?:https?|ftp)://[\x21-\x7e]+", raw)
            if wide:
                target = wide.group(0).decode("utf-16-le", "replace")
            elif narrow:
                target = narrow.group(0).decode("latin-1")
        except OSError:
            pass
        found.append({"name": os.path.basename(folder), "target": PASSWORD.sub(r"\1@", target)})
    return found


def _offline():
    """Whether Offline Files is switched on (it can keep copies of network files). None if unknown."""
    start = _security.values("SYSTEM\\CurrentControlSet\\Services\\CSC").get("Start")
    return None if start is None else start != 4


# ---------- Linux ----------

def _unescape(text):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text)


def _table(path):
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            for line in file:
                parts = line.split()
                if len(parts) >= 3 and not parts[0].startswith("#"):
                    rows.append([_unescape(x) for x in parts[:4]] + [""] * (4 - len(parts[:4])))
    except OSError:
        pass
    return rows


def _options(text):
    found = {}
    for item in text.split(","):
        name, _, value = item.partition("=")
        found[name] = value
    return found


def _linux(mounts="/proc/mounts", fstab="/etc/fstab", gvfs=None):
    drives, mounted, automount = [], set(), set()
    for source, where, kind, options in _table(mounts):
        mounted.add(where)
        if kind == "autofs":
            automount.add(where)
        nature = NETWORK_TYPES.get(kind) or ("webdav" if kind == "fuse" and source.startswith("http") else None)
        if nature:
            o = _options(options)
            d = _drive(source, where=where, kind=nature, user=o.get("username") or o.get("user") or "",
                       source="mount")
            d["target"] = where
            drives.append(d)
    for source, where, kind, options in _table(fstab):
        nature = NETWORK_TYPES.get(kind)
        if not nature or any(d["where"] == where for d in drives):
            continue
        o = _options(options)
        credentials = "fstab" if "password" in o or "pass" in o else "file" if "credentials" in o else ""
        state = "automount" if where in automount else "unmounted"
        drives.append(_drive(source, where=where, kind=nature, state=state, credentials=credentials,
                             user=o.get("username") or o.get("user") or "", source="fstab"))
    for d in drives:  # a mounted drive whose fstab line holds the password
        if d["source"] == "mount":
            line = next((o for s, wh, k, o in _table(fstab) if wh == d["where"]), "")
            o = _options(line)
            d["credentials"] = "fstab" if "password" in o or "pass" in o else "file" if "credentials" in o else ""
    root = gvfs or (f"/run/user/{os.getuid()}/gvfs" if hasattr(os, "getuid") else "")
    for name in sorted(_within(lambda: os.listdir(root), LIMIT) or []):
        scheme, _, rest = name.partition(":")
        if scheme not in GVFS_KINDS:
            continue  # phones and cameras also appear here
        o = _options(rest)
        host = o.get("server") or o.get("host") or ""
        share = o.get("share") or o.get("prefix", "").strip("/")
        d = _drive(f"{scheme.split('-')[0]}://{host}/{share}".rstrip("/"), where=f"{root}/{name}",
                   kind=GVFS_KINDS[scheme], user=o.get("user", ""), source="gvfs")
        d["target"] = d["where"]
        drives.append(d)
    for d in drives:
        d.setdefault("target", d["where"])
    return {"system": "linux", "drives": _check(drives, _statvfs), "shortcuts": [], "offline": None}


def _statvfs(target):
    try:
        s = os.statvfs(target)
        return "yes", s.f_bavail * s.f_frsize, s.f_blocks * s.f_frsize
    except PermissionError:
        return "denied", None, None


# ---------- in words ----------

def _name(d):
    if d["letter"]:
        return f"{d['letter']} ({d['path']})" if d["path"] else d["letter"]
    return d["where"] if d["source"] in ("mount", "fstab") and d["where"] else d["path"] or d["where"]


def tell(data, lang):
    system = data["system"]
    items, findings = [], []
    for d in data["drives"]:
        name = _name(d)
        state = d["answers"] if d["state"] == "connected" else d["state"]
        level = {"yes": "ok", "no": "warning"}.get(state, "unknown")
        detail = t(lang, f"drives.state.{state}" + ("_" + system if state in ("no", "remembered") else ""),
                   letter=d["letter"] or d["path"], where=d["where"])
        if d["source"] == "gvfs" and state == "no":
            detail = t(lang, "drives.state.no_gvfs")
        facts = [t(lang, "drives.kind." + d["kind"])]
        if d["free"] is not None and d["total"]:
            facts.append(t(lang, "drives.free", free=size(d["free"], lang), total=size(d["total"], lang)))
        if d["user"]:
            facts.append(t(lang, "drives.user", user=d["user"]))
        if d["credentials"] == "file":
            facts.append(t(lang, "drives.credentials_file"))
        if d["where"] and d["source"] != "gvfs" and name != d["where"]:
            facts.append(d["where"])
        if d["path"] and name != d["path"] and d["path"] not in name:
            facts.append(d["path"])
        items.append({"name": name, "level": level, "state": state, "detail": detail, "facts": " · ".join(facts)})
        if d["credentials"] == "fstab":
            findings.append({"level": "warning", "title": t(lang, "drives.password.title", name=name),
                             "detail": t(lang, "drives.password.detail")})
    dead = [x for x in items if x["state"] == "no"]
    connected = [x for x in items if x["state"] in ("yes", "no", "denied")]
    if len(dead) == 1:
        headline = t(lang, "drives.headline_dead_one", name=dead[0]["name"])
    elif dead:
        headline = t(lang, "drives.headline_dead", n=len(dead))
    elif connected:
        headline = t(lang, "drives.headline_answer", n=len(connected))
    elif items:
        headline = t(lang, "drives.headline_none_connected", n=len(items))
    elif data["shortcuts"]:
        headline = t(lang, "drives.headline_shortcuts", n=len(data["shortcuts"]))
    else:
        headline = t(lang, "drives.headline_none")
    notes = []
    if items:
        notes.append(t(lang, "drives.how_" + system))
    if data["shortcuts"]:
        notes.append(t(lang, "drives.shortcuts_note"))
    if data["offline"] and items:
        notes.append(t(lang, "drives.offline"))
    notes.append(t(lang, "drives.never_" + system))
    worst = "warning" if dead or findings else "ok" if items and all(x["level"] == "ok" for x in items) else "unknown"
    return {"level": worst, "headline": headline, "intro": t(lang, "drives.intro"), "drives": items,
            "findings": findings, "shortcuts": data["shortcuts"], "shortcuts_title": t(lang, "drives.shortcuts"),
            "notes": notes}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for f in told["findings"]:
        print()
        print(f"{mark(f['level'])}  {bold(f['title'])}")
        paragraph(f["detail"], 4)
    for x in told["drives"]:
        print()
        print(f"{mark(x['level']) if x['level'] != 'unknown' else ' ?'}  {bold(x['name'])}")
        paragraph(x["detail"], 4)
        if everything and x["facts"]:
            paragraph(x["facts"], 4)
    if told["shortcuts"]:
        print("\n" + bold(told["shortcuts_title"]))
        for s in told["shortcuts"]:
            paragraph(f"{s['name']}: {s['target']}" if s["target"] else s["name"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
