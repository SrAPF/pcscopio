"""The battery level of wireless mice, keyboards, headphones and controllers, for the Battery and Bluetooth screens.

Windows keeps it for Bluetooth devices in a device property; Linux in /sys/class/power_supply (devices with scope
"Device") and in the Bluetooth service, BlueZ. Not every device reports it. It only reads.
"""
import ctypes
import glob
import os
import re

from . import _devices
from ._devices import WINDOWS, read

LOW = 20  # % and below: time to charge it
LEVEL = ("104ea319-6ee2-4701-bd47-8ddbf425bbe5", 2)  # DEVPKEY_Bluetooth_Battery
ADDRESS = re.compile(r"([0-9a-f]{2}(?::[0-9a-f]{2}){5})", re.I)


def devices():
    """[{id, name, kind, level}] of the devices connected now that tell their battery level."""
    return list(windows().values()) if WINDOWS else list(linux().values())


def _device(**known):
    device = dict.fromkeys(("id", "name", "kind", "level"))
    device.update(known)
    return device


# ---------- Windows ----------

def levels():
    """{container: %} of the Bluetooth devices Windows knows a battery level of."""
    found = {}
    if not WINDOWS:
        return found
    try:
        api = ctypes.WinDLL("cfgmgr32")
    except OSError:
        return found
    key = _devices._key(*LEVEL)
    for d in _devices.devices():
        if not d["present"] or not d["id"].upper().startswith(("BTHLE\\", "BTHENUM\\")):
            continue
        node, kind, size = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong(8)
        buffer = ctypes.create_string_buffer(8)
        if api.CM_Locate_DevNodeW(ctypes.byref(node), d["id"], 0) or api.CM_Get_DevNode_PropertyW(
                node, ctypes.byref(key), ctypes.byref(kind), buffer, ctypes.byref(size), 0):
            continue
        if kind.value == 3 and size.value >= 1 and buffer.raw[0] <= 100:  # one byte
            found[d["container"] or d["id"].lower()] = buffer.raw[0]
    return found


def windows():
    """{container: device}, only those connected now: a level kept from earlier would no longer be true."""
    from .bluetooth import _kind
    boxes, found = _devices.containers(), {}
    for container, level in levels().items():
        box = boxes.get(container, {})
        if box.get("connected") is False:
            continue
        found[container] = _device(id=container, name=box.get("name") or "", level=level,
                                   kind=_kind(box.get("category") or [], {}))
    return found


# ---------- Linux ----------

def linux(root="/sys/class/power_supply", objects=None):
    """{address or name: device}, from the kernel and from BlueZ (asked here unless `objects` is given)."""
    found = {}
    for folder in sorted(glob.glob(root + "/*")):
        level = read(folder + "/capacity") or ""
        if read(folder + "/scope") != "Device" or not level.isdigit():
            continue  # the computer's own battery has no scope, or "System"
        match = ADDRESS.search(os.path.basename(folder))
        key = match.group(1).lower() if match else os.path.basename(folder)
        found[key] = _device(id=key, name=read(folder + "/model_name") or "", kind="other", level=min(int(level), 100))
    if objects is None:
        from .bluetooth import _bluez
        objects = _bluez() or {}
    from .bluetooth import ICONS
    for interfaces in objects.values():
        device, battery = interfaces.get("org.bluez.Device1"), interfaces.get("org.bluez.Battery1")
        level = (battery or {}).get("Percentage")
        if not device or not device.get("Connected") or not isinstance(level, int):
            continue
        key = (device.get("Address") or "").lower()
        found[key] = _device(id=key, name=device.get("Alias") or device.get("Name") or "",
                             kind=ICONS.get(device.get("Icon") or "") or "other", level=min(level, 100))
    return found
