"""Turns what was seen into sentences. The page and the console use the same ones."""
import time

from .texts import country, duration, number, percent, size, t

# Percentages at which we warn: (warning, critical)
MEMORY, CPU, DISK_FREE = (75, 90), (50, 85), (10, 5)
UPTIME_DAYS = 14
BACKGROUND = ("system", "security", "hardware")  # categories we never suggest closing
WORTH_CLEANING = 50 * 2**20
FOLDERS_SHOWN = 40


def name_of(group, lang):
    if group["entry"]:
        return group["entry"]["name"][lang]
    return group["description"] or group["executables"][0]


# ---------- programs ----------

def program(group, groups, lang):
    """Everything there is to tell about a program."""
    entry = group["entry"]
    if entry:
        what, notes = entry["what"][lang], [entry["note"][lang]] if "note" in entry else []
    else:
        what, notes = t(lang, "program.unknown"), []
        if group["description"] and group["company"]:
            notes.append(t(lang, "program.claims_by", name=group["description"], company=group["company"]))
        elif group["description"]:
            notes.append(t(lang, "program.claims", name=group["description"]))
    category = entry["category"] if entry else "unknown"
    count = len(group["pids"])
    return {
        "id": group["id"],
        "name": name_of(group, lang),
        "known": bool(entry),
        "category": category,
        "category_text": t(lang, "category." + category),
        "what": what,
        "if_closed": t(lang, "close." + (entry["if_closed"] if entry else "unknown")),
        "warnings": [t(lang, "program.misplaced", path=p) for p in group["misplaced"]],
        "notes": notes,
        "memory": group["memory"],
        "memory_text": size(group["memory"], lang),
        "cpu": round(group["cpu"], 1),
        "cpu_text": percent(group["cpu"], lang, 1),
        "processes": count,
        "processes_text": t(lang, "program.process" if count == 1 else "program.processes", n=count),
        "since": t(lang, "program.since", time=duration(time.time() - group["started"], lang)),
        "opened_by": sorted({name_of(groups[p], lang) for p in group["parents"]}),
        "executables": group["executables"],
        "paths": group["paths"],
        "services": group["services"],
    }


def programs(snapshot, lang):
    groups = snapshot["groups"]
    return sorted((program(g, groups, lang) for g in groups.values()), key=lambda p: -p["memory"])


# ---------- status ----------

def status(s, lang):
    """Sentences about the computer, with what matters first."""
    sentences = []

    def say(level, key, **values):
        sentences.append({"level": level, "topic": key.split("_")[0], "title": t(lang, "status." + key, **values),
                          "detail": t(lang, f"status.{key}.detail", **values)})

    groups = list(s["groups"].values())
    m = s["memory"]
    biggest = max(groups, key=lambda g: g["memory"])
    level = _level(m["percent"], MEMORY)
    say(level, "memory_" + level, used=size(m["used"], lang), total=size(m["total"], lang),
        program=name_of(biggest, lang), its=size(biggest["memory"], lang))
    closable = [g for g in groups if g["entry"] and g["entry"]["category"] not in BACKGROUND]
    if level != "ok" and closable:
        candidate = max(closable, key=lambda g: g["memory"])
        sentences[-1]["tip"] = t(lang, "status.tip_close", program=name_of(candidate, lang),
                                 its=size(candidate["memory"], lang))

    busiest = max(groups, key=lambda g: g["cpu"])
    level = _level(s["cpu"], CPU)
    say(level, "cpu_" + level, percent=number(s["cpu"], lang), program=name_of(busiest, lang),
        its=number(busiest["cpu"], lang))

    for d in s["disks"]:
        free = d["free"] * 100 / d["total"]
        level = "critical" if free < DISK_FREE[1] else "warning" if free < DISK_FREE[0] else "ok"
        say(level, "disk_" + level, disk=d["name"], free=size(d["free"], lang), total=size(d["total"], lang),
            percent=number(free, lang))
        if level != "ok":
            sentences[-1]["tip"] = t(lang, "status.tip_disk")

    level = "warning" if s["uptime"] > UPTIME_DAYS * 86400 else "ok"
    say(level, "uptime_" + level, time=duration(s["uptime"], lang))

    b = s["battery"]
    if b and not b["plugged"] and b["percent"] <= 20:
        say("critical" if b["percent"] <= 10 else "warning", "battery", percent=number(b["percent"], lang))

    sentences.sort(key=lambda x: ("critical", "warning", "ok").index(x["level"]))
    worst = sentences[0]["level"]
    warnings = sum(x["level"] != "ok" for x in sentences)
    key = "status.headline_" + worst + ("_many" if warnings > 1 else "")
    return {"level": worst, "headline": t(lang, key, n=warnings), "sentences": sentences}


def _level(value, limits):
    return "critical" if value >= limits[1] else "warning" if value >= limits[0] else "ok"


# ---------- connections ----------

PORTS = {80: "web", 443: "secure_web", 22: "ssh", 53: "dns", 853: "dns", 25: "mail", 465: "mail", 587: "mail",
         993: "mail", 995: "mail", 143: "mail", 445: "shares", 3389: "desktop", 5222: "messages", 5223: "messages",
         5228: "messages", 1883: "smart", 8883: "smart", 631: "printer", 9100: "printer", 123: "clock"}


def connections(c, lang):
    result, companies, countries, outside = [], set(), set(), 0
    for p in c["programs"]:
        entry, destinations = p["group"]["entry"], []
        for d in p["destinations"]:
            if d["kind"] == "internet":
                who = d["company"] or t(lang, "network.unknown_company")
                where = country(d["country"], lang) if d["country"] else t(lang, "network.unknown_country")
                companies.add(d["company"])
                countries.add(d["country"])
            else:
                who, where = t(lang, "network." + d["kind"]), ""
            destinations.append({"who": who, "where": where, "count": d["count"], "ips": d["ips"],
                                 "purpose": sorted({_port(x, lang) for x in d["ports"]})})
        outside += any(d["kind"] == "internet" for d in p["destinations"])
        result.append({
            "id": p["group"]["id"], "name": name_of(p["group"], lang), "known": bool(entry),
            "explanation": entry["network"][lang] if entry and "network" in entry else "",
            "destinations": destinations})
    companies.discard("")
    countries.discard("")
    headline = t(lang, "network.headline_none") if not outside else t(
        lang, "network.headline", programs=_count(outside, "program", "programs", lang),
        companies=_count(len(companies), "company", "companies", lang),
        countries=_count(len(countries), "country", "countries", lang))
    return {"headline": headline, "programs": result,
            "notice": t(lang, "network.ownerless", n=c["ownerless"]) if c["ownerless"] else ""}


def _count(n, one, many, lang):
    return t(lang, "count." + (one if n == 1 else many), n=n)


def _port(port, lang):
    return t(lang, "port." + PORTS[port]) if port in PORTS else t(lang, "port.other", port=port)


# ---------- disk ----------

KIND_COLOR = {"keep": "system", "app": "system", "depends": "system", "yours": "yours", "clean": "clean"}


def disk_choices(disks, lang):
    return [{"name": d["name"], "used": round(100 - d["free"] * 100 / d["total"]),
             "text": t(lang, "disk.free", free=size(d["free"], lang), total=size(d["total"], lang))} for d in disks]


def disk(scan, parts, lang):
    """One folder of a disk, plus what can be cleaned and the biggest files."""
    with scan.lock:
        node = scan.find(parts)
        if node is None:
            node, parts = scan.root, []
        children = sorted(node.children.values(), key=lambda n: -n.size)
        folders = [_folder_row(n, parts, lang) for n in children[:FOLDERS_SHOWN] if n.size]
        rest = [n.size for n in children[FOLDERS_SHOWN:] if n.size]
        if rest:
            folders.append(_extra_row("more", t(lang, "disk.more", n=number(len(rest), lang)), sum(rest), lang))
        if node.loose:
            folders.append(_extra_row("loose", t(lang, "disk.loose"), node.loose, lang))
        cleanable = sorted((c for c in scan.cleanable.values() if c[1] >= WORTH_CLEANING), key=lambda c: -c[1])
        biggest = sorted(scan.biggest, reverse=True)
        state, files, seen, denied = scan.state, scan.files, scan.root.size, scan.denied
        own = _folder(node, parts, lang)
    used = scan.usage().used
    missing = used - seen
    total = sum(c[1] for c in cleanable)
    return {
        "disk": scan.path.rstrip("\\") or "/", "state": state,
        "progress": 100 if state == "done" else min(round(seen * 100 / max(used, 1)), 99),
        "files": number(files, lang), "seen": size(seen, lang),
        "notice": t(lang, "disk.missing", size=size(missing, lang))
        if state == "done" and denied and missing > 2**30 else "",
        "folder": own,
        "children": sorted(folders, key=lambda f: -f["size"]),
        "cleanable": {
            "title": t(lang, "disk.cleanable", size=size(total, lang)) if cleanable
            else t(lang, "disk.nothing_cleanable"),
            "list": [{"name": e["name"][lang], "what": e["what"][lang], "how": e["how"][lang],
                      "size": s, "size_text": size(s, lang)} for e, s in cleanable]},
        "biggest": [_file(scan, item, lang) for item in biggest],
    }


def _nearest(node):
    while node and not node.entry:
        node = node.parent
    return node.entry if node else None


def _color(node):
    entry = _nearest(node)
    return KIND_COLOR[entry["kind"]] if entry else "unknown"


def _folder_row(node, parts, lang):
    return {"id": "/" + node.name, "name": node.name, "label": node.entry["name"][lang] if node.entry else "",
            "size": node.size, "size_text": size(node.size, lang), "color": _color(node),
            "parts": [*parts, node.name]}


def _extra_row(key, name, total, lang):
    return {"id": key, "name": name, "label": "", "size": total, "size_text": size(total, lang),
            "color": "unknown", "parts": None}


def _folder(node, parts, lang):
    entry = node.entry or _nearest(node)
    if not node.parent:
        what, delete = t(lang, "folder.disk"), ""
    elif node.entry:
        what = entry["what"][lang]
    elif entry:
        what = t(lang, "folder.inside", name=entry["name"][lang], what=entry["what"][lang])
    else:
        what = t(lang, "folder.unknown_folder")
    if node.parent:
        delete = t(lang, "folder." + entry["kind"] if entry else "folder.unknown")
        if entry and "how" in entry:
            delete += " " + entry["how"][lang]
    return {"parts": list(parts), "name": node.name.rstrip("\\") or "/",
            "label": node.entry["name"][lang] if node.entry else "", "what": what, "can_delete": delete,
            "size_text": size(node.size, lang)}


def _file(scan, item, lang):
    total, _, parts, name = item
    entry = scan.file_entry(name)
    if entry:
        what = entry["what"][lang] + (" " + entry["how"][lang] if "how" in entry else "")
    else:
        around = _nearest(scan.find(parts))
        what = t(lang, "disk.file_inside", name=around["name"][lang]) if around else ""
    return {"name": name, "folder": scan.full_path(parts), "parts": list(parts), "size": total,
            "size_text": size(total, lang), "what": what}


# ---------- internet ----------

def internet_step(s, lang):
    """One line of the network doctor, already in words."""
    if "verdict" in s:
        key = "doctor." + s["verdict"]
        return {"verdict": s["verdict"], "title": t(lang, key), "detail": t(lang, key + ".detail")}
    d = s["detail"]
    key = f"step.{s['step']}." + (d.get("reason") or ("ok" if s["ok"] else "bad"))
    return {"step": s["step"], "ok": s["ok"], "name": t(lang, "step." + s["step"]),
            "text": t(lang, key, ms=d.get("ms", ""), ip=d.get("ip", ""))}
