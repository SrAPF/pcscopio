"""Wi-Fi quality: the signal, the channel, and the neighbours' networks that share it.

It reads what the Wi-Fi adapter already knows. It doesn't search again, so it sends nothing over the air.
"""
import ctypes
import os
import re
import shutil
import subprocess
import threading
import time

from . import _homenet
from .console import bold, mark, paragraph
from .texts import number, t

WINDOWS = _homenet.WINDOWS
CACHE = 8           # seconds: the adapter refreshes its list of networks every minute or so
NEAR = -85          # dBm: weaker neighbours hardly bother
CHANNELS_24 = (1, 6, 11)  # the only three that don't overlap each other

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _read():
    adapter = _homenet.active()
    data = {"system": "windows" if WINDOWS else "linux", "cable": bool(adapter and not adapter["wifi"]),
            "online": adapter is not None, "radio": False, "connection": None, "networks": [], "denied": False,
            "partial": False, "gateway": adapter["gateway"] if adapter else None}
    try:
        (_windows if WINDOWS else _linux)(data, adapter)
    except (OSError, ValueError, AttributeError):
        pass  # no Wi-Fi service, or an answer we don't understand: say what we have
    for n in data["networks"]:
        n.update(_place(n))
    if data["connection"]:
        data["connection"].update(_place(data["connection"]))
        mine = data["connection"]
        for n in data["networks"]:
            n["mine"] = n["bssid"] == mine["bssid"] or bool(mine["ssid"]) and n["ssid"] == mine["ssid"]
    data["networks"].sort(key=lambda n: -(n["signal"] if n["signal"] is not None else -200))
    return data


def network(ssid=None, bssid="", signal=None, frequency=None, width=20, offset=0, center=None, **more):
    """One network. frequency and center in MHz; width of the whole channel, offset of the 40 MHz half (+1/-1)."""
    n = {"ssid": ssid, "bssid": bssid, "signal": signal, "frequency": frequency, "width": width, "offset": offset,
         "center": center, "mine": False}
    n.update(more)
    return n


def _place(n):
    """Band, channel and the stretch of the radio dial it covers (low, high in MHz)."""
    f = n["frequency"]
    if not f:
        return {"band": None, "channel": n.get("channel"), "low": None, "high": None}
    band = "2.4" if f < 2500 else "5" if f < 5925 else "6"
    if band == "2.4":
        channel = 14 if f == 2484 else (f - 2407) // 5
    else:
        channel = (f - 5000) // 5 if band == "5" else (f - 5950) // 5
    half = 11 if band == "2.4" else 10  # a 2.4 GHz channel spills 22 MHz wide
    if n["center"] and n["width"] >= 80:
        low, high = n["center"] - n["width"] // 2, n["center"] + n["width"] // 2
    elif n["width"] >= 40 and n["offset"]:
        low, high = (f - half, f + 20 + half) if n["offset"] > 0 else (f - 20 - half, f + half)
    else:
        low, high = f - half, f + half
    return {"band": band, "channel": channel, "low": low, "high": high}


def overlaps(a, b):
    return a["low"] is not None and b["low"] is not None and a["low"] < b["high"] and b["low"] < a["high"]


# ---------- Windows: the Native Wifi API, the same in every language ----------

class _Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]


class _Ssid(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("name", ctypes.c_ubyte * 32)]


class _Interface(ctypes.Structure):
    _fields_ = [("guid", _Guid), ("description", ctypes.c_wchar * 256), ("state", ctypes.c_uint)]


class _Association(ctypes.Structure):
    _fields_ = [("ssid", _Ssid), ("bss_type", ctypes.c_uint), ("bssid", ctypes.c_ubyte * 6), ("phy", ctypes.c_uint),
                ("phy_index", ctypes.c_ulong), ("quality", ctypes.c_ulong), ("rx", ctypes.c_ulong),
                ("tx", ctypes.c_ulong)]


class _Security(ctypes.Structure):
    _fields_ = [("enabled", ctypes.c_int), ("onex", ctypes.c_int), ("auth", ctypes.c_uint), ("cipher", ctypes.c_uint)]


class _Connection(ctypes.Structure):
    _fields_ = [("state", ctypes.c_uint), ("mode", ctypes.c_uint), ("profile", ctypes.c_wchar * 256),
                ("association", _Association), ("security", _Security)]


class _Bss(ctypes.Structure):
    _fields_ = [("ssid", _Ssid), ("phy_id", ctypes.c_ulong), ("bssid", ctypes.c_ubyte * 6), ("bss_type", ctypes.c_uint),
                ("phy", ctypes.c_uint), ("rssi", ctypes.c_long), ("quality", ctypes.c_ulong),
                ("domain", ctypes.c_ubyte),
                ("beacon", ctypes.c_ushort), ("timestamp", ctypes.c_ulonglong), ("host_timestamp", ctypes.c_ulonglong),
                ("capability", ctypes.c_ushort), ("frequency", ctypes.c_ulong), ("rates_length", ctypes.c_ulong),
                ("rates", ctypes.c_ushort * 126), ("ie_offset", ctypes.c_ulong), ("ie_size", ctypes.c_ulong)]


# dot11AuthAlgorithm and dot11CipherAlgorithm, as wlantypes.h numbers them
AUTH = {1: "open", 2: "wep", 3: "enterprise", 4: "wpa", 6: "enterprise", 7: "wpa2", 8: "enterprise", 9: "wpa3",
        10: "owe", 11: "enterprise"}
OLD_CIPHERS = (0x01, 0x02, 0x05, 0x100, 0x101)  # WEP and TKIP
GENERATIONS = {4: "a", 5: "b", 6: "g", 7: "4", 8: "5", 10: "6", 11: "7"}
OPENED = 7            # wlan_intf_opcode_current_connection
CHANNEL = 8           # wlan_intf_opcode_channel_number
RSSI = 0x10000102     # wlan_intf_opcode_rssi


def _windows(data, adapter):
    wlan = ctypes.WinDLL("wlanapi")
    wlan.WlanOpenHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong),
                                    ctypes.POINTER(ctypes.c_void_p)]
    wlan.WlanCloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    wlan.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    wlan.WlanEnumInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    wlan.WlanQueryInterface.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.c_uint, ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_void_p),
                                        ctypes.c_void_p]
    wlan.WlanGetNetworkBssList.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.c_void_p, ctypes.c_uint,
                                           ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    handle, version = ctypes.c_void_p(), ctypes.c_ulong()
    if wlan.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return  # the Wi-Fi service isn't running: a desktop without Wi-Fi
    try:
        listed = ctypes.c_void_p()
        if wlan.WlanEnumInterfaces(handle, None, ctypes.byref(listed)):
            return
        try:
            count = ctypes.c_uint.from_address(listed.value).value
            interfaces = (_Interface * count).from_address(listed.value + 8)
            chosen = sorted(interfaces, key=lambda i: i.state != 1)  # 1: connected first
            guids = [_Guid.from_buffer_copy(i.guid) for i in chosen]
            states = [i.state for i in chosen]
        finally:
            wlan.WlanFreeMemory(listed)
        if not guids:
            return
        data["radio"] = True
        guid = guids[0]

        def query(code, kind):
            size, answer = ctypes.c_ulong(), ctypes.c_void_p()
            if wlan.WlanQueryInterface(handle, ctypes.byref(guid), code, None, ctypes.byref(size),
                                       ctypes.byref(answer), None):
                return None
            try:
                return kind.from_buffer_copy(ctypes.string_at(answer.value, ctypes.sizeof(kind)))
            finally:
                wlan.WlanFreeMemory(answer)

        found = ctypes.c_void_p()
        error = wlan.WlanGetNetworkBssList(handle, ctypes.byref(guid), None, 3, False, None, ctypes.byref(found))
        if error == 5:  # ACCESS_DENIED: Windows 11 asks for the location permission first
            data["denied"] = True
        elif not error:
            try:
                data["networks"] = _windows_networks(found.value)
            finally:
                wlan.WlanFreeMemory(found)
        if states[0] != 1:
            return
        c = query(OPENED, _Connection)
        if not c:
            return
        a = c.association
        bssid = ":".join(f"{b:02X}" for b in a.bssid)
        same = next((n for n in data["networks"] if n["bssid"] == bssid), None)
        rssi = query(RSSI, ctypes.c_long)
        channel = query(CHANNEL, ctypes.c_ulong)
        ssid = bytes(a.ssid.name[:a.ssid.length]).decode("utf-8", "replace") or c.profile or None
        connection = network(
            ssid=ssid, bssid=bssid if any(a.bssid) else "",
            signal=rssi.value if rssi and rssi.value < 0 else (a.quality // 2 - 100 if a.quality else None),
            frequency=same["frequency"] if same else None, width=same["width"] if same else 20,
            offset=same["offset"] if same else 0, center=same["center"] if same else None,
            channel=channel.value if channel else None, generation=GENERATIONS.get(a.phy),
            receive=a.rx // 1000 or None, send=a.tx // 1000 or None,
            security=AUTH.get(c.security.auth, "unknown") if c.security.enabled or c.security.auth != 1 else "open",
            old_cipher=c.security.cipher in OLD_CIPHERS)
        if not connection["frequency"] and connection["channel"]:
            ch = connection["channel"]  # without the list, the channel number alone says the band
            connection["frequency"] = 2484 if ch == 14 else 2407 + ch * 5 if ch <= 13 else 5000 + ch * 5
        data["partial"] = not any(a.bssid) or not a.ssid.length
        data["connection"] = connection
    finally:
        wlan.WlanCloseHandle(handle, None)


def _windows_networks(address):
    count = ctypes.c_uint.from_address(address + 4).value
    entries = (_Bss * count).from_address(address + 8)
    found = []
    for i, e in enumerate(entries):
        start = address + 8 + i * ctypes.sizeof(_Bss)
        elements = ctypes.string_at(start + e.ie_offset, e.ie_size) if e.ie_size else b""
        found.append(network(
            ssid=bytes(e.ssid.name[:e.ssid.length]).decode("utf-8", "replace").strip("\0") or None,
            bssid=":".join(f"{b:02X}" for b in e.bssid), signal=e.rssi, frequency=e.frequency // 1000,
            generation=GENERATIONS.get(e.phy), **_width(elements)))
    return found


def _width(elements):
    """How wide the channel is, from the elements every router sends in its beacons (802.11 HT and VHT)."""
    width, offset, center = 20, 0, None
    i = 0
    while i + 2 <= len(elements):
        kind, length = elements[i], elements[i + 1]
        body = elements[i + 2:i + 2 + length]
        if kind == 61 and len(body) >= 2 and body[1] & 0x04 and body[1] & 0x03 in (1, 3):
            width, offset = 40, 1 if body[1] & 0x03 == 1 else -1
        elif kind == 192 and len(body) >= 3 and body[0] == 1 and body[1]:
            wide = body[2] and abs(body[2] - body[1]) == 8
            width, center = (160, 5000 + body[2] * 5) if wide else (80, 5000 + body[1] * 5)
        i += 2 + length
    return {"width": width, "offset": offset, "center": center}


# ---------- Linux: NetworkManager, or the kernel's own file ----------

def _linux(data, adapter):
    radios = [name for name in _listdir("/sys/class/net") if os.path.isdir(f"/sys/class/net/{name}/wireless")]
    data["radio"] = bool(radios)
    program = shutil.which("nmcli")
    if program:
        out = _run([program, "-t", "-f", "IN-USE,SSID,BSSID,CHAN,FREQ,RATE,SIGNAL,SECURITY", "device", "wifi",
                    "list", "--rescan", "no"])
        for line in out.splitlines():
            fields = [f.replace("\\:", ":").replace("\\\\", "\\") for f in re.split(r"(?<!\\):", line)]
            if len(fields) != 8:
                continue
            used, ssid, bssid, _, freq, rate, quality, security = fields
            data["radio"] = True
            n = network(ssid=ssid or None, bssid=bssid.upper(), frequency=_digits(freq),
                        signal=_digits(quality) // 2 - 100 if _digits(quality) is not None else None)
            data["networks"].append(n)
            if used.strip() == "*":
                data["connection"] = dict(n, receive=_digits(rate), send=None, generation=None,
                                          security=_linux_security(security), old_cipher=False)
        if data["networks"]:
            return
    # Without NetworkManager: the signal of the connected network, from the kernel.
    try:
        with open("/proc/net/wireless") as f:
            rows = [line.split() for line in f.readlines()[2:]]
    except OSError:
        return
    for row in rows:
        if adapter and row and row[0].rstrip(":") == adapter["name"] and len(row) > 3:
            level = _digits(row[3].rstrip("."))
            data["connection"] = network(signal=-abs(level) if level else None, security="unknown",
                                         receive=None, send=None, generation=None, old_cipher=False)
            data["partial"] = True


def _linux_security(text):
    words = text.split()
    if not words:
        return "open"
    if "802.1X" in words:
        return "enterprise"
    for key, name in (("WPA3", "wpa3"), ("WPA2", "wpa2"), ("WPA1", "wpa"), ("WEP", "wep"), ("OWE", "owe")):
        if key in words:
            return name
    return "unknown"


def _digits(text):
    found = re.search(r"-?\d+", text or "")
    return int(found.group()) if found else None


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def _run(arguments):
    try:
        r = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                           timeout=5, env=dict(os.environ, LC_ALL="C"))
        return r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ---------- in words ----------

def quality(dbm):
    """The 0-100 scale Windows and NetworkManager show, from the signal in dBm."""
    return None if dbm is None else max(0, min(100, 2 * (dbm + 100)))


def strength(dbm):
    if dbm is None:
        return None
    return "excellent" if dbm >= -55 else "good" if dbm >= -67 else "fair" if dbm >= -75 else "weak"


def _name(n, lang):
    return n["ssid"] or t(lang, "wifi.hidden")


def sharing(mine, networks):
    """The neighbours' networks whose channel overlaps mine, strong enough to matter, one per name."""
    found = {}
    for n in networks:
        if not n["mine"] and n["signal"] is not None and n["signal"] >= NEAR and overlaps(mine, n):
            key = n["ssid"] or n["bssid"]
            found[key] = max(found.get(key, -200), n["signal"])
    return found


def best_channel(networks):
    """The 2.4 GHz channel among 1, 6 and 11 with the fewest neighbours: (channel, how many)."""
    counts = []
    for channel in CHANNELS_24:
        f = 2407 + channel * 5
        counts.append((len(sharing({"low": f - 11, "high": f + 11}, networks)), channel))
    count, channel = min(counts)
    return channel, count


def tell(data, lang):
    c, advice, notes = data["connection"], [], []
    networks = data["networks"]
    if data["denied"]:
        notes.append(t(lang, "wifi.note.location"))
    elif networks and data["system"] == "windows":
        notes.append(t(lang, "wifi.note.list"))
    if data["system"] == "linux" and data["radio"] and not networks:
        notes.append(t(lang, "wifi.note.linux"))
    told = {"level": "ok", "connection": None, "advice": advice, "notes": notes, "networks": []}
    if c:
        told["connection"] = _tell_connection(c, lang)
        advice += _advise(c, networks, data["gateway"], lang)
        shared = sharing(c, networks) if c["low"] is not None else {}
    else:
        shared = {}
    for n in networks[:40]:
        bars = quality(n["signal"])
        told["networks"].append({
            "name": _name(n, lang), "mine": n["mine"], "shares": (n["ssid"] or n["bssid"]) in shared,
            "quality": bars,
            "where": t(lang, "wifi.where", band=(n["band"] or "?").replace(".", "," if lang == "es" else "."),
                       channel=n["channel"] or "?"),
            "signal_text": t(lang, "wifi.strength." + strength(n["signal"])) if n["signal"] is not None else "?"})
    worst = next((a for level in ("critical", "warning") for a in advice if a["level"] == level), None)
    if c:
        told["level"] = worst["level"] if worst else "ok"
        told["headline"] = worst["title"] if worst else t(lang, "wifi.headline.fine")
    elif data["cable"]:
        told["headline"] = t(lang, "wifi.headline.cable")
        told["level"] = "unknown"
    elif data["radio"]:
        told["headline"] = t(lang, "wifi.headline.off")
        told["level"] = "unknown"
    else:
        told["headline"] = t(lang, "wifi.headline.none" if data["online"] else "wifi.headline.offline")
        told["level"] = "unknown"
    crowded = any(a["id"] in ("move", "crowded24", "crowded5") for a in advice)  # the headline already says it
    told["summary"] = t(lang, "wifi.summary", n=len(shared)) if c and c["band"] and not crowded else ""
    return told


def _tell_connection(c, lang):
    facts = []
    if c["signal"] is not None:
        facts.append([t(lang, "wifi.fact.signal"), t(lang, "wifi.signal", words=t(lang, "wifi.strength." + strength(
            c["signal"])), dbm=c["signal"])])
    if c["band"]:
        facts.append([t(lang, "wifi.fact.band"), t(lang, "wifi.band." + c["band"])])
    if c.get("channel"):
        width = t(lang, "wifi.width", mhz=c["width"]) if c["width"] > 20 else ""
        facts.append([t(lang, "wifi.fact.channel"), f"{c['channel']}{width}"])
    if c.get("receive"):
        facts.append([t(lang, "wifi.fact.speed"), t(lang, "wifi.speed", down=number(c["receive"], lang),
                                                    up=number(c["send"], lang) if c.get("send") else "?")])
    if c.get("generation"):
        facts.append([t(lang, "wifi.fact.generation"), t(lang, "wifi.generation." + c["generation"])])
    facts.append([t(lang, "wifi.fact.security"), t(lang, "wifi.security." + c["security"])])
    return {"name": c["ssid"] or t(lang, "wifi.hidden"), "quality": quality(c["signal"]),
            "level": {"weak": "warning", "fair": "warning"}.get(strength(c["signal"]), "ok"),
            "quality_text": "" if c["signal"] is None else t(lang, "wifi.strength." + strength(c["signal"])),
            "facts": facts}


def _advise(c, networks, gateway, lang):
    advice = []

    def add(level, key, **values):
        advice.append({"level": level, "id": key, "title": t(lang, f"wifi.advice.{key}", **values),
                       "detail": t(lang, f"wifi.advice.{key}.detail", **values)})

    power = strength(c["signal"])
    if power in ("weak", "fair"):
        add("warning", power)
    router = gateway or "192.168.1.1"
    shared = sharing(c, networks) if c["low"] is not None else {}
    five = any(n["mine"] and n["band"] in ("5", "6") for n in networks)
    if c["band"] == "2.4" and len(shared) >= 3:
        channel, count = best_channel(networks)
        if channel != c["channel"] and count < len(shared):
            add("warning", "move", n=len(shared), channel=c["channel"], best=channel, router=router)
        else:
            add("warning", "crowded24", n=len(shared), channel=c["channel"], router=router)
    elif c["band"] in ("5", "6") and len(shared) >= 3:
        add("warning", "crowded5", n=len(shared), channel=c["channel"], router=router)
    if c["band"] == "2.4" and five:
        add("warning" if len(shared) >= 3 else "ok", "five")
    security = c["security"]
    if security == "wep":
        add("critical", "wep", router=router)
    elif security == "open":
        add("warning", "open")
    elif security == "wpa" or c.get("old_cipher"):
        add("warning", "old_security", router=router)
    if c.get("generation") in ("a", "b", "g"):
        add("warning", "old_standard")
    return [a for a in advice if a["level"] != "ok"] + [a for a in advice if a["level"] == "ok"]


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    c = told["connection"]
    if c:
        print("\n" + bold(c["name"]))
        for label, value in c["facts"]:
            print(f"    {label}: {value}")
    for a in told["advice"]:
        print()
        print(f"{mark(a['level']) if a['level'] in ('warning', 'critical') else '  '}  {a['title']}")
        paragraph(a["detail"], 4)
    if told["networks"]:
        print("\n" + bold(t(lang, "wifi.nearby")))
        for n in told["networks"] if everything else told["networks"][:12]:
            tag = t(lang, "wifi.tag.mine") if n["mine"] else t(lang, "wifi.tag.shares") if n["shares"] else ""
            print(f"  {n['signal_text']:<12} {n['where']:<22} {n['name']}" + (f"  ({tag})" if tag else ""))
    for note in told["notes"]:
        print()
        paragraph(note)
