"""Accounts: who can sign in on this computer, which accounts are administrators, and which nobody uses.
It never reads passwords, nor the file where Linux keeps them."""
import os
import sqlite3
import struct
import sys
import threading
import time

from . import _security as sec
from .console import bold, mark, paragraph
from .texts import number, t

WINDOWS = sys.platform == "win32"
CACHE = 60
UNUSED = 90          # days: an administrator account not used for this long looks forgotten
LEVELS = ("critical", "warning", "unknown", "ok")
NO_LOGIN = ("nologin", "false", "sync", "shutdown", "halt")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _account(**known):
    fields = ("name", "full_name", "admin", "enabled", "locked", "builtin", "me", "microsoft", "last", "used_here",
              "password_days", "never_expires", "password_optional", "uid", "login")
    account = dict.fromkeys(fields)
    account.update(known)
    return account


# ---------- Windows ----------

def _windows():
    me = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    local = not domain or domain.lower() == os.environ.get("COMPUTERNAME", "").lower()
    found = sec.users()
    if found is None:
        return {"system": "windows", "accounts": None, "me": me, "me_kind": "local" if local else "work",
                "system_count": 0}
    profiles = sec.profiles()
    accounts = []
    for u in found:
        builtin = sec.BUILT_IN.get(u["user_id"])
        enabled = not u["flags"] & sec.UF_DISABLED
        sid = sec.sid_of(u["name"])
        last = profiles.get(sid) if sid in profiles else None
        if not last and u["last_logon"]:
            last = u["last_logon"]
        accounts.append(_account(
            name=u["name"], full_name=u["full_name"] or "", admin=u["priv"] == 2, enabled=enabled,
            locked=bool(u["flags"] & sec.UF_LOCKED), builtin=builtin, me=local and u["name"].lower() == me.lower(),
            microsoft=sec.microsoft_account(u["name"]) if enabled and not builtin else None,
            last=last, used_here=sid in profiles, password_days=u["password_age"] // 86400,
            never_expires=bool(u["flags"] & sec.UF_NEVER_EXPIRES),
            password_optional=bool(u["flags"] & sec.UF_NO_PASSWORD_NEEDED), login=enabled))
    mine = next((a for a in accounts if a["me"]), None)
    kind = ("microsoft" if mine["microsoft"] else "local") if mine else "work"
    return {"system": "windows", "accounts": accounts, "me": me, "me_kind": kind, "system_count": 0}


# ---------- Linux ----------

def _linux():
    import pwd
    defs = sec.read("/etc/login.defs") or ""
    limits = dict(line.split()[:2] for line in defs.splitlines() if line.split()[:1] in (["UID_MIN"], ["UID_MAX"])
                  and len(line.split()) >= 2 and line.split()[1].isdigit())
    low, high = int(limits.get("UID_MIN", 1000)), int(limits.get("UID_MAX", 60000))
    groups = sec.groups()
    admins = {g: (gid, members) for g, (gid, members) in groups.items() if g in sec.ADMIN_GROUPS}
    me = pwd.getpwuid(os.getuid()).pw_name if hasattr(os, "getuid") else ""
    last = _last_logins()
    accounts, system = [], 0
    for line in (sec.read("/etc/passwd") or "").splitlines():
        parts = line.split(":")
        if len(parts) < 7 or not parts[2].isdigit() or not parts[3].isdigit():
            continue
        name, uid, gid, shell = parts[0], int(parts[2]), int(parts[3]), parts[6]
        if not low <= uid <= high:
            system += 1
            continue
        admin = any(name in members or gid == group_gid for group_gid, members in admins.values())
        accounts.append(_account(name=name, full_name=parts[4].split(",")[0], admin=admin, uid=uid, me=name == me,
                                 login=os.path.basename(shell) not in NO_LOGIN, last=last.get(name),
                                 enabled=None, used_here=None))
    return {"system": "linux", "accounts": accounts, "me": me, "me_kind": "local", "system_count": system,
            "admin_groups": sorted(g for g in admins)}


def _last_logins():
    """{name: seconds since 1970} of the last sign-in, from wtmp, lastlog and lastlog2: whichever exist."""
    import pwd
    result = {}

    def keep(name, when):
        if name and when and when > result.get(name, 0):
            result[name] = when
    try:
        with open("/var/log/wtmp", "rb") as file:
            data = file.read()
        for at in range(0, len(data) - 383, 384):  # struct utmp
            kind = struct.unpack_from("<h", data, at)[0]
            if kind == 7:  # USER_PROCESS: someone signed in
                keep(data[at + 44:at + 76].split(b"\0")[0].decode("utf-8", "replace"),
                     struct.unpack_from("<i", data, at + 340)[0])
    except OSError:
        pass
    try:
        with open("/var/log/lastlog", "rb") as file:
            for entry in pwd.getpwall():
                file.seek(entry.pw_uid * 292)  # struct lastlog, one per user number
                record = file.read(4)
                if len(record) == 4:
                    keep(entry.pw_name, struct.unpack("<i", record)[0])
    except OSError:
        pass
    if os.path.exists("/var/lib/lastlog/lastlog2.db"):
        try:
            with sqlite3.connect("file:/var/lib/lastlog/lastlog2.db?mode=ro", uri=True) as db:
                for name, when in db.execute("SELECT Name, Time FROM Lastlog2"):
                    keep(name, when)
        except sqlite3.Error:
            pass
    return result


# ---------- in words ----------

def tell(data, lang):
    if data["accounts"] is None:
        return {"level": "unknown", "headline": t(lang, "accounts.headline_unknown"), "summary": "", "cards": [],
                "notes": [t(lang, "accounts.denied")]}
    people = [a for a in data["accounts"] if not a["builtin"] or a["enabled"]]
    quiet = [a["name"] for a in data["accounts"] if a["builtin"] and not a["enabled"]]
    cards = sorted((_card(a, data["system"], lang) for a in people),
                   key=lambda c: (LEVELS.index(c["level"]), not c["me"], not c["admin"], c["name"].lower()))
    able = [a for a in people if a["login"] is not False]
    admins = [a for a in able if a["admin"]]
    worst = cards[0]["level"] if cards else "unknown"
    if worst in ("critical", "warning"):
        headline = cards[0]["title"]
    else:
        headline = t(lang, "accounts.headline_one" if len(able) == 1 else "accounts.headline", n=len(able))
    summary = t(lang, "accounts.admins_only") if len(able) == 1 and admins == able else t(lang, "accounts.admins_one" if len(admins) == 1 else "accounts.admins", n=len(admins),
                names=", ".join(a["name"] for a in admins)) if admins else t(lang, "accounts.admins_none")
    notes = []
    if quiet:
        notes.append(t(lang, "accounts.quiet", names=", ".join(quiet)))
    if data["system"] == "linux":
        notes.append(t(lang, "accounts.system_linux", n=data["system_count"]))
        notes.append(t(lang, "accounts.shadow"))
    elif data["me_kind"] == "work":
        notes.append(t(lang, "accounts.work"))
    mine = next((a for a in people if a["me"]), None)
    if mine and mine["admin"]:
        notes.append(t(lang, "accounts.me_admin"))
    return {"level": worst, "headline": headline, "summary": summary, "cards": cards, "notes": notes}


def _days(when):
    return None if not when else max(int((time.time() - when) // 86400), 0)


def _ago(days, lang):
    return t(lang, "accounts.today" if days == 0 else "accounts.yesterday" if days == 1 else "accounts.days_ago",
             n=number(days, lang))


def _card(a, system, lang):
    days = _days(a["last"])
    level, key = _judge(a, days, system)
    values = {"name": a["name"], "n": number(days, lang) if days is not None else "?", "limit": UNUSED}
    tags = [t(lang, "accounts.tag.admin" if a["admin"] else "accounts.tag.standard")]
    if a["me"]:
        tags.insert(0, t(lang, "accounts.tag.me"))
    if a["login"] is False:
        tags.append(t(lang, "accounts.tag.off" if system == "windows" else "accounts.tag.no_login"))
    if a["microsoft"]:
        tags.append(t(lang, "accounts.tag.microsoft"))
    facts = []
    if a["full_name"] and a["full_name"] != a["name"]:
        facts.append([t(lang, "accounts.fact.full_name"), a["full_name"]])
    if a["me"]:
        last = t(lang, "accounts.now")
    elif days is not None:
        last = _ago(days, lang)
    else:
        last = t(lang, "accounts.never" if a["used_here"] is False else "accounts.unknown")
    facts.append([t(lang, "accounts.fact.last"), last])
    if system == "windows" and not a["builtin"]:
        facts.append([t(lang, "accounts.fact.signs_in"),
                      t(lang, "accounts.microsoft" if a["microsoft"] else "accounts.local")])
        if not a["microsoft"] and a["password_days"] is not None and a["enabled"]:
            facts.append([t(lang, "accounts.fact.password"), _ago(a["password_days"], lang)])
        if a["password_optional"] and a["enabled"] and not a["microsoft"]:
            facts.append([t(lang, "accounts.fact.empty"), t(lang, "accounts.empty_allowed")])
    if system == "linux":
        facts.append([t(lang, "accounts.fact.uid"), str(a["uid"])])
    return {"name": a["name"], "me": bool(a["me"]), "admin": bool(a["admin"]), "level": level, "tags": tags,
            "title": t(lang, "accounts." + key, **values), "detail": t(lang, f"accounts.{key}.detail", **values),
            "tip": t(lang, f"accounts.{key}.tip", **values) if level != "ok" else "", "facts": facts}


def _judge(a, days, system):
    """(level, text key)."""
    if a["builtin"] == "guest" and a["enabled"]:
        return "warning", "guest_on"
    if a["builtin"] == "administrator" and a["enabled"]:
        return "warning", "administrator_on"
    if a["locked"]:
        return "warning", "locked"
    if a["admin"] and a["login"] is not False and not a["me"]:
        if a["used_here"] is False:
            return "warning", "admin_never"
        if days is not None and days >= UNUSED:
            return "warning", "admin_unused"
    if a["admin"]:
        return "ok", "admin" if a["login"] is not False else "admin_off"
    return "ok", "standard" if a["login"] is not False else "standard_off"


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        print(told["summary"])
    for c in told["cards"]:
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {bold(c['name'])}  ({', '.join(c['tags'])})")
        paragraph(c["title"] + ". " + c["detail"], 4)
        if c["tip"]:
            paragraph(c["tip"], 4)
        for label, value in c["facts"]:
            print(f"    {label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
