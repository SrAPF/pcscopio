"""Bluetooth: whether it is on, the paired devices, which are connected and which haven't been used in months."""
import ctypes
import glob
import json
import os
import shutil
import struct
import subprocess
import time

from . import _batteries, _devices
from ._devices import WINDOWS, read
from .console import bold, paragraph
from .texts import t

if WINDOWS:
    import winreg

OLD = 90 * 86400  # not seen in three months: worth asking if it is still needed
REGISTRY = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices"
# Container categories, the most precise first.
CATEGORIES = (("communication.headset", "headphones"), ("input.mouse", "mouse"), ("input.keyboard", "keyboard"),
              ("input.gaming", "gamepad"), ("input.pen", "pen"), ("communication.phone", "phone"),
              ("computer", "computer"), ("multimedia.speaker", "speaker"), ("audio", "headphones"),
              ("wearable", "watch"), ("printfax", "printer"), ("display", "screen"))
# Class of Device, for classic Bluetooth: (major, minor) or major alone.
AUDIO = {1: "headphones", 2: "headphones", 4: "headphones", 5: "speaker", 6: "headphones", 7: "speaker",
         8: "car", 10: "speaker", 18: "gamepad"}
MAJOR = {1: "computer", 2: "phone", 6: "printer", 7: "watch", 8: "gamepad", 9: "health"}
# Appearance, for Bluetooth Low Energy: its category is the value divided by 64.
APPEARANCE = {1: "phone", 2: "computer", 3: "watch", 10: "speaker", 13: "health", 14: "health", 16: "health",
              33: "speaker", 37: "headphones", 41: "hearing", 49: "health"}
HID = {1: "keyboard", 2: "mouse", 3: "gamepad", 4: "gamepad", 5: "pen", 7: "pen"}
PERIPHERAL = {1: "gamepad", 2: "gamepad", 5: "pen"}  # the lower bits of a classic peripheral's minor class
ICONS = {"audio-headset": "headphones", "audio-headphones": "headphones", "audio-card": "speaker",
         "input-mouse": "mouse", "input-keyboard": "keyboard", "input-gaming": "gamepad", "input-tablet": "pen",
         "phone": "phone", "computer": "computer", "printer": "printer", "video-display": "screen"}


def look():
    return _windows() if WINDOWS else _linux()


def _device(**known):
    device = dict.fromkeys(("id", "name", "connected", "last", "paired", "problem", "battery"))
    device.update(kind="other")
    device.update(known)
    return device


# ---------- Windows ----------

def _windows():
    found, boxes = _devices.devices(), _devices.containers()
    by_id, children = _devices.family(found)
    adapters = [d for d in found if d["present"] and (d["cls"] or "").lower() == "bluetooth"
                and not d["id"].upper().startswith("BTH") and not d["id"].upper().startswith("SWD")]
    if not adapters:
        radio = "none"
    elif any(d["problem"] for d in adapters):
        radio = "problem"
    else:
        radio = "on" if _radio_answers() else "off"
    remembered, levels = _registry(), _batteries.levels()
    devices = []
    for d in found:
        parts = d["id"].split("\\")
        if len(parts) != 3 or parts[0].upper() not in ("BTHENUM", "BTHLE") or not parts[1].upper().startswith("DEV_"):
            continue
        address = parts[1][4:].lower()
        saved = remembered.get(address, {})
        box = boxes.get(d["container"], {})
        pieces = _devices.below(d, children)[1:]
        # A piece that came and went shows when the device was really connected; Windows' own dates lag behind.
        seen = [p["removal"] for p in pieces if p["removal"]] + [p["arrival"] for p in pieces if p["arrival"]
                                                                 and not p["present"]]
        seen += [_devices.when(saved.get(k)) for k in ("LastSeen", "LastConnected", "FingerprintTimestamp")]
        connected = box.get("connected") if d["present"] else False
        last = time.time() if connected else max((s for s in seen if s), default=None)
        kind = _kind(box.get("category") or [], saved)
        name = saved.get("FriendlyName") or box.get("name") or d["name"] or saved.get("Name") or ""
        problems = [p["problem"] for p in [d] + pieces if p["present"] and p["problem"]]
        devices.append(_device(id=address, name=name, kind=kind, connected=connected, last=last, paired=d["first"],
                               problem=problems[0] if problems else None,
                               battery=levels.get(d["container"]) if connected else None))
    return {"system": "windows", "radio": radio, "adapter": adapters[0]["name"] if adapters else "",
            "devices": devices, "read": True}


def _radio_answers():
    """Windows only answers about a radio that is switched on."""
    try:
        api = ctypes.WinDLL("bluetoothapis")
    except OSError:
        return False
    api.BluetoothFindFirstRadio.restype = ctypes.c_void_p
    api.BluetoothFindRadioClose.argtypes = [ctypes.c_void_p]
    params, radio = ctypes.c_ulong(4), ctypes.c_void_p()
    search = api.BluetoothFindFirstRadio(ctypes.byref(params), ctypes.byref(radio))
    if not search:
        return False
    api.BluetoothFindRadioClose(search)
    ctypes.windll.kernel32.CloseHandle(radio)
    return True


def _registry():
    """{address: values}: names, class and dates Windows keeps for each device it has met. Anyone can read it."""
    result = {}
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, REGISTRY)
    except OSError:
        return result
    with key:
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                address = winreg.EnumKey(key, i)
                with winreg.OpenKey(key, address) as one:
                    values = {}
                    for j in range(winreg.QueryInfoKey(one)[1]):
                        name, value, kind = winreg.EnumValue(one, j)
                        if kind == winreg.REG_BINARY and name in ("Name", "FriendlyName", "LEName"):
                            value = value.split(b"\0")[0].decode("utf-8", "replace").strip()
                        values[name] = value
                    result[address.lower()] = values
            except OSError:
                continue
    return result


def _kind(categories, saved):
    for category in categories:
        for prefix, kind in CATEGORIES:
            if category.lower().startswith(prefix):
                return kind
    cod = saved.get("COD") or 0
    major, minor = cod >> 8 & 0x1F, cod >> 2 & 0x3F
    if major == 4:
        return AUDIO.get(minor, "speaker")
    if major == 5:
        return {1: "keyboard", 2: "mouse", 3: "keyboard_mouse"}.get(minor >> 4) or PERIPHERAL.get(minor & 0x0F, "other")
    if major in MAJOR:
        return MAJOR[major]
    appearance = saved.get("LEAppearance") or 0
    if appearance >> 6 == 15:
        return HID.get(appearance & 0x3F, "other")
    return APPEARANCE.get(appearance >> 6, "other")


# ---------- Linux ----------

def _linux(sys_root="/sys/class"):
    adapters = glob.glob(sys_root + "/bluetooth/hci*")
    blocked = any(read(f + "/soft") == "1" or read(f + "/hard") == "1" for f in glob.glob(sys_root + "/rfkill/*")
                  if read(f + "/type") == "bluetooth")
    objects = _bluez()
    powered = [v["org.bluez.Adapter1"].get("Powered") for v in (objects or {}).values() if "org.bluez.Adapter1" in v]
    if not adapters and not powered:
        radio = "none"
    elif blocked or powered and not any(powered):
        radio = "off"
    else:
        radio = "on" if powered else "unknown"
    devices, levels = [], _batteries.linux(sys_root + "/power_supply", objects or {})
    for path, interfaces in sorted((objects or {}).items()):
        d = interfaces.get("org.bluez.Device1")
        if not d or not d.get("Paired"):
            continue
        kind = ICONS.get(d.get("Icon") or "") or _kind([], {"COD": d.get("Class") or 0,
                                                             "LEAppearance": d.get("Appearance") or 0})
        address = (d.get("Address") or path).lower()
        devices.append(_device(id=address, name=d.get("Alias") or d.get("Name") or "", kind=kind,
                               connected=bool(d.get("Connected")),
                               battery=levels[address]["level"] if d.get("Connected") and address in levels else None))
    names = [os.path.basename(a) for a in adapters]
    return {"system": "linux", "radio": radio, "adapter": ", ".join(names), "devices": devices,
            "read": objects is not None}


def _bluez():
    """What the Bluetooth service tells any user, through busctl. None if it can't be asked."""
    program = shutil.which("busctl")
    if not program:
        return None
    try:
        answer = subprocess.run([program, "--system", "--json=short", "call", "org.bluez", "/",
                                 "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"],
                                capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
        data = json.loads(answer.stdout or b"null")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if answer.returncode or not isinstance(data, dict) or not data.get("data"):
        return None
    plain = lambda v: v.get("data") if isinstance(v, dict) and "data" in v else v
    return {path: {iface: {k: plain(v) for k, v in props.items()} for iface, props in ifaces.items()}
            for path, ifaces in data["data"][0].items()}


# ---------- in words ----------

def tell(data, lang):
    months = t(lang, "bluetooth.months").split()
    now = time.time()
    devices = [_tell(d, data["system"], lang, months, now) for d in data["devices"]]
    devices.sort(key=lambda d: (not d["connected"], -(d["last"] or 0)))
    connected = [d for d in devices if d["connected"]]
    old = [d for d in devices if d["old"]]
    if data["radio"] == "none":
        headline = t(lang, "bluetooth.headline_none")
    elif data["radio"] == "off":
        headline = t(lang, "bluetooth.headline_off")
    elif data["radio"] == "problem":
        headline = t(lang, "bluetooth.headline_problem")
    elif not devices:
        headline = t(lang, "bluetooth.headline_empty")
    elif len(connected) == 1:
        headline = t(lang, "bluetooth.headline_one", name=connected[0]["name"])
    elif connected:
        headline = t(lang, "bluetooth.headline_some", n=len(connected), total=len(devices))
    else:
        headline = t(lang, "bluetooth.headline_idle", n=len(devices))
    radio = t(lang, "bluetooth.radio." + data["radio"], adapter=data["adapter"] or "?")
    notes = []
    if old:
        notes.append(t(lang, "bluetooth.remove_" + data["system"]))
    if data["system"] == "windows" and devices:
        notes.append(t(lang, "bluetooth.dates"))
    if connected:
        notes.append(t(lang, "bluetooth.battery_note"))
    if data["system"] == "linux" and data["radio"] != "none":
        notes.append(t(lang, "bluetooth.linux_dates" if data["read"] else "bluetooth.linux_unread"))
    return {"level": "warning" if data["radio"] == "problem" else "ok", "headline": headline, "radio": radio,
            "radio_state": data["radio"], "devices": devices, "old": len(old), "notes": notes,
            "old_title": t(lang, "bluetooth.old_title", n=len(old)) if old else ""}


def _tell(d, system, lang, months, now):
    idle = now - d["last"] if d["last"] else None
    old = not d["connected"] and idle is not None and idle >= OLD
    if d["connected"]:
        state = t(lang, "bluetooth.connected")
    elif idle is None:
        state = t(lang, "bluetooth.not_connected")
    elif idle < 86400:
        state = t(lang, "bluetooth.seen_today")
    elif idle < 60 * 86400:
        state = t(lang, "bluetooth.seen_days", n=int(idle // 86400))
    else:
        state = t(lang, "bluetooth.seen_months", n=int(idle // (30 * 86400)))
    facts = []
    if d["last"] and not d["connected"]:
        facts.append([t(lang, "bluetooth.fact.last"), _devices.day(d["last"], months)])
    if d["paired"]:
        facts.append([t(lang, "bluetooth.fact.paired"), _devices.day(d["paired"], months)])
    if d["id"]:
        facts.append([t(lang, "bluetooth.fact.address"), ":".join(d["id"][i:i + 2] for i in range(0, 12, 2)).upper()
                      if len(d["id"]) == 12 else d["id"].upper()])
    level = d.get("battery")
    battery = "" if level is None else t(lang, "bluetooth.battery_low" if level <= _batteries.LOW
                                           else "bluetooth.battery", n=level)
    return {"id": d["id"], "name": d["name"] or t(lang, "bluetooth.unnamed"), "battery": level, "battery_text": battery,
            "battery_low": level is not None and level <= _batteries.LOW,
            "kind": t(lang, "bluetooth.kind." + d["kind"]),
            "connected": bool(d["connected"]), "last": d["last"], "old": old, "state": state, "facts": facts,
            "warning": t(lang, "bluetooth.problem", code=d["problem"]) if d["problem"] else ""}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    paragraph(told["radio"])
    for d in told["devices"]:
        print(f"\n{'*' if d['connected'] else ' '} {bold(d['name'])}  ({d['kind']})")
        paragraph(d["state"], 4)
        if d["battery_text"]:
            paragraph(("!! " if d["battery_low"] else "") + d["battery_text"], 4)
        if d["warning"]:
            paragraph("!! " + d["warning"], 4)
        if everything:
            for label, value in d["facts"]:
                print(f"    {label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
