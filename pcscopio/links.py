"""Full speed? Links that run slower than they could: the network cable, the Wi-Fi band, USB 3 devices and disks.

It reads what the system already knows about each link. It sends nothing and changes nothing.
"""
import ctypes
import glob
import os
import re
import socket
import struct
import threading
import time

from . import _devices, _homenet, _security, wifi
from .console import bold, mark, paragraph
from .texts import t

WINDOWS = _homenet.WINDOWS
CACHE = 30  # seconds: links rarely change, and asking Windows about adapters takes a moment
USB_SPEEDS = {0: "low", 1: "full", 2: "high", 3: "super"}
USB_ORDER = ("low", "full", "high", "super", "super_plus")
# Standard *SpeedDuplex values of Windows network drivers; others vary between makers, so they mean "unknown".
SPEED_DUPLEX = {1: 10, 2: 10, 3: 100, 4: 100, 5: 1000, 6: 1000, 7: 10000}
# ethtool's "supported" bits that say a top speed for sure (Linux).
ETHTOOL_BITS = {0: 10, 1: 10, 2: 100, 3: 100, 4: 1000, 5: 1000, 12: 10000, 15: 2500, 17: 1000, 18: 10000, 19: 10000}

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _read():
    data = {"system": "windows" if WINDOWS else "linux", "network": [], "usb": [], "usb_read": False, "disks": [],
            "disks_read": False}
    for read in (_network, _usb, _disks):
        try:
            read(data)
        except (OSError, ValueError, AttributeError, TypeError):
            pass  # what could not be read is reported as not checked
    return data


def adapter(name, kind, connected, speed=None, most=None, full_duplex=None, partner=None, band=None,
            rate=None, five=False):
    """One network adapter. Speeds in Mb/s; most is its top speed only when known for sure."""
    return {"name": name, "kind": kind, "connected": connected, "speed": speed, "most": most,
            "full_duplex": full_duplex, "partner": partner, "band": band, "rate": rate, "five": five}


def top_from_name(description):
    """The top speed an adapter's own name promises, or None. Names only count when they say it plainly."""
    text = description or ""
    if re.search(r"\b10\s?G(b|bE|BASE|igabit)?\b|10-Gigabit", text, re.I):
        return 10000
    if re.search(r"\b2\.5\s?G(b|bE|BASE|igabit)?\b|\b2500\b", text, re.I):
        return 2500
    if re.search(r"Gigabit|\bGbE\b|\b1000\s?(Base|Mb)", text, re.I):
        return 1000
    return None


def _network(data):
    found = _windows_network() if WINDOWS else _linux_network()
    radio = wifi.look() if any(a["kind"] == "wifi" and a["connected"] for a in found) else None
    c = radio and radio.get("connection")
    for a in found:
        if a["kind"] == "wifi" and c:
            a["band"], a["rate"] = c.get("band"), c.get("receive")
            a["five"] = c.get("band") == "2.4" and any(n["mine"] and n.get("band") in ("5", "6")
                                                         for n in radio["networks"])
    data["network"] = found


def _windows_network():
    answer = _security.powershell(
        "$a = Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetAdapter | "
        "Where-Object { $_.HardwareInterface -and -not $_.Virtual } | "
        "Select-Object Name, InterfaceDescription, Speed, NdisPhysicalMedium, FullDuplex, MediaConnectState\n"
        "$s = Get-CimInstance -Namespace root/StandardCimv2 -ClassName MSFT_NetAdapterAdvancedPropertySettingData "
        "-Filter \"RegistryKeyword='*SpeedDuplex'\" | Select-Object Name, ValidRegistryValues\n"
        "@{adapters = @($a); speeds = @($s)} | ConvertTo-Json -Depth 4", timeout=20)
    if not isinstance(answer, dict):
        raise OSError("no answer")
    speeds = {s.get("Name"): _security.as_list(s.get("ValidRegistryValues"))
              for s in _security.as_list(answer.get("speeds")) if isinstance(s, dict)}
    found = []
    for a in _security.as_list(answer.get("adapters")):
        if not isinstance(a, dict):
            continue
        medium = a.get("NdisPhysicalMedium")
        kind = "ethernet" if medium == 14 else "wifi" if medium in (1, 9) else None
        if not kind:
            continue
        connected = a.get("MediaConnectState") == 1
        speed = a.get("Speed") if connected and isinstance(a.get("Speed"), int) else None
        found.append(adapter(a.get("InterfaceDescription") or a.get("Name") or "?", kind, connected,
                             speed=speed // 1000000 if speed else None,
                             most=most_speed(speeds.get(a.get("Name")), a.get("InterfaceDescription")),
                             full_duplex=a.get("FullDuplex") if isinstance(a.get("FullDuplex"), bool) else None))
    return found


def most_speed(values, description):
    """The top speed from the driver's list of speeds, or else from a plain name. None when not sure."""
    codes = []
    for v in values or []:
        try:
            codes.append(int(v))
        except (TypeError, ValueError):
            return top_from_name(description)
    codes = [c for c in codes if c]  # 0 is "choose by itself"
    if codes and all(c in SPEED_DUPLEX for c in codes):
        return max(SPEED_DUPLEX[c] for c in codes)
    return top_from_name(description)


def _linux_network(root="/sys/class/net"):
    found = []
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        if not os.path.exists(os.path.join(folder, "device")):
            continue  # virtual: bridges, tunnels, containers
        kind = "wifi" if os.path.isdir(os.path.join(folder, "wireless")) else "ethernet"
        connected = (_devices.read(folder + "/operstate") or "") == "up"
        speed = _number(_devices.read(folder + "/speed")) if connected else None
        duplex = _devices.read(folder + "/duplex") if connected else None
        most, partner = _ethtool(name) if kind == "ethernet" else (None, None)
        found.append(adapter(name, kind, connected, speed=speed if speed and speed > 0 else None, most=most,
                             full_duplex={"full": True, "half": False}.get(duplex or ""), partner=partner))
    return found


def _ethtool(name):
    """(top speed of the adapter, top speed the other end offers) from the kernel, without administrator rights."""
    import fcntl
    answer = ctypes.create_string_buffer(struct.pack("<I", 1) + bytes(40))  # ETHTOOL_GSET
    request = bytearray(struct.pack("16sP", name.encode()[:15], ctypes.addressof(answer)).ljust(40, b"\0"))
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            fcntl.ioctl(s.fileno(), 0x8946, request)  # SIOCETHTOOL
    except OSError:
        return None, None
    supported = struct.unpack_from("<I", answer.raw, 4)[0]
    partner = struct.unpack_from("<I", answer.raw, 32)[0]
    return ethtool_top(supported), ethtool_top(partner)


def ethtool_top(mask):
    return max((speed for bit, speed in ETHTOOL_BITS.items() if mask >> bit & 1), default=None)


def _number(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


# ---------- USB ----------

def usb_device(name, speed, capable, inside):
    """One USB device: the speed it runs at now, and the top one it says it could run at (None if it doesn't say)."""
    return {"name": name, "speed": speed, "capable": capable, "inside": inside}


def _usb(data):
    data["usb"] = _windows_usb() if WINDOWS else _linux_usb()
    data["usb_read"] = True


def _windows_usb():
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32")
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    names = _windows_names()
    found = []
    for path in _hubs():
        # Reading a hub's ports needs no administrator rights; write access is how Windows asks to be opened.
        hub = k32.CreateFileW(path, 0x40000000, 2, None, 3, 0, None)  # GENERIC_WRITE, FILE_SHARE_WRITE
        if hub in (None, wintypes.HANDLE(-1).value):
            continue
        try:
            got = wintypes.DWORD()
            info = ctypes.create_string_buffer(256)
            if not k32.DeviceIoControl(hub, 0x220454, None, 0, info, 256, ctypes.byref(got), None):
                continue  # IOCTL_USB_GET_HUB_INFORMATION_EX
            ports = struct.unpack_from("<H", info.raw, 4)[0]
            for port in range(1, min(ports, 64) + 1):
                one = ctypes.create_string_buffer(struct.pack("<I", port), 512)
                if not k32.DeviceIoControl(hub, 0x220448, one, 512, one, 512, ctypes.byref(got), None):
                    continue  # IOCTL_USB_GET_NODE_CONNECTION_INFORMATION_EX
                raw = one.raw
                if struct.unpack_from("<I", raw, 31)[0] != 1 or raw[24]:
                    continue  # nothing connected there, or another hub (its own ports are read on their own)
                vid, pid = struct.unpack_from("<HH", raw, 12)
                v2 = ctypes.create_string_buffer(struct.pack("<IIII", port, 16, 7, 0), 16)
                flags = None
                if k32.DeviceIoControl(hub, 0x22045C, v2, 16, v2, 16, ctypes.byref(got), None):
                    flags = struct.unpack_from("<I", v2.raw, 12)[0]  # IOCTL_..._INFORMATION_EX_V2
                speed = USB_SPEEDS.get(raw[23])
                if flags is not None and flags & 4:
                    speed = "super_plus"
                name, inside = names.get(f"{vid:04x}:{pid:04x}", (None, False))
                found.append(usb_device(name or _devices.vendor(f"{vid:04x}"), speed, capable(flags), inside))
        finally:
            k32.CloseHandle(hub)
    return found


def capable(flags):
    """The top speed a device says it can do, from the flags Windows gives (None if Windows didn't say)."""
    if flags is None:
        return None
    return "super_plus" if flags & 8 else "super" if flags & 2 else "high_or_less"


def _hubs():
    """The device paths of every USB hub, the computer's own and the ones plugged in."""
    cfg = ctypes.WinDLL("cfgmgr32")
    guid = ctypes.create_string_buffer(bytes.fromhex("880e8af10cc3d0118815" + "00a0c906bed8"), 16)
    size = ctypes.c_ulong()
    if cfg.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), guid, None, 0) or not size.value:
        return []
    listed = ctypes.create_unicode_buffer(size.value)
    if cfg.CM_Get_Device_Interface_ListW(guid, None, listed, size.value, 0):
        return []
    return [p for p in listed[:size.value].split("\0") if p]


def _windows_names():
    """{vid:pid: (name, built in)} of the USB devices plugged in now."""
    names = {}
    for d in _devices.devices():
        vid, pid, _ = _devices.usb_ids(d)
        if d["present"] and vid and "&MI_" not in d["id"].upper() and d["id"].upper().startswith("USB\\"):
            names[f"{vid}:{pid}"] = (d.get("told") or d.get("name") or d.get("desc"),
                                     d.get("container") in ("", _devices.HERE))
    return names


def _linux_usb(root="/sys/bus/usb/devices"):
    found = []
    for d in _devices.linux_usb(root):
        if d["class"] == "09":
            continue  # hubs
        folder = os.path.join(root, d["id"])
        speed = linux_speed(_devices.read(folder + "/speed"))
        version = _devices.read(folder + "/version") or ""
        match = re.match(r"\s*(\d+)\.", version)
        could = "super" if match and int(match.group(1)) >= 3 else None
        found.append(usb_device(d["product"] or d["maker"] or _devices.vendor(d["vid"]), speed, could,
                                d["removable"] == "fixed"))
    return found


def linux_speed(text):
    value = {"1.5": "low", "12": "full", "480": "high", "5000": "super"}.get((text or "").strip())
    if value is None and (_number(text) or 0) >= 10000:
        value = "super_plus"
    return value


# ---------- disks (Linux only) ----------

def _disks(data):
    if WINDOWS:
        return
    for folder in sorted(glob.glob("/sys/class/nvme/nvme*")):
        pci = os.path.join(folder, "device")
        now, most = _gts(_devices.read(pci + "/current_link_speed")), _gts(_devices.read(pci + "/max_link_speed"))
        lanes = _number(_devices.read(pci + "/current_link_width"))
        lanes_most = _number(_devices.read(pci + "/max_link_width"))
        if now and most and lanes and lanes_most:
            data["disks"].append({"name": _devices.read(folder + "/model") or os.path.basename(folder),
                                  "kind": "nvme", "now": now, "most": most, "lanes": lanes, "lanes_most": lanes_most})
    for block in sorted(glob.glob("/sys/block/sd*")):
        if _devices.read(block + "/queue/rotational") != "0":
            continue  # spinning disks can't fill even an older link
        port = re.search(r"/ata(\d+)/", os.path.realpath(block))
        if not port:
            continue
        link = f"/sys/class/ata_link/link{port.group(1)}"
        now, most = _gbps(_devices.read(link + "/sata_spd")), _gbps(_devices.read(link + "/hw_sata_spd_limit"))
        if now and most:
            data["disks"].append({"name": _devices.read(block + "/device/model") or os.path.basename(block),
                                  "kind": "sata", "now": now, "most": most, "lanes": None, "lanes_most": None})
    data["disks_read"] = True


def _gts(text):
    """'8.0 GT/s PCIe' -> 8.0"""
    match = re.match(r"\s*([\d.]+)\s*GT/s", text or "")
    return float(match.group(1)) if match else None


def _gbps(text):
    """'6.0 Gbps' -> 6.0"""
    match = re.match(r"\s*([\d.]+)\s*Gbps", text or "")
    return float(match.group(1)) if match else None


# ---------- in words ----------

def rate(mbps, lang):
    """100 -> '100 Mb/s', 2500 -> '2.5 Gb/s'."""
    if mbps >= 1000:
        value = f"{mbps / 1000:g}"
        return (value.replace(".", ",") if lang == "es" else value) + " Gb/s"
    return f"{mbps:g} Mb/s"


PCIE = {2.5: 1, 5.0: 2, 8.0: 3, 16.0: 4, 32.0: 5, 64.0: 6}


def tell(data, lang):
    findings, fine, unknown = [], [], []

    def find(key, **values):
        findings.append({"level": "warning", "id": key, "title": t(lang, f"links.find.{key}", **values),
                         "now": t(lang, f"links.find.{key}.now", **values),
                         "cause": t(lang, f"links.find.{key}.cause", **values),
                         "try": t(lang, f"links.find.{key}.try", **values)})

    for a in data["network"]:
        if not a["connected"]:
            continue
        name = a["name"]
        if a["kind"] == "wifi":
            if a["five"]:
                find("band", name=name, rate=rate(a["rate"], lang) if a["rate"] else "?")
            elif a["band"]:
                band = a["band"].replace(".", ",") if lang == "es" else a["band"]
                fine.append(t(lang, "links.fine.wifi", name=name, band=band,
                              rate=rate(a["rate"], lang) if a["rate"] else "?"))
            else:
                unknown.append(t(lang, "links.unknown.wifi", name=name))
            continue
        speed = a["speed"]
        if not speed:
            unknown.append(t(lang, "links.unknown.ethernet", name=name))
            continue
        if a["full_duplex"] is False:
            find("half", name=name, now=rate(speed, lang))
        if a["most"] and speed < a["most"]:
            other = a["partner"] is not None and a["partner"] <= speed
            find("other_end" if other else "ethernet", name=name, now=rate(speed, lang), most=rate(a["most"], lang))
        elif a["most"]:
            fine.append(t(lang, "links.fine.ethernet", name=name, now=rate(speed, lang)))
        else:
            unknown.append(t(lang, "links.unknown.most", name=name, now=rate(speed, lang)))
    usb_fine = 0
    for d in data["usb"]:
        name = d["name"] or t(lang, "links.usb.unnamed")
        if d["inside"] or not d["speed"]:
            continue
        if d["capable"] in ("super", "super_plus") and USB_ORDER.index(d["speed"]) < USB_ORDER.index("super"):
            find("usb2", name=name, now=t(lang, f"links.usb.{d['speed']}"))
        elif d["capable"] == "super_plus" and d["speed"] == "super":
            find("usb_plus", name=name)
        elif d["capable"] is not None:
            usb_fine += 1
    if usb_fine:
        fine.append(t(lang, "links.fine.usb" if usb_fine > 1 else "links.fine.usb_one", n=usb_fine))
    for d in data["disks"]:
        slower = d["now"] < d["most"] or (d["lanes"] or 0) < (d["lanes_most"] or 0)
        if d["kind"] == "nvme":
            values = {"name": d["name"], "gen": PCIE.get(d["now"], "?"), "gen_most": PCIE.get(d["most"], "?"),
                      "lanes": d["lanes"], "lanes_most": d["lanes_most"]}
            if slower:
                find("nvme", **values)
            else:
                fine.append(t(lang, "links.fine.nvme", **values))
        elif slower:
            find("sata", name=d["name"], now=f"{d['now']:g}", most=f"{d['most']:g}")
        else:
            fine.append(t(lang, "links.fine.sata", name=d["name"], now=f"{d['now']:g}"))
    outside = sum(1 for d in data["usb"] if not d["inside"])
    checked = [t(lang, "links.checked.usb." + (data["system"] if outside else "none"), n=outside) if data["usb_read"]
               else t(lang, "links.checked.no_usb")]
    checked.append(t(lang, "links.checked.disks." + data["system"])
                   if data["disks_read"] or data["system"] == "windows" else t(lang, "links.checked.no_disks"))
    if not data["network"]:
        checked.insert(0, t(lang, "links.checked.no_network"))
    n = len(findings)
    if n:
        headline = t(lang, "links.headline" if n > 1 else "links.headline_one", n=n)
    elif fine:
        headline = t(lang, "links.headline.fine")
    else:
        headline = t(lang, "links.headline.nothing")
    return {"level": "warning" if n else "ok" if fine else "unknown", "headline": headline, "findings": findings,
            "fine": fine, "unknown": unknown, "checked": checked}


def show(told, lang, everything):
    print(bold(told["headline"]))
    for f in told["findings"]:
        print()
        print(f"{mark('warning')}  {f['title']}")
        for line in (f["now"], f["cause"], f["try"]):
            paragraph(line, 4)
    for title, lines in ((t(lang, "links.fine_title"), told["fine"]),
                         (t(lang, "links.unknown_title"), told["unknown"])):
        if lines:
            print("\n" + bold(title))
            for line in lines:
                paragraph("- " + line, 2)
    print()
    for line in told["checked"]:
        paragraph(line)
