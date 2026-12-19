"""The PATH explained: the folders where a console looks for the commands you type, in order. It only reads."""
import fnmatch
import functools
import json
import os
import re
import threading
import time

from . import _path, windows
from .catalog import catalog
from .console import bold, paragraph
from .texts import DATA, number, t

WINDOWS = _path.WINDOWS
CACHE = 30
SETX = 1024           # the old "setx" tool cuts what it saves at this length
LIMIT = 32767         # the longest a variable can be on Windows
SYSTEM = ("/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin")
SHOWN = 40            # commands named for each hidden folder; the rest are only counted

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def _known():
    return json.loads((DATA / "path.json").read_text("utf-8"))


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _look()
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))


def _look():
    parts = _path.parts()
    found, owners, seen = [], {}, {}
    for i, part in enumerate(parts):
        folder = _path.clean(part["folder"])
        key = _path.same(folder)
        inside = _path.listing(folder) if key else None
        programs = sorted((inside or {}).get("programs", {}))
        item = {"from": part["from"], "raw": part["raw"], "folder": folder, "exists": _path.exists(folder),
                "is_folder": os.path.isdir(folder) if folder else False, "programs": len(programs),
                "libraries": (inside or {}).get("libraries", 0), "known": _which_folder(folder),
                "examples": programs[:6], "description": "", "company": "", "catalog": "",
                "quotes": '"' in part["raw"], "spaces": part["raw"] != part["raw"].strip(),
                "relative": bool(folder) and not os.path.isabs(folder), "empty": not part["raw"].strip(),
                "undefined": re.findall(r"%([^%;]+)%", folder), "others": "" if WINDOWS or not folder else
                _path.others_can_write(folder), "same_as": seen.get(key, -1) if key else -1, "hides": []}
        if not item["known"] and inside:
            _describe(item, folder, inside["programs"])
        if key and key not in seen:
            seen[key] = i
            for command in programs:
                if command in owners:
                    _hidden(found[owners[command]], command, i)
                else:
                    owners[command] = i
        found.append(item)
    lengths = {"system": 0, "user": 0, "total": len(";".join(p["folder"] for p in parts))}
    for p in parts:
        if p["from"] in lengths:
            lengths[p["from"]] += len(p["raw"]) + 1
    return {"system": "windows" if WINDOWS else "linux", "parts": found, "lengths": lengths}


def _hidden(winner, command, by):
    for h in winner["hides"]:
        if h["folder"] == by:
            h["count"] += 1
            if len(h["commands"]) < SHOWN:
                h["commands"].append(command)
            return
    winner["hides"].append({"folder": by, "commands": [command], "count": 1})


def _pattern(text):
    text = os.path.expanduser(os.path.expandvars(text))
    return os.path.normcase(text.replace("/", os.sep)) if "%" not in text and "$" not in text else None


def _which_folder(folder):
    if not folder:
        return ""
    name = os.path.normcase(os.path.normpath(folder))
    for entry in _known():
        for pattern in filter(None, map(_pattern, entry["folders"])):
            if fnmatch.fnmatchcase(name, pattern):
                return entry["id"]
    return ""


def _describe(item, folder, programs):
    """For a folder not in the list: a known program inside it, or what its first program says it is."""
    for name in programs.values():
        entry = catalog().find(name)
        if entry:
            item["catalog"] = entry["id"]
            return
    for name in programs.values():
        if name.lower().endswith(".exe"):
            item["description"], item["company"] = windows.exe_details(os.path.join(folder, name))
            if item["description"]:
                return


# ---------- in words ----------

LEVELS = ("critical", "warning", "info")


def tell(data, lang):
    parts, known = data["parts"], {e["id"]: e for e in _known()}
    rows, problems = [], []

    def problem(level, key, i=-1, **values):
        values.setdefault("folder", parts[i]["folder"] or parts[i]["raw"] if i >= 0 else "")
        found = {"level": level, "folder": i, "title": t(lang, f"path.problem.{key}", **values),
                 "detail": t(lang, f"path.problem.{key}.detail", **values)}
        problems.append(found)
        return found["title"]

    linux = data["system"] == "linux"
    system_at = next((i for i, p in enumerate(parts) if p["folder"].rstrip("/") in SYSTEM), len(parts))
    for i, p in enumerate(parts):
        notes = []
        if p["empty"]:
            notes.append(problem("critical" if linux else "info", "empty_" + data["system"], i, n=i + 1))
        elif p["same_as"] >= 0:
            notes.append(problem("info", "duplicate", i, n=i + 1, first=p["same_as"] + 1))
        elif p["undefined"]:
            notes.append(problem("warning", "undefined", i, name=p["undefined"][0]))
        elif p["relative"]:
            notes.append(problem("critical" if linux else "warning", "relative", i))
        elif p["exists"] is False:
            notes.append(problem("warning", "missing", i))
        elif p["exists"] and not p["is_folder"]:
            notes.append(problem("warning", "not_folder", i))
        elif p["exists"] and not p["programs"]:
            notes.append(t(lang, "path.no_programs_libraries" if p["libraries"] else "path.no_programs"))
        if p["quotes"]:
            notes.append(problem("warning", "quotes", i))
        if p["spaces"] and not p["empty"]:
            notes.append(problem("warning", "spaces", i))
        if p["others"]:
            before = i < system_at
            notes.append(problem("critical" if before else "warning", f"others_{p['others']}", i,
                                 where=t(lang, "path.before_system" if before else "path.after_system")))
        hides = []
        for h in p["hides"]:
            hides.append({"folder": h["folder"], "count": h["count"], "commands": h["commands"],
                          "text": t(lang, "path.hides.one" if h["count"] == 1 else "path.hides.many", n=h["count"],
                                    number=h["folder"] + 1, folder=parts[h["folder"]]["folder"])})
        name, what = _name(p, known, lang)
        rows.append({"n": i + 1, "folder": p["folder"] or p["raw"], "raw": p["raw"] if p["raw"] != p["folder"] else "",
                     "from": t(lang, f"path.from.{p['from']}"), "name": name, "what": what, "notes": notes,
                     "hides": hides, "hidden_by": [], "level": "", "programs": p["programs"],
                     "examples": p["examples"]})
    for row in rows:
        for h in row["hides"]:
            rows[h["folder"]]["hidden_by"].append(
                t(lang, "path.hidden_by", number=row["n"], folder=row["folder"], n=h["count"]))
    for f in problems:
        if f["folder"] >= 0:
            row = rows[f["folder"]]
            row["level"] = min((row["level"] or "info", f["level"]), key=LEVELS.index)
    lengths = data["lengths"]
    if not linux:
        if lengths["total"] > LIMIT * 0.9:
            problem("critical", "too_long", total=number(lengths["total"], lang), limit=number(LIMIT, lang))
        for part in ("system", "user"):
            if lengths[part] > SETX:
                problem("info", "setx", part=t(lang, f"path.from.{part}"), n=number(lengths[part], lang),
                        limit=number(SETX, lang))
    hidden = sum(len(r["hides"]) > 0 for r in rows)
    problems.sort(key=lambda f: LEVELS.index(f["level"]))
    serious = [f for f in problems if f["level"] != "info"]
    key = "fine" if not serious else "one" if len(serious) == 1 else "many"
    return {"headline": t(lang, f"path.headline.{key}", folders=len(rows), n=len(serious)),
            "problems": problems, "folders": rows,
            "summary": t(lang, "path.summary." + data["system"], n=len(rows),
                         system=sum(p["from"] == "system" for p in parts), user=sum(p["from"] == "user" for p in parts),
                         length=number(lengths["total"], lang)),
            "hiding": t(lang, "path.hiding", n=hidden) if hidden else "",
            "how": [t(lang, f"path.how.{data['system']}.{n}") for n in (1, 2, 3)]}


def _name(p, known, lang):
    if p["empty"]:
        return t(lang, "path.empty_name"), ""
    entry = known.get(p["known"])
    if entry:
        return entry["name"][lang], entry["what"][lang]
    program = catalog().entries.get(p["catalog"]) if p["catalog"] else None
    if program:
        return program["name"][lang], program["what"][lang]
    if p["description"]:
        return p["description"], t(lang, "program.claims_by" if p["company"] else "program.claims",
                                    name=p["description"], company=p["company"])
    # "C:\Program Files\SatDump\bin" says more by its program's folder than by "bin".
    words = [w for w in re.split(r"[\\/]", p["folder"]) if w]
    while len(words) > 1 and words[-1].lower() in ("bin", "cmd", "sbin", "scripts", "x64", "x86"):
        words.pop()
    return (words[-1] if words else p["folder"]), t(lang, "path.unknown")


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for f in told["problems"]:
        if f["level"] != "info" or everything:
            paragraph(("!! " if f["level"] == "critical" else "!  " if f["level"] == "warning" else "-  ") + f["title"])
            if everything:
                paragraph(f["detail"], 3)
    print()
    for row in told["folders"]:
        paragraph(f"{row['n']:>3}. {row['folder']}  " + bold(row["name"]))
        if everything:
            for text in row["notes"] + [h["text"] + ": " + ", ".join(h["commands"]) for h in row["hides"]]:
                paragraph(text, 6)
    print()
    if told["hiding"]:
        paragraph(told["hiding"])
    for line in told["how"]:
        paragraph(line)
    if not everything:
        paragraph(t(lang, "path.more"))
