"""Router ports: which doors the router opened to the internet by itself (UPnP), and for which device.

Only when the person presses the button. It asks the local network "is there a router that speaks UPnP?", then asks
that router, and only if it is on this computer's own private network, for its list of open ports. Every question is
one that only reads: it never opens, closes or changes a port. Nothing goes to the internet and nothing is stored.
"""
import http.client
import ipaddress
import re
import socket
import time
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse

import psutil

from . import _homenet, devices
from .console import bold, mark, paragraph
from .texts import duration, number, t

WINDOWS = _homenet.WINDOWS
SSDP = ("239.255.255.250", 1900)
SEARCH_FOR = ("urn:schemas-upnp-org:device:InternetGatewayDevice:1",
              "urn:schemas-upnp-org:device:InternetGatewayDevice:2", "urn:schemas-upnp-org:service:WANIPConnection:1",
              "urn:schemas-upnp-org:service:WANIPConnection:2", "urn:schemas-upnp-org:service:WANPPPConnection:1")
WAIT = 2.5            # seconds to wait for routers to answer
TIMEOUT = 3           # seconds for each question to the router
LARGEST = 256 * 1024  # bytes: a router's description is a few kilobytes
MOST = 256            # port mappings read at most
READ_ONLY = ("GetExternalIPAddress", "GetStatusInfo", "GetGenericPortMappingEntry")
# Ports that let someone in from outside straight into a computer, a file share or a database.
RISKY = {21: "ftp", 22: "ssh", 23: "telnet", 135: "windows", 137: "windows", 138: "windows", 139: "files",
         445: "files", 1433: "database", 1900: "upnp", 2323: "telnet", 3306: "database", 3389: "desktop",
         5432: "database", 5900: "vnc", 5901: "vnc", 5985: "windows", 5986: "windows", 6379: "database",
         27017: "database"}
WEB = (80, 443, 8000, 8080, 8443, 8888)
SHARED = ipaddress.ip_network("100.64.0.0/10")  # addresses providers share between many homes (CGNAT)


def look():
    started = time.monotonic()
    net = _homenet.active()
    data = {"system": "windows" if WINDOWS else "linux", "refused": None, "gateway": net["gateway"] if net else None,
            "wifi": bool(net and net["wifi"]), "answered": 0, "ignored": 0, "router": None, "problem": None,
            "public": None, "status": None, "mappings": [], "capped": False, "seconds": 0}
    if not net:
        data["refused"] = "offline"
        return data
    network = ipaddress.ip_network(f"{net['ip']}/{net['prefix']}", strict=False)
    if not ipaddress.ip_address(net["ip"]).is_private or ipaddress.ip_address(net["ip"]) in SHARED:
        data["refused"] = "not_private"
        return data
    routers, data["ignored"] = _search(net["ip"], network)
    data["answered"] = len(routers)
    if routers:
        ip = net["gateway"] if net["gateway"] in routers else sorted(routers)[0]
        _ask_router(data, ip, routers[ip], ip == net["gateway"])
    data["seconds"] = round(time.monotonic() - started, 1)
    return data


def _ask_router(data, ip, location, is_gateway):
    router = {"ip": ip, "gateway": is_gateway, "name": None, "maker": None, "model": None}
    data["router"] = router
    root = _get(ip, location)
    if root is None:
        data["problem"] = "description"
        return
    device = _first(root, "device")
    if device is not None:
        router.update(name=_text(device, "friendlyName"), maker=_text(device, "manufacturer"),
                      model=_text(device, "modelName"))
    base = _text(root, "URLBase") or location
    services = control_urls(root, base, ip)
    if not services:
        data["problem"] = "no_service"
        return
    seen, answered = set(), False
    for service, url in services:
        address = _soap(url, service, "GetExternalIPAddress")
        if address is not None:
            answered = True
            data["public"] = data["public"] or public(address.get("NewExternalIPAddress"))
        status = _soap(url, service, "GetStatusInfo")
        if status is not None:
            answered = True
            data["status"] = data["status"] or status.get("NewConnectionStatus")
        for entry in _mappings(url, service, data):
            answered = True
            key = (entry["external"], entry["protocol"], entry["remote"])
            if key not in seen:
                seen.add(key)
                data["mappings"].append(entry)
    if not answered:
        data["problem"] = "control"
    _describe_clients(data["mappings"], ip)


def _mappings(url, service, data):
    found = []
    for index in range(MOST):
        entry = _soap(url, service, "GetGenericPortMappingEntry", NewPortMappingIndex=index)
        if entry is None:  # the router says the list ends here (error 713), or stops answering
            return found
        mapping = mapping_entry(entry)
        if mapping:
            found.append(mapping)
    data["capped"] = True
    return found


def mapping_entry(entry):
    """A port mapping from the router's answer, or None if it makes no sense."""
    try:
        external = int(entry.get("NewExternalPort") or "")
        internal = int(entry.get("NewInternalPort") or "0")
        lease = int(entry.get("NewLeaseDuration") or "0")
    except ValueError:
        return None
    client = (entry.get("NewInternalClient") or "").strip()
    return {"external": external, "protocol": (entry.get("NewProtocol") or "").upper()[:4],
            "internal_port": internal, "client": client[:45], "remote": (entry.get("NewRemoteHost") or "")[:45],
            "description": clean(entry.get("NewPortMappingDescription")), "lease": lease,
            "enabled": (entry.get("NewEnabled") or "1").strip() in ("1", "true", "yes"),
            "self": False, "maker": None, "known": False}


def _describe_clients(mappings, router):
    """Who each port leads to: this computer, or the maker of the device from the neighbour table."""
    mine = {a.address for addresses in psutil.net_if_addrs().values() for a in addresses if a.family == socket.AF_INET}
    try:
        neighbours = dict(devices._neighbours())
    except (OSError, AttributeError, ValueError):
        neighbours = {}
    makers = devices._makers() if any(m["client"] in neighbours for m in mappings) else {}
    for m in mappings:
        m["self"] = m["client"] in mine
        m["known"] = m["self"] or m["client"] in neighbours or m["client"] == router
        if m["client"] in neighbours:
            m["maker"] = devices.maker(neighbours[m["client"]], makers)


def public(address):
    """What kind of address the router has towards the internet, never the whole address."""
    try:
        ip = ipaddress.ip_address((address or "").strip())
    except ValueError:
        return {"kind": "unknown", "masked": ""}
    if ip.is_unspecified:
        return {"kind": "none", "masked": ""}
    if ip in SHARED:
        return {"kind": "shared", "masked": ""}
    if ip.is_private:
        return {"kind": "private", "masked": ""}
    return {"kind": "public", "masked": str(ip).split(".")[0] + ".•.•.•" if ip.version == 4 else ""}


def clean(text):
    """The name a program gave its port, without control characters and not too long."""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text or "").strip()
    return text[:80] or None


# ---------- asking who is a router ----------

def _search(my_ip, network):
    """{router ip: description address} of the devices of this network that answer as internet routers."""
    found, ignored = {}, set()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setblocking(False)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(my_ip))
        except OSError:
            pass  # the system chooses the adapter
        for _ in range(2):
            for target in SEARCH_FOR:
                message = (f"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
                           f"MX: 2\r\nST: {target}\r\n\r\n").encode("ascii")
                try:
                    s.sendto(message, SSDP)
                except OSError:
                    pass
            time.sleep(0.2)
        end = time.monotonic() + WAIT
        while time.monotonic() < end:
            try:
                answer, (ip, _) = s.recvfrom(4096)
            except (BlockingIOError, InterruptedError):
                time.sleep(0.05)
                continue
            except OSError:
                continue
            location = accepted(answer, ip, network)
            if location:
                found.setdefault(ip, location)
            else:
                ignored.add(ip)
    return found, len(ignored - set(found))


def accepted(answer, ip, network):
    """The description address of an SSDP answer, only if it is a router on this computer's own private network."""
    headers = {}
    for line in answer.decode("latin-1").split("\r\n")[1:]:
        name, _, value = line.partition(":")
        headers[name.strip().lower()] = value.strip()
    kind = headers.get("st", "") + " " + headers.get("usn", "")
    if not any(k in kind for k in ("InternetGatewayDevice", "WANIPConnection", "WANPPPConnection")):
        return None
    location = headers.get("location", "")
    return location if _local_http(location, ip, network) else None


def _local_http(url, ip, network):
    """Plain http to the very address that answered, which must be private and on this network."""
    try:
        parts = urlparse(url)
        host = ipaddress.ip_address(parts.hostname or "")
        if parts.port == 0:
            return False
    except ValueError:
        return False
    return (parts.scheme == "http" and str(host) == ip and host.version == 4 and host.is_private
            and host not in SHARED and network is not None and host in network)


# ---------- asking the router ----------

def _get(ip, url):
    """The router's description as XML, or None."""
    return _request(ip, url, "GET", None, {})


def _soap(url, service, action, **arguments):
    """One read-only question to the router: {name: value} of its answer, or None."""
    if action not in READ_ONLY:
        raise ValueError(f"{action} would change the router")
    body = "".join(f"<{k}>{v}</{k}>" for k, v in arguments.items())
    envelope = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{service}">{body}</u:{action}></s:Body></s:Envelope>').encode("utf-8")
    headers = {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{service}#{action}"'}
    root = _request(urlparse(url).hostname, url, "POST", envelope, headers)
    answer = _first(root, action + "Response") if root is not None else None
    if answer is None:
        return None
    return {_bare(child.tag): (child.text or "").strip() for child in answer}


def _request(ip, url, method, body, headers):
    parts = urlparse(url)
    if parts.scheme != "http" or parts.hostname != ip:
        return None
    connection = http.client.HTTPConnection(ip, parts.port or 80, timeout=TIMEOUT)
    try:
        connection.request(method, (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), body,
                           dict(headers, Connection="close"))
        response = connection.getresponse()
        if response.status != 200:
            return None
        return parse(response.read(LARGEST + 1))
    except (OSError, http.client.HTTPException, ValueError):
        return None
    finally:
        connection.close()


def parse(raw):
    """XML from the router, refusing anything that could make the parser fetch or expand things."""
    if len(raw) > LARGEST or b"\x00" in raw or re.search(rb"<!(DOCTYPE|ENTITY)", raw, re.I):
        return None
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        return None


def control_urls(root, base, ip):
    """[(service type, control address)] of the services that know the router's open ports."""
    found = []
    for service in root.iter():
        if _bare(service.tag) != "service":
            continue
        kind, control = _text(service, "serviceType") or "", _text(service, "controlURL") or ""
        if not re.fullmatch(r"urn:schemas-upnp-org:service:WAN(IP|PPP)Connection:\d", kind) or not control:
            continue
        url = urljoin(base, control)
        if urlparse(url).scheme == "http" and urlparse(url).hostname == ip and (kind, url) not in found:
            found.append((kind, url))
    return found


def _bare(tag):
    return tag.rsplit("}", 1)[-1]


def _first(root, name):
    return next((e for e in root.iter() if _bare(e.tag) == name), None)


def _text(root, name):
    e = next((c for c in root if _bare(c.tag) == name), None)
    return clean(e.text) if e is not None else None


# ---------- in words ----------

def risk(m):
    """Why a port stands out, or None."""
    for port in (m["external"], m["internal_port"]):
        if port in RISKY:
            return RISKY[port]
    if m["external"] in WEB and not m["self"]:
        return "web"
    return None


def tell(data, lang):
    told = {"level": "unknown", "headline": "", "summary": "", "router": [], "mappings": [], "notes": []}
    gateway = data["gateway"] or "192.168.1.1"
    if data["refused"]:
        told["headline"] = t(lang, f"upnp.refused.{data['refused']}")
        told["summary"] = t(lang, f"upnp.refused.{data['refused']}.detail")
        return told
    r = data["router"]
    if not r:
        told["headline"] = t(lang, "upnp.none")
        told["summary"] = t(lang, "upnp.none.detail", seconds=number(data["seconds"], lang))
        told["notes"] = [t(lang, "upnp.note.none_how", router=gateway)]
        return told
    name = r["name"] or r["model"] or t(lang, "upnp.router")
    if r["maker"] and r["maker"] not in name:
        name += f" ({r['maker']})"
    told["router"] = [[t(lang, "upnp.fact.router"), name], [t(lang, "upnp.fact.address"), r["ip"]]]
    if data["public"]:
        kind = data["public"]["kind"]
        told["router"].append([t(lang, "upnp.fact.public"), t(lang, f"upnp.public.{kind}",
                                                               masked=data["public"]["masked"])])
    if data["status"]:
        told["router"].append([t(lang, "upnp.fact.status"), t(lang, "upnp.status.connected")
                               if data["status"] == "Connected" else data["status"][:30]])
    if data["problem"]:
        told["headline"] = t(lang, "upnp.problem")
        told["summary"] = t(lang, f"upnp.problem.{data['problem']}")
        told["notes"] = [t(lang, "upnp.note.remove", router=gateway)]
        return told
    cards = [_card(m, lang) for m in sorted(data["mappings"], key=lambda m: (risk(m) is None, m["external"]))]
    told["mappings"] = cards
    risky = sum(1 for c in cards if c["risk"])
    n = len(cards)
    if not n:
        told["level"] = "ok"
        told["headline"] = t(lang, "upnp.headline.empty")
        told["summary"] = t(lang, "upnp.summary.empty")
    else:
        told["level"] = "warning" if risky else "ok"
        told["headline"] = t(lang, "upnp.headline" if n != 1 else "upnp.headline_one", n=n)
        told["summary"] = t(lang, "upnp.summary" if not risky else "upnp.summary.risky_one" if risky == 1
                               else "upnp.summary.risky", n=risky)
    notes = told["notes"]
    if not r["gateway"]:
        notes.append(t(lang, "upnp.note.not_gateway", ip=r["ip"], router=gateway))
    if data["public"] and data["public"]["kind"] in ("shared", "private"):
        notes.append(t(lang, "upnp.note.behind"))
    if data["capped"]:
        notes.append(t(lang, "upnp.note.capped", n=MOST))
    notes.append(t(lang, "upnp.note.what"))
    if n:
        notes.append(t(lang, "upnp.note.open"))
    notes.append(t(lang, "upnp.note.remove", router=gateway))
    notes.append(t(lang, "upnp.note.missing"))
    return told


def _card(m, lang):
    who = (t(lang, "upnp.who.self") if m["self"] else
           t(lang, "upnp.who.maker", maker=m["maker"]) if m["maker"] else
           t(lang, "upnp.who.unknown") if not m["known"] else t(lang, "upnp.who.device"))
    details = [t(lang, "upnp.to", client=m["client"] or "?", port=m["internal_port"])]
    if m["remote"]:
        details.append(t(lang, "upnp.only_from", remote=m["remote"]))
    details.append(t(lang, "upnp.lease", time=duration(m["lease"], lang)) if m["lease"] else t(lang, "upnp.forever"))
    if not m["enabled"]:
        details.append(t(lang, "upnp.disabled"))
    why = risk(m)
    return {"port": f"{m['external']} {m['protocol']}", "program": m["description"] or t(lang, "upnp.no_name"),
            "who": who, "details": details, "risk": t(lang, f"upnp.risk.{why}") if why else "",
            "level": "warning" if why else "ok", "enabled": m["enabled"]}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    if told["router"]:
        print()
        for label, value in told["router"]:
            print(f"    {label}: {value}")
    for c in told["mappings"]:
        print()
        print(f"{mark('warning') if c['risk'] else '  '}  {bold(c['port'])}  {c['program']}  ({c['who']})")
        paragraph(" · ".join(c["details"]), 4)
        if c["risk"]:
            paragraph(c["risk"], 4)
    for note in told["notes"]:
        print()
        paragraph(note)
