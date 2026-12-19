"""Are you protected? Antivirus, firewall, updates, disk encryption, backups and a few switches, as a traffic light.
It only reads settings; it never changes them."""
import datetime
import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import psutil

from . import _security as sec
from .console import bold, mark, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
CACHE = 300          # seconds: these settings change rarely, and reading some of them takes a few seconds
LEVELS = ("critical", "warning", "unknown", "ok")
LATE, OLD = 45, 90   # days without a Windows update: Windows publishes them every month
STALE = 7            # days: an antivirus that hasn't learned new threats in a week is out of date
# Programs whose only job is backups, by the process that keeps running. Sync folders only count as "maybe".
BACKUP_PROGRAMS = {"bzserv.exe": "Backblaze", "veeam.endpoint.service.exe": "Veeam Agent",
                   "reflectservice.exe": "Macrium Reflect", "trueimagehomeservice.exe": "Acronis True Image",
                   "crashplanservice.exe": "CrashPlan", "deja-dup-monitor": "Déjà Dup", "deja-dup": "Déjà Dup",
                   "pika-backup-monitor": "Pika Backup", "vorta": "Vorta", "backintime": "Back In Time",
                   "kopia": "Kopia", "kopiaui.exe": "Kopia", "duplicati.server.exe": "Duplicati",
                   "duplicati.gui.trayicon.exe": "Duplicati"}
SYNC_PROGRAMS = {"googledrivefs.exe": "Google Drive", "dropbox.exe": "Dropbox", "dropbox": "Dropbox",
                 "icloudservices.exe": "iCloud", "insync": "Insync", "nextcloud": "Nextcloud",
                 "nextcloud.exe": "Nextcloud"}

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows() if WINDOWS else _linux()
            _cache["at"] = time.monotonic()
        return dict(_cache["data"])


def _laptop():
    try:
        return psutil.sensors_battery() is not None
    except (RuntimeError, OSError, psutil.Error):
        return False


def _running():
    names = set()
    for p in psutil.process_iter(["name"]):
        names.add((p.info["name"] or "").lower())
    return names


def _backups(running):
    found = sorted({BACKUP_PROGRAMS[n] for n in running if n in BACKUP_PROGRAMS})
    sync = sorted({SYNC_PROGRAMS[n] for n in running if n in SYNC_PROGRAMS})
    return {"onedrive": [], "file_history": False, "windows7": False, "timeshift": False, "deja_dup": False,
            "programs": found, "sync": sync}


# ---------- Windows ----------

SCRIPT = r"""
$r = @{}
try {
  $r.antivirus = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction Stop |
    ForEach-Object { @{ name = $_.displayName; state = [int64]$_.productState } })
  $r.firewalls = @(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct |
    ForEach-Object { @{ name = $_.displayName; state = [int64]$_.productState } })
} catch { $r.antivirus = $null }
$mp = Get-MpComputerStatus
if ($mp) { $r.defender = @{ realtime = $mp.RealTimeProtectionEnabled; running = $mp.AMServiceEnabled;
  age = $mp.AntivirusSignatureAge; mode = "$($mp.AMRunningMode)" } }
$r.networks = @(Get-NetConnectionProfile | ForEach-Object { [int]$_.NetworkCategory })
$r.bitlocker = (New-Object -ComObject Shell.Application).NameSpace($env:SystemDrive + '\').Self.ExtendedProperty(
  'System.Volume.BitLockerProtection')
$days = @(Get-CimInstance Win32_QuickFixEngineering | ForEach-Object { $_.InstalledOn } | Where-Object { $_ -is [datetime] })
if ($days) { $r.updated = (($days | Measure-Object -Maximum).Maximum).ToString('yyyy-MM-dd') }
ConvertTo-Json -InputObject $r -Depth 4 -Compress
"""


def _windows():
    found = sec.powershell(SCRIPT) or {}
    data = {"system": "windows", "laptop": _laptop(), "drive": os.environ.get("SystemDrive", "C:")}
    data["antivirus"] = None if found.get("antivirus") is None else [
        {"name": a.get("name") or "?", "on": _product_on(a.get("state")), "current": _product_current(a.get("state"))}
        for a in sec.as_list(found["antivirus"])]
    defender = found.get("defender")
    data["defender"] = {k: defender.get(k) for k in ("realtime", "running", "age", "mode")} if isinstance(
        defender, dict) else None
    data["firewall"] = _firewall([f.get("name") or "?" for f in sec.as_list(found.get("firewalls"))
                                  if _product_on(f.get("state"))],
                                 sorted({sec.NETWORK_CATEGORIES.get(c, "public")
                                         for c in sec.as_list(found.get("networks")) if isinstance(c, int)}))
    data["updates"] = _updates(found.get("updated"))
    state = found.get("bitlocker")
    data["encryption"] = state if isinstance(state, int) else None
    data["backups"] = _windows_backups()
    data["smartscreen"] = _smartscreen()
    policy = sec.values("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System")
    data["uac"] = {"lua": policy.get("EnableLUA", 1), "consent": policy.get("ConsentPromptBehaviorAdmin", 5),
                   "secure": policy.get("PromptOnSecureDesktop", 1)}
    data["smb1"] = _smb1()
    return data


def _product_on(state):
    """Security Center's productState: the second byte says whether it is running (0x10) or not."""
    return bool(state >> 12 & 1) if isinstance(state, int) else None


def _product_current(state):
    """The last byte says whether its list of threats is up to date (0x00) or not (0x10)."""
    return not state & 0x10 if isinstance(state, int) else None


PROFILES = {"domain": "DomainProfile", "private": "StandardProfile", "public": "PublicProfile"}
POLICIES = {"domain": "DomainProfile", "private": "PrivateProfile", "public": "PublicProfile"}


def _firewall(others, networks):
    """Each kind of network: is Windows' firewall on there? A rule set by an organisation wins over the setting."""
    try:
        running = psutil.win_service_get("mpssvc").status() == "running"
    except (psutil.Error, OSError):
        running = None
    profiles = {}
    for kind in PROFILES:
        policy = sec.values("SOFTWARE\\Policies\\Microsoft\\WindowsFirewall\\" + POLICIES[kind]).get("EnableFirewall")
        setting = sec.values("SYSTEM\\CurrentControlSet\\Services\\SharedAccess\\Parameters\\FirewallPolicy\\"
                             + PROFILES[kind]).get("EnableFirewall")
        value = policy if policy is not None else setting
        profiles[kind] = None if value is None else bool(value) and running is not False
    return {"profiles": profiles, "others": others, "networks": networks}


def _updates(updated):
    days = None
    if updated:
        try:
            days = max((datetime.date.today() - datetime.date.fromisoformat(updated)).days, 0)
        except ValueError:
            pass
    service = sec.values("SYSTEM\\CurrentControlSet\\Services\\wuauserv").get("Start")
    policy = sec.values("SOFTWARE\\Policies\\Microsoft\\Windows\\WindowsUpdate\\AU").get("NoAutoUpdate")
    restart = any(sec.exists(p) for p in (
        "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsUpdate\\Auto Update\\RebootRequired",
        "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Component Based Servicing\\RebootPending"))
    ux = sec.values("SOFTWARE\\Microsoft\\WindowsUpdate\\UX\\Settings")
    paused = None
    for name in ("PauseUpdatesExpiryTime", "PauseQualityUpdatesEndTime"):
        value = ux.get(name)
        if isinstance(value, str) and re.match(r"\d{4}-\d\d-\d\d", value) and value[:10] > datetime.date.today().isoformat():
            paused = max(paused or "", value[:10])
    return {"days": days, "off": service == 4 or policy == 1, "restart": restart, "paused": paused}


def _windows_backups():
    import winreg
    found = _backups(_running())
    user = winreg.HKEY_CURRENT_USER
    clouds = [os.path.normcase(v.get("UserFolder")) for a in sec.subkeys("Software\\Microsoft\\OneDrive\\Accounts", user)
              for v in [sec.values("Software\\Microsoft\\OneDrive\\Accounts\\" + a, user)] if v.get("UserFolder")]
    folders = sec.values("Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders", user)
    for key, name in (("Desktop", "desktop"), ("Personal", "documents"), ("My Pictures", "pictures")):
        path = os.path.normcase(os.path.expandvars(folders.get(key) or ""))
        if path and any(path.startswith(c + os.sep) for c in clouds):
            found["onedrive"].append(name)
    configuration = os.path.expandvars("%LOCALAPPDATA%\\Microsoft\\Windows\\FileHistory\\Configuration\\Config1.xml")
    found["file_history"] = os.path.isfile(configuration)
    found["windows7"] = bool(set(sec.subkeys("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\WindowsBackup"))
                             & {"ScheduleParams", "ValidConfig"})
    return found


def _smartscreen():
    """'on', 'off', or None. Without any setting, Windows 10 and 11 have it on."""
    policy = sec.values("SOFTWARE\\Policies\\Microsoft\\Windows\\System").get("EnableSmartScreen")
    if policy is not None:
        return "on" if policy else "off"
    value = sec.values("SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer").get("SmartScreenEnabled")
    return "off" if isinstance(value, str) and value.lower() == "off" else "on"


def _smb1():
    """Since 2017 Windows doesn't install SMB1, and then its drivers (mrxsmb10 to use it, srv to offer it) are gone."""
    services = "SYSTEM\\CurrentControlSet\\Services\\"
    client = sec.values(services + "mrxsmb10").get("Start")
    server = sec.values(services + "srv").get("Start")
    offered = sec.values(services + "LanmanServer\\Parameters").get("SMB1")
    return {"client": client is not None and client != 4,
            "server": server is not None and server != 4 and offered != 0}


# ---------- Linux ----------

def _linux():
    return {"system": "linux", "laptop": _laptop(), "firewall": _linux_firewall(), "updates": _linux_updates(),
            "encryption": _linux_encryption(), "backups": _linux_backups(), "sudo": _sudo()}


def _systemd_enabled(unit):
    return any(glob.glob(f"/etc/systemd/system/*.wants/{unit}"))


def _linux_firewall():
    running = _running()
    ufw = sec.read("/etc/ufw/ufw.conf")
    if ufw is not None:
        on = re.search(r"^\s*ENABLED\s*=\s*yes", ufw, re.M | re.I) is not None
        return {"tool": "ufw", "on": on}
    if "firewalld" in running or _systemd_enabled("firewalld.service"):
        return {"tool": "firewalld", "on": "firewalld" in running}
    if shutil.which("firewalld") or os.path.isdir("/etc/firewalld"):
        return {"tool": "firewalld", "on": False}
    if _systemd_enabled("nftables.service") or _systemd_enabled("iptables.service"):
        return {"tool": "nftables", "on": None}
    return {"tool": None, "on": None}


def _linux_updates():
    auto = None
    if os.path.isfile("/usr/bin/unattended-upgrade"):
        auto = False
        for file in sorted(glob.glob("/etc/apt/apt.conf.d/*")):
            for value in re.findall(r'APT::Periodic::Unattended-Upgrade\s+"(\d+)"', sec.read(file) or ""):
                auto = value != "0"
    elif glob.glob("/usr/lib/systemd/system/dnf*-automatic*.timer") or glob.glob("/etc/systemd/system/dnf*-automatic*"):
        auto = any(_systemd_enabled(os.path.basename(f))
                   for f in glob.glob("/usr/lib/systemd/system/dnf*-automatic*.timer"))
    changed = [os.path.getmtime(f) for f in ("/var/log/dpkg.log", "/var/lib/dnf/history.sqlite",
                                             "/var/log/pacman.log", "/var/lib/rpm/rpmdb.sqlite") if os.path.exists(f)]
    days = int((time.time() - max(changed)) // 86400) if changed else None
    pending = security = None
    check = "/usr/lib/update-notifier/apt-check"
    if os.path.isfile(check):
        try:
            done = subprocess.run([check], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
            m = re.match(r"(\d+);(\d+)", done.stderr.decode("ascii", "replace").strip())
            if m:
                pending, security = int(m.group(1)), int(m.group(2))
        except (OSError, subprocess.SubprocessError):
            pass
    return {"auto": auto, "days": days, "pending": pending, "security": security,
            "restart": os.path.exists("/var/run/reboot-required")}


def _linux_encryption():
    """'disk' if the system lives on a LUKS volume, 'home' if only the home folder is encrypted, 'none', or None."""
    root = next((p.device for p in psutil.disk_partitions(all=False) if p.mountpoint == "/"), None)
    if not root or not root.startswith("/dev/"):
        return None
    name = os.path.basename(os.path.realpath(root))
    if not os.path.exists(f"/sys/class/block/{name}"):
        return None
    if _crypted(name):
        return "disk"
    return "home" if os.path.isdir("/home/.ecryptfs") else "none"


def _crypted(name, root="/sys/class/block", depth=0):
    """Follows the chain of volumes under it: LVM on top of LUKS is common."""
    if (sec.read(f"{root}/{name}/dm/uuid") or "").startswith("CRYPT-"):
        return True
    slaves = f"{root}/{name}/slaves"
    return depth < 6 and os.path.isdir(slaves) and any(_crypted(s, root, depth + 1) for s in os.listdir(slaves))


def _linux_backups():
    found = _backups(_running())
    for path in ("/etc/timeshift/timeshift.json", "/etc/timeshift.json"):
        text = sec.read(path)
        if text and re.search(r'"schedule_(monthly|weekly|daily|hourly|boot)"\s*:\s*"true"', text):
            found["timeshift"] = True
    gsettings = shutil.which("gsettings")
    if gsettings:
        try:
            done = subprocess.run([gsettings, "get", "org.gnome.DejaDup", "periodic"], capture_output=True, timeout=5,
                                  stdin=subprocess.DEVNULL)
            found["deja_dup"] = done.stdout.strip() == b"true"
        except (OSError, subprocess.SubprocessError):
            pass
    return found


_sudo_seen = {}


def _sudo():
    """Can this account become administrator, and does sudo ask for its password? Asked once per run: the system
    writes each try in its log."""
    if "answer" not in _sudo_seen:
        _sudo_seen["answer"] = _ask_sudo()
    return dict(_sudo_seen["answer"])


def _ask_sudo():
    """-k ignores a recent password."""
    if os.geteuid() == 0:
        return {"member": True, "password": None, "root": True}
    me = os.getuid()
    import pwd
    try:
        name, primary = pwd.getpwuid(me).pw_name, pwd.getpwuid(me).pw_gid
    except KeyError:
        return {"member": None, "password": None, "root": False}
    member = any(name in members or gid == primary for group, (gid, members) in sec.groups().items()
                 if group in sec.ADMIN_GROUPS)
    password = None
    program = shutil.which("sudo")
    if member and program:
        try:
            # -n: never ask; -k: forget the password typed a moment ago. "true" does nothing.
            done = subprocess.run([program, "-k", "-n", "true"], capture_output=True, timeout=10,
                                  stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
            password = done.returncode != 0
        except (OSError, subprocess.SubprocessError):
            pass
    return {"member": member, "password": password, "root": False}


# ---------- in words ----------

def tell(data, lang):
    rows = [row(data, lang) for row in (WINDOWS_ROWS if data["system"] == "windows" else LINUX_ROWS)]
    rows.sort(key=lambda r: LEVELS.index(r["level"]))
    worst = rows[0]["level"] if rows else "unknown"
    if worst in ("critical", "warning"):
        headline = rows[0]["title"]
    elif worst == "unknown":
        headline = t(lang, "protection.headline_partial")
    else:
        headline = t(lang, "protection.headline_ok")
    problems = sum(r["level"] in ("critical", "warning") for r in rows)
    summary = t(lang, "protection.summary_none") if not problems else t(
        lang, "protection.summary_one" if problems == 1 else "protection.summary", n=problems)
    return {"level": worst, "headline": headline, "summary": summary, "rows": rows,
            "notes": [t(lang, "protection.note_" + data["system"])]}


def _row(lang, id, level, key, link=None, **values):
    base = f"protection.{id}.{key}"
    row = {"id": id, "level": level, "title": t(lang, base, **values),
           "detail": t(lang, base + ".detail", **values).strip()}
    if base + ".tip" in _texts(lang):
        row["tip"] = t(lang, base + ".tip", **values)
    if link:
        row["link"] = link
    return row


def _texts(lang):
    from .texts import texts
    return texts(lang)


def _list(items, lang):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    text = t(lang, "protection.and", first=", ".join(items[:-1]), last=items[-1])
    if lang == "es" and re.match(r"h?[ií](?!e)", items[-1], re.I):
        text = text[::-1].replace(" y ", " e ", 1)[::-1]  # "documentos e imágenes"
    return text


def _when(days, lang):
    return t(lang, "protection.today" if days == 0 else "protection.yesterday" if days == 1 else "protection.days_ago",
             n=days)


def _antivirus(data, lang):
    products, defender = data["antivirus"], data["defender"]
    if products is None and not defender:
        return _row(lang, "antivirus", "unknown", "unknown")
    products = list(products or [])
    if not products and defender and defender.get("running"):
        products = [{"name": "Microsoft Defender", "on": bool(defender.get("realtime")), "current": None}]
    if defender and defender.get("realtime") is False:
        for p in products:
            if "defender" in p["name"].lower():
                p["on"] = False  # Security Center can take a while to notice
    if not products:
        return _row(lang, "antivirus", "critical", "none")
    on = [p for p in products if p["on"]]
    if not on:
        return _row(lang, "antivirus", "critical", "off", name=_list((p["name"] for p in products), lang))
    names = _list((p["name"] for p in on), lang)
    defender_only = all("defender" in p["name"].lower() for p in on)
    age = defender.get("age") if defender and defender_only else None
    if any(p["current"] is False for p in on) or isinstance(age, int) and STALE <= age < 60000:
        return _row(lang, "antivirus", "warning", "outdated", name=names)
    return _row(lang, "antivirus", "ok", "on", name=names)


def _firewall_row(data, lang):
    f = data["firewall"]
    profiles, networks = f["profiles"], f["networks"]
    off = [k for k in ("public", "private", "domain") if profiles.get(k) is False]
    now = t(lang, "protection.firewall.now" if len(networks) == 1 else "protection.firewall.now_many", kind=_list((t(lang, "protection.network." + n) for n in networks), lang)) \
        if networks else ""
    if f["others"] and off:
        return _row(lang, "firewall", "ok", "other", name=_list(f["others"], lang), now=now)
    if all(v is None for v in profiles.values()):
        return _row(lang, "firewall", "unknown", "unknown", now=now)
    kinds = _list((t(lang, "protection.network." + k) for k in off), lang)
    if any(k in networks or k == "public" for k in off):
        return _row(lang, "firewall", "critical", "off", kinds=kinds, now=now)
    if off:
        return _row(lang, "firewall", "warning", "off_some", kinds=kinds, now=now)
    return _row(lang, "firewall", "ok", "on", now=now)


def _updates_row(data, lang):
    u = data["updates"]
    days = u["days"]
    when = _when(days, lang) if days is not None else ""
    if u["off"]:
        return _row(lang, "updates", "critical", "off")
    if days is not None and days >= OLD:
        return _row(lang, "updates", "critical", "old", n=days)
    if u["restart"]:
        return _row(lang, "updates", "warning", "restart")
    if days is not None and days >= LATE:
        return _row(lang, "updates", "warning", "late", n=days)
    if u["paused"]:
        return _row(lang, "updates", "warning", "paused", date=u["paused"])
    if days is None:
        return _row(lang, "updates", "unknown", "unknown")
    return _row(lang, "updates", "ok", "ok", when=when)


BITLOCKER = {1: ("ok", "on"), 6: ("ok", "on"), 3: ("ok", "encrypting"), 2: ("warning", "off"), 0: ("warning", "off"),
             4: ("warning", "decrypting"), 5: ("warning", "suspended"), 8: ("warning", "waiting")}


def _encryption(data, lang):
    state = data["encryption"]
    drive = data.get("drive", "C:")
    if data["system"] == "linux":
        level, key = {"disk": ("ok", "on_linux"), "home": ("ok", "home"), "none": ("warning", "off")}.get(
            state, ("unknown", "unknown_linux"))
    else:
        level, key = BITLOCKER.get(state, ("unknown", "unknown"))
    if key == "off":
        key = "off" if data["laptop"] else "off_desktop"
        if data["system"] == "linux":
            key += "_linux"
    return _row(lang, "encryption", level, key, drive=drive)


def _backups_row(data, lang):
    b = data["backups"]
    said = []
    if b["onedrive"]:
        said.append(("onedrive", {"folders": _list((t(lang, "protection.folder." + f) for f in b["onedrive"]), lang)}))
    for key in ("file_history", "windows7", "timeshift", "deja_dup"):
        if b.get(key):
            said.append((key, {}))
    if b["programs"]:
        said.append(("program", {"name": _list(b["programs"], lang)}))
    if said:
        key, values = said[0]
        row = _row(lang, "backups", "ok", key, **values)
        others = [t(lang, "protection.backup_name." + k, **v) for k, v in said[1:]]
        if others:
            row["detail"] += " " + t(lang, "protection.backups.also", what=_list(others, lang))
        return row
    if b["sync"]:
        return _row(lang, "backups", "unknown", "sync", name=_list(b["sync"], lang))
    return _row(lang, "backups", "warning", "none" if data["system"] == "windows" else "none_linux")


def _smartscreen_row(data, lang):
    return _row(lang, "smartscreen", "ok" if data["smartscreen"] == "on" else "warning", data["smartscreen"])


def _uac(data, lang):
    u = data["uac"]
    if not u["lua"]:
        return _row(lang, "uac", "critical", "off", link="accounts")
    if u["consent"] == 0:
        return _row(lang, "uac", "warning", "never", link="accounts")
    if not u["secure"] and u["consent"] == 5:
        return _row(lang, "uac", "warning", "no_dim", link="accounts")
    return _row(lang, "uac", "ok", "on", link="accounts")


def _smb1_row(data, lang):
    on = data["smb1"]["client"] or data["smb1"]["server"]
    return _row(lang, "smb1", "warning" if on else "ok", "on" if on else "off", link="shared")


def _linux_firewall_row(data, lang):
    f = data["firewall"]
    if f["tool"] is None:
        return _row(lang, "firewall", "warning", "none_linux")
    if f["on"] is None:
        return _row(lang, "firewall", "unknown", "rules_linux", tool=f["tool"])
    key = "on_linux" if f["on"] else "off_" + f["tool"]
    return _row(lang, "firewall", "ok" if f["on"] else "warning", key, tool=f["tool"])


def _linux_updates_row(data, lang):
    u = data["updates"]
    when = _when(u["days"], lang) if u["days"] is not None else t(lang, "protection.unknown_when")
    if u["security"]:
        return _row(lang, "updates", "warning", "security_linux", n=u["security"], when=when)
    if u["restart"]:
        return _row(lang, "updates", "warning", "restart_linux", when=when)
    if u["days"] is not None and u["days"] >= OLD:
        return _row(lang, "updates", "warning", "old_linux", n=u["days"], when=when)
    if u["auto"]:
        return _row(lang, "updates", "ok", "auto_linux", when=when)
    if u["auto"] is False:
        return _row(lang, "updates", "warning", "manual_linux", when=when)
    return _row(lang, "updates", "unknown", "unknown_linux", when=when)


def _sudo_row(data, lang):
    s = data["sudo"]
    if s["root"]:
        return _row(lang, "sudo", "unknown", "root")
    if s["member"] is False:
        return _row(lang, "sudo", "ok", "not_member")
    if s["password"] is True:
        return _row(lang, "sudo", "ok", "password")
    if s["password"] is False:
        return _row(lang, "sudo", "warning", "no_password")
    return _row(lang, "sudo", "unknown", "unknown")


WINDOWS_ROWS = (_antivirus, _firewall_row, _updates_row, _encryption, _backups_row, _smartscreen_row, _uac, _smb1_row)
LINUX_ROWS = (_linux_firewall_row, _linux_updates_row, _encryption, _backups_row, _sudo_row)


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    print(told["summary"])
    for row in told["rows"]:
        print()
        print(f"{mark(row['level']) if row['level'] != 'unknown' else ' ?'}  {bold(row['title'])}")
        paragraph(row["detail"], 4)
        if row.get("tip") and (everything or row["level"] != "ok"):
            paragraph(row["tip"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
