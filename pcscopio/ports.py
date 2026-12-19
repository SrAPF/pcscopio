"""Who is using this port? Every port in use, the program behind it, and how to stop that program. It only reads."""
import os
import sys

from . import _listening as listening
from .catalog import catalog
from .console import bold, paragraph
from .networks import place
from .texts import country, t

WINDOWS = sys.platform == "win32"
DOCKER = ("docker-proxy", "com.docker.backend.exe", "com.docker.backend", "vpnkit.exe", "rootlesskit")
WSL = ("wslrelay.exe", "wslhost.exe")


def look():
    sockets, failed = listening.sockets()
    shown = [s for s in sockets if s["state"] != "other"]
    for s in shown:
        s["reach"] = listening.reach(s["ip"]) if s["state"] == "listening" else ""
    return {"windows": WINDOWS, "admin": listening.is_admin(), "failed": failed, "own": os.getpid(),
            "sockets": shown, "closing": len(sockets) - len(shown)}


# ---------- in words ----------

def tell(data, lang):
    listening_rows, talking_rows = {}, {}
    for s in data["sockets"]:
        prog = s["program"]
        pid = prog["pid"] if prog else 0
        if s["state"] == "listening":
            row = listening_rows.setdefault((s["protocol"], s["port"], pid), {"socket": s, "addresses": set()})
            row["addresses"].add(s["ip"])
            if listening.REACH.index(s["reach"]) > listening.REACH.index(row["socket"]["reach"]):
                row["socket"] = s
        else:
            key = (s["protocol"], s["port"], pid, s["remote_ip"], s["remote_port"])
            talking_rows.setdefault(key, {"socket": s, "addresses": {s["ip"]}})
    servers = {(s["protocol"], s["port"]): s["program"] for s in data["sockets"]
               if s["state"] == "listening" and s["program"]}
    waiting = sorted((_listening_row(r, data, lang) for r in listening_rows.values()),
                     key=lambda r: (r["port"], r["protocol"], r["name"].lower()))
    talking = sorted((_talking_row(r, data, servers, lang) for r in talking_rows.values()),
                     key=lambda r: (r["name"].lower(), r["remote_port"], r["port"]))
    tcp = len({r["port"] for r in waiting if r["protocol"] == "TCP"})
    notes = []
    if data["failed"]:
        notes.append(t(lang, "ports.failed"))
    elif not data["admin"] and any(not r["key"] for r in waiting + talking):
        notes.append(t(lang, "ports.hidden_windows" if data["windows"] else "ports.hidden_linux"))
    if data["closing"]:
        notes.append(t(lang, "ports.closing", n=data["closing"]))
    return {
        "headline": t(lang, "ports.headline.one" if tcp == 1 else "ports.headline.many", n=tcp),
        "summary": t(lang, "ports.summary", udp=len({r["port"] for r in waiting if r["protocol"] == "UDP"}),
                     talking=len(talking)),
        "waiting": waiting, "talking": talking, "notes": notes,
        "finding": t(lang, "ports.find_windows" if data["windows"] else "ports.find_linux"),
    }


def _program_text(prog, data, lang):
    """(name, what it is), for a program that may not be visible."""
    if not prog:
        return t(lang, "ports.hidden"), t(lang, "ports.hidden.what")
    if prog["pid"] == data["own"]:
        return "PCscopio", t(lang, "ports.self")
    entry = catalog().entries.get(prog["key"])
    return listening.owner_name(prog, lang), entry["what"][lang] if entry else t(lang, "program.unknown")


def _meaning(protocol, port, lang):
    found = listening.meaning(protocol, port)
    if found:
        return found[lang]
    return t(lang, "ports.dynamic") if port >= 49152 else ""


def _listening_row(row, data, lang):
    s, prog = row["socket"], row["socket"]["program"]
    name, what = _program_text(prog, data, lang)
    protocol, port = s["protocol"], s["port"]
    return {
        "id": f"L{protocol}{port}-{prog['pid'] if prog else 0}", "kind": "listening", "port": port,
        "protocol": protocol.upper(), "remote_port": 0, "name": name, "what": what,
        "key": prog["key"] if prog and prog["pid"] != data["own"] else "",
        "meaning": _meaning(protocol, port, lang), "where": t(lang, "ports.reach." + s["reach"]),
        "how": _how(prog, data, lang), "commands": _commands(prog, protocol, port, data),
        "addresses": sorted(row["addresses"]), "pid": prog["pid"] if prog else None,
        "path": prog["path"] if prog else "",
    }


def _talking_row(row, data, servers, lang):
    s, prog = row["socket"], row["socket"]["program"]
    name, what = _program_text(prog, data, lang)
    protocol, port, remote = s["protocol"], s["port"], s["remote_ip"]
    kind, company, where = place(remote)
    if kind == "self":
        other = servers.get((protocol, s["remote_port"]))
        peer = t(lang, "ports.peer.self_program", name=_program_text(other, data, lang)[0]) if other else \
            t(lang, "ports.peer.self")
    elif kind == "internet":
        peer = company or t(lang, "network.unknown_company")
        if where:
            peer += f" ({country(where, lang)})"
    else:
        peer = t(lang, "network." + kind)
    return {
        "id": f"T{protocol}{port}-{prog['pid'] if prog else 0}-{remote}-{s['remote_port']}", "kind": "talking",
        "port": port, "protocol": protocol.upper(), "remote_port": s["remote_port"], "name": name, "what": what,
        "key": prog["key"] if prog and prog["pid"] != data["own"] else "",
        "meaning": _meaning(protocol, s["remote_port"], lang),
        "where": t(lang, "ports.talking_to", peer=peer, port=s["remote_port"]),
        "how": _how(prog, data, lang), "commands": _commands(prog, protocol, port, data),
        "addresses": [f"{s['ip']}:{port} → {remote}:{s['remote_port']}"], "pid": prog["pid"] if prog else None,
        "path": prog["path"] if prog else "",
    }


def _how(prog, data, lang):
    if not prog:
        return t(lang, "ports.how.hidden_windows" if data["windows"] else "ports.how.hidden_linux")
    name = prog["name"].lower()
    if prog["pid"] == data["own"]:
        return t(lang, "ports.how.self")
    if name in DOCKER:
        return t(lang, "ports.how.docker")
    if name in WSL:
        return t(lang, "ports.how.wsl")
    if data["windows"] and prog["pid"] == 4:
        return t(lang, "ports.how.system")
    if prog["services"]:
        if data["windows"]:
            return t(lang, "ports.how.service", service=prog["services"][0][1])
        return t(lang, "ports.how.unit", unit=prog["services"][0][0])
    return t(lang, "ports.how.program_windows" if data["windows"] else "ports.how.program_linux",
             name=_program_text(prog, data, lang)[0], pid=prog["pid"])


def _commands(prog, protocol, port, data):
    """Commands to find and stop it by hand. Shown, never run."""
    if data["windows"]:
        lookup = (f"Get-NetTCPConnection -LocalPort {port} | Select-Object LocalAddress, State, OwningProcess"
                  if protocol == "tcp" else f"Get-NetUDPEndpoint -LocalPort {port} | Select-Object LocalAddress, "
                  "OwningProcess")
        if not prog or prog["pid"] in (4, data["own"]):
            return [lookup]
        if prog["services"]:
            return [lookup, f"Stop-Service -Name '{prog['services'][0][0]}'"]
        return [lookup, f"Stop-Process -Id {prog['pid']}"]
    lookup = f"ss -{'t' if protocol == 'tcp' else 'u'}anp 'sport = :{port}'"
    if not prog:
        return ["sudo " + lookup]
    if prog["pid"] == data["own"]:
        return [lookup]
    if prog["services"]:
        return [lookup, f"sudo systemctl stop {prog['services'][0][0]}"]
    return [lookup, f"kill {prog['pid']}"]


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    print("\n" + bold(t(lang, "ports.waiting")))
    for r in told["waiting"]:
        if r["protocol"] == "UDP" and not everything:
            continue
        print(f"  {r['port']:>6} {r['protocol']}  {r['name']}" + (f"  ({r['meaning']})" if r["meaning"] else ""))
        if everything:
            paragraph(r["where"], 15)
            paragraph("> " + r["how"], 15)
    if everything:
        print("\n" + bold(t(lang, "ports.talking")))
        for r in told["talking"]:
            print(f"  {r['port']:>6} {r['protocol']}  {r['name']}: {r['where']}")
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything:
        paragraph(t(lang, "ports.more"))
