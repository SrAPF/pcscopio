"""Signs that something changed the network or the browsers: hosts file, proxy, DNS, search engine and home page."""
import ipaddress
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import urllib.parse

import psutil

from . import _browsers, extensions
from .catalog import catalog
from .console import bold, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

INTERNET = "Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings"
NETWORK = "SYSTEM\\CurrentControlSet\\Control\\Network\\{4D36E972-E325-11CE-BFC1-08002BE10318}\\"
STANDARD = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback", "ip6-allnodes", "ip6-allrouters",
            "ip6-localnet", "ip6-mcastprefix", "broadcasthost", "local"}
DOCKER = {"host.docker.internal", "gateway.docker.internal", "kubernetes.docker.internal"}
BLOCKED = {"0.0.0.0", "127.0.0.1", "::1", "::", "0", "255.255.255.255"}
SECURITY = re.compile(r"windowsupdate|update\.microsoft|download\.microsoft|wdcp|smartscreen|defender|kaspersky"
                      r"|avast|avg\.com|eset\.|mcafee|norton|symantec|malwarebytes|bitdefender|sophos|avira|virustotal"
                      r"|trendmicro|f-secure|drweb|clamav|emsisoft|hitmanpro|adwcleaner")
LICENCE = re.compile(r"adobe|autodesk|corel|activat|licen[cs]|genuine|lmlicensing|ccmdl")
SENSITIVE = re.compile(r"bank|banco|paypal|google|facebook|instagram|whatsapp|microsoft|live\.com|outlook|apple"
                       r"|icloud|amazon|login|account|signin|santander|bbva|caixa|sabadell|bankinter|ing\.|unicaja"
                       r"|kutxa|openbank|revolut|n26|wise\.com|binance|coinbase|steam|netflix|gmail|yahoo")
ENGINES = re.compile(r"(^|\.)(google\.[a-z.]+|bing\.com|duckduckgo\.com|search\.brave\.com|ecosia\.org|yahoo\.com"
                     r"|startpage\.com|qwant\.com|yandex\.[a-z.]+|baidu\.com|naver\.com|perplexity\.ai|you\.com"
                     r"|kagi\.com|mojeek\.com|seznam\.cz|metager\.org|presearch\.com|swisscows\.com|sogou\.com"
                     r"|so\.com|daum\.net|wikipedia\.org|chatgpt\.com|ya\.ru)$")
SITES = re.compile(r"(^|\.)(msn\.com|microsoft\.com|mozilla\.org|firefox\.com|brave\.com|opera\.com|vivaldi\.com"
                   r"|github\.com|youtube\.com)$")
PARTNER = re.compile(r"hspart=|[?&]fr=yhs|[?&]type=.*yhs", re.I)
RESOLVERS = {
    "Google": ("8.8.8.8", "8.8.4.4", "2001:4860:4860::8888", "2001:4860:4860::8844"),
    "Cloudflare": ("1.1.1.1", "1.0.0.1", "1.1.1.2", "1.0.0.2", "1.1.1.3", "1.0.0.3", "2606:4700:4700::1111",
                   "2606:4700:4700::1001", "2606:4700:4700::1112", "2606:4700:4700::1002", "2606:4700:4700::1113",
                   "2606:4700:4700::1003"),
    "Quad9": ("9.9.9.9", "149.112.112.112", "9.9.9.10", "149.112.112.10", "9.9.9.11", "149.112.112.11",
              "2620:fe::fe", "2620:fe::9", "2620:fe::10", "2620:fe::fe:10", "2620:fe::11", "2620:fe::fe:11"),
    "OpenDNS": ("208.67.222.222", "208.67.220.220", "208.67.222.123", "208.67.220.123", "2620:119:35::35",
                "2620:119:53::53"),
    "AdGuard DNS": ("94.140.14.14", "94.140.15.15", "94.140.14.15", "94.140.15.16", "94.140.14.140",
                    "94.140.14.141", "2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"),
    "CleanBrowsing": ("185.228.168.9", "185.228.169.9", "185.228.168.10", "185.228.169.11", "185.228.168.168",
                      "185.228.169.168"),
    "Control D": ("76.76.2.0", "76.76.10.0", "76.76.2.1", "76.76.2.2", "76.76.2.3", "76.76.2.4", "76.76.2.5"),
    "Comodo Secure DNS": ("8.26.56.26", "8.20.247.20"),
    "Level3": ("4.2.2.1", "4.2.2.2", "4.2.2.3", "4.2.2.4", "4.2.2.5", "4.2.2.6"),
    "DNS.WATCH": ("84.200.69.80", "84.200.70.40"),
    "Yandex DNS": ("77.88.8.8", "77.88.8.1", "77.88.8.88", "77.88.8.2"),
    "Mullvad DNS": ("194.242.2.2", "194.242.2.3", "194.242.2.4", "194.242.2.9"),
    "Tailscale": ("100.100.100.100", "fd7a:115c:a1e0::53"),  # its own resolver inside the VPN
}
KNOWN_RESOLVERS = {address: name for name, addresses in RESOLVERS.items() for address in addresses}
# Browser rules that matter here, grouped by what they change.
POLICY_GROUPS = {
    "search": ("DefaultSearchProviderEnabled", "DefaultSearchProviderName", "DefaultSearchProviderSearchURL",
               "DefaultSearchProviderKeyword", "SearchEngines"),
    "homepage": ("HomepageLocation", "HomepageIsNewTabPage", "Homepage"),
    "startup": ("RestoreOnStartup", "RestoreOnStartupURLs"),
    "newtab": ("NewTabPageLocation", "NewTabPage"),
    "extensions": ("ExtensionInstallForcelist", "ExtensionInstallSources", "ExtensionSettings", "Extensions"),
    "proxy": ("ProxyMode", "ProxyServer", "ProxyPacUrl", "ProxySettings", "Proxy"),
}


def look():
    return {"system": "windows" if WINDOWS else "linux", "computer": socket.gethostname().lower(),
            "hosts": _hosts(), "proxy": _proxy_windows() if WINDOWS else _proxy_linux(),
            "dns": _dns_windows() if WINDOWS else _dns_linux(), "browsers": _browser_settings(),
            "policies": _policies()}


# ---------- hosts ----------

def hosts_path():
    if WINDOWS:
        return os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "drivers", "etc", "hosts")
    return "/etc/hosts"


def _hosts(path=None):
    path = path or hosts_path()
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            text = file.read(20 * 2**20)
    except OSError:
        return {"path": path, "read": False, "entries": []}
    return {"path": path, "read": True, "entries": read_hosts(text)}


def read_hosts(text):
    """[{address, names}] for each line that is not a comment."""
    entries = []
    for line in text.splitlines():
        words = line.split("#", 1)[0].split()
        if len(words) >= 2:
            entries.append({"address": words[0], "names": [w.lower() for w in words[1:]]})
    return entries


# ---------- proxy ----------

def _proxy_windows():
    found = []
    person = _values(winreg.HKEY_CURRENT_USER, INTERNET)
    per_user = _values(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Policies\\Microsoft\\Windows\\CurrentVersion\\"
                                                  "Internet Settings").get("ProxySettingsPerUser", 1)
    settings = (person, "user") if per_user else (_values(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\Microsoft\\Windows\\"
                                                          "CurrentVersion\\Internet Settings"), "machine")
    values, scope = settings
    if values.get("ProxyEnable") and values.get("ProxyServer") or values.get("AutoConfigURL"):
        found.append(_proxy(scope, values.get("ProxyServer", "") if values.get("ProxyEnable") else "",
                            values.get("AutoConfigURL", ""), values.get("ProxyOverride", "")))
    raw = _values(winreg.HKEY_LOCAL_MACHINE, INTERNET.replace("Software", "SOFTWARE") + "\\Connections").get(
        "WinHttpSettings")
    winhttp = read_winhttp(raw) if isinstance(raw, bytes) else None
    if winhttp:
        found.append(_proxy("winhttp", winhttp[0], "", winhttp[1]))
    return found


def read_winhttp(raw):
    """WinHttpSettings: a header, the flags (3 = through a proxy), then the proxy and its exceptions."""
    try:
        flags, length = struct.unpack_from("<II", raw, 8)
        server = raw[16:16 + length].decode("ascii", "replace")
        (rest,) = struct.unpack_from("<I", raw, 16 + length)
        bypass = raw[20 + length:20 + length + rest].decode("ascii", "replace")
    except struct.error:
        return None
    return (server, bypass) if flags & 2 and server else None


def _proxy(scope, server, pac, bypass):
    return {"scope": scope, "server": server, "pac": pac, "bypass": bypass, "program": _listener(server or pac)}


def _listener(address):
    """The program on this computer that answers at a proxy like 127.0.0.1:8888, if that is where it points."""
    m = re.search(r"(?:^|[=/;])(?:localhost|127\.\d+\.\d+\.\d+|\[::1\]):(\d+)", address or "")
    if not m:
        return ""
    try:
        for c in psutil.net_connections("tcp"):
            if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == int(m.group(1)) and c.pid:
                name = psutil.Process(c.pid).name()
                entry = catalog().find(name)
                return entry["name"]["en"] if entry else name
    except (psutil.Error, OSError):
        pass
    return ""


def _proxy_linux():
    found = []
    for name in ("https_proxy", "http_proxy", "all_proxy", "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"):
        if os.environ.get(name):
            found.append(_proxy("environment", os.environ[name], "", os.environ.get("no_proxy", "")))
            break
    program = shutil.which("gsettings")
    if program:
        try:
            mode = subprocess.run([program, "get", "org.gnome.system.proxy", "mode"], capture_output=True, text=True,
                                  timeout=3, stdin=subprocess.DEVNULL).stdout.strip().strip("'")
            if mode == "manual":
                host = subprocess.run([program, "get", "org.gnome.system.proxy.http", "host"], capture_output=True,
                                      text=True, timeout=3, stdin=subprocess.DEVNULL).stdout.strip().strip("'")
                port = subprocess.run([program, "get", "org.gnome.system.proxy.http", "port"], capture_output=True,
                                      text=True, timeout=3, stdin=subprocess.DEVNULL).stdout.strip()
                found.append(_proxy("gnome", f"{host}:{port}", "", ""))
            elif mode == "auto":
                url = subprocess.run([program, "get", "org.gnome.system.proxy", "autoconfig-url"], capture_output=True,
                                     text=True, timeout=3, stdin=subprocess.DEVNULL).stdout.strip().strip("'")
                found.append(_proxy("gnome", "", url or "?", ""))
        except (OSError, subprocess.SubprocessError):
            pass
    return found


# ---------- DNS ----------

def _dns_windows():
    found = []
    present = {name for name, s in psutil.net_if_stats().items() if s.isup}
    for version, folder in (("4", "Tcpip"), ("6", "Tcpip6")):
        base = f"SYSTEM\\CurrentControlSet\\Services\\{folder}\\Parameters\\Interfaces"
        for guid in _subkeys(winreg.HKEY_LOCAL_MACHINE, base):
            values = _values(winreg.HKEY_LOCAL_MACHINE, base + "\\" + guid)
            name = _values(winreg.HKEY_LOCAL_MACHINE, NETWORK + guid.upper() + "\\Connection").get("Name") or \
                _values(winreg.HKEY_LOCAL_MACHINE, NETWORK + guid + "\\Connection").get("Name")
            if not name or name not in present:
                continue
            manual = _servers(values.get("NameServer"))
            if manual:
                found.append({"adapter": name, "servers": manual, "manual": True})
            else:
                automatic = _servers(values.get("DhcpNameServer"))
                if automatic:
                    found.append({"adapter": name, "servers": automatic, "manual": False})
    return found


def _servers(text):
    return [s for s in re.split(r"[ ,;]+", text) if s] if isinstance(text, str) else []


def _dns_linux(paths=("/etc/resolv.conf", "/run/systemd/resolve/resolv.conf")):
    servers = []
    for path in paths:
        try:
            with open(path, encoding="utf-8", errors="replace") as file:
                for line in file:
                    words = line.split()
                    if len(words) >= 2 and words[0] == "nameserver" and words[1] not in servers:
                        servers.append(words[1])
        except OSError:
            continue
    # systemd-resolved answers at 127.0.0.53 and asks the real servers listed in the second file.
    real = [s for s in servers if s not in ("127.0.0.53", "127.0.0.54")]
    return [{"adapter": "", "servers": real or servers, "manual": None}] if servers else []


# ---------- browsers ----------

def _browser_settings():
    found = []
    for p in _browsers.profiles():
        about = {"browser": p["browser"], "name": p["name"], "profile": p["profile"], "search": None,
                 "homepage": "", "startup": [], "extensions": []}
        if p["engine"] == "chromium":
            prefs = _browsers.chromium_preferences(p["path"])
            engine = _browsers.dig(prefs, "default_search_provider_data", "template_url_data")
            if isinstance(engine, dict) and engine.get("url"):
                about["search"] = {"name": str(engine.get("short_name", "")), "url": str(engine["url"])}
            if prefs.get("homepage") and not prefs.get("homepage_is_newtabpage", True) and _browsers.dig(
                    prefs, "browser", "show_home_button"):
                about["homepage"] = str(prefs["homepage"])
            if _browsers.dig(prefs, "session", "restore_on_startup") == 4:
                about["startup"] = [str(u) for u in _browsers.dig(prefs, "session", "startup_urls", default=[])
                                    if isinstance(u, str)][:10]
            for e in extensions._chromium(p["path"]):
                if e["enabled"] and e["overrides"]:
                    about["extensions"].append({"name": e["name"], "overrides": e["overrides"]})
        else:
            prefs = _browsers.firefox_preferences(p["path"], {"browser.startup.homepage", "browser.startup.page",
                                                              "browser.urlbar.placeholderName"})
            name = prefs.get("browser.urlbar.placeholderName")
            if isinstance(name, str) and name:
                about["search"] = {"name": name, "url": ""}
            home = prefs.get("browser.startup.homepage")
            if isinstance(home, str) and not home.startswith(("about:", "chrome:", "moz-extension:")):
                pages = [u for u in home.split("|") if u]
                if prefs.get("browser.startup.page", 1) == 1:
                    about["startup"] = pages[:10]
                else:
                    about["homepage"] = pages[0] if pages else ""
        found.append(about)
    return found


def _policies():
    found = []
    for browser, name in (("chrome", "Google Chrome"), ("chromium", "Chromium"), ("edge", "Microsoft Edge"),
                          ("brave", "Brave"), ("firefox", "Firefox")):
        rules = _browsers.policies(browser)
        groups = [g for g, keys in POLICY_GROUPS.items() if any(k in rules for k in keys)]
        if groups:
            values = {k: rules[k] for keys in POLICY_GROUPS.values() for k in keys if k in rules}
            found.append({"browser": browser, "name": name, "groups": groups,
                          "values": {k: str(v)[:300] for k, v in values.items()}})
    return found


def _values(root, path):
    result = {}
    try:
        with winreg.OpenKey(root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                result[name] = value
    except OSError:
        pass
    return result


def _subkeys(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


# ---------- in words ----------

def _private(address):
    try:
        ip = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")


def _host(url):
    url = url.replace("{google:baseURL}", "https://www.google.com/")  # how Chromium writes its own Google
    try:
        return (urllib.parse.urlsplit(url if "//" in url else "http://" + url).hostname or "").lower()
    except ValueError:
        return ""


def _finding(level, title, detail="", how="", link=""):
    return {"level": level, "title": title, "detail": detail, "how": how, "link": link}


def judge_hosts(hosts, computer, system, lang):
    if not hosts["read"]:
        return [_finding("unknown", t(lang, "hijack.hosts.unread"), hosts["path"])]
    how = t(lang, "hijack.hosts.how." + system, path=hosts["path"])
    security, licence, blocked, sensitive, local, other, docker = [], [], [], [], [], [], []
    for e in hosts["entries"]:
        for name in e["names"]:
            if name in STANDARD or name == computer or name.startswith(computer + "."):
                continue
            if name in DOCKER:
                docker.append(name)
            elif e["address"] in BLOCKED or e["address"].startswith("127."):
                (security if SECURITY.search(name) else licence if LICENCE.search(name) else blocked).append(name)
            elif SENSITIVE.search(name):
                sensitive.append(f"{name} → {e['address']}")
            elif _private(e["address"]):
                local.append(f"{name} → {e['address']}")
            else:
                other.append(f"{name} → {e['address']}")
    found = []

    def listed(names):
        return ", ".join(names[:6]) + (t(lang, "hijack.more", n=len(names) - 6) if len(names) > 6 else "")
    if sensitive:
        found.append(_finding("critical", t(lang, "hijack.hosts.sensitive"), listed(sensitive), how))
    if security:
        found.append(_finding("critical", t(lang, "hijack.hosts.security", n=len(security)), listed(security), how))
    if other:
        found.append(_finding("warning", t(lang, "hijack.hosts.other", n=len(other)), listed(other), how))
    if licence:
        found.append(_finding("warning", t(lang, "hijack.hosts.licence", n=len(licence)), listed(licence), how))
    if len(blocked) >= 20:
        found.append(_finding("ok", t(lang, "hijack.hosts.blocklist", n=len(blocked)), listed(blocked), how))
    elif blocked:
        found.append(_finding("ok", t(lang, "hijack.hosts.blocked", n=len(blocked)), listed(blocked), how))
    if local:
        found.append(_finding("ok", t(lang, "hijack.hosts.local", n=len(local)), listed(local), how))
    if docker:
        found.append(_finding("ok", t(lang, "hijack.hosts.docker"), listed(docker)))
    if not found:
        found.append(_finding("ok", t(lang, "hijack.hosts.clean")))
    return found


def judge_proxy(proxies, system, lang):
    if not proxies:
        return [_finding("ok", t(lang, "hijack.proxy.none"))]
    found = []
    for p in proxies:
        how = t(lang, "hijack.proxy.how." + p["scope"])
        if p["pac"]:
            found.append(_finding("warning", t(lang, "hijack.proxy.pac"), p["pac"], how))
        if p["server"]:
            local = bool(re.search(r"(localhost|127\.\d+\.\d+\.\d+|\[::1\])", p["server"]))
            if local:
                key = "hijack.proxy.local_known" if p["program"] else "hijack.proxy.local"
                title = t(lang, key, program=p["program"])
            else:
                title = t(lang, "hijack.proxy.remote")
            found.append(_finding("warning", title, p["server"], how))
    return found


def judge_dns(dns, system, lang):
    found = []
    for d in dns:
        for server in d["servers"]:
            where = t(lang, "hijack.dns.adapter", adapter=d["adapter"]) if d["adapter"] else ""
            if server in KNOWN_RESOLVERS:
                found.append(_finding("ok", t(lang, "hijack.dns.known", server=server, name=KNOWN_RESOLVERS[server]),
                                      where))
            elif _private(server):
                found.append(_finding("ok", t(lang, "hijack.dns.private", server=server), where))
            elif d["manual"] is False:
                found.append(_finding("ok", t(lang, "hijack.dns.automatic", server=server), where))
            elif d["manual"]:
                found.append(_finding("warning", t(lang, "hijack.dns.unknown", server=server), where,
                                      t(lang, "hijack.dns.how.windows", adapter=d["adapter"])))
            else:
                found.append(_finding("unknown", t(lang, "hijack.dns.unknown_linux", server=server), where,
                                      t(lang, "hijack.dns.how.linux")))
    return found or [_finding("unknown", t(lang, "hijack.dns.none"))]


def judge_browser(b, lang):
    found = []
    page = extensions.PAGES.get(b["browser"], "chrome://extensions").replace("extensions", "settings")
    if b["browser"] == "firefox":
        page = "about:preferences"
    if b["search"]:
        host = _host(b["search"]["url"])
        name = b["search"]["name"] or host
        if b["search"]["url"] and not ENGINES.search(host):
            found.append(_finding("warning", t(lang, "hijack.search.unknown", name=name), b["search"]["url"],
                                  t(lang, "hijack.search.how", page=page)))
        elif PARTNER.search(b["search"]["url"]):
            found.append(_finding("warning", t(lang, "hijack.search.partner", name=name), b["search"]["url"],
                                  t(lang, "hijack.search.how", page=page)))
        else:
            found.append(_finding("ok", t(lang, "hijack.search.known", name=name)))
    else:
        found.append(_finding("ok", t(lang, "hijack.search.usual")))
    for key, urls in (("homepage", [b["homepage"]] if b["homepage"] else []), ("startup", b["startup"])):
        odd = [u for u in urls if not (ENGINES.search(_host(u)) or SITES.search(_host(u)))]
        if odd:
            found.append(_finding("unknown", t(lang, f"hijack.{key}.unknown"), ", ".join(odd),
                                  t(lang, f"hijack.{key}.how", page=page)))
        elif urls:
            found.append(_finding("ok", t(lang, f"hijack.{key}.known"), ", ".join(urls)))
    for e in b["extensions"]:
        what = ", ".join(t(lang, "hijack.changes." + o) for o in e["overrides"])
        found.append(_finding("warning", t(lang, "hijack.extension", name=e["name"].get(lang, "")), what,
                              t(lang, "hijack.extension.how", page=extensions.PAGES.get(b["browser"], "about:addons")),
                              "extensions"))
    return found


def tell(data, lang):
    system = data["system"]
    groups = [
        {"id": "hosts", "title": t(lang, "hijack.group.hosts"), "intro": t(lang, "hijack.intro.hosts"),
         "findings": judge_hosts(data["hosts"], data["computer"], system, lang)},
        {"id": "proxy", "title": t(lang, "hijack.group.proxy"), "intro": t(lang, "hijack.intro.proxy"),
         "findings": judge_proxy(data["proxy"], system, lang)},
        {"id": "dns", "title": t(lang, "hijack.group.dns"), "intro": t(lang, "hijack.intro.dns"),
         "findings": judge_dns(data["dns"], system, lang)},
    ]
    if data["policies"]:
        findings = []
        for p in data["policies"]:
            what = ", ".join(t(lang, "hijack.rule." + g) for g in p["groups"])
            findings.append(_finding("warning", t(lang, "hijack.policy", name=p["name"], what=what),
                                     "; ".join(f"{k} = {v}" for k, v in p["values"].items()),
                                     t(lang, f"hijack.policy.how.{system}", where=_browsers.POLICIES[p["browser"]][0],
                                       folder=_browsers.POLICIES[p["browser"]][1][0])))
        groups.append({"id": "policies", "title": t(lang, "hijack.group.policies"),
                       "intro": t(lang, "hijack.intro.policies"), "findings": findings})
    seen = {}
    for b in data["browsers"]:
        seen[b["browser"]] = seen.get(b["browser"], 0) + 1
    for b in data["browsers"]:
        title = t(lang, "extensions.profile", browser=b["name"], profile=b["profile"]) if b["profile"] and \
            seen[b["browser"]] > 1 else b["name"]
        groups.append({"id": f"browser:{b['browser']}:{b['profile']}", "title": title, "intro": "",
                       "findings": judge_browser(b, lang)})
    every = [f for g in groups for f in g["findings"]]
    bad = sum(f["level"] in ("critical", "warning") for f in every)
    worst = "critical" if any(f["level"] == "critical" for f in every) else "warning" if bad else "ok"
    if worst == "ok":
        headline = t(lang, "hijack.headline.clean")
    else:
        headline = t(lang, "hijack.headline." + ("one" if bad == 1 else "many"), n=bad)
    return {"headline": headline, "level": worst, "groups": groups, "note": t(lang, "hijack.note")}


# ---------- console ----------

MARKS = {"critical": "!!", "warning": "! ", "ok": "OK", "unknown": "? "}


def show(told, lang, everything):
    print(bold(told["headline"]))
    for g in told["groups"]:
        print("\n" + bold(g["title"]))
        for f in g["findings"]:
            if not everything and f["level"] == "ok" and any(x["level"] != "ok" for x in g["findings"]):
                continue
            print(f"  {MARKS[f['level']]}  {f['title']}")
            if f["detail"]:
                paragraph(f["detail"], 6)
            if f["how"] and (everything or f["level"] != "ok"):
                paragraph("> " + f["how"], 6)
    print()
    paragraph(told["note"])
