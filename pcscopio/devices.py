"""Who is on my Wi-Fi? Only when the person presses the button, it knocks on every address of the home network.

What it sends: one small NetBIOS name question (UDP port 137) to each address of this computer's own network,
which makes the system ask "who has this address?" on the local network. Then it reads the table of neighbours
the system keeps, and asks the router and each device for its name. Nothing goes beyond the local network.
"""
import ctypes
import gzip
import ipaddress
import secrets
import socket
import struct
import time

from . import _homenet
from .console import bold, paragraph
from .texts import DATA, number, t

WINDOWS = _homenet.WINDOWS
LARGEST = 22          # a /22 has 1022 addresses: bigger networks are offices, not homes
WAIT = 2.0            # seconds to wait for answers after knocking
NAMES_WAIT = 1.5
NBSTAT = (b"\x00\x00\x00\x01\x00\x00\x00\x00\x00\x00" + b"\x20" + b"CK" + b"A" * 30 + b"\x00\x00\x21\x00\x01")


def look():
    started = time.monotonic()
    net = _homenet.active()
    data = {"system": "windows" if WINDOWS else "linux", "network": net, "refused": None, "devices": [],
            "range": None, "seconds": 0}
    if not net:
        data["refused"] = "offline"
        return data
    network = ipaddress.ip_network(f"{net['ip']}/{net['prefix']}", strict=False)
    data["range"] = str(network)
    address = ipaddress.ip_address(net["ip"])
    if not address.is_private or address in ipaddress.ip_network("100.64.0.0/10"):
        data["refused"] = "not_private"
        return data
    if network.prefixlen < LARGEST:
        data["refused"] = "too_big"
        return data
    names = _knock([str(h) for h in network.hosts() if str(h) != net["ip"]])
    found = {ip: mac for ip, mac in _neighbours() if ipaddress.ip_address(ip) in network and ip != net["ip"]}
    found[net["ip"]] = net["mac"]
    names[net["ip"]] = socket.gethostname()
    names.update({ip: n for ip, n in _ask_names(found, net["gateway"]).items() if ip not in names})
    makers = _makers()
    for ip, mac in sorted(found.items(), key=lambda x: ipaddress.ip_address(x[0])):
        data["devices"].append({"ip": ip, "mac": mac, "name": names.get(ip), "maker": maker(mac, makers),
                                "random": random_mac(mac), "self": ip == net["ip"], "router": ip == net["gateway"]})
    data["seconds"] = round(time.monotonic() - started, 1)
    return data


def random_mac(mac):
    """Phones and laptops make up an address for each network; the second digit is then 2, 6, A or E."""
    return len(mac) > 1 and int(mac[1], 16) & 2 == 2


def maker(mac, makers):
    digits = mac.replace(":", "")
    if random_mac(mac):
        return None
    return makers.get(digits[:9]) or makers.get(digits[:7]) or makers.get(digits[:6])


def _makers():
    """{start of the address: maker}. Read for each scan and then forgotten, so it takes no memory the rest of the time.
    """
    try:
        text = gzip.decompress((DATA / "devices" / "makers.gz").read_bytes()).decode("utf-8")
    except OSError:
        return {}
    return dict(line.split("\t", 1) for line in text.splitlines() if line and not line.startswith("#"))


# ---------- knocking ----------

def _knock(hosts):
    """Sends the name question to every address, twice in case a phone was dozing. Returns the names that came back."""
    names = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setblocking(False)
        for _ in range(2):
            for i, host in enumerate(hosts):
                try:
                    s.sendto(NBSTAT, (host, 137))
                except OSError:
                    pass  # an address the system refuses to reach: skip it
                if i % 32 == 31:
                    time.sleep(0.02)  # a gentle pace, so as not to flood the router
                _collect(s, names)
            time.sleep(0.5)
        end = time.monotonic() + WAIT
        while time.monotonic() < end:
            _collect(s, names)
            time.sleep(0.05)
    return names


def _collect(s, names):
    while True:
        try:
            answer, (ip, _) = s.recvfrom(2048)
        except (BlockingIOError, InterruptedError):
            return
        except OSError:
            continue  # Windows reports here that a device without that service said no
        name = netbios_name(answer)
        if name:
            names[ip] = name


def netbios_name(answer):
    """The computer's own name in a NetBIOS status answer, or None."""
    try:
        _, at = dns_name(answer, 12)
        count = answer[at + 10]
        for i in range(count):
            entry = answer[at + 11 + i * 18:at + 29 + i * 18]
            flags = struct.unpack(">H", entry[16:18])[0]
            if entry[15] == 0 and not flags & 0x8000:  # a unique name of type 0: the computer itself
                return entry[:15].decode("latin-1").strip() or None
    except (IndexError, struct.error, ValueError):
        return None
    return None


def dns_name(message, at):
    """(name, position after it), following the compression pointers of DNS."""
    labels, end, jumps = [], None, 0
    while True:
        length = message[at]
        if length >= 0xC0:
            end = end or at + 2
            at = struct.unpack(">H", message[at:at + 2])[0] & 0x3FFF
            jumps += 1
            if jumps > 20:
                raise ValueError("loop")
            continue
        if length == 0:
            return ".".join(labels), end or at + 1
        labels.append(message[at + 1:at + 1 + length].decode("utf-8", "replace"))
        at += 1 + length


# ---------- names: the router, and each device itself ----------

def _ptr_question(ip):
    name = ".".join(reversed(ip.split("."))) + ".in-addr.arpa"
    body = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0"
    return secrets.token_bytes(2) + struct.pack(">5H", 0x0100, 1, 0, 0, 0) + body + struct.pack(">2H", 12, 1)


def ptr_answer(message):
    """(ip, name) from a reverse DNS answer, or None."""
    try:
        questions, answers = struct.unpack(">2H", message[4:8])
        at = 12
        for _ in range(questions):
            at = dns_name(message, at)[1] + 4
        for _ in range(answers):
            owner, at = dns_name(message, at)
            kind, _, _, length = struct.unpack(">HHIH", message[at:at + 10])
            at += 10
            if kind == 12 and owner.lower().endswith(".in-addr.arpa"):
                ip = ".".join(reversed(owner.split(".")[:4]))
                return ip, dns_name(message, at)[0]
            at += length
    except (IndexError, struct.error, ValueError):
        return None
    return None


def _ask_names(found, router):
    """Asks the router's DNS (it often knows the names it gave out) and each device's own mDNS (Apple, Linux, printers).
    """
    names = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setblocking(False)
        for ip in found:
            for target in ((router, 53), (ip, 5353)):
                try:
                    s.sendto(_ptr_question(ip), target)
                except OSError:
                    pass
        end = time.monotonic() + NAMES_WAIT
        while time.monotonic() < end:
            try:
                answer, _ = s.recvfrom(2048)
            except (BlockingIOError, InterruptedError):
                time.sleep(0.05)
                continue
            except OSError:
                continue
            got = ptr_answer(answer)
            if got and got[0] in found and got[0] not in names:
                name = clean_name(got[1], got[0])
                if name:
                    names[got[0]] = name
    return names


def clean_name(name, ip):
    """'Galaxy-S21.lan' -> 'Galaxy-S21'. Names the router made up from the address say nothing, so they are dropped."""
    first = name.rstrip(".").split(".")[0]
    if not first or all(part in first for part in ip.split(".")[2:]) or first.lower() in ("localhost", "unknown"):
        return None
    return first


# ---------- the table of neighbours the system keeps ----------

def _neighbours():
    """(ip, mac) of the devices that answered on the local network."""
    return _windows_neighbours() if WINDOWS else _linux_neighbours()


def _windows_neighbours():
    iphlp = ctypes.WinDLL("iphlpapi")
    table = ctypes.c_void_p()
    if iphlp.GetIpNetTable2(2, ctypes.byref(table)):
        return []
    try:
        count = ctypes.c_ulong.from_address(table.value).value
        raw = ctypes.string_at(table.value + 8, count * 88)  # MIB_IPNET_ROW2 is 88 bytes, after 8 of header
    finally:
        iphlp.FreeMibTable(table)
    found = []
    for i in range(count):
        row = raw[i * 88:(i + 1) * 88]
        length, state = struct.unpack_from("<II", row, 72)
        if struct.unpack_from("<H", row)[0] != 2 or length != 6 or state < 2:
            continue  # 0 unreachable, 1 still asking
        mac = _homenet.mac_text(row[40:46].hex())
        if _real(mac):
            found.append((socket.inet_ntoa(row[4:8]), mac))
    return found


def _linux_neighbours(path="/proc/net/arp"):
    try:
        with open(path) as f:
            rows = [line.split() for line in f.readlines()[1:]]
    except OSError:
        return []
    return [(r[0], _homenet.mac_text(r[3])) for r in rows
            if len(r) >= 4 and int(r[2], 16) & 2 and _real(_homenet.mac_text(r[3]))]


def _real(mac):
    """Not empty, not broadcast and not multicast."""
    return bool(mac) and mac != "00:00:00:00:00:00" and not int(mac[:2], 16) & 1


# ---------- in words ----------

def tell(data, lang):
    net, devices = data["network"], data["devices"]
    router = net["gateway"] if net else ""
    if data["refused"]:
        key = data["refused"]
        return {"level": "unknown", "headline": t(lang, f"devices.refused.{key}"),
                "summary": t(lang, f"devices.refused.{key}.detail", range=data["range"] or ""), "devices": [],
                "notes": []}
    cards = [_card(d, lang) for d in sorted(devices, key=lambda d: (not d["router"], not d["self"]))]
    unknown = sum(1 for c in cards if c["unknown"])
    others = len(devices) - 1
    notes = []
    if unknown:
        notes.append(t(lang, "devices.note.unknown" if unknown > 1 else "devices.note.unknown_one", n=unknown,
                       router=router))
    if any(d["random"] for d in devices):
        notes.append(t(lang, "devices.note.random"))
    notes.append(t(lang, "devices.note.maker"))
    notes.append(t(lang, "devices.note.missing"))
    return {"level": "ok", "headline": t(lang, "devices.headline" if others != 1 else "devices.headline_one", n=others),
            "summary": t(lang, "devices.summary", range=data["range"], seconds=number(data["seconds"], lang),
                         kind=t(lang, "devices.by_wifi" if net["wifi"] else "devices.by_cable")),
            "devices": cards, "notes": notes}


def _card(d, lang):
    tags = []
    if d["router"]:
        tags.append(t(lang, "devices.tag.router"))
    if d["self"]:
        tags.append(t(lang, "devices.tag.self"))
    if d["random"]:
        tags.append(t(lang, "devices.tag.random"))
    unknown = not (d["name"] or d["maker"] or d["self"] or d["router"])
    title = d["name"] or (t(lang, "devices.this") if d["self"] else t(lang, "devices.router") if d["router"]
                          else d["maker"] or t(lang, "devices.unknown_random" if d["random"] else "devices.unknown"))
    maker = t(lang, "devices.made_by", maker=d["maker"]) if d["maker"] and d["maker"] != title else ""
    return {"ip": d["ip"], "mac": d["mac"], "title": title, "maker": maker, "tags": tags, "unknown": unknown}


def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["summary"])
    for c in told["devices"]:
        extra = ", ".join(x for x in [c["maker"], *c["tags"]] if x)
        print(f"\n  {c['ip']:<16}{bold(c['title'])}" + (f"  ({extra})" if extra else ""))
        print(f"  {'':<16}{c['mac']}")
    for note in told["notes"]:
        print()
        paragraph(note)
