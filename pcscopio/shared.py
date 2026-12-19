"""Shared folders: which folders of this computer other people on the network can open, and who.
It only reads the sharing settings; it never changes them."""
import glob
import os
import re
import sys
import threading
import time

import psutil

from . import _security as sec
from .console import bold, mark, paragraph
from .texts import number, t

WINDOWS = sys.platform == "win32"
CACHE = 30
LEVELS = ("critical", "warning", "unknown", "ok")
# Firewall rule groups, by the same code in every language: File and Printer Sharing, and Network Discovery.
SHARING, DISCOVERY = "@FirewallAPI.dll,-28502", "@FirewallAPI.dll,-32752"
SPECIAL, PRINTER, IPC = 0x80000000, 1, 3
OPEN_TO_ALL = ("everyone", "anonymous", "guests")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _share(**known):
    share = dict.fromkeys(("name", "path", "kind", "remark", "who", "guest", "writable", "uses"))
    share.update(known)
    return share


def _running(*names):
    try:
        return any((p.info["name"] or "").lower() in names for p in psutil.process_iter(["name"]))
    except psutil.Error:
        return False


# ---------- Windows ----------

def _windows():
    found = sec.shares()
    descriptors = sec.values("SYSTEM\\CurrentControlSet\\Services\\LanmanServer\\Shares\\Security")
    shares, hidden = [], []
    for s in found or []:
        if s["type"] & SPECIAL or s["type"] & 0xFF == IPC or s["name"].lower() == "print$":
            hidden.append(s["name"])
            continue
        allowed = sec.allowed(descriptors[s["name"]]) if isinstance(descriptors.get(s["name"]), bytes) else None
        who = None if allowed is None else [
            {"who": sec.WELL_KNOWN.get(sid, "account"), "name": None if sid in sec.WELL_KNOWN else sec.name_of(sid),
             "access": sec.access(mask)} for sid, mask in allowed]
        shares.append(_share(name=s["name"], path=s["path"], remark=s["remark"], uses=s["uses"], who=who,
                             kind="printer" if s["type"] & 0xFF == PRINTER else "folder"))
    try:
        server = psutil.win_service_get("LanmanServer").status() == "running"
    except (psutil.Error, OSError):
        server = None
    rules = sec.values("SYSTEM\\CurrentControlSet\\Services\\SharedAccess\\Parameters\\FirewallPolicy\\FirewallRules")
    guest = next((u for u in sec.users() or [] if u["user_id"] == 501), None)
    system_drive = os.environ.get("SystemDrive", "C:")
    return {"system": "windows", "shares": None if found is None else shares, "hidden": sorted(hidden),
            "server": server, "sharing": _profiles(rules.values(), SHARING, "445"),
            "discovery": _profiles(rules.values(), DISCOVERY), "networks": sec.networks(),
            "guest": None if guest is None else not guest["flags"] & sec.UF_DISABLED,
            "public_folder": any(s["name"].lower() == "users" and (s["path"] or "").lower().rstrip("\\") ==
                                 (system_drive + "\\Users").lower() for s in shares)}


def _profiles(rules, group, port=None):
    """The kinds of network where a firewall group lets connections in: Windows' own on/off switch for sharing."""
    found = set()
    for rule in rules:
        if not isinstance(rule, str):
            continue
        fields = [part.partition("=") for part in rule.split("|")]
        values = {}
        for key, _, value in fields:
            values.setdefault(key.lower(), []).append(value)
        if (values.get("embedctxt") == [group] and values.get("active") == ["TRUE"] and values.get("dir") == ["In"]
                and values.get("action") == ["Allow"] and (port is None or port in values.get("lport", []))):
            kinds = [k.lower() for k in values.get("profile", ["domain", "private", "public"])]
            found.update({"standard": "private"}.get(k, k) for k in kinds)
    return sorted(found)


# ---------- Linux ----------

def _linux():
    shares = _samba(sec.read("/etc/samba/smb.conf") or "") + _usershares() + _nfs()
    return {"system": "linux", "shares": shares, "hidden": [], "server": None,
            "samba": _running("smbd"), "nfs": os.path.exists("/proc/fs/nfsd/threads") and _nfs_threads(),
            "samba_readable": os.path.exists("/etc/samba/smb.conf") and sec.read("/etc/samba/smb.conf") is not None}


def _nfs_threads():
    value = (sec.read("/proc/fs/nfsd/threads") or "0").strip()
    return value.isdigit() and int(value) > 0


def _yes(value):
    return value.strip().lower() in ("yes", "true", "1")


def _samba(text):
    shares, section, options = [], None, {}

    def close():
        if section and section.lower() not in ("global", "printers", "print$") and not (
                "available" in options and not _yes(options["available"])):
            shares.append(_samba_share(section, options))
    for line in text.splitlines():
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        m = re.match(r"\[(.+)\]$", line)
        if m:
            close()
            section, options = m.group(1).strip(), {}
        elif "=" in line and section:
            key, _, value = line.partition("=")
            options[" ".join(key.lower().split())] = value.strip()
    close()
    return shares


def _samba_share(name, options):
    guest = _yes(options.get("guest ok", options.get("public", "no")))
    writable = any(_yes(options[k]) for k in ("writable", "writeable", "write ok") if k in options) or (
        "read only" in options and not _yes(options["read only"]))
    users = [u.strip() for u in re.split(r"[\s,]+", options.get("valid users", "")) if u.strip()]
    access = "change" if writable else "read"
    if name.lower() == "homes":
        who = [{"who": "owner", "name": None, "access": access}]
    elif users:
        who = [{"who": "account", "name": u, "access": access} for u in users]
    else:
        who = [{"who": "guests" if guest else "authenticated", "name": None, "access": access}]
    return _share(name=name, path=options.get("path", "~" if name.lower() == "homes" else None),
                  kind="homes" if name.lower() == "homes" else "printer" if _yes(options.get("printable", "no"))
                  else "folder", remark=options.get("comment", ""), who=who, guest=guest, writable=writable)


def _usershares(folder="/var/lib/samba/usershares"):
    """Folders people share from the file manager. Each one is a small file."""
    shares = []
    for file in sorted(glob.glob(folder + "/*")):
        options = dict(line.partition("=")[::2] for line in (sec.read(file) or "").splitlines() if "=" in line)
        if "path" not in options:
            continue
        who = []
        for entry in filter(None, options.get("usershare_acl", "S-1-1-0:R").split(",")):
            sid, _, right = entry.partition(":")
            if right.upper() in ("R", "F"):
                kind = sec.WELL_KNOWN.get(sid.strip(), "account") if sid.startswith("S-") else (
                    "everyone" if sid.strip().lower() == "everyone" else "account")
                who.append({"who": kind, "name": None if kind != "account" else sid.split("\\")[-1],
                            "access": "change" if right.upper() == "F" else "read"})
        guest = options.get("guest_ok", "n").strip().lower() == "y"
        shares.append(_share(name=options.get("sharename", os.path.basename(file)), path=options["path"],
                             kind="folder", remark=options.get("comment", ""), who=who, guest=guest,
                             writable=any(w["access"] == "change" for w in who)))
    return shares


def _nfs():
    text = "\n".join(sec.read(f) or "" for f in ["/etc/exports"] + sorted(glob.glob("/etc/exports.d/*.exports")))
    shares = []
    for line in text.replace("\\\n", " ").splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        path, *clients = line.split()
        who = []
        for client in clients or ["*"]:
            host, _, options = client.partition("(")
            writable = "rw" in options.rstrip(")").split(",")
            who.append({"who": "everyone" if host in ("", "*") else "hosts", "name": host or None,
                        "access": "change" if writable else "read"})
        shares.append(_share(name=path.strip('"'), path=path.strip('"'), kind="nfs", remark="", who=who,
                             guest=None, writable=any(w["access"] == "change" for w in who)))
    return shares


# ---------- in words ----------

def tell(data, lang):
    if data["shares"] is None:
        return {"level": "unknown", "headline": t(lang, "shared.headline_unknown"), "summary": "", "rows": [],
                "cards": [], "notes": [t(lang, "shared.denied")]}
    cards = [_card(s, data, lang) for s in data["shares"]]
    cards.sort(key=lambda c: (LEVELS.index(c["level"]), c["name"].lower()))
    rows = _rows(data, lang)
    folders = [c for c in cards if c["kind"] != "printer"]
    worst = min([c["level"] for c in cards] + [r["level"] for r in rows], key=LEVELS.index, default="ok")
    if cards and cards[0]["level"] in ("critical", "warning"):
        headline = cards[0]["title"]
    elif not folders:
        headline = t(lang, "shared.headline_none")
    else:
        headline = t(lang, "shared.headline_one" if len(folders) == 1 else "shared.headline", n=len(folders))
    notes = []
    if data["hidden"]:
        notes.append(t(lang, "shared.hidden", names=", ".join(data["hidden"])))
    notes.append(t(lang, "shared.note_" + data["system"]))
    return {"level": worst, "headline": headline, "rows": rows, "cards": cards, "notes": notes}


def _who(entry, lang):
    if entry["who"] in ("account", "hosts") and entry["name"]:
        return entry["name"]
    return t(lang, "shared.who." + entry["who"])


def _card(s, data, lang):
    windows = data["system"] == "windows"
    who = s["who"] or []
    level, key = _judge(s, data)
    names = ", ".join(_who(w, lang) for w in who)
    values = {"name": s["name"], "names": names}
    facts = []
    if s["path"]:
        facts.append([t(lang, "shared.fact.path"), s["path"]])
    if s["remark"]:
        facts.append([t(lang, "shared.fact.remark"), s["remark"]])
    for w in who:
        facts.append([_who(w, lang), t(lang, "shared.access." + w["access"])])
    if s["uses"]:
        facts.append([t(lang, "shared.fact.uses"), number(s["uses"], lang)])
    how = "windows" if windows else "nfs" if s["kind"] == "nfs" else "samba"
    return {"name": s["name"], "kind": s["kind"], "level": level,
            "type": t(lang, "shared.kind." + s["kind"]), "title": t(lang, "shared." + key, **values),
            "detail": t(lang, f"shared.{key}.detail", **values), "tip": t(lang, "shared.stop." + how), "facts": facts}


def _judge(s, data):
    """(level, text key). On Windows "Everyone" still needs an account of this computer, unless Guest is on."""
    who = s["who"]
    if s["kind"] == "printer":
        return "ok", "printer"
    if who is None:
        return "unknown", "unknown"
    changes = any(w["access"] in ("full", "change") for w in who if w["who"] in OPEN_TO_ALL + ("authenticated",))
    if s["kind"] == "nfs":
        if any(w["who"] == "everyone" for w in who):
            return "warning", "nfs_all_change" if changes else "nfs_all_read"
        return "ok", "nfs_hosts"
    open_door = data.get("guest") or s.get("guest")
    if any(w["who"] in OPEN_TO_ALL for w in who) and open_door:
        return ("critical", "guest_change") if changes else ("warning", "guest_read")
    if any(w["who"] in OPEN_TO_ALL + ("authenticated",) for w in who):
        return ("warning", "everyone_change") if changes else ("ok", "everyone_read")
    if s["kind"] == "homes":
        return "ok", "homes"
    return "ok", "some"


def _rows(data, lang):
    """How sharing is switched on in general, as sentences."""
    rows = []
    if data["system"] == "windows":
        networks = data["networks"] or []
        def kinds(found):
            names = [t(lang, "shared.network." + k) for k in found]
            return names[0] if len(names) == 1 else t(lang, "shared.and", first=", ".join(names[:-1]), last=names[-1])
        if data["server"] is False:
            rows.append(("ok", "server_off", {}))
        elif data["sharing"]:
            public = "public" in data["sharing"]
            here = any(n in data["sharing"] for n in networks)
            level = "warning" if public else "ok"
            rows.append((level, "sharing_public" if public else "sharing_on",
                         {"kinds": kinds(data["sharing"]), "here": t(lang, "shared.here" if here else "shared.not_here")}))
        else:
            rows.append(("ok", "sharing_off", {}))
        if data["discovery"]:
            rows.append(("warning" if "public" in data["discovery"] else "ok", "discovery_on",
                         {"kinds": kinds(data["discovery"])}))
        else:
            rows.append(("ok", "discovery_off", {}))
        if data["guest"]:
            rows.append(("warning", "guest_on", {}))
        if data["public_folder"]:
            rows.append(("ok", "public_folder", {}))
    else:
        if data["samba"]:
            rows.append(("ok", "samba_on", {}))
        if data["nfs"]:
            rows.append(("ok", "nfs_on", {}))
        if not data["samba_readable"] and os.path.exists("/etc/samba"):
            rows.append(("unknown", "samba_unreadable", {}))
    return [{"level": level, "title": t(lang, "shared." + key, **values),
             "detail": t(lang, f"shared.{key}.detail", **values),
             **({"tip": t(lang, f"shared.{key}.tip")} if level != "ok" else {})} for level, key, values in rows]


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for r in told["rows"]:
        print()
        print(f"{mark(r['level']) if r['level'] != 'unknown' else ' ?'}  {bold(r['title'])}")
        paragraph(r["detail"] + (" " + r["tip"] if r.get("tip") else ""), 4)
    for c in told["cards"]:
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {bold(c['name'])}  ({c['type']})")
        paragraph(c["title"] + ". " + c["detail"], 4)
        for label, value in c["facts"]:
            print(f"    {label}: {value}")
        if everything or c["level"] != "ok":
            paragraph(c["tip"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
