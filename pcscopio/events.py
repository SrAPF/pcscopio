"""The event log explained: the warnings and errors of the last days that matter to a person, grouped and put into
plain words with what to do. Unknown ones are counted, never guessed. It only reads."""
import functools
import json
import re
import sys
import time

from . import _eventlog
from .catalog import catalog
from .console import bold, mark, paragraph
from .texts import DATA, duration, t

WINDOWS = sys.platform == "win32"
DAYS = 7
TOGETHER = 600  # seconds: events of the same kind this close together are one single time
# From the gravest to the mildest; "noise" is what Windows writes often and doesn't matter.
GROUPS = {"bluescreen": "critical", "shutdown": "critical", "disk": "critical", "hardware": "warning",
          "secureboot": "warning", "update": "warning", "crash": "warning", "hang": "warning", "memory": "warning",
          "heat": "warning", "driver": "warning", "service": "warning", "network": "ok", "noise": "ok"}
LINKS = {"shutdown": "usage", "disk": "health", "memory": "memory", "heat": "slow"}


@functools.lru_cache(None)
def known():
    data = json.loads((DATA / "events.json").read_text("utf-8"))
    return {(e["provider"].lower(), e["id"]): e for e in data["windows"]}, data["linux"]


def look():
    read = _windows if WINDOWS else _linux
    found, notes = read()
    return {"system": "windows" if WINDOWS else "linux", "days": DAYS, "now": time.time(), "events": found,
            "notes": notes}


def _event(source, number, moment, group, subject, what):
    return {"source": source, "id": number, "time": moment, "group": group, "subject": subject, "what": what}


# ---------- Windows ----------

def _windows():
    table, _ = known()
    found = []
    for channel in ("System", "Application"):
        for e in _eventlog.windows_events(channel, "Level=1 or Level=2 or Level=3", DAYS):
            entry = table.get((e["provider"].lower(), e["id"]))
            group, subject, what = None, None, None
            if entry:
                group, what = entry["group"], entry["what"]
                subject = e["data"].get(entry["subject"]) if entry.get("subject") else None
            if e["provider"] == "Microsoft-Windows-Kernel-Power" and e["id"] == 41:
                code = e["data"].get("BugcheckCode", "0")
                if code.isdigit() and int(code):  # it didn't just lose power: Windows stopped with a blue screen
                    group, subject = "bluescreen", f"0x{int(code):X}"
            if e["provider"] in ("Microsoft-Windows-WER-SystemErrorReporting", "BugCheck"):
                subject = (e["values"][0].split(" ")[0] if e["values"] else None) or None
            found.append(_event(e["provider"], e["id"], e["time"], group, subject, what))
    # The Security log needs administrator rights, and what it holds is about sign-ins, not problems.
    return found, ["security_log"]


# ---------- Linux ----------

def _linux():
    entries, complete = _eventlog.journal(["-p", "warning"], DAYS)
    if entries is None:
        return [], ["no_journal"]
    _, rules = known()
    found = []
    for entry in entries:
        message = _eventlog.journal_text(entry)
        group, subject, what = None, None, None
        for rule in rules:
            if "message_id" in rule:
                if entry.get("MESSAGE_ID") == rule["message_id"]:
                    group, what, subject = rule["group"], rule["what"], _eventlog.journal_text(entry, rule["subject"])
                    break
            else:
                match = re.search(rule["pattern"], message)
                if match:
                    group, what = rule["group"], rule["what"]
                    subject = next((g for g in match.groups() if g and len(g) > 1), None) if match.groups() else None
                    break
        source = _eventlog.journal_text(entry, "SYSLOG_IDENTIFIER") or _eventlog.journal_text(entry, "_COMM") or "?"
        found.append(_event(source, None, _eventlog.journal_time(entry), group, subject or None, what))
    return found, [] if complete else ["linux_admin"]


# ---------- in words ----------

def tell(data, lang):
    now = data["now"]
    groups, unknown = {}, {}
    for e in sorted(data["events"], key=lambda e: e["time"] or 0):
        if not e["group"]:
            name = f"{e['source']} {e['id']}" if e["id"] is not None else e["source"]
            unknown[name] = unknown.get(name, 0) + 1
            continue
        g = groups.setdefault(e["group"], {"times": 0, "last": None, "subjects": {}, "kinds": [], "seen": {}})
        key = e["subject"] or ""
        if g["seen"].get(key) is None or (e["time"] or 0) - g["seen"][key] > TOGETHER:
            g["times"] += 1
            if key:
                name = _name(key, lang)
                g["subjects"][name] = g["subjects"].get(name, 0) + 1
        g["seen"][key] = e["time"] or 0
        g["last"] = e["time"]
        if e["what"] and e["what"][lang] not in g["kinds"]:
            g["kinds"].append(e["what"][lang])
    cards = []
    for group, level in GROUPS.items():
        if group not in groups:
            continue
        g = groups[group]
        subjects = sorted(g["subjects"].items(), key=lambda s: -s[1])
        cards.append({"id": group, "level": level, "title": t(lang, f"events.group.{group}"),
                      "detail": t(lang, f"events.group.{group}.detail"), "todo": t(lang, f"events.group.{group}.todo"),
                      "count": g["times"], "count_text": t(lang, "events.times" + _one(g["times"]), n=g["times"],
                                                           last=_ago(now - (g["last"] or now), lang)),
                      "subjects": [{"name": n, "count": c} for n, c in subjects[:8]], "kinds": g["kinds"],
                      "link": LINKS.get(group)})
    serious = [c for c in cards if c["level"] != "ok"]
    if not data["events"] and data["notes"] and data["notes"][0] == "no_journal":
        headline, level = t(lang, "events.headline_unread"), "unknown"
    elif any(c["level"] == "critical" for c in serious):
        first = serious[0]
        headline, level = t(lang, "events.headline_critical" + _one(first["count"]), what=first["title"],
                             n=first["count"], days=data["days"]), "critical"
    elif serious:
        headline, level = t(lang, "events.headline_some" + _one(len(serious)), n=len(serious)), "warning"
    else:
        headline, level = t(lang, "events.headline_calm", days=data["days"]), "ok"
    total = sum(unknown.values())
    return {"headline": headline, "level": level, "cards": serious, "calm": [c for c in cards if c["level"] == "ok"],
            "unknown": {"count": total, "text": t(lang, "events.unknown", n=total) if total else "",
                        "sources": [{"name": n, "count": c} for n, c in sorted(unknown.items(), key=lambda u: -u[1])][:12]},
            "notes": [t(lang, "events.note." + n) for n in data["notes"]],
            "intro": t(lang, "events.intro." + data["system"], days=data["days"])}


def _one(n):
    return ".one" if n == 1 else ""


def _name(subject, lang):
    """chrome.exe -> Google Chrome, when the catalogue knows it."""
    store = re.match(r"[0-9A-Z]{12}-.*\.(\w+)$", subject)  # a Microsoft Store app: 9NBLGGH4NNS1-Maker.AppName
    if store:
        return store.group(1)
    entry = catalog().find(subject) if subject.lower().endswith(".exe") else None
    return entry["name"][lang] if entry and isinstance(entry.get("name"), dict) else subject


def _ago(seconds, lang):
    return t(lang, "events.ago.now") if seconds < 3600 else t(lang, "events.ago", time=duration(seconds, lang))


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["intro"])
    for card in told["cards"] + (told["calm"] if everything else []):
        print()
        print(f"{mark(card['level'])}  {bold(card['title'])}  ({card['count_text']})")
        paragraph(card["detail"] + " " + card["todo"], 4)
        for s in card["subjects"]:
            print(f"      {s['name']}" + (f"  ×{s['count']}" if s["count"] > 1 else ""))
    if not everything and told["calm"]:
        print()
        paragraph(t(lang, "events.cli.calm", n=sum(c["count"] for c in told["calm"])))
    if told["unknown"]["count"]:
        print()
        paragraph(told["unknown"]["text"])
        if everything:
            for s in told["unknown"]["sources"]:
                print(f"      {s['name']}  ×{s['count']}")
    for note in told["notes"]:
        print()
        paragraph(note)
