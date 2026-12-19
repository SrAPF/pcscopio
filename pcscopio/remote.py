"""Who can get in? The programs that wait for connections from other computers, the remote access tools, and
whether the firewall lets them in. It only reads."""
import fnmatch
import functools
import json
import os
import pathlib
import sys

import psutil

from . import _listening as listening
from .catalog import catalog
from .console import bold, mark, paragraph
from .texts import DATA, t

WINDOWS = sys.platform == "win32"
TERMINAL = "SYSTEM\\CurrentControlSet\\Control\\Terminal Server"
HOME_EDITIONS = ("Core", "CoreN", "CoreSingleLanguage", "CoreCountrySpecific")  # Windows Home can't be reached by RDP
LEVELS = ("critical", "warning", "unknown", "ok")


@functools.lru_cache(None)
def tools():
    return json.loads((DATA / "remote.json").read_text("utf-8"))


def look():
    sockets, failed = listening.sockets()
    return {"windows": WINDOWS, "admin": listening.is_admin(), "failed": failed,
            "listeners": _listeners(sockets), "tools": _tools(sockets),
            "desktop": _desktop() if WINDOWS else None, "firewall": _firewall()}


def _listeners(sockets):
    """One per program and port. The same port open on several addresses counts once, with the widest reach.
    Only TCP: UDP has no connections to accept, and the Ports screen lists it."""
    found = {}
    for s in sockets:
        if s["state"] != "listening" or s["protocol"] != "tcp":
            continue
        prog = s["program"]
        key = (prog["pid"] if prog else None, s["protocol"], s["port"])
        item = found.setdefault(key, {"program": prog, "protocol": s["protocol"], "port": s["port"],
                                      "reach": "self", "addresses": []})
        item["addresses"].append(s["ip"])
        item["reach"] = max(item["reach"], listening.reach(s["ip"]), key=listening.REACH.index)
    for item in found.values():
        item["firewall"] = None if item["reach"] == "self" else listening.verdict(
            item["protocol"], item["port"], item["program"])
    return sorted(found.values(), key=lambda i: (i["port"], i["protocol"]))


def _tools(sockets):
    """The remote access programs that are open now, or installed as a service."""
    running = {}
    for p in psutil.process_iter(["name"]):
        name = (p.info["name"] or "").lower()
        for tool in tools():
            if any(fnmatch.fnmatchcase(name, e.lower()) for e in tool["executables"]):
                running.setdefault(tool["id"], []).append(p.pid)
    services = _services()
    result = []
    for tool in tools():
        pids = running.get(tool["id"], [])
        service = next((s for pattern in tool["services"] for name, s in services.items()
                        if fnmatch.fnmatchcase(name, pattern.lower())), None)
        if not pids and not service:
            continue
        ports = sorted({s["port"] for s in sockets if s["state"] == "listening" and s["program"]
                        and s["program"]["pid"] in pids and listening.reach(s["ip"]) != "self"})
        prog = listening.program(pids[0]) if pids else None
        result.append({"id": tool["id"], "running": bool(pids), "key": prog["key"] if prog else "",
                       "service": service, "ports": ports})
    return result


def _services():
    """{lowercase name: {"running", "automatic"}} of the services that could belong to a remote access tool."""
    wanted = [p.lower() for tool in tools() for p in tool["services"]]
    found = {}
    if WINDOWS:
        for service in psutil.win_service_iter():
            name = service.name().lower()
            if any(fnmatch.fnmatchcase(name, w) for w in wanted):
                try:
                    found[name] = {"running": service.status() == "running",
                                   "automatic": service.start_type() == "automatic"}
                except (psutil.Error, OSError):
                    continue
        return found
    folder = pathlib.Path("/etc/systemd/system")
    for link in list(folder.glob("*.wants/*.service")):
        name = link.name[:-len(".service")].lower()
        if any(fnmatch.fnmatchcase(name, w) for w in wanted):
            found[name] = {"running": None, "automatic": True}
    return found


def _registry(path):
    return listening.registry_values(path) or {}


def _desktop():
    """Remote Desktop: whether Windows lets people in with it, on which port, and whether the firewall agrees."""
    edition = _registry("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion").get("EditionID", "")
    settings = _registry(TERMINAL)
    settings.update(_registry("SOFTWARE\\Policies\\Microsoft\\Windows NT\\Terminal Services"))
    rdp = _registry(TERMINAL + "\\WinStations\\RDP-Tcp")
    port = rdp.get("PortNumber", 3389)
    on = settings.get("fDenyTSConnections", 1) == 0 and edition not in HOME_EDITIONS
    # The service that answers lives inside svchost.exe.
    host = {"pid": -1, "path": str(pathlib.Path(os.environ.get("SystemRoot", "C:\\Windows"),
                                                "System32", "svchost.exe")),
            "services": [["TermService", "Remote Desktop Services"]]}
    return {"on": on, "port": port, "safer_sign_in": rdp.get("UserAuthentication", 1) == 1,
            "home_edition": edition in HOME_EDITIONS,
            "firewall": listening.verdict("tcp", port, host) if on else None}


def _firewall():
    if WINDOWS:
        wall = listening.windows_firewall()
        if not wall:
            return {"kind": "windows", "read": False}
        return {"kind": "windows", "read": True, "running": wall["running"], "active": wall["active"],
                "off": [k for k, p in wall["profiles"].items() if not p["on"]]}
    wall = listening.cached("linux-firewall", 120, listening.linux_firewall)
    return {"kind": wall["kind"], "read": True, "on": wall["on"], "rules": wall["allowed"] is not None}


# ---------- in words ----------

def tell(data, lang):
    access = [_tell_tool(tool, data, lang) for tool in data["tools"]]
    desktop = data["desktop"]
    if desktop and desktop["on"]:
        access.append(_tell_desktop(desktop, lang))
    shares = [i for i in data["listeners"] if _is_sharing(i)]
    if shares:
        access.append(_tell_sharing(shares, data, lang))
    wall = _tell_firewall(data, lang)
    if wall:
        access.append(wall)
    access.sort(key=lambda a: LEVELS.index(a["level"]))

    special = {"tcp/445", "tcp/139"} | {f"tcp/{p}" for tool in data["tools"] for p in tool["ports"]}
    if desktop and desktop["on"]:
        special.add(f"tcp/{desktop['port']}")
    outside = [i for i in data["listeners"] if i["reach"] != "self"]
    groups = {}
    for item in outside:
        if f"{item['protocol']}/{item['port']}" in special and item["program"] and _shown_elsewhere(item, data):
            continue
        prog = item["program"]
        key = prog["key"] + "|" + ",".join(s[0] for s in prog["services"]) if prog else "?hidden"
        groups.setdefault(key, []).append(item)
    programs = sorted((_tell_program(key, items, data, lang) for key, items in groups.items()),
                      key=lambda p: (LEVELS.index(p["level"]), p["name"].lower()))
    stopped = [p for p in programs if p["level"] == "ok"]
    local = sorted({listening.owner_name(i["program"], lang) for i in data["listeners"]
                    if i["reach"] == "self" and i["program"]}, key=str.lower)

    headline, summary, level = _headline(data, access, programs, lang)
    notes = []
    if any(i["reach"] == "anywhere" for i in outside):
        notes.append(t(lang, "remote.note.router"))
    notes.append(t(lang, "remote.note.upnp"))
    if data["failed"]:
        notes.append(t(lang, "remote.note.failed"))
    elif not data["admin"] and any(not i["program"] for i in data["listeners"]):
        notes.append(t(lang, "remote.note.admin_windows" if data["windows"] else "remote.note.admin_linux"))
    return {"level": level, "headline": headline, "summary": summary, "access": access,
            "programs": [p for p in programs if p["level"] != "ok"], "stopped": stopped,
            "stopped_title": t(lang, "remote.stopped", n=len(stopped)), "local": local, "notes": notes,
            "local_title": t(lang, "remote.local_one" if len(local) == 1 else "remote.local", n=len(local))}


def _shown_elsewhere(item, data):
    """Ports already explained in the remote access list, so they aren't explained twice."""
    if _is_sharing(item):
        return True
    return any(item["port"] in tool["ports"] for tool in data["tools"]) or \
        bool(data["desktop"] and data["desktop"]["on"] and item["port"] == data["desktop"]["port"])


def _is_sharing(item):
    prog = item["program"]
    if item["protocol"] != "tcp" or item["port"] not in (445, 139) or item["reach"] == "self":
        return False
    return bool(prog) and (prog["pid"] == 4 or prog["name"].lower() in ("smbd", "nmbd"))


def _tool(tool_id):
    return next(tool for tool in tools() if tool["id"] == tool_id)


def _tell_tool(found, data, lang):
    tool = _tool(found["id"])
    name, service = tool["name"], found["service"]
    if found["running"]:
        level = "critical" if tool["scam"] else "warning"
        title = t(lang, "remote.tool.waiting", name=name)
    elif service and service["automatic"]:
        level, title = "warning", t(lang, "remote.tool.starts", name=name)
    else:
        level, title = "ok", t(lang, "remote.tool.installed", name=name)
    lines = [tool["what"][lang]]
    if tool["scam"] and found["running"]:
        lines.append(t(lang, "remote.tool.scam", name=name))
    if found["ports"]:
        lines.append(t(lang, "remote.tool.ports", ports=", ".join(map(str, found["ports"]))))
    how = tool.get("how_linux", tool["how"]) if not data["windows"] else tool["how"]
    return {"id": tool["id"], "level": level, "title": title, "lines": lines, "how": how[lang],
            "key": found["key"] if found["running"] else ""}


def _tell_desktop(desktop, lang):
    verdict = desktop["firewall"]
    level = "ok" if verdict == "blocked" else "warning"
    lines = [t(lang, "remote.desktop.what", port=desktop["port"])]
    if verdict:
        lines.append(t(lang, "remote.firewall." + verdict))
    if not desktop["safer_sign_in"]:
        lines.append(t(lang, "remote.desktop.weak"))
    return {"id": "desktop", "level": level, "title": t(lang, "remote.desktop.on"), "lines": lines,
            "how": t(lang, "remote.desktop.how"), "key": ""}


def _tell_sharing(items, data, lang):
    verdict = max((i["firewall"] or "unknown" for i in items),
                  key=lambda v: (listening.OPENNESS + ("unknown",)).index(v))
    level = "ok" if verdict in ("blocked", "home") else "unknown" if verdict == "unknown" else "warning"
    lines = [t(lang, "remote.sharing.what")]
    if verdict != "unknown":
        lines.append(t(lang, "remote.firewall." + verdict))
    return {"id": "sharing", "level": level, "title": t(lang, "remote.sharing.title"), "lines": lines,
            "how": t(lang, "remote.sharing.how" if data["windows"] else "remote.sharing.how_linux"), "key": "",
            "link": "shared"}


def _tell_firewall(data, lang):
    wall = data["firewall"]
    if wall["kind"] == "windows":
        if not wall["read"]:
            return {"id": "firewall", "level": "unknown", "title": t(lang, "remote.wall.unread"), "lines": [],
                    "how": "", "key": ""}
        if wall["running"] is False or wall["off"]:
            kinds = t(lang, "remote.wall.all") if wall["running"] is False or len(wall["off"]) == 3 else \
                t(lang, "remote.and").join(t(lang, "remote.kind." + k) for k in wall["off"])
            return {"id": "firewall", "level": "warning", "title": t(lang, "remote.wall.off", kinds=kinds),
                    "lines": [t(lang, "remote.wall.off.detail")], "how": t(lang, "remote.wall.how"), "key": ""}
        return None
    if wall["kind"] is None:
        return {"id": "firewall", "level": "warning", "title": t(lang, "remote.wall.none"),
                "lines": [t(lang, "remote.wall.none.detail")], "how": t(lang, "remote.wall.how_linux"), "key": ""}
    if wall["on"] is False:
        return {"id": "firewall", "level": "warning", "title": t(lang, "remote.wall.linux_off", kind=wall["kind"]),
                "lines": [], "how": t(lang, "remote.wall.how_linux"), "key": ""}
    if not wall["rules"]:
        return {"id": "firewall", "level": "ok", "title": t(lang, "remote.wall.linux_on", kind=wall["kind"]),
                "lines": [t(lang, "remote.wall.linux_rules")], "how": "", "key": ""}
    return None


def _tell_program(key, items, data, lang):
    prog = items[0]["program"]
    entry = catalog().entries.get(prog["key"]) if prog else None
    if prog:
        name = listening.owner_name(prog, lang)
        what = entry["what"][lang] if entry else t(lang, "program.unknown")
    else:
        name, what = t(lang, "remote.hidden"), t(lang, "remote.hidden.what")
    ports, worst, unknown = [], "ok", "unknown_windows" if data["windows"] else "unknown"
    for item in items:
        verdict = item["firewall"]
        meaning = listening.meaning(item["protocol"], item["port"])
        level = "ok" if verdict in ("blocked", "home", "limited") else "unknown" if verdict is None else "warning"
        worst = min(worst, level, key=LEVELS.index)
        ports.append({
            "port": item["port"], "protocol": item["protocol"].upper(), "level": level,
            "title": t(lang, "remote.port", port=item["port"], protocol=item["protocol"].upper()) +
            (f" · {meaning[lang]}" if meaning else ""),
            "reach": t(lang, "remote.reach." + item["reach"]),
            "firewall": t(lang, "remote.firewall." + (verdict or unknown)),
            "addresses": sorted(set(item["addresses"]))})
    ports.sort(key=lambda p: (LEVELS.index(p["level"]), p["port"]))
    services = prog["services"] if prog else []
    if not prog:
        how = t(lang, "remote.how.hidden")
    elif data["windows"] and entry and entry["category"] in ("system", "security"):
        how = t(lang, "remote.how.windows")
    elif data["windows"] and services:
        how = t(lang, "remote.how.service", service=services[0][1])
    elif services:
        how = t(lang, "remote.how.unit", unit=services[0][0])
    else:
        how = t(lang, "remote.how.program", name=name)
    return {"id": key, "key": prog["key"] if prog else "", "name": name, "what": what, "level": worst,
            "ports": ports, "how": how, "path": prog["path"] if prog else ""}


def _headline(data, access, programs, lang):
    tools_running = [a for a in access if a["id"] not in ("desktop", "sharing", "firewall") and
                     a["level"] in ("critical", "warning") and a["title"].startswith(_waiting_prefix(lang))]
    ways = [a for a in access if a["id"] == "desktop"] + tools_running
    open_programs = [p for p in programs if p["level"] == "warning"]
    unknown = [p for p in programs if p["level"] == "unknown"]
    if ways:
        names = [_tool(a["id"])["name"] if a["id"] != "desktop" else t(lang, "remote.desktop.name") for a in ways]
        first = ways[0]
        if len(ways) == 1 and first["id"] == "desktop":
            return t(lang, "remote.headline.desktop"), t(lang, "remote.summary.desktop"), "warning"
        if len(ways) == 1:
            scam = _tool(first["id"])["scam"]
            return (t(lang, "remote.headline.tool", name=names[0]),
                    t(lang, "remote.summary.scam" if scam else "remote.summary.tool"),
                    first["level"])
        level = min((a["level"] for a in ways), key=LEVELS.index)
        return (t(lang, "remote.headline.ways", n=len(ways), names=t(lang, "remote.and").join(names)),
                t(lang, "remote.summary.ways"), level)
    if open_programs:
        n = len(open_programs)
        return (t(lang, "remote.headline.open_one" if n == 1 else "remote.headline.open_many", n=n,
                  name=open_programs[0]["name"]), t(lang, "remote.summary.open"), "warning")
    if unknown:
        n = len(unknown)
        return (t(lang, "remote.headline.unknown_one" if n == 1 else "remote.headline.unknown_many", n=n),
                t(lang, "remote.summary.unknown"), "unknown")
    if programs:
        return t(lang, "remote.headline.closed"), t(lang, "remote.summary.closed"), "ok"
    return t(lang, "remote.headline.nobody"), t(lang, "remote.summary.nobody"), "ok"


def _waiting_prefix(lang):
    return t(lang, "remote.tool.waiting", name="\0").split("\0")[0]


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for a in told["access"]:
        print()
        print(f"{mark(a['level']) if a['level'] != 'unknown' else ' ?'}  {bold(a['title'])}")
        for line in a["lines"]:
            paragraph(line, 4)
        if a["how"]:
            paragraph("> " + a["how"], 4)
    if told["programs"]:
        print("\n" + bold(t(lang, "remote.open_title")))
    for p in told["programs"] + (told["stopped"] if everything else []):
        print(f"\n{mark(p['level']) if p['level'] != 'unknown' else ' ?'}  {bold(p['name'])}")
        if everything:
            paragraph(p["what"], 4)
        for port in p["ports"]:
            paragraph(f"{port['title']}: {port['reach']} {port['firewall']}", 4)
        if everything or p["level"] != "ok":
            paragraph("> " + p["how"], 4)
    if told["stopped"] and not everything:
        print()
        paragraph(told["stopped_title"] + ": " + ", ".join(p["name"] for p in told["stopped"]))
    if told["local"]:
        print()
        paragraph(told["local_title"] + (": " + ", ".join(told["local"]) if everything else ""))
    for note in told["notes"]:
        print()
        paragraph(note)
