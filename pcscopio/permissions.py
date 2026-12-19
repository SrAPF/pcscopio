"""Linux permissions in plain words: who can touch a file. It never changes them, only explains."""
import errno
import fnmatch
import os
import re
import shlex
import stat
import sys

import psutil

from .console import bold, color, mark, paragraph
from .texts import t

LINUX = sys.platform.startswith("linux")
MAX_TEXT, MAX_LINES, MAX_LINKS = 20000, 300, 40
LEVELS = ("ok", "warning", "critical")
EXAMPLES = ("755", "-rw-------", "chmod -R 777 web", "-rw-r--r-- 1 alex alex 1679 Dec 17 10:30 id_rsa")

TYPES = {"-": "file", "d": "folder", "l": "link", "b": "device", "c": "device", "p": "device", "s": "device"}
LETTERS = re.compile(r"([-dlbcps]?)([-r][-w][-xsS][-r][-w][-xsS][-r][-w][-xtT])([.+@]?)")
DATE = (r"(?:\d{4}-\d\d-\d\d \d\d:\d\d(?::\S+ [-+]\d{4})?|\d\d-\d\d \d\d:\d\d"
        r"|\S+\s+\S+\s+(?:\d{1,2}:\d\d|\d{4}))")
# permissions, links, owner, group, size (two numbers in devices), date and name
LS_LINE = re.compile(r"\s*([-dlbcps][-rwxsStT]{9}[.+@]?)\s+\d+\s+(\S+)\s+(\S+)\s+(?:\d+,\s*\d+|[\d.,]+[A-Za-z]?)\s+"
                     + DATE + r"\s(.+)")
CLAUSE = re.compile(r"([ugoa]*)((?:[-+=](?:[rwxXst]*|[ugo]))+)")

PRIVATE_KEYS = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "*.pem", "*.key", "*.ppk")
PUBLIC_KEYS = ("*cert*", "*chain*", "*pub*", "ca.*", "ca-*")  # same endings, but meant to be shared
SECRETS = (".env", ".env.*", "wp-config.php", "*shadow", "shadow-", ".pgpass", ".netrc", ".my.cnf", "*.kdbx",
           "credentials*", "*password*")
# Programs that come with Linux and need the special permission to do their job.
TRUSTED = ("passwd", "sudo", "sudoedit", "su", "mount", "umount", "ping", "chsh", "chfn", "chage", "expiry", "newgrp",
           "gpasswd", "pkexec", "fusermount", "fusermount3", "crontab", "ssh-agent", "at", "wall", "write", "ntfs-3g",
           "unix_chkpwd", "ssh-keysign", "polkit-agent-helper-1", "dbus-daemon-launch-helper", "snap-confine")
PROGRAM_FOLDERS = ("", "/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/lib", "/usr/libexec")
SYSTEM_FOLDERS = ("/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64", "/opt", "/proc", "/root", "/sbin",
                  "/sys", "/usr", "/var")
# Disks that don't store Linux permissions: what is shown there is made up when connecting them.
FOREIGN = ("9p", "drvfs", "vfat", "msdos", "exfat", "ntfs", "ntfs3", "fuseblk", "cifs", "smb3")
USUAL = ("600", "640", "644", "700", "755", "775", "777", "1777", "2775", "4755")


# ---------- understanding what was pasted ----------

def look(text):
    """Works out what the text is: a number, letters, "ls -l" lines, a command or a path."""
    cut = len(text) >= MAX_TEXT
    text = text[:MAX_TEXT].replace("\0", "").strip()
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return {"kind": "empty", "linux": LINUX}
    items = [item for item in map(_listed, lines) if item]
    if items:
        return {"kind": "listing", "items": items[:MAX_LINES], "more": cut or len(items) > MAX_LINES}
    if len(lines) > 1:
        return {"kind": "unknown", "reason": "lines"}
    line = re.sub(r"^[$#]\s+", "", lines[0].strip())  # the prompt is often copied along with the command
    item = _written(line)
    if item:
        return {"kind": "mode", "item": item}
    if re.fullmatch(r"\d{3,4}", line):
        return {"kind": "unknown", "reason": "number"}
    words = _words(line)
    while words and words[0] == "sudo":
        words.pop(0)
    name = words[0].rsplit("/", 1)[-1] if words else ""
    if name in ("chmod", "chown", "chgrp"):
        return _command(name, words[1:])
    if name == "ls":
        return {"kind": "unknown", "reason": "ls"}
    path = words[0] if len(words) == 1 else line
    if re.match(r"~|/|\.{1,2}(/|$)", path) or re.match(r"[A-Za-z]:[\\/]|\\\\", line):
        return _path(path) if LINUX else {"kind": "not_here", "path": line}
    if LINUX and os.path.lexists(path):
        return _path(path)
    return {"kind": "unknown", "reason": "other"}


def _words(line):
    try:
        return shlex.split(line)
    except ValueError:  # a quote that never closes
        return line.split()


def _item(mode, kind="unknown", name="", **more):
    return dict({"mode": mode, "type": kind, "name": name, "owner": "", "group": "", "target": "", "acl": False},
                **more)


def _from_letters(text):
    """('-rw-r--r--') -> item, or None if those aren't permissions."""
    match = LETTERS.fullmatch(text)
    if not match:
        return None
    kind, letters, extra = match.groups()
    mode = 0
    for i, letter in enumerate(letters):
        if letter not in "-ST":
            mode |= 0o400 >> i
        if letter in "sStT":
            mode |= 0o4000 >> i // 3
    return _item(mode, TYPES.get(kind, "unknown"), acl=extra == "+")


def _written(text):
    """A number or letters, maybe followed by a name: '755', 'rwxr-xr-x', '600 id_rsa'."""
    first, _, name = text.partition(" ")
    item = _item(int(first, 8)) if re.fullmatch(r"0?[0-7]{3,4}", first) else _from_letters(first)
    return dict(item, name=name.strip()) if item else None


def _listed(line):
    """One line of "ls -l"."""
    match = LS_LINE.fullmatch(line.rstrip())
    item = match and _from_letters(match.group(1))
    if not item:
        return None
    name, target = match.group(4).strip(), ""
    if item["type"] == "link" and " -> " in name:
        name, target = name.split(" -> ", 1)
    return dict(item, name=_unquoted(name), target=_unquoted(target), owner=match.group(2), group=match.group(3))


def _unquoted(name):
    """"ls" puts quotes around names with spaces."""
    return name[1:-1] if len(name) > 2 and name[0] == name[-1] and name[0] in "'\"" else name


def _command(name, words):
    """chmod, chown or chgrp, taken apart."""
    recursive, more, rest = False, False, []
    for i, word in enumerate(words):
        if word in ("&&", "||", ";", "|", ">", ">>") or word.endswith(";"):
            rest += [word[:-1]] if len(word) > 1 and word.endswith(";") else []
            more = i + 1 < len(words)
            break
        if word.startswith("--reference"):
            return {"kind": "unknown", "reason": "reference"}
        # "chmod -x file" takes a permission away: there the dash doesn't start an option.
        if word.startswith("-") and not (name == "chmod" and not rest and re.fullmatch(r"-[rwxXst]+(,.*)?", word)):
            recursive |= word == "--recursive" or not word.startswith("--") and "R" in word
        else:
            rest.append(word)
    if not rest:
        return {"kind": "unknown", "reason": "incomplete"}
    data = {"kind": name, "recursive": recursive, "more": more, "targets": rest[1:]}
    if name != "chmod":
        owner, _, group = rest[0].partition(":") if name == "chown" else ("", "", rest[0])
        return dict(data, kind="chown", owner=owner, group=group, own_group=rest[0].endswith(":"))
    if re.fullmatch(r"[0-7]{1,5}", rest[0]):
        return dict(data, mode=int(rest[0], 8) & 0o7777, changes=[])
    changes = []
    for clause in rest[0].split(","):
        match = CLAUSE.fullmatch(clause)
        if not match:
            return {"kind": "unknown", "reason": "chmod"}
        for op, what in re.findall(r"([-+=])([rwxXstugo]*)", match.group(2)):
            changes.append({"who": match.group(1), "op": op, "what": what})
    return dict(data, mode=None, changes=changes)


# ---------- looking at a real file (Linux only) ----------

def _path(path):
    path = os.path.join(os.getcwd(), os.path.expanduser(path))
    steps, problem = _route(path)
    uid, groups = os.geteuid(), {os.getegid(), *os.getgroups()}
    for s in steps:
        s["row"] = "owner" if s["uid"] == uid else "group" if s["gid"] in groups else "others"
        s["passes"] = s["type"] != "folder" or os.access(s["path"], os.X_OK)
    data = {"kind": "path", "path": path, "steps": steps, "problem": problem, "me": _user(uid), "root": uid == 0,
            "can": {}, "why": {}}
    if not problem:
        _rights(data, uid)
    return data


def _route(path):
    """Every folder and link between / and the file, in order. Links are followed one by one."""
    steps, seen, links, here = [], set(), 0, "/"
    pending = [p for p in path.split("/") if p][::-1]
    steps.append(_read("/"))
    while pending:
        name = pending.pop()
        if name in (".", ".."):
            here = os.path.dirname(here) if name == ".." else here
            continue
        full = os.path.join(here, name)
        try:
            step = _read(full)
        except PermissionError:
            return steps, "blocked"
        except (OSError, ValueError) as e:
            return steps, {errno.ENOTDIR: "not_folder", errno.ENAMETOOLONG: "too_long"}.get(
                getattr(e, "errno", 0), "broken_link" if links else "missing")
        if step["type"] == "link":
            links += 1
            if links > MAX_LINKS:
                return steps, "loop"
            pending += [p for p in step["target"].split("/") if p][::-1]
            here = "/" if step["target"].startswith("/") else here
        else:
            here = full
        if full not in seen:
            seen.add(full)
            steps.append(step)
    # With links or "..", the last thing seen may not be the destination.
    last = next(s for s in steps if s["path"] == here)
    return [s for s in steps if s is not last] + [last], ""


def _read(path):
    s = os.lstat(path)
    kind = "folder" if stat.S_ISDIR(s.st_mode) else "link" if stat.S_ISLNK(s.st_mode) else \
        "file" if stat.S_ISREG(s.st_mode) else "device"
    try:
        acl = "system.posix_acl_access" in os.listxattr(path, follow_symlinks=False)
    except OSError:
        acl = False
    return _item(stat.S_IMODE(s.st_mode), kind, path, path=path, uid=s.st_uid, gid=s.st_gid, owner=_user(s.st_uid),
                 group=_group(s.st_gid), acl=acl, target=os.readlink(path) if kind == "link" else "",
                 foreign=kind != "link" and _disk_type(path) in FOREIGN)


def _user(uid):
    import pwd
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:  # the account was deleted, or comes from another computer
        return str(uid)


def _group(gid):
    import grp
    try:
        return grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def _disk_type(path):
    best = ("", "")
    for d in psutil.disk_partitions(all=True):
        inside = path == d.mountpoint or path.startswith(d.mountpoint.rstrip("/") + "/")
        if inside and len(d.mountpoint) >= len(best[0]):
            best = (d.mountpoint, d.fstype)
    return best[1]


def _rights(data, uid):
    """Asks the system what we can do, and works out why not."""
    step = data["steps"][-1]
    path, can, why = step["path"], data["can"], data["why"]
    shift = {"owner": 6, "group": 3, "others": 0}[step["row"]]
    flags = os.statvfs(path).f_flag
    for action, bit in (("read", 4), ("change", 2), ("run", 1)):
        can[action] = os.access(path, bit)  # R_OK, W_OK and X_OK have those same values
        if can[action]:
            continue
        if action == "run" and step["type"] != "folder" and not step["mode"] & 0o111:
            why[action] = "not_program"
        elif action == "change" and flags & os.ST_RDONLY:
            why[action] = "read_only"
        elif not data["root"] and not step["mode"] >> shift & bit:
            why[action] = step["row"]
        else:
            why[action] = "no_exec" if action == "run" and flags & os.ST_NOEXEC else "hidden"
    if path == "/":
        return
    # Deleting a file doesn't depend on the file, but on the folder that holds it.
    folder = _read(os.path.dirname(path))
    can["delete"] = os.access(folder["path"], os.W_OK | os.X_OK)
    if not can["delete"]:
        why["delete"] = "folder"
    elif folder["mode"] & stat.S_ISVTX and uid not in (0, step["uid"], folder["uid"]):
        can["delete"], why["delete"] = False, "sticky"


# ---------- in words ----------

def tell(data, lang):
    kind = data["kind"]
    told = {"kind": kind, "level": "ok", "headline": "", "detail": [], "cards": [], "answers": [], "steps": [],
            "fixes": [], "examples": [], "number": None}
    if kind == "empty":
        told.update(headline=t(lang, "permissions.title"), detail=[t(lang, "permissions.intro")],
                    examples=[*EXAMPLES, *(["/etc/passwd"] if data["linux"] else [])])
    elif kind == "unknown":
        told.update(level="warning", headline=t(lang, "permissions.unknown"),
                    detail=[t(lang, "permissions.unknown." + data["reason"])])
    elif kind == "not_here":
        told.update(level="warning", headline=t(lang, "permissions.not_here"),
                    detail=[t(lang, "permissions.not_here.detail")])
        if data["path"].startswith(("/", "~")):
            told["fixes"] = [{"text": t(lang, "permissions.not_here.paste"), "command": "ls -ld " + data["path"]}]
    else:
        {"mode": _tell_mode, "listing": _tell_listing, "chmod": _tell_chmod, "chown": _tell_chown,
         "path": _tell_path}[kind](data, told, lang)
    return told


def _assess(item):
    """(level, what stands out) of some permissions."""
    mode, name = item["mode"], item["name"]
    short, folder = os.path.basename(name.rstrip("/")), item["type"] == "folder"
    others, group = mode & 7, mode >> 3 & 7
    if item["type"] in ("link", "device"):
        return "ok", item["type"]
    if item.get("foreign"):
        return "ok", "foreign"
    if not folder and mode & 0o077 and _matches(short, PRIVATE_KEYS) and not _matches(short, PUBLIC_KEYS):
        return "critical" if others & 4 else "warning", "key"
    if folder and others & 3 == 3:
        return ("ok", "sticky") if mode & stat.S_ISVTX else ("critical", "open_folder")
    if not folder and others & 2:
        return "critical", "open"
    if not folder and (mode & stat.S_ISUID and mode & 0o100 or mode & stat.S_ISGID and mode & 0o010):
        known = short in TRUSTED and (os.path.dirname(name) in PROGRAM_FOLDERS or name.startswith("/usr/lib"))
        return "ok" if known else "warning", "trusted" if known else "special"
    if not folder and others & 4 and _matches(short, SECRETS):
        return "warning", "secret"
    if not mode & 0o777:
        return "ok", "none"
    if not others:
        return "ok", "shared" if group else "private"
    if not others & 4:
        return "ok", "pass"
    return "ok", "public_group" if group & 2 else "public" if mode & 0o200 else "frozen"


def _matches(name, patterns):
    return any(fnmatch.fnmatchcase(name.lower(), p) for p in patterns)


def _number(mode):
    return f"{mode:03o}"


def _letters(mode):
    return stat.filemode(mode)[1:]


def _card(item, lang, sudo=False):
    """Everything about the permissions of one thing."""
    mode, folder = item["mode"], item["type"] == "folder"
    level, stands_out = _assess(item)
    values = {"name": item["name"], "target": item["target"]}
    notes = []

    def note(key):
        notes.append(t(lang, "permissions.note." + key, **values))

    if stands_out in ("special", "trusted", "sticky", "key", "secret", "open", "open_folder", "foreign", "device"):
        note(stands_out)
    if item["type"] not in ("link", "device") and not item.get("foreign"):
        if folder and mode & stat.S_ISGID:
            note("inherits")
        if item["type"] == "file" and mode & stat.S_ISVTX:
            note("sticky_file")
        if not folder and (mode & stat.S_ISUID and not mode & 0o100 or mode & stat.S_ISGID and not mode & 0o010):
            note("idle")
        if (mode >> 3 | mode) & 7 & ~(mode >> 6):
            note("order")
    if item["acl"]:
        note("acl")
    kind = "folder" if folder else "file"
    people = [] if item["type"] == "link" else [
        {"who": t(lang, "permissions.who." + who), "name": name, "you": item.get("row") == who,
         "can": t(lang, f"permissions.{kind}.{mode >> shift & 7}")}
        for who, name, shift in (("owner", item["owner"], 6), ("group", item["group"], 3), ("others", "", 0))]
    return {"name": item["name"], "folder": folder, "type": t(lang, "permissions.type." + item["type"]), "level": level,
            "headline": t(lang, "permissions.is." + stands_out, **values), "people": people, "number": _number(mode),
            "letters": _letters(mode), "notes": notes, "fix": _tighten(item, stands_out, lang, sudo)}


def _tighten(item, stands_out, lang, sudo):
    change = {"key": "600", "open": "o-w", "open_folder": "o-w", "secret": "o-rwx"}.get(stands_out)
    if not change or not item["name"]:
        return None
    return {"text": t(lang, "permissions.fix." + stands_out),
            "command": f"{'sudo ' if sudo else ''}chmod {change} {_safe(item['name'])}"}


def _safe(name):
    """The name as it has to be written in a console."""
    return shlex.quote("./" + name if name.startswith("-") else name)


def _worst(levels):
    return max(levels, key=LEVELS.index, default="ok")


def _both(item, lang):
    """A bare number means one thing for a file and another for a folder: the more relevant one goes first."""
    cards = [_card(dict(item, type=kind), lang) for kind in ("file", "folder")]
    if item["mode"] & stat.S_ISVTX:
        cards.reverse()
    return cards


def _tell_mode(data, told, lang):
    item = data["item"]
    cards = _both(item, lang) if item["type"] == "unknown" else [_card(item, lang)]
    told.update(level=cards[0]["level"], headline=cards[0]["headline"], cards=cards, number=_number(item["mode"]))
    if _number(item["mode"]) in USUAL:
        told["detail"] = [t(lang, "permissions.usual." + _number(item["mode"]))]
    if told["level"] == "critical" and not item["name"]:
        told["fixes"] = [{"text": t(lang, "permissions.fix.number"), "command": ""}]


def _tell_listing(data, told, lang):
    cards = sorted((_card(item, lang) for item in data["items"]), key=lambda c: -LEVELS.index(c["level"]))
    bad = sum(c["level"] != "ok" for c in cards)
    told.update(level=cards[0]["level"], cards=cards, number=cards[0]["number"] if cards[0]["people"] else None)
    if len(cards) == 1:
        told["headline"] = cards[0]["headline"]
    else:
        key = "none" if not bad else "one" if bad == 1 else "some"
        told["headline"] = t(lang, "permissions.listing." + key, n=bad, total=len(cards))
    if data["more"]:
        told["detail"] = [t(lang, "permissions.listing.more")]


def _targets(data, lang):
    names, quotes = data["targets"], "«{}»" if lang == "es" else "“{}”"
    return ", ".join(quotes.format(n) for n in names[:3]) + (", …" if len(names) > 3 else "")


def _hits_system(data):
    """-R over a folder the computer needs."""
    return data["recursive"] and any((re.sub(r"/+\*?$", "", x) or "/") in SYSTEM_FOLDERS
                                     for x in data["targets"] if x.startswith("/"))


def _about_command(data, told, lang):
    """What chmod and chown have in common."""
    if not data["targets"]:
        told["detail"].append(t(lang, "permissions.no_target"))
    if data["more"]:
        told["detail"].append(t(lang, "permissions.only_first"))
    if _hits_system(data):
        told.update(level="critical", headline=t(lang, "permissions.breaks_system"), fixes=[])
        told["detail"].insert(0, t(lang, "permissions.breaks_system.detail", targets=_targets(data, lang)))


def _tell_chmod(data, told, lang):
    told["headline"] = t(lang, "permissions.chmod", targets=_targets(data, lang)) if data["targets"] else t(
        lang, "permissions.chmod.nothing")
    if data["recursive"]:
        told["detail"].append(t(lang, "permissions.recursive"))
    where = " ".join(_safe(x) for x in data["targets"])
    mode = data["mode"]
    if mode is not None:
        name = data["targets"][0] if len(data["targets"]) == 1 else ""
        # Without -R only that one changes, so its name says which advice applies.
        cards = _both(_item(mode, name="" if data["recursive"] else name), lang)
        told.update(level=cards[0]["level"], cards=cards, number=_number(mode))
        told["detail"].append(cards[0]["headline"] + ".")
        for c in cards:
            c["name"], c["fix"] = "", None
        safe = mode if not mode & 2 or mode & stat.S_ISVTX else 0o755
        if data["recursive"] and not mode & 0o100:
            told.update(level="critical")
            told["detail"].append(t(lang, "permissions.recursive.no_way_in"))
            safe |= (safe & 0o444) >> 2
        elif data["recursive"] and mode & 0o111:
            told["level"] = _worst([told["level"], "warning"])
            told["detail"].append(t(lang, "permissions.recursive.programs"))
        if data["recursive"] and mode & 0o111 | (not mode & 0o100):
            told["fixes"].append({"text": t(lang, "permissions.fix.recursive"),
                                  "command": f"chmod -R {_symbols(safe)} {where}".rstrip()})
        elif safe != mode:
            told["fixes"].append({"text": t(lang, "permissions.fix.number"), "command": ""})
    for change in data["changes"]:
        who, op, what = change["who"], change["op"], change["what"]
        everyone = who or "a"
        if op == "+" and "w" in what and set(who) & set("oa"):
            told.update(level="critical")
            told["detail"].append(t(lang, "permissions.chmod.open"))
        elif op == "+" and "s" in what and everyone != "o":
            told["level"] = _worst([told["level"], "warning"])
        names = [t(lang, "permissions.to." + w) for w in ("a" if "a" in everyone else everyone)]
        rights = [t(lang, "permissions.right." + w) for w in what] or [t(lang, "permissions.right.nothing")]
        told["answers"].append({"what": t(lang, "permissions.op." + op, who=", ".join(names)), "ok": None,
                                "text": "; ".join(rights) + "."})
        if not who and "w" in what:
            told["detail"].append(t(lang, "permissions.chmod.umask"))
    if told["level"] != "ok":
        told["detail"].insert(0, told["headline"] + ".")
        told["headline"] = t(lang, "permissions.chmod.careful")
    _about_command(data, told, lang)


def _symbols(mode):
    """0o755 -> 'u=rwX,go=rX': folders stay open and documents don't become programs."""
    rows = {who: "".join(c for c, bit in zip("rwX", (4, 2, 1)) if mode >> shift & bit)
            for who, shift in (("u", 6), ("g", 3), ("o", 0))}
    if rows["g"] == rows["o"]:
        return f"u={rows['u']},go={rows['g']}"
    return ",".join(f"{who}={letters}" for who, letters in rows.items())


def _tell_chown(data, told, lang):
    told["headline"] = t(lang, "permissions.chown", targets=_targets(data, lang)) if data["targets"] else t(
        lang, "permissions.chown.nothing")
    if data["recursive"]:
        told["detail"].append(t(lang, "permissions.recursive"))
    if data["owner"]:
        told["detail"].append(t(lang, "permissions.chown.owner", owner=data["owner"]))
    if data["group"]:
        told["detail"].append(t(lang, "permissions.chown.group", group=data["group"]))
    elif data["own_group"]:
        told["detail"].append(t(lang, "permissions.chown.own_group", owner=data["owner"]))
    told["detail"].append(t(lang, "permissions.chown.effect"))
    _about_command(data, told, lang)


def _tell_path(data, told, lang):
    steps = data["steps"]
    for s in steps[:None if data["problem"] else -1]:
        level, stands_out = _assess(s)
        text = "link" if s["type"] == "link" else "stops" if not s["passes"] else \
            "open" if stands_out == "open_folder" else "passes"
        told["steps"].append({"path": s["path"], "level": "critical" if text == "stops" else level,
                              "text": t(lang, "permissions.step." + text, target=s["target"])})
    last = steps[-1]
    if data["problem"]:
        told.update(level="warning", headline=t(lang, "permissions.path." + data["problem"], folder=last["path"]),
                    detail=[t(lang, f"permissions.path.{data['problem']}.detail", folder=last["path"],
                              path=data["path"], owner=last["owner"], target=last["target"])])
        if data["problem"] == "blocked":
            told["fixes"] = _let_in(data, last, "x", lang)
        return
    can, why = data["can"], data["why"]
    kind = "folder" if last["type"] == "folder" else "file"
    card = _card(last, lang, sudo=last["row"] != "owner" and not data["root"])
    told.update(cards=[card], number=card["number"],
                level=_worst([card["level"], *(s["level"] for s in told["steps"])]))
    told["headline"] = t(lang, f"permissions.you.{kind}."
                         + ("all" if can["read"] and can["change"] else "read" if can["read"]
                            else "change" if can["change"] else "none"))
    if any(s["type"] == "link" for s in steps[:-1]):
        told["detail"].append(t(lang, "permissions.path.leads", path=last["path"]))
    told["detail"] += [t(lang, "permissions.path.open_above", folder=s["path"]) for s in steps[:-1]
                       if _assess(s)[1] == "open_folder"]
    if data["root"]:
        told["detail"].append(t(lang, "permissions.path.root"))
    for action, ok in can.items():
        text = t(lang, "permissions.yes") if ok else t(
            lang, "permissions.why." + why[action], owner=last["owner"], group=last["group"],
            folder=os.path.dirname(last["path"]))
        told["answers"].append({"what": t(lang, f"permissions.action.{kind}.{action}"), "ok": ok, "text": text})
    missing = "".join(letter for action, letter in (("read", "r"), ("change", "w"), ("run", "x"))
                      if why.get(action) in ("owner", "group", "others"))
    if kind == "file" and "x" in missing:
        missing = missing.replace("x", "")  # whether it should run is for the person to know
    if missing and not last["foreign"]:
        told["fixes"] = _let_in(data, last, missing, lang)


def _let_in(data, item, letters, lang):
    """How to get the missing permission without opening the door to everyone."""
    name = _safe(item["path"])

    def fix(key, command=""):
        return [{"text": t(lang, "permissions.let." + key, owner=item["owner"], group=item["group"]),
                 "command": command}]

    if item["row"] == "owner":
        return fix("mine", f"chmod u+{letters} {name}")
    if item["uid"] < 1000:  # accounts below 1000 belong to the system, not to people
        return fix("system")
    if item["row"] == "group":
        return fix("group", f"sudo chmod g+{letters} {name}")
    enough = all(item["mode"] >> 3 & {"r": 4, "w": 2, "x": 1}[x] for x in letters)
    if enough and item["gid"] >= 1000:
        return fix("join", f"sudo usermod -aG {_safe(item['group'])} {_safe(data['me'])}")
    return fix("ask")


# ---------- console ----------

def show(told, lang, everything):
    print(f"{mark(told['level'])}  {bold(told['headline'])}" if told["kind"] != "empty" else bold(told["headline"]))
    for p in told["detail"]:
        paragraph(p, 4)
    for a in told["answers"]:
        sign = color("+", "32") if a["ok"] else "-"
        paragraph(f"{sign} {a['what']}: {a['text']}", 4)
    if told["steps"]:
        print("\n" + bold(t(lang, "permissions.steps")))
        for s in told["steps"]:
            print(f"{mark(s['level'])}  {s['path']}: {s['text']}")
    cards = told["cards"]
    if len(cards) > 5 and not everything:
        cards = [c for c in cards if c["level"] != "ok"]
    for c in cards:
        print(f"\n{bold(c['name'] or c['type'])}  {c['number']}  {c['letters']}")
        if told["kind"] not in ("mode", "chmod"):
            paragraph(c["type"] + (f". {c['headline']}." if c["headline"] != told["headline"] else ""), 4)
        for p in c["people"]:
            paragraph(f"{p['who']}{' (' + p['name'] + ')' if p['name'] else ''}: {p['can']}", 4)
        for n in c["notes"]:
            paragraph(n, 4)
        _show_fixes([c["fix"]] if c["fix"] else [])
    if len(cards) < len(told["cards"]):
        print("\n" + t(lang, "permissions.listing.rest"))
    _show_fixes(told["fixes"])
    if told["examples"]:
        print("\n" + t(lang, "permissions.examples"))
        for e in told["examples"]:
            print(f'    pcscopio permissions -- "{e}"')


def _show_fixes(fixes):
    for f in fixes:
        print()
        paragraph(f["text"], 4)
        if f["command"]:
            print("        " + bold(f["command"]))
