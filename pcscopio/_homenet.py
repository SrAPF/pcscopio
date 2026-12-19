"""The network adapter that leads to the internet, shared by the home network screens (devices, wifi, traffic).

It only reads tables the system keeps: no packets, no administrator rights.
"""
import ctypes
import ipaddress
import os
import socket
import struct
import sys

import psutil

WINDOWS = sys.platform == "win32"
WIFI_TYPE = 71  # IF_TYPE_IEEE80211


def active():
    """{"name", "ip", "prefix", "mac", "gateway", "wifi", "guid"} of the adapter with the default route, or None."""
    route = _windows_route() if WINDOWS else _linux_route()
    if not route:
        return None
    name, gateway, wifi, guid = route
    for a in psutil.net_if_addrs().get(name, []):
        if a.family == socket.AF_INET and a.netmask and not a.address.startswith("169.254."):
            prefix = ipaddress.ip_network(f"0.0.0.0/{a.netmask}").prefixlen
            mac = next((m.address for m in psutil.net_if_addrs()[name] if m.family == psutil.AF_LINK), "")
            return {"name": name, "ip": a.address, "prefix": prefix, "mac": mac_text(mac), "gateway": gateway,
                    "wifi": wifi, "guid": guid}
    return None


def mac_text(mac):
    """'d8-80-83-06-e5-17' or 'D880...' -> 'D8:80:83:06:E5:17'."""
    digits = "".join(c for c in mac.upper() if c in "0123456789ABCDEF")
    return ":".join(digits[i:i + 2] for i in range(0, len(digits), 2)) if len(digits) == 12 else ""


# ---------- Windows ----------

def _windows_route():
    """(friendly name, gateway, is Wi-Fi, adapter GUID) from the routing table and the adapter list."""
    iphlp = ctypes.WinDLL("iphlpapi")
    size = ctypes.c_ulong(0)
    iphlp.GetIpForwardTable(None, ctypes.byref(size), False)
    table = ctypes.create_string_buffer(size.value or 4)
    if iphlp.GetIpForwardTable(table, ctypes.byref(size), False):
        return None
    count = struct.unpack_from("<I", table.raw)[0]
    defaults = []
    for i in range(count):
        dest, mask, _, hop, index, *_, metric = struct.unpack_from("<10I", table.raw, 4 + i * 56)
        if dest == 0 and mask == 0 and hop:
            defaults.append((metric, index, socket.inet_ntoa(struct.pack("<I", hop))))
    adapters = _windows_adapters(iphlp)
    for _, index, gateway in sorted(defaults):
        if index in adapters:
            name, kind, guid = adapters[index]
            return name, gateway, kind == WIFI_TYPE, guid
    return None


def _windows_adapters(iphlp):
    """{interface index: (friendly name, type, GUID)}"""
    class Adapter(ctypes.Structure):
        pass
    Adapter._fields_ = [("length", ctypes.c_ulong), ("index", ctypes.c_ulong), ("next", ctypes.POINTER(Adapter)),
                        ("guid", ctypes.c_char_p), ("unicast", ctypes.c_void_p), ("anycast", ctypes.c_void_p),
                        ("multicast", ctypes.c_void_p), ("dns", ctypes.c_void_p), ("suffix", ctypes.c_wchar_p),
                        ("description", ctypes.c_wchar_p), ("name", ctypes.c_wchar_p),
                        ("address", ctypes.c_ubyte * 8), ("address_length", ctypes.c_ulong), ("flags", ctypes.c_ulong),
                        ("mtu", ctypes.c_ulong), ("type", ctypes.c_ulong)]
    size = ctypes.c_ulong(16384)
    for _ in range(3):
        buffer = ctypes.create_string_buffer(size.value)
        # 2 = IPv4; 0x0E skips anycast, multicast and DNS servers, which aren't needed here.
        result = iphlp.GetAdaptersAddresses(2, 0x0E, None, buffer, ctypes.byref(size))
        if result != 111:  # ERROR_BUFFER_OVERFLOW: try again with the size it asked for
            break
    if result:
        return {}
    found, item = {}, ctypes.cast(buffer, ctypes.POINTER(Adapter))
    while item:
        a = item.contents
        found[a.index] = (a.name or "", a.type, (a.guid or b"").decode("ascii", "replace"))
        item = a.next
    return found


# ---------- Linux ----------

def _linux_route(path="/proc/net/route"):
    try:
        with open(path) as f:
            rows = [line.split() for line in f.readlines()[1:]]
    except OSError:
        return None
    rows = sorted((int(r[6]), r[0], r[2]) for r in rows if len(r) > 7 and r[1] == "00000000" and r[2] != "00000000")
    if not rows:
        return None
    _, name, hop = rows[0]
    gateway = socket.inet_ntoa(struct.pack("<I", int(hop, 16)))
    wifi = os.path.isdir(f"/sys/class/net/{name}/wireless") or os.path.exists(f"/sys/class/net/{name}/phy80211")
    return name, gateway, wifi, ""
