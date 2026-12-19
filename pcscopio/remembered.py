"""Saved Wi-Fi: the networks this computer remembers, and the ones that put it at risk.

The danger is an open network the computer joins by itself: anyone can make a network with the same name, and the
computer joins it without asking. It never reads a password: on Windows it asks for each profile without its key and
throws the key part away unread; on Linux it asks NetworkManager only for settings that aren't secret.
"""
import ctypes
import os
import re
import shutil
import subprocess
import threading
import time
import xml.etree.ElementTree as ElementTree

from . import _homenet, wifi
from .console import bold, paragraph
from .texts import t

WINDOWS = _homenet.WINDOWS
CACHE = 30            # seconds: saved networks change rarely

# What Windows writes in <authentication>, and how risky each is.
AUTH = {"open": "open", "shared": "wep", "wpa": "wpa", "wpapsk": "wpa", "wpa2": "enterprise", "wpa2psk": "wpa2",
        "wpa3": "enterprise", "wpa3ent": "enterprise", "wpa3ent192": "enterprise", "wpa3sae": "wpa3", "owe": "owe"}
# What NetworkManager writes in key-mgmt.
KEY_MGMT = {"none": "wep", "ieee8021x": "wep", "wpa-psk": "wpa2", "sae": "wpa3", "owe": "owe", "wpa-eap": "enterprise",
            "wpa-eap-suite-b-192": "enterprise"}
POLICY, USER = 1, 2   # WLAN_PROFILE_GROUP_POLICY and WLAN_PROFILE_USER

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _read():
    data = {"system": "windows" if WINDOWS else "linux", "radio": False, "readable": False, "networks": []}
    try:
        (_windows if WINDOWS else _linux)(data)
    except (OSError, ValueError, AttributeError):
        pass  # no Wi-Fi service, or an answer we don't understand: say what we have
    try:
        now = wifi.look()
    except (OSError, ValueError, AttributeError):
        now = None
    if now:
        mine = (now.get("connection") or {}).get("ssid")
        near = {n["ssid"] for n in now.get("networks", []) if n.get("ssid")}
        for n in data["networks"]:
            n["now"] = bool(mine) and n["ssid"] == mine
            n["near"] = n["ssid"] in near
    data["networks"].sort(key=lambda n: (n["name"] or "").lower())
    return data


def saved(name, ssid=None, security="unknown", old_cipher=False, auto=None, hidden=False, policy=False):
    return {"name": name, "ssid": ssid if ssid is not None else name, "security": security, "old_cipher": old_cipher,
            "auto": auto, "hidden": hidden, "policy": policy, "now": False, "near": False}


# ---------- Windows: the Native Wifi API ----------

class _ProfileInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_wchar * 256), ("flags", ctypes.c_ulong)]


def _windows(data):
    api = ctypes.WinDLL("wlanapi")
    api.WlanOpenHandle.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong),
                                   ctypes.POINTER(ctypes.c_void_p)]
    api.WlanCloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    api.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    api.WlanEnumInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    api.WlanGetProfileList.argtypes = [ctypes.c_void_p, ctypes.POINTER(wifi._Guid), ctypes.c_void_p,
                                       ctypes.POINTER(ctypes.c_void_p)]
    api.WlanGetProfile.argtypes = [ctypes.c_void_p, ctypes.POINTER(wifi._Guid), ctypes.c_wchar_p, ctypes.c_void_p,
                                   ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_ulong),
                                   ctypes.POINTER(ctypes.c_ulong)]
    handle, version = ctypes.c_void_p(), ctypes.c_ulong()
    if api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(handle)):
        return  # the Wi-Fi service isn't running: a desktop without Wi-Fi
    try:
        listed = ctypes.c_void_p()
        if api.WlanEnumInterfaces(handle, None, ctypes.byref(listed)):
            return
        try:
            count = ctypes.c_uint.from_address(listed.value).value
            guids = [wifi._Guid.from_buffer_copy(i.guid)
                     for i in (wifi._Interface * count).from_address(listed.value + 8)]
        finally:
            api.WlanFreeMemory(listed)
        data["radio"] = bool(guids)
        seen = set()
        for guid in guids:  # each adapter keeps its own list; with two adapters most profiles are in both
            profiles = ctypes.c_void_p()
            if api.WlanGetProfileList(handle, ctypes.byref(guid), None, ctypes.byref(profiles)):
                continue
            data["readable"] = True
            try:
                count = ctypes.c_uint.from_address(profiles.value).value
                infos = [(p.name, p.flags) for p in (_ProfileInfo * count).from_address(profiles.value + 8)]
            finally:
                api.WlanFreeMemory(profiles)
            for name, flags in infos:
                if name in seen:
                    continue
                seen.add(name)
                text, asked, access = ctypes.c_void_p(), ctypes.c_ulong(0), ctypes.c_ulong()
                # asked stays 0: never WLAN_PROFILE_GET_PLAINTEXT_KEY, so Windows doesn't hand out the password
                if api.WlanGetProfile(handle, ctypes.byref(guid), name, None, ctypes.byref(text),
                                      ctypes.byref(asked), ctypes.byref(access)):
                    data["networks"].append(saved(name, policy=bool(flags & POLICY)))
                    continue
                try:
                    found = profile(ctypes.wstring_at(text.value), name)
                finally:
                    api.WlanFreeMemory(text)
                found["policy"] = bool(flags & POLICY)
                data["networks"].append(found)
    finally:
        api.WlanCloseHandle(handle, None)


def profile(text, name):
    """What a Windows profile says about one network, from its XML. The key is removed before reading anything."""
    text = re.sub(r"<sharedKey\b.*?</sharedKey>", "", text, flags=re.S)
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return saved(name)
    values = {}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag not in values and element.text and element.text.strip():
            values[tag] = element.text.strip()
    ssid = None
    for element in root.iter():  # the network's own name sits in SSIDConfig/SSID, apart from the profile's
        if element.tag.endswith("}SSID"):
            named = {child.tag.rsplit("}", 1)[-1]: child.text for child in element if child.text}
            try:
                ssid = named.get("name") or bytes.fromhex(named.get("hex", "")).decode("utf-8", "replace") or None
            except ValueError:
                pass
            break
    auth, cipher = values.get("authentication", "").lower(), values.get("encryption", "").lower()
    security = AUTH.get(auth, "unknown")
    if security == "open" and cipher == "wep":
        security = "wep"
    if security in ("wpa2", "wpa3") and values.get("useOneX", "").lower() == "true":
        security = "enterprise"
    mode = values.get("connectionMode", "").lower()
    return saved(name, ssid=ssid or name, security=security, old_cipher=cipher == "tkip",
                 auto={"auto": True, "manual": False}.get(mode),
                 hidden=values.get("nonBroadcast", "").lower() == "true")


# ---------- Linux: NetworkManager ----------

FIELDS = ("802-11-wireless.ssid", "802-11-wireless.hidden", "802-11-wireless-security.key-mgmt",
          "802-11-wireless-security.proto", "802-11-wireless-security.pairwise")


def _linux(data):
    data["radio"] = any(os.path.isdir(f"/sys/class/net/{n}/wireless") for n in _listdir("/sys/class/net"))
    program = shutil.which("nmcli")
    if not program:
        return
    out = _run([program, "-t", "-f", "NAME,UUID,TYPE,AUTOCONNECT", "connection", "show"])
    if out is None:
        return
    data["readable"] = True
    for line in out.splitlines():
        fields = [f.replace("\\:", ":").replace("\\\\", "\\") for f in re.split(r"(?<!\\):", line)]
        if len(fields) != 4 or fields[2] != "802-11-wireless":
            continue
        name, uuid, _, auto = fields
        # Only settings that aren't secret: without --show-secrets NetworkManager never prints a password.
        details = (_run([program, "-g", ",".join(FIELDS), "connection", "show", "uuid", uuid]) or "").split("\n")
        data["networks"].append(nm_network(name, auto, details))


def nm_network(name, auto, details):
    ssid, hidden, key, proto, pairwise = (details + [""] * len(FIELDS))[:len(FIELDS)]
    key = key.strip().lower()
    security = KEY_MGMT.get(key, "unknown") if key else "open"
    if security == "wpa2" and proto.strip().lower() == "wpa":
        security = "wpa"
    return saved(name, ssid=ssid.strip() or name, security=security, old_cipher="tkip" in pairwise.lower()
                 and "ccmp" not in pairwise.lower(), auto={"yes": True, "no": False}.get(auto.strip().lower()),
                 hidden=hidden.strip().lower() == "yes")


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def _run(arguments):
    try:
        r = subprocess.run(arguments, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                           timeout=5, env=dict(os.environ, LC_ALL="C"))
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


# ---------- in words ----------

def risk(n):
    if n["security"] == "open":
        return "risky" if n["auto"] else "open"
    if n["security"] in ("wep", "wpa") or n["old_cipher"]:
        return "old"
    return "unknown" if n["security"] == "unknown" else "fine"


GROUPS = ("risky", "old", "open", "unknown", "fine")


def tell(data, lang):
    groups = {g: [] for g in GROUPS}
    for n in data["networks"]:
        groups[risk(n)].append(n)
    total, risky, old = len(data["networks"]), len(groups["risky"]), len(groups["old"])
    if not data["readable"]:
        headline = t(lang, "remembered.headline.unreadable" if data["radio"] else "remembered.headline.no_wifi")
    elif not total:
        headline = t(lang, "remembered.headline.none")
    elif risky:
        headline = t(lang, "remembered.headline.risky" if risky > 1 else "remembered.headline.risky_one",
                     n=risky, total=total)
    elif old:
        headline = t(lang, "remembered.headline.old" if old > 1 else "remembered.headline.old_one", n=old, total=total)
    else:
        headline = t(lang, "remembered.headline.calm" if total > 1 else "remembered.headline.calm_one", total=total)
    sections = [{"id": g, "title": t(lang, f"remembered.group.{g}", n=len(groups[g])),
                 "note": t(lang, f"remembered.why.{g}"), "networks": [_tell_one(n, lang) for n in groups[g]]}
                for g in GROUPS if groups[g]]
    system = data["system"]
    notes = [t(lang, f"remembered.forget.{system}"), t(lang, "remembered.note.never")] if data["readable"] else []
    if any(n["hidden"] and n["auto"] for n in data["networks"]):
        notes.insert(1, t(lang, "remembered.note.hidden"))
    if system == "linux":
        notes.append(t(lang, "remembered.note.linux" if data["readable"] else "remembered.note.no_nmcli"))
    summary = t(lang, "remembered.summary", total=total) if total else ""
    return {"headline": headline, "summary": summary, "sections": sections, "notes": notes}


def _tell_one(n, lang):
    tags = [t(lang, "remembered.auto.yes" if n["auto"] else "remembered.auto.no")] if n["auto"] is not None else []
    for key in ("now", "near", "hidden", "policy"):
        if n[key] and not (key == "near" and n["now"]):
            tags.append(t(lang, f"remembered.tag.{key}"))
    security = t(lang, f"remembered.security.{n['security']}")
    if n["old_cipher"] and n["security"] not in ("wep", "open"):
        security = t(lang, "remembered.security.tkip", security=security)
    other = n["ssid"] if n["ssid"] and n["ssid"] != n["name"] else ""
    return {"name": n["name"] or t(lang, "remembered.nameless"), "security": security, "tags": ", ".join(tags),
            "ssid": t(lang, "remembered.ssid", ssid=other) if other else ""}


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for s in told["sections"]:
        if s["id"] == "fine" and not everything:
            print("\n" + bold(s["title"]) + " " + t(lang, "remembered.cli.more"))
            continue
        print("\n" + bold(s["title"]))
        paragraph(s["note"], 2)
        for n in s["networks"]:
            print(f"  {n['name']}: {n['security']}" + (f" ({n['tags']})" if n["tags"] else ""))
    for note in told["notes"]:
        print()
        paragraph(note)
