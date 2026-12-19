"""Who listens for connections, on which ports, and whether a firewall stands in the way. Shared by the screens
"Who can get in?", "Who is using this port?" and "Server review". It only reads."""
import ctypes
import functools
import ipaddress
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time

import psutil

from . import windows
from .catalog import catalog
from .networks import place
from .texts import DATA

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

TALKING = (psutil.CONN_ESTABLISHED, psutil.CONN_SYN_SENT, psutil.CONN_SYN_RECV)
REACH = ("self", "vpn", "network", "anywhere")  # from the narrowest to the widest
OPENNESS = ("blocked", "limited", "home", "allowed", "off")  # what a firewall does, from the most closed
_cache, _lock = {}, threading.Lock()


def cached(name, seconds, read):
    """The value read less than `seconds` ago, or a fresh one: some of these readings are slow."""
    with _lock:
        at, value = _cache.get(name, (-seconds, None))
        if time.monotonic() - at >= seconds:
            value = read()
            _cache[name] = (time.monotonic(), value)
        return value


def is_admin():
    return bool(ctypes.windll.shell32.IsUserAnAdmin()) if WINDOWS else os.geteuid() == 0


@functools.lru_cache(None)
def well_known():
    """{"tcp/22": {...}}: what each common port is usually for."""
    return json.loads((DATA / "ports.json").read_text("utf-8"))


def meaning(protocol, port):
    """The usual use of a port, or None."""
    known = well_known()
    return known.get(f"{protocol}/{port}") or known.get(str(port))


# ---------- sockets ----------

def reach(ip):
    """From where a program listening on this address could be reached."""
    ip = ip.split("%")[0]
    try:
        if ipaddress.ip_address(ip).is_unspecified:
            return "anywhere"  # 0.0.0.0 and :: mean every network the computer is on
    except ValueError:
        return "anywhere"
    kind = place(ip)[0]
    return {"self": "self", "private": "vpn", "local": "network"}.get(kind, "anywhere")


def sockets():
    """Every IPv4 and IPv6 socket, with the program behind it when it can be seen.

    Returns (sockets, failed). Each socket: protocol, ip, port, state (listening, talking or other), remote_ip,
    remote_port, and program, which is None when the program belongs to someone else and can't be seen.
    """
    try:
        found = psutil.net_connections("inet")
    except (psutil.AccessDenied, OSError):
        return [], True
    services, result = service_map(), []
    for c in found:
        protocol = "udp" if c.type == 2 else "tcp"
        if c.status == psutil.CONN_LISTEN or protocol == "udp" and not c.raddr:
            state = "listening"
        else:
            state = "talking" if c.status in TALKING else "other"
        result.append({"protocol": protocol, "ip": c.laddr.ip, "port": c.laddr.port, "state": state,
                       "remote_ip": c.raddr.ip if c.raddr else "", "remote_port": c.raddr.port if c.raddr else 0,
                       "program": program(c.pid, services) if c.pid else None})
    return result, False


@functools.lru_cache(512)
def _process(pid, started):
    """What a process is. `started` tells apart two processes that had the same number."""
    try:
        p = psutil.Process(pid)
        name = p.name() or "?"
    except (psutil.Error, OSError):
        return None
    try:
        path = p.exe() or ""
    except (psutil.Error, OSError):
        path = ""
    entry = catalog().find(name)
    description, company = windows.exe_details(path) if os.path.isabs(path) else ("", "")
    return {"pid": pid, "name": name, "path": path if os.path.isabs(path) else "",
            # The same key that the Programs screen uses, so a link can open it there.
            "key": entry["id"] if entry else "?" + name.lower(), "known": bool(entry),
            "description": description, "company": company}


def program(pid, services=None):
    try:
        started = psutil.Process(pid).create_time()
    except (psutil.Error, OSError):
        started = 0
    found = _process(pid, started)
    if found is None:
        return None
    found = dict(found)
    found["services"] = (services or {}).get(pid, [])
    if not WINDOWS and not found["services"]:
        found["services"] = _linux_unit(pid)
    return found


def service_map():
    """Windows: {pid: [[name, display name]...]} of the services running inside each process."""
    if not WINDOWS:
        return {}

    def read():
        result = {}
        for service in psutil.win_service_iter():
            try:
                pid = service.pid()
                if pid:
                    result.setdefault(pid, []).append([service.name(), service.display_name()])
            except (psutil.Error, OSError):
                continue
        return result
    return cached("services", 30, read)


def _linux_unit(pid):
    """The systemd service a Linux process belongs to, read from its control group."""
    try:
        text = pathlib.Path(f"/proc/{pid}/cgroup").read_text()
    except OSError:
        return []
    found = re.search(r"/system\.slice/(?:[^/\n]*\.slice/)?([^/\n]+)\.service", text)
    return [[found.group(1), found.group(1)]] if found else []


def owner_name(prog, lang):
    """The name to show: from the catalogue, or from the file, plus the services inside it."""
    entry = catalog().entries.get(prog["key"])
    name = entry["name"][lang] if entry else prog["description"] or prog["name"]
    shown = [s[1] for s in prog["services"]][:2]
    return f"{name} ({', '.join(shown)})" if shown and WINDOWS else name


# ---------- the Windows firewall ----------

POLICY = "SYSTEM\\CurrentControlSet\\Services\\SharedAccess\\Parameters\\FirewallPolicy"
GROUP_POLICY = "SOFTWARE\\Policies\\Microsoft\\WindowsFirewall"
PROFILES = {"domain": ("DomainProfile", "DomainProfile"), "private": ("StandardProfile", "PrivateProfile"),
            "public": ("PublicProfile", "PublicProfile")}
CATEGORY = {0: "public", 1: "private", 2: "domain"}


def registry_values(path):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return dict(winreg.EnumValue(key, i)[:2] for i in range(winreg.QueryInfoKey(key)[1]))
    except OSError:
        return None


def parse_rule(text):
    """'v2.33|Action=Allow|Dir=In|LPort=445|...' -> {"Action": ["Allow"], "LPort": ["445"], ...}"""
    rule = {}
    for part in text.split("|")[1:]:
        key, _, value = part.partition("=")
        if key:
            rule.setdefault(key, []).append(value)
    return rule


def windows_firewall():
    """What the Windows firewall is told: its state for each kind of network, its rules, and the kinds of
    network the computer is on now. None if it can't be read."""
    def read():
        local = registry_values(POLICY + "\\FirewallRules")
        if local is None:
            return None
        rules = [parse_rule(v) for v in local.values() if isinstance(v, str)]
        rules += [parse_rule(v) for v in (registry_values(GROUP_POLICY + "\\FirewallRules") or {}).values()
                  if isinstance(v, str)]
        profiles = {}
        for kind, (own, policy) in PROFILES.items():
            settings = dict(registry_values(POLICY + "\\" + own) or {})
            settings.update(registry_values(GROUP_POLICY + "\\" + policy) or {})  # the organisation's rules win
            profiles[kind] = {"on": settings.get("EnableFirewall", 1) != 0,
                              "shut": settings.get("DoNotAllowExceptions", 0) == 1,
                              "default_allow": settings.get("DefaultInboundAction", 1) == 0}
        try:
            running = psutil.win_service_get("mpssvc").status() == "running"
        except (psutil.Error, OSError):
            running = None
        return {"rules": [r for r in rules if r.get("Dir") == ["In"] and r.get("Active") == ["TRUE"]],
                "profiles": profiles, "running": running, "active": _active_profiles()}
    return cached("firewall", 120, read)


def _active_profiles():
    """The kinds of network (public, private, domain) the computer is connected to now. Empty if unknown."""
    tool = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "WindowsPowerShell", "v1.0",
                        "powershell.exe")
    try:
        done = subprocess.run(
            [tool, "-NoProfile", "-NonInteractive", "-Command",
             "@(Get-NetConnectionProfile | ForEach-Object { [int]$_.NetworkCategory }) | ConvertTo-Json"],
            capture_output=True, timeout=15, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        found = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    found = found if isinstance(found, list) else [found]
    return sorted({CATEGORY[n] for n in found if n in CATEGORY})


def _port_matches(values, port):
    if not values:
        return True
    for value in values:
        if value == "RPC" and port >= 49152:
            return True  # Windows' own programs that are given a free port each time
        low, _, high = value.partition("-")
        if low.isdigit() and int(low) <= port <= int(high or low):
            return True
    return False


def _rule_matches(rule, protocol, port, prog):
    if rule.get("PFN") or rule.get("AppPkgId"):
        return False  # only for one Microsoft Store app, inside its own box
    wanted = {"tcp": "6", "udp": "17"}[protocol]
    if not rule.get("LPort") and any(k.startswith("LPort2") for k in rule):
        return False  # special ports with a name, such as those of IP-HTTPS
    if rule.get("Protocol", [wanted])[0] != wanted or not _port_matches(rule.get("LPort"), port):
        return False
    app = rule.get("App", [""])[0]
    if app:
        if app.lower() == "system":
            if not prog or prog["pid"] != 4:
                return False
        elif not prog or not prog["path"] or \
                os.path.normcase(os.path.expandvars(app)) != os.path.normcase(prog["path"]):
            return False
    service = rule.get("Svc", [""])[0].lower()
    if service:
        hosted = [s[0].lower() for s in prog["services"]] if prog else []
        if not hosted or service != "*" and service not in hosted:
            return False
    return True


def _limits(rule):
    """'home' if the rule only lets in the same network, 'limited' if only some addresses or one network card."""
    remote = [v for k, values in rule.items() if k.startswith("RA") for v in values]
    if remote and all(r.lower() == "localsubnet" for r in remote):
        return "home"
    # Only one network card, one local address, or devices like a Wi-Fi Direct screen ("TTK").
    narrow = any(k == "IF" or k.startswith(("LA", "TTK")) for k in rule)
    return "limited" if remote or narrow else "allowed"


def windows_verdict(wall, protocol, port, prog):
    """What the firewall does with connections from other computers to this port, on the networks the computer is
    on now: blocked, limited (only some addresses), home (only the same network), allowed, or off. None if unknown."""
    if not wall:
        return None
    if wall["running"] is False:
        return "off"
    verdicts = []
    for kind in wall["active"] or list(PROFILES):
        profile = wall["profiles"][kind]
        if not profile["on"]:
            verdicts.append("off")
            continue
        if profile["shut"]:
            verdicts.append("blocked")
            continue
        matching = [r for r in wall["rules"] if _applies(r, kind) and _rule_matches(r, protocol, port, prog)]
        # A rule that blocks wins over one that allows, unless it only blocks some addresses.
        if any(r.get("Action") == ["Block"] and _limits(r) == "allowed" for r in matching):
            verdicts.append("blocked")
            continue
        allowed = [_limits(r) for r in matching if r.get("Action") == ["Allow"]]
        verdicts.append(max(allowed, key=OPENNESS.index) if allowed else
                        "allowed" if profile["default_allow"] else "blocked")
    return max(verdicts, key=OPENNESS.index)


def _applies(rule, kind):
    profiles = [p.lower() for p in rule.get("Profile", [])]
    return not profiles or kind in profiles


# ---------- firewalls on Linux ----------

def linux_firewall(root="/"):
    """Which firewall is set up and whether it is on, from what can be read without administrator rights.

    kind: ufw, firewalld, nftables, iptables or None. on: True, False or None (unknown).
    allowed: for ufw, the ports it lets in ({"22/tcp", "80"}), or None if its rules can't be read."""
    root = pathlib.Path(root)
    found = {"kind": None, "on": None, "allowed": None}
    ufw = _read(root / "etc/ufw/ufw.conf")
    if ufw is not None:
        enabled = re.search(r"^\s*ENABLED\s*=\s*\"?(\w+)", ufw, re.M)
        found.update(kind="ufw", on=enabled.group(1).lower() == "yes" if enabled else None)
        rules = _read(root / "etc/ufw/user.rules")
        if rules is not None:
            found["allowed"] = read_ufw_rules(rules)
        if found["on"]:
            return found
    if any(p.info["name"] == "firewalld" for p in psutil.process_iter(["name"])):
        return dict(found, kind="firewalld", on=True)
    wants = list(root.glob("etc/systemd/system/*.wants/nftables.service"))
    if wants:
        return dict(found, kind="nftables", on=True)
    if list(root.glob("etc/systemd/system/*.wants/netfilter-persistent.service")) or \
            (root / "etc/iptables/rules.v4").exists() or (root / "etc/sysconfig/iptables").exists():
        return dict(found, kind="iptables", on=True)
    if found["kind"] == "ufw":
        return found
    if (root / "usr/sbin/firewalld").exists():
        return dict(found, kind="firewalld", on=False)
    return found


def read_ufw_rules(text):
    """The ports ufw lets in from anywhere: lines like '### tuple ### allow tcp 22 0.0.0.0/0 any 0.0.0.0/0 in'."""
    allowed = set()
    for protocol, port, source in re.findall(
            r"^### tuple ### (?:allow|limit) (\w+) ([\d:,]+|any) \S+ \S+ (\S+)(?: \S+ \S+)? in(?:_\S+)?$", text, re.M):
        if source not in ("0.0.0.0/0", "::/0"):
            continue  # only from some addresses
        for part in port.split(","):
            allowed.add(part if protocol == "any" else f"{part}/{protocol}")
    return sorted(allowed)


def ufw_lets_in(allowed, protocol, port):
    for value in allowed:
        number, _, kind = value.partition("/")
        if kind and kind != protocol:
            continue
        low, _, high = number.partition(":")
        if number == "any" or low.isdigit() and int(low) <= port <= int(high or low):
            return True
    return False


def linux_verdict(wall, protocol, port):
    if wall["on"] is False or wall["kind"] is None:
        return "off" if wall["on"] is False else None
    if wall["kind"] == "ufw" and wall["allowed"] is not None:
        return "allowed" if ufw_lets_in(wall["allowed"], protocol, port) else "blocked"
    return None


def _read(path):
    try:
        return path.read_text("utf-8", "replace")
    except OSError:
        return None


def verdict(protocol, port, prog):
    """What the firewall of this computer does with connections to this port from other computers."""
    if WINDOWS:
        return windows_verdict(windows_firewall(), protocol, port, prog)
    return linux_verdict(cached("linux-firewall", 120, linux_firewall), protocol, port)
