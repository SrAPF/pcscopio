"""Environment variables besides PATH, explained, and the ones that look wrong. It only reads them.

The value of a variable whose name looks like a secret (a token, a password, a key) is never shown, sent to the page
or kept: only that it is set.
"""
import fnmatch
import functools
import glob
import json
import os
import re
import threading
import time
import urllib.parse

from . import _path
from .console import bold, paragraph
from .texts import DATA, number, t

WINDOWS = _path.WINDOWS
if WINDOWS:
    import winreg

CACHE = 30
LONG = 2048    # longer than this, some programs cut it or fail
SHOWN = 300    # characters of a value shown; the rest is cut
SECRET = re.compile(r"TOKEN|SECRET|PASSW|(^|_)PASS(PHRASE)?($|_)|(^|_)PWD$|KEY|(^|_)API|AUTH|CREDENTIAL"
                    r"|(^|_)CREDS?($|_)"
                    r"|PRIVATE|COOKIE|WEBHOOK|SIGNATURE|CONNECTION_?STRING|(^|_)DSN$|(^|_)SAS($|_)")
# Names that only look like a secret: a folder, a socket or a switch.
NOT_SECRET = {"PWD", "OLDPWD", "NODE_TLS_REJECT_UNAUTHORIZED", "GOPRIVATE", "XAUTHORITY", "SSH_AUTH_SOCK"}
TRUE = {"1", "true", "yes", "on"}
EXPECTED_TWICE = {"TEMP", "TMP"}  # Windows sets them for the account and for the system, on purpose
# Windows gives these to every program from elsewhere, not from the saved variables.
WINDOWS_MADE = {"ALLUSERSPROFILE", "APPDATA", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432",
                "COMPUTERNAME", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "LOGONSERVER", "PROGRAMDATA", "PROGRAMFILES",
                "PROGRAMFILES(X86)", "PROGRAMW6432", "PUBLIC", "SESSIONNAME", "SYSTEMDRIVE", "SYSTEMROOT", "USERDOMAIN",
                "USERDOMAIN_ROAMINGPROFILE", "USERNAME", "USERPROFILE", "CLIENTNAME", "USERDNSDOMAIN"}
LINUX_FILES = ("/etc/environment", "~/.profile", "~/.bash_profile", "~/.bash_login", "~/.bashrc", "~/.zshenv",
               "~/.zprofile", "~/.zshrc", "~/.config/environment.d/*.conf")
LINE = re.compile(r"\s*(export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def _known():
    return json.loads((DATA / "variables.json").read_text("utf-8"))


def secret(name):
    upper = name.upper()
    return upper not in NOT_SECRET and bool(SECRET.search(upper))


def which(name):
    upper = name.upper()
    for entry in _known():
        if any(fnmatch.fnmatchcase(upper, pattern) for pattern in entry["names"]):
            return entry
    return None


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _look_windows() if WINDOWS else _look_linux()
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))


# ---------- reading ----------

def _registry(root, path):
    """{name: (value, expands)} of a key of variables; secrets come without their value."""
    found = {}
    try:
        with winreg.OpenKey(root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, kind = winreg.EnumValue(key, i)
                if isinstance(value, str):
                    found[name] = (None if secret(name) else value, kind == winreg.REG_EXPAND_SZ)
    except OSError:
        pass
    return found


def _look_windows():
    user = _registry(winreg.HKEY_CURRENT_USER, "Environment")
    system = _registry(winreg.HKEY_LOCAL_MACHINE, _path.SESSION)
    volatile = _registry(winreg.HKEY_CURRENT_USER, "Volatile Environment")
    expand = _path.expander({k: v for k, (v, _) in system.items() if v is not None},
                            {k: v for k, (v, _) in user.items() if v is not None})
    names = {}
    for variables in (system, user, volatile, os.environ):
        for name in variables:
            names.setdefault(name.upper(), name)
    found = []
    for upper, name in sorted(names.items()):
        if upper == "PATH":
            continue
        hidden = secret(name)
        u, s, v = _get(user, upper), _get(system, upper), _get(volatile, upper)
        here = None if hidden else next((x for k, x in os.environ.items() if k.upper() == upper), None)
        in_process = any(k.upper() == upper for k in os.environ)
        # A new program gets the system's, then the account's, then those Windows sets at sign-in: the last wins.
        raw, expands = (v or u or s or (None, False))
        value = here
        if raw is not None:
            value = expand(raw) if expands else raw
        item = _item(name, hidden, value)
        item.update({
            "user": None if u is None else {"raw": u[0] and mask(u[0]), "expands": u[1]},
            "system": None if s is None else {"raw": s[0] and mask(s[0]), "expands": s[1]},
            "windows": v is not None or in_process and upper in WINDOWS_MADE, "process": in_process,
            "differs": u is not None and s is not None and not hidden and u[0] != s[0],
            "changed": not hidden and raw is not None and in_process and here != value and v is None,
            "undefined": re.findall(r"%([^%;]+)%", value or "") if raw is not None and expands else []})
        found.append(item)
    return {"system": "windows", "variables": found, "profile_d": [], "files": []}


def _get(variables, upper):
    return next((x for k, x in variables.items() if k.upper() == upper), None)


def _look_linux():
    files, read = {}, []
    for pattern in LINUX_FILES:
        for path in sorted(glob.glob(os.path.expanduser(pattern))) if "*" in pattern else [os.path.expanduser(pattern)]:
            text = _path.read_text(path, 2**20)
            if not text:
                continue
            read.append(path)
            plain = os.path.basename(path) == "environment" or path.endswith(".conf")
            for name, value in _exports(text, plain):
                files.setdefault(name, []).append({"file": _short(path), "raw": None if secret(name) else mask(value)})
    names = sorted(set(os.environ) | set(files))
    found = []
    for name in names:
        if name == "PATH":
            continue
        hidden = secret(name)
        here = None if hidden else os.environ.get(name)
        sources = files.get(name, [])
        value = here if name in os.environ else (sources[-1]["raw"] if sources else None)
        item = _item(name, hidden, value)
        last = sources[-1]["raw"] if sources else None
        item.update({"files": sources, "process": name in os.environ,
                     "changed": not hidden and name in os.environ and last is not None and "$" not in last
                     and "`" not in last and last != here})
        found.append(item)
    profile = sorted(os.path.basename(p) for p in glob.glob("/etc/profile.d/*.sh"))
    return {"system": "linux", "variables": found, "profile_d": profile, "files": [_short(p) for p in read]}


def _exports(text, plain):
    """name=value lines that set a variable for every program: no shell is run, so anything clever is left as is."""
    for line in text.splitlines():
        m = LINE.match(line)
        if not m or not (plain or m.group(1)):
            continue
        value = m.group(3).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        yield m.group(2), value


def _short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def _item(name, hidden, value):
    """What can be said about a value without keeping it if it is a secret."""
    entry = which(name)
    item = {"name": name, "secret": hidden, "known": entry["id"] if entry else "", "value": None, "length": 0,
            "exists": None, "missing": [], "proxy": "", "tls_off": False}
    if hidden or value is None:
        return item
    kind = entry["kind"] if entry else ""
    item["value"], item["length"] = mask(value), len(value)
    if kind in ("folder", "file", "ca") or not entry and _one_path(value):
        item["exists"] = _path.exists(value) if os.path.isabs(value) else None
    elif kind == "folders":
        item["missing"] = [p for p in value.split(os.pathsep) if p and os.path.isabs(p) and _path.exists(p) is False]
    elif kind == "proxy":
        item["proxy"] = item["value"] = proxy_address(value)
    elif kind == "tls":
        upper = name.upper()
        item["tls_off"] = value.strip().lower() in TRUE if upper == "GIT_SSL_NO_VERIFY" else value.strip() == "0"
    return item


def _one_path(value):
    if WINDOWS:
        return bool(re.fullmatch(r"[A-Za-z]:\\[^;%\"<>|?*]*", value))
    return bool(re.fullmatch(r"/[^:$`\s]*", value)) and value.count("/") > 1


def mask(value):
    """A user and password written inside an address (https://user:pass@host) are never shown."""
    return re.sub(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/@\s]+@", r"\1***@", value)


def proxy_address(value):
    """Only the computer and the port of a proxy, never the user or password it may carry."""
    text = value.strip()
    try:
        parts = urllib.parse.urlsplit(text if "://" in text else "http://" + text)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return "?"
    return f"{host}:{port}" if host and port else host or "?"


# ---------- in words ----------

LEVELS = ("critical", "warning", "info")


def tell(data, lang):
    entries = {e["id"]: e for e in _known()}
    rows, problems = [], []

    def problem(level, key, name, **values):
        problems.append({"level": level, "name": name,
                         "title": t(lang, f"variables.problem.{key}", name=name, **values),
                         "detail": t(lang, f"variables.problem.{key}.detail", name=name, **values)})

    secrets = []
    for v in data["variables"]:
        name, entry = v["name"], entries.get(v["known"])
        kind = entry["kind"] if entry else ""
        notes = []
        if v["secret"]:
            permanent = bool(v.get("user") or v.get("system") or v.get("files"))
            secrets.append((name, permanent))
        elif v["value"] is not None:
            if v["exists"] is False:
                problem("warning" if entry else "info", "missing" if entry else "missing_unknown", name,
                        path=v["value"])
            if v["missing"]:
                problem("info", "missing_some", name, n=len(v["missing"]), path=v["missing"][0])
            if v["known"] == "pythonhome":
                problem("critical", "pythonhome", name, path=v["value"])
            if kind == "proxy":
                problem("warning", "proxy", name, host=v["proxy"])
            if v["tls_off"]:
                problem("critical", "tls", name, value=v["value"])
            if kind == "ca":
                problem("info", "ca", name, path=v["value"])
            if kind == "preload":
                problem("warning", "preload", name, value=v["value"])
            if v["length"] > LONG:
                problem("info", "long", name, n=number(v["length"], lang), limit=number(LONG, lang))
            if v.get("undefined"):
                problem("warning", "undefined", name, missing=v["undefined"][0])
        if v.get("differs") and name.upper() not in EXPECTED_TWICE:
            problem("info", "twice", name, user=v["user"]["raw"], system=v["system"]["raw"])
        if v.get("changed"):
            notes.append(t(lang, "variables.changed"))
        rows.append(_row(v, entry, notes, lang, data["system"]))
    for name, permanent in secrets:
        problem("warning" if permanent else "info", "secret" if permanent else "secret_session", name)
    problems.sort(key=lambda p: (LEVELS.index(p["level"]), p["name"].lower()))
    serious = sum(p["level"] != "info" for p in problems)
    key = "fine" if not serious else "one" if serious == 1 else "many"
    notes = [t(lang, "variables.note." + data["system"])]
    if data["files"]:
        notes.append(t(lang, "variables.note.files", files=", ".join(data["files"])))
    if data["profile_d"]:
        notes.append(t(lang, "variables.note.profile_d", names=", ".join(data["profile_d"])))
    return {"headline": t(lang, f"variables.headline.{key}", n=serious, total=len(rows)),
            "problems": problems, "variables": rows, "notes": notes,
            "how": [t(lang, f"variables.how.{data['system']}.{n}") for n in (1, 2)]}


def _row(v, entry, notes, lang, system):
    where = []
    for origin in ("user", "system"):
        if v.get(origin):
            where.append(t(lang, "variables.from." + origin))
    if v.get("windows"):
        where.append(t(lang, "variables.from.windows"))
    for f in v.get("files", []):
        where.append(f["file"])
    if not where:
        where.append(t(lang, "variables.from.session" if system == "windows" else "variables.from.session_linux"))
    value = t(lang, "variables.hidden") if v["secret"] else v["value"] if v["value"] is not None else \
        t(lang, "variables.not_here")
    if len(value) > SHOWN:
        value = value[:SHOWN] + "…"
    raws = []
    if not v["secret"]:
        for origin in ("user", "system"):
            o = v.get(origin)
            if o and o["expands"] and o["raw"] != v["value"]:
                raws.append(t(lang, "variables.raw." + origin, raw=o["raw"]))
        for f in v.get("files", []):
            if f["raw"] is not None and f["raw"] != v["value"]:
                raws.append(t(lang, "variables.raw.file", file=f["file"], raw=f["raw"]))
    if v["secret"]:
        what = t(lang, "variables.secret_what")
    elif entry:
        what = entry["what"][lang]
    else:
        what = t(lang, "variables.unknown")
    return {"name": v["name"], "where": ", ".join(where), "value": value, "raws": raws, "what": what,
            "notes": notes, "secret": v["secret"], "known": bool(entry)}


def show(told, lang, everything):
    print(bold(told["headline"]))
    for p in told["problems"]:
        if p["level"] != "info" or everything:
            paragraph(("!! " if p["level"] == "critical" else "!  " if p["level"] == "warning" else "-  ") + p["title"])
            if everything:
                paragraph(p["detail"], 3)
    print()
    for row in told["variables"]:
        if everything or row["known"]:
            paragraph(f"{bold(row['name'])} = {row['value']}  ({row['where']})")
            if everything:
                paragraph(row["what"], 4)
    print()
    for note in told["notes"] + told["how"]:
        paragraph(note)
    if not everything:
        paragraph(t(lang, "variables.cli.more"))
