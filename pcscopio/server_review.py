"""Server review: a check-up of a Linux server, done on the server itself. It never connects anywhere and only reads:
each check says how to fix it, but PCscopio doesn't do it.

(The screen is called "server"; this module can't have that name because pcscopio/server.py is the page's server.)
"""
import glob
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time

import psutil

from . import _listening as listening
from .console import bold, mark, paragraph
from .monitor import disks
from .texts import percent, size, t, texts

LINUX = sys.platform.startswith("linux")
CACHE = 900  # seconds: asking the package manager takes a while, and updates don't change every minute
RISKY = (2375, 3306, 5432, 6379, 9200, 9229, 11211, 27017, 5984, 8086, 9000, 15672, 1433, 1521, 6443)
GUARDS = ("fail2ban-server", "sshguard", "crowdsec")
LEVELS = ("critical", "warning", "unknown", "ok")
_cache, _lock = {"at": -CACHE, "updates": None}, threading.Lock()


def look(root="/"):
    if not LINUX:
        return {"system": "windows" if sys.platform == "win32" else "other", "checks": []}
    root = pathlib.Path(root)
    ssh = read_sshd(root)
    sockets, _ = listening.sockets()
    exposed = _exposed(sockets, ssh)
    checks = _ssh_checks(ssh) + [exposed, _firewall(root), *_updates(root), _reboot(root), *_disks(),
                                 _failed_units(), _guard(ssh, exposed), _clock()]
    return {"system": "linux", "admin": listening.is_admin(), "checks": checks}


def _check(id, level, **values):
    return {"id": id, "level": level, "values": values}


def _run(*words, timeout=30):
    """Output of a tool, or None. In English whatever the language of the system, so it can be read."""
    tool = shutil.which(words[0])
    if not tool:
        return None
    try:
        done = subprocess.run([tool, *words[1:]], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, LC_ALL="C", LANG="C"))
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode, done.stdout.decode("utf-8", "replace")


# ---------- SSH ----------

def read_sshd(root):
    """What the SSH server is told: {"installed", "read", "values"}. Like sshd itself, the first value found wins,
    and the files of an Include are read where the Include is."""
    main = root / "etc/ssh/sshd_config"
    installed = main.exists() or any((root / p).exists() for p in ("usr/sbin/sshd", "usr/bin/sshd"))
    values, state = {}, {"read": True}

    def read(path, depth=0):
        try:
            text = path.read_text("utf-8", "replace")
        except OSError:
            state["read"] = False
            return
        for line in text.splitlines():
            words = line.split("#", 1)[0].split()
            if not words:
                continue
            key = words[0].lower()
            if key == "match":
                return  # what follows only applies to some users or addresses
            if key == "include" and depth < 4:
                for pattern in words[1:]:
                    full = pattern if pattern.startswith("/") else "/etc/ssh/" + pattern
                    for found in sorted(glob.glob(str(root) + full)):
                        read(pathlib.Path(found), depth + 1)
                continue
            if len(words) > 1 and key not in values:
                values[key] = words[1].lower()

    if main.exists():
        read(main)
    return {"installed": installed, "read": state["read"] and main.exists(), "values": values}


def ssh_settings(ssh):
    """(passwords allowed, root may sign in with a password, port), with OpenSSH's defaults for what isn't said."""
    v = ssh["values"]
    keyboard = v.get("kbdinteractiveauthentication", v.get("challengeresponseauthentication", "yes"))
    passwords = v.get("passwordauthentication", "yes") != "no" or keyboard != "no" and v.get("usepam") == "yes"
    root = v.get("permitrootlogin", "prohibit-password")
    return passwords, root == "yes", int(v.get("port", "22")) if v.get("port", "22").isdigit() else 22


def _ssh_checks(ssh):
    if not ssh["installed"]:
        return [_check("ssh", "ok", state="none")]
    if not ssh["read"]:
        return [_check("ssh", "unknown", state="unread")]
    passwords, root_password, port = ssh_settings(ssh)
    return [_check("ssh_passwords", "warning" if passwords else "ok", port=port),
            _check("ssh_root", "warning" if root_password else "ok")]


# ---------- ports and firewall ----------

def _exposed(sockets, ssh):
    """Services that wait for connections from any network, other than SSH."""
    ssh_port = ssh_settings(ssh)[2] if ssh["read"] else 22
    found = {}
    for s in sockets:
        if s["state"] != "listening" or s["protocol"] != "tcp" or listening.reach(s["ip"]) != "anywhere":
            continue
        if s["port"] == ssh_port or listening.verdict("tcp", s["port"], s["program"]) == "blocked":
            continue
        found.setdefault(s["port"], s["program"]["name"] if s["program"] else "")
    risky = sorted(p for p in found if p in RISKY)
    level = "warning" if risky else "ok"
    return _check("exposed", level, ports=sorted(found), names=found, risky=risky)


def _firewall(root):
    wall = listening.linux_firewall(root)
    if wall["kind"] and wall["on"]:
        return _check("firewall", "ok", state="on", kind=wall["kind"])
    if wall["kind"] and wall["on"] is False:
        return _check("firewall", "warning", state="off", kind=wall["kind"])
    if wall["kind"]:
        return _check("firewall", "unknown", state="unknown", kind=wall["kind"])
    return _check("firewall", "warning", state="none", kind="")


# ---------- updates ----------

def _updates(root):
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE or _cache["updates"] is None:
            _cache["updates"] = _read_updates(root)
            _cache["at"] = time.monotonic()
        found = _cache["updates"]
    return [found, _automatic(root)]


def _read_updates(root):
    if shutil.which("apt-get"):
        answer = _run("apt-get", "-s", "-o", "Debug::NoLocking=1", "dist-upgrade", timeout=60)
        if not answer or answer[0]:
            return _check("updates", "unknown", tool="apt")
        total, security = read_apt(answer[1])
        stamp = next((p for p in ("var/lib/apt/periodic/update-success-stamp", "var/lib/apt/lists/partial",
                                  "var/cache/apt/pkgcache.bin") if (root / p).exists()), None)
        days = int((time.time() - (root / stamp).stat().st_mtime) // 86400) if stamp else None
        return _updates_check("apt", total, security, days)
    if shutil.which("dnf"):
        # -C: only what is already downloaded. It never goes to the internet.
        answer = _run("dnf", "-C", "-q", "--assumeno", "check-update", timeout=60)
        if not answer or answer[0] not in (0, 100):
            return _check("updates", "unknown", tool="dnf")
        total = len([line for line in answer[1].splitlines() if re.match(r"^\S+\.\S+\s+\S+\s+\S+\s*$", line)])
        found = _run("dnf", "-C", "-q", "updateinfo", "list", "--security", timeout=60)
        security = len({line.split()[-1] for line in found[1].splitlines() if line.strip()}) if found and \
            not found[0] else None
        return _updates_check("dnf", total, security, None)
    return _check("updates", "unknown", tool="")


def read_apt(text):
    """(updates, security updates) from 'apt-get -s' lines such as
    'Inst openssl [3.0.2-0ubuntu1.15] (3.0.2-0ubuntu1.18 Ubuntu:22.04/jammy-security [amd64])'."""
    # "Inst name [old] (new...)": packages already installed. Without [old], it is a new one they bring along.
    lines = [line for line in text.splitlines() if re.match(r"Inst \S+ \[", line)]
    return len(lines), sum("-security" in line or "Debian-Security" in line for line in lines)


def _updates_check(tool, total, security, days):
    level = "critical" if security else "warning" if total else "ok"
    if not total and days is not None and days > 7:
        level = "unknown"  # nothing pending, but the list is old
    return _check("updates", level, tool=tool, total=total, security=security, days=days)


def _automatic(root):
    if (root / "usr/bin/unattended-upgrade").exists():
        settings = "".join(_text(p) for p in sorted((root / "etc/apt/apt.conf.d").glob("*")))
        on = re.search(r'APT::Periodic::Unattended-Upgrade\s+"?([1-9])', settings)
        return _check("automatic", "ok" if on else "warning", tool="apt", state="on" if on else "off")
    if list(root.glob("etc/systemd/system/*.wants/dnf*-automatic*.timer")):
        return _check("automatic", "ok", tool="dnf", state="on")
    if shutil.which("apt-get"):
        return _check("automatic", "warning", tool="apt", state="missing")
    if shutil.which("dnf"):
        return _check("automatic", "warning", tool="dnf", state="missing")
    return _check("automatic", "unknown", tool="", state="unknown")


def _text(path):
    try:
        return path.read_text("utf-8", "replace") if path.is_file() else ""
    except OSError:
        return ""


def _reboot(root):
    for folder in ("run", "var/run"):
        if (root / folder / "reboot-required").exists():
            packages = _text(root / folder / "reboot-required.pkgs").split()
            return _check("reboot", "warning", packages=sorted(set(packages))[:6])
    if (root / "var/lib/dpkg").exists():
        return _check("reboot", "ok", packages=[])
    # Other systems don't leave that note: a kernel newer than the running one means a restart is pending.
    try:
        modules = sorted((root / "lib/modules").iterdir(), key=lambda p: p.stat().st_mtime)
    except OSError:
        return _check("reboot", "unknown", packages=[])
    if modules and modules[-1].name != os.uname().release:
        return _check("reboot", "warning", packages=["kernel"])
    return _check("reboot", "ok", packages=[])


def _disks():
    found = []
    for d in disks():
        free = d["free"] * 100 / d["total"]
        level = "critical" if free < 5 else "warning" if free < 10 else "ok"
        try:
            stat = os.statvfs(d["name"])
            files = stat.f_favail * 100 / stat.f_files if stat.f_files else 100
        except OSError:
            files = 100
        if files < 10 and level == "ok":
            level = "warning"
        found.append(_check("disk", level, name=d["name"], free=d["free"], total=d["total"], percent=free,
                            files=files))
    return found


def _failed_units():
    answer = _run("systemctl", "list-units", "--state=failed", "--plain", "--no-legend", "--no-pager", timeout=15)
    if not answer or answer[0]:
        return _check("units", "unknown", units=[])
    units = [line.split()[0] for line in answer[1].splitlines() if line.strip()]
    return _check("units", "warning" if units else "ok", units=units)


def _guard(ssh, exposed):
    names = {p.info["name"] for p in psutil.process_iter(["name"])}
    running = [g for g in GUARDS if g in names]
    passwords = ssh["read"] and ssh_settings(ssh)[0]
    if running:
        return _check("guard", "ok", state="on", name=running[0].replace("-server", ""))
    if passwords or exposed["values"]["ports"] and ssh["installed"]:
        return _check("guard", "warning" if passwords else "ok", state="off", name="")
    return _check("guard", "ok", state="quiet", name="")


def _clock():
    answer = _run("timedatectl", "show", "-p", "NTPSynchronized", "--value", timeout=10)
    if answer and not answer[0] and answer[1].strip() in ("yes", "no"):
        return _check("clock", "ok" if answer[1].strip() == "yes" else "warning")
    names = {p.info["name"] for p in psutil.process_iter(["name"])}
    if names & {"chronyd", "ntpd", "systemd-timesyncd", "systemd-timesyn"}:
        return _check("clock", "ok")
    return _check("clock", "unknown")


# ---------- in words ----------

def tell(data, lang):
    if data["system"] != "linux":
        return {"system": data["system"], "headline": t(lang, "server.windows.headline"),
                "summary": t(lang, "server.windows.summary"), "checks": [],
                "list": [t(lang, "server.windows.check." + k) for k in ("ssh", "ports", "firewall", "updates",
                                                                        "disks", "services")],
                "notes": [t(lang, "server.windows.run")]}
    checks = [_tell_check(c, lang) for c in data["checks"]]
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    bad = sum(c["level"] in ("critical", "warning") for c in checks)
    unknown = sum(c["level"] == "unknown" for c in checks)
    if bad:
        headline = t(lang, "server.headline.one" if bad == 1 else "server.headline.many", n=bad)
    else:
        headline = t(lang, "server.headline.ok")
    notes = [t(lang, "server.unknown", n=unknown)] if unknown else []
    if not data["admin"]:
        notes.append(t(lang, "server.no_admin"))
    return {"system": "linux", "headline": headline, "summary": t(lang, "server.summary"), "checks": checks,
            "list": [], "notes": notes}


def _tell_check(c, lang):
    v, key = dict(c["values"]), c["id"]
    if key in ("ssh", "firewall", "automatic", "guard"):
        key += "." + v["state"]
    elif key == "updates":
        key += ".unknown" if c["level"] == "unknown" and v.get("total") is None else ".old" if c["level"] == "unknown" \
            else ".security" if v["security"] else ".some" if v["total"] else ".none"
        v["security"] = v.get("security") or 0
    elif key in ("disk",):
        key += "." + c["level"]
        v.update(free=size(v["free"], lang), total=size(v["total"], lang), percent=percent(v["percent"], lang),
                 files=percent(v["files"], lang))
    elif key in ("reboot", "units", "clock", "exposed", "ssh_passwords", "ssh_root"):
        key += "." + c["level"]
    if c["id"] == "units":
        v["units"] = ", ".join(v["units"][:5]) + ("…" if len(v["units"]) > 5 else "")
        v["n"] = len(c["values"]["units"])
    if c["id"] == "reboot":
        v["packages"] = ", ".join(v["packages"])
    if c["id"] == "exposed":
        v["list"] = ", ".join(f"{p} ({v['names'][p]})" if v["names"][p] else str(p) for p in v["ports"])
        v["first"] = v["risky"][0] if v["risky"] else ""
        v["risky"] = ", ".join(map(str, v["risky"]))
        if not v["ports"]:
            key = "exposed.none"
    v["tool"] = v.get("tool") or ""
    v.pop("names", None)
    fix_key = f"server.{key}.fix" + ("_" + v["tool"] if v["tool"] and c["id"] in ("updates", "automatic") else "")
    return {"id": c["id"], "level": c["level"], "title": t(lang, f"server.{key}", **v),
            "detail": t(lang, f"server.{key}.detail", **v),
            "fix": t(lang, fix_key, **v) if fix_key in texts(lang) else ""}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for line in told["list"]:
        paragraph("- " + line, 2)
    for c in told["checks"]:
        if c["level"] == "ok" and not everything:
            continue
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {bold(c['title'])}")
        paragraph(c["detail"], 4)
        for line in c["fix"].splitlines():
            paragraph(line if line.endswith(":") else "> " + line, 4)
    oks = [c["title"] for c in told["checks"] if c["level"] == "ok"]
    if oks and not everything:
        print()
        paragraph(t(lang, "server.fine") + " " + "; ".join(oks) + ".")
    for note in told["notes"]:
        print()
        paragraph(note)
