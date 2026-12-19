"""Is this Windows activated? Edition, kind of license, the last five characters of the key and the KMS server it
asks, from Windows' own licensing service. It never reads the whole key and opens no window."""
import functools
import ipaddress
import json
import os
import pathlib
import sys
import threading
import time

from . import _security as sec
from .console import bold, mark, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
DATA = pathlib.Path(__file__).parent / "data" / "activation.json"
CACHE = 600            # seconds: the license changes rarely, and asking for it takes a second or two
LEVELS = ("critical", "warning", "unknown", "ok")
WINDOWS_APP = "55c92734-d682-4d71-983e-d6ec3f16059f"
OFFICE_APP = "0ff1ce15-a989-479d-af46-f275c6370663"
KMS_LONGEST = 180 * 24 * 60   # minutes: a real KMS server activates for 180 days at most, then renews
STATES = {0: "unlicensed", 1: "licensed", 2: "grace", 3: "hardware", 4: "genuine", 5: "notification", 6: "grace"}
EDITIONS = {"Core": "Home", "CoreN": "Home N", "CoreSingleLanguage": "Home Single Language",
            "CoreCountrySpecific": "Home China", "Professional": "Pro", "ProfessionalN": "Pro N",
            "ProfessionalWorkstation": "Pro for Workstations", "ProfessionalEducation": "Pro Education",
            "Education": "Education", "EducationN": "Education N", "Enterprise": "Enterprise",
            "EnterpriseN": "Enterprise N", "EnterpriseS": "Enterprise LTSC", "IoTEnterprise": "IoT Enterprise",
            "IoTEnterpriseS": "IoT Enterprise LTSC", "ServerRdsh": "Enterprise multi-session", "Cloud": "SE"}
LOCAL_SUFFIXES = (".local", ".lan", ".internal", ".intranet", ".corp", ".home.arpa", ".home")
# Only these properties are asked for. SoftwareLicensingService also holds the maker's whole key: never asked.
SCRIPT = r"""
$apps = '%s', '%s'
$p = @(Get-CimInstance -Query ('SELECT ApplicationID, Name, LicenseFamily, LicenseStatus, ProductKeyChannel, ' +
  'PartialProductKey, KeyManagementServiceMachine, DiscoveredKeyManagementServiceMachineName, GracePeriodRemaining, ' +
  'LicenseIsAddon FROM SoftwareLicensingProduct WHERE PartialProductKey IS NOT NULL') |
  Where-Object { $apps -contains $_.ApplicationID } | ForEach-Object { [pscustomobject]@{
    app = [string]$_.ApplicationID; name = [string]$_.Name; family = [string]$_.LicenseFamily
    status = [int]$_.LicenseStatus; channel = [string]$_.ProductKeyChannel; partial = [string]$_.PartialProductKey
    kms = [string]$_.KeyManagementServiceMachine; discovered = [string]$_.DiscoveredKeyManagementServiceMachineName
    grace = [int64]$_.GracePeriodRemaining; addon = [bool]$_.LicenseIsAddon } })
$s = Get-CimInstance -Query 'SELECT KeyManagementServiceMachine FROM SoftwareLicensingService'
$t = @()
try {
  $c = New-Object -ComObject Schedule.Service; $c.Connect()
  $t = @($c.GetFolder('\').GetTasks(1) | ForEach-Object { $_.Name })
} catch {}
@{ products = $p; kms = [string]$s.KeyManagementServiceMachine; tasks = $t } | ConvertTo-Json -Depth 3
""" % (WINDOWS_APP, OFFICE_APP)

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


@functools.lru_cache(None)
def signs():
    return json.loads(DATA.read_text("utf-8"))


def look(root="/"):
    if not WINDOWS:
        return _linux(pathlib.Path(root))
    with _lock:
        if _cache["data"] is None or time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _windows()
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))


# ---------- Windows ----------

def _value(path, name, root=None):
    """One value of a registry key, or None. Only the value asked for is read."""
    try:
        with winreg.OpenKey(root or winreg.HKEY_LOCAL_MACHINE, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _windows():
    found = sec.powershell(SCRIPT, timeout=60)
    current = "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion"
    build = str(_value(current, "CurrentBuildNumber") or "")
    edition = _value(current, "EditionID") or ""
    domain = (_value("SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters", "Domain") or "").strip().lower()
    computer = os.environ.get("COMPUTERNAME", "").lower()
    products = [p for p in sec.as_list((found or {}).get("products")) if isinstance(p, dict)]
    hosts = {}
    service = (found or {}).get("kms") or _value(current + "\\SoftwareProtectionPlatform", "KeyManagementServiceName")
    for host, used_by in [(service, "all")] + [(p.get("kms"), _app(p)) for p in products] + \
                         [(p.get("discovered"), "found") for p in products]:
        host = _host(host)
        if host and host not in hosts:
            hosts[host] = {"host": host, "for": used_by, "where": where(host, domain, computer)}
    return {"system": "windows", "read": found is not None, "build": int(build) if build.isdigit() else None,
            "edition": edition, "name": _value(current, "ProductName") or "", "domain": bool(domain),
            "products": [_product(p) for p in products], "kms": list(hosts.values()),
            "leftovers": leftovers(sec.as_list((found or {}).get("tasks")))}


def _app(product):
    return "office" if str(product.get("app", "")).lower() == OFFICE_APP else "windows"


def _product(p):
    return {"app": _app(p), "family": str(p.get("family") or ""), "status": p.get("status"),
            "channel": str(p.get("channel") or ""), "partial": str(p.get("partial") or "")[-5:],
            "grace": p.get("grace") or 0, "addon": bool(p.get("addon"))}


def _host(text):
    """'kms.example.com:1688' -> 'kms.example.com'. Empty if none."""
    host = str(text or "").strip().lower().rstrip(".")
    if host.count(":") == 1:
        host = host.split(":")[0]
    return host.strip("[]")


def where(host, domain="", computer=""):
    """Where a KMS server is: local (this computer: what activators do), known (a public activator), public (the
    internet), domain (the company network this computer belongs to), private (some local network) or unknown."""
    if host in ("localhost", computer) or host.endswith(".localhost"):
        return "local"
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address:
        if address.is_loopback or address.is_unspecified:
            return "local"
        return "private" if address.is_private or address.is_link_local else "public"
    if any(host == d or host.endswith("." + d) for d in signs()["kms_domains"]):
        return "known"
    if domain and ("." not in host or host.endswith("." + domain)):
        return "domain"
    if "." not in host or host.endswith(LOCAL_SUFFIXES):
        return "private"
    return "unknown"


def leftovers(tasks):
    """What unofficial activators are known to leave behind: scheduled tasks, folders, files, and a hook that makes
    Windows' licensing service load their code."""
    data, found = signs(), []
    names = {str(n).lower() for n in tasks}
    found += [{"kind": "task", "name": n} for n in data["tasks"] if n.lower() in names]
    for kind in ("folders", "files"):
        for path in data[kind]:
            full = os.path.expandvars(path)
            if "%" not in full and os.path.exists(full):
                found.append({"kind": kind[:-1], "name": full})
    for program in data["hooked"]:
        options = "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Image File Execution Options\\" + program
        if any(_value(options, v) for v in ("VerifierDlls", "Debugger")):
            found.append({"kind": "hook", "name": program})
    return found


# ---------- Linux: there is no activation ----------

def _os_release(root):
    values = {}
    for path in ("etc/os-release", "usr/lib/os-release"):
        try:
            text = (root / path).read_text("utf-8", "replace")
        except OSError:
            continue
        for line in text.splitlines():
            name, _, value = line.partition("=")
            if value:
                values[name.strip()] = value.strip().strip("\"'")
        break
    return values


def _linux(root):
    release = _os_release(root)
    ids = [release.get("ID", "")] + release.get("ID_LIKE", "").split()
    subscription, registered = None, None
    if release.get("ID") == "rhel":
        # Present once the computer is registered with Red Hat; whether the subscription is current needs sudo.
        subscription, registered = "rhel", (root / "etc/pki/consumer/cert.pem").exists()
    elif release.get("ID", "").startswith(("sles", "sled", "sle_")):
        subscription, registered = "suse", (root / "etc/zypp/credentials.d/SCCcredentials").exists()
    elif "ubuntu" in ids:
        subscription = "ubuntu"
    return {"system": "linux" if sys.platform.startswith("linux") else "other",
            "distro": release.get("PRETTY_NAME") or release.get("NAME") or "", "subscription": subscription,
            "registered": registered}


# ---------- in words ----------

def tell(data, lang):
    if data["system"] != "windows":
        return _tell_linux(data, lang)
    notes = [t(lang, "activation.note.key"), t(lang, "activation.note.tasks"), t(lang, "activation.note.check")]
    if not data["read"]:
        return {"level": "unknown", "headline": t(lang, "activation.headline.unread"), "rows": [], "notes": notes}
    name = _windows_name(data)
    rows, own = [], [p for p in data["products"] if p["app"] == "windows"]
    main = next((p for p in own if not p["addon"]), None)
    rows.append(_tell_windows(main, data, name, lang))
    for p in own:
        if p is not main and p["addon"]:
            rows[0]["facts"].append([t(lang, "activation.fact.addon"), p["family"] or "?"])
    rows += [_tell_kms(k, data["domain"], lang) for k in data["kms"]]
    if data["leftovers"]:
        rows.append(_tell_leftovers(data["leftovers"], lang))
    rows += [_tell_office(p, lang) for p in data["products"] if p["app"] == "office"]
    # A Microsoft 365 subscription can't be judged from here: it doesn't make the whole answer unknown.
    level = min((r["level"] for r in rows if not r.get("aside")), key=LEVELS.index)
    if level == "critical" and rows[0]["level"] != "critical":
        headline = t(lang, "activation.headline.activator", name=name)
    else:
        headline = rows[0]["title"]
    return {"level": level, "headline": headline, "rows": rows, "notes": notes}


def _windows_name(data):
    edition = data["edition"]
    if edition.startswith("Server") or edition.startswith("Azure"):
        return data["name"] or "Windows Server"
    version = "Windows 11" if (data["build"] or 0) >= 22000 else "Windows 10" if data["build"] else "Windows"
    return f"{version} {EDITIONS.get(edition, edition)}".strip()


def kind(product):
    """The kind of license, from the channel Windows reports, in a word."""
    channel = product["channel"].lower()
    if ":tb:" in channel or "subscription" in product["family"].lower():
        return "timed"
    if channel == "retail":
        return "digital" if product["partial"] in signs()["generic_keys"] else "retail"
    if channel.startswith("oem:dm"):
        return "oem_firmware"
    if channel.startswith("oem"):
        return "oem"
    if channel == "volume:gvlk":
        return "kms38" if product["status"] == 1 and product["grace"] > KMS_LONGEST else "kms"
    if channel == "volume:mak":
        return "mak"
    if channel == "volume:csvlk":
        return "kms_host"
    return "other"


def _tell_windows(p, data, name, lang):
    if not p:
        return {"level": "unknown", "title": t(lang, "activation.windows.none", name=name),
                "detail": t(lang, "activation.windows.none.detail"), "tip": "", "facts": []}
    state = STATES.get(p["status"], "unknown")
    license_kind = kind(p)
    days = p["grace"] // 1440
    facts = [[t(lang, "activation.fact.edition"), name],
             [t(lang, "activation.fact.kind"), t(lang, "activation.kind." + license_kind)],
             [t(lang, "activation.fact.key"), "XXXXX-XXXXX-XXXXX-XXXXX-" + p["partial"] if p["partial"] else "?"]]
    if p["channel"]:
        facts.append([t(lang, "activation.fact.channel"), p["channel"]])
    if state != "licensed" and p["grace"]:
        facts.append([t(lang, "activation.fact.left"), t(lang, "activation.days", n=days)])
    if license_kind == "kms38":
        level = "critical"
    elif state == "licensed":
        level = "ok"
    elif state in ("unlicensed", "notification", "genuine"):
        level = "critical"
    else:
        level = "warning" if state != "unknown" else "unknown"
    detail = t(lang, "activation.state." + state + ".detail", days=days)
    return {"level": level, "title": t(lang, "activation.state." + state, name=name, days=days),
            "detail": detail + " " + t(lang, "activation.kind." + license_kind + ".detail"),
            "tip": t(lang, "activation.buy") if level == "critical" else "", "facts": facts}


def _tell_kms(k, domain, lang):
    where_ = k["where"]
    if where_ in ("unknown", "private") and not domain:
        level = "warning"
    else:
        level = {"local": "critical", "known": "critical", "public": "warning", "domain": "ok"}.get(where_, "unknown")
    key = "found" if k["for"] == "found" else where_
    return {"level": level, "title": t(lang, "activation.kms." + where_, host=k["host"]),
            "detail": t(lang, "activation.kms." + key + ".detail", host=k["host"]) + (
                " " + t(lang, "activation.kms.office") if k["for"] == "office" else ""),
            "tip": t(lang, "activation.buy") if level != "ok" else "", "facts": []}


def _tell_leftovers(found, lang):
    facts = [[t(lang, "activation.leftover." + f["kind"]), f["name"]] for f in found]
    return {"level": "critical", "title": t(lang, "activation.leftovers"),
            "detail": t(lang, "activation.leftovers.detail"), "tip": t(lang, "activation.buy"), "facts": facts,
            "link": "protection"}


def _office_name(family):
    low = family.lower()
    if "o365" in low or "365" in low:
        return "Microsoft 365"
    years = {"office15": "2013", "office16": "2016", "office19": "2019", "office21": "2021", "office24": "2024"}
    year = next((y for prefix, y in years.items() if low.startswith(prefix)), "")
    return ("Office " + year).strip()


def _tell_office(p, lang):
    name, license_kind = _office_name(p["family"]), kind(p)
    facts = [[t(lang, "activation.fact.key"), "XXXXX-XXXXX-XXXXX-XXXXX-" + p["partial"] if p["partial"] else "?"],
             [t(lang, "activation.fact.channel"), p["channel"] or "?"],
             [t(lang, "activation.fact.family"), p["family"]]]
    if license_kind == "timed":
        return {"level": "unknown", "title": t(lang, "activation.office.subscription", name=name),
                "detail": t(lang, "activation.office.subscription.detail"), "tip": "", "facts": facts,
                "aside": True}
    state = STATES.get(p["status"], "unknown")
    level = "critical" if license_kind == "kms38" else "ok" if state == "licensed" else "warning"
    title = t(lang, "activation.office." + ("on" if state == "licensed" else "off"), name=name)
    return {"level": level, "title": title,
            "detail": t(lang, "activation.kind." + license_kind + ".detail"),
            "tip": t(lang, "activation.office.buy") if level != "ok" else "", "facts": facts}


def _tell_linux(data, lang):
    if data["system"] != "linux":
        return {"level": "unknown", "headline": t(lang, "activation.other"), "rows": [], "notes": []}
    distro = data["distro"] or "Linux"
    rows = [{"level": "ok", "title": t(lang, "activation.linux", distro=distro),
             "detail": t(lang, "activation.linux.detail"), "tip": "", "facts": []}]
    if data["subscription"]:
        key = data["subscription"] + ("" if data["registered"] is None else ".yes" if data["registered"] else ".no")
        rows.append({"level": "unknown" if data["registered"] is not False else "warning",
                     "title": t(lang, "activation.sub." + key), "detail": "",
                     "tip": t(lang, "activation.sub." + data["subscription"] + ".check"), "facts": []})
    return {"level": "ok", "headline": t(lang, "activation.headline.linux"), "rows": rows, "notes": []}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for row in told["rows"]:
        print()
        print(f"{mark(row['level']) if row['level'] != 'unknown' else ' ?'}  {bold(row['title'])}")
        if row["detail"]:
            paragraph(row["detail"], 4)
        for label, value in row["facts"]:
            print(f"    {label}: {value}")
        if row["tip"]:
            paragraph(row["tip"], 4)
    for note in told["notes"] if everything else told["notes"][:1]:
        print()
        paragraph(note)
