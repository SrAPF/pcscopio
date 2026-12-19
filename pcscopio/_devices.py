"""What the system knows about its devices, shared by the USB, Bluetooth and problem screens. It only reads.

On Windows it asks Plug and Play (cfgmgr32) directly: the same records Device Manager shows, read by their fixed keys
and numbers, never by their translated text. On Linux it reads /sys.
"""
import ctypes
import functools
import glob
import json
import os
import re
import struct
import sys
import threading
import time
import uuid

from .texts import DATA

WINDOWS = sys.platform == "win32"
CACHE = 10  # seconds: the three screens ask often, and devices don't change every second
HERE = "00000000-0000-0000-ffff-ffffffffffff"  # the container of the computer itself: what is built in
DISABLED, NO_DRIVER, NOT_THERE = 22, 28, 45

_cache = {"at": -CACHE, "devices": []}
_lock = threading.Lock()


@functools.lru_cache(None)
def vendors():
    try:
        return json.loads((DATA / "usb.json").read_text("utf-8"))["vendors"]
    except (OSError, ValueError, KeyError):
        return {}


def vendor(vid):
    """The maker of a USB device from its number, as registered with the USB group. None if unknown."""
    return vendors().get((vid or "").lower())


def day(moment, months, hour=False):
    """'12 Nov 2026' (or with the time), from seconds since 1970 and the month names of the screen's language."""
    if not moment:
        return ""
    local = time.localtime(moment)
    text = f"{local.tm_mday} {months[local.tm_mon - 1]} {local.tm_year}"
    return text + time.strftime(", %H:%M", local) if hour else text


def when(filetime):
    """Windows counts time in 100 ns steps since 1601; this gives seconds since 1970, or None."""
    return filetime / 1e7 - 11644473600 if filetime and filetime > 116444736000000000 else None


# ---------- Windows ----------

class _Key(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_byte * 16), ("pid", ctypes.c_ulong)]


def _key(guid, pid):
    key = _Key(pid=pid)
    ctypes.memmove(key.guid, uuid.UUID(guid).bytes_le, 16)
    return key


GENERAL, DATES = "a45c254e-df1c-4efd-8020-67d146a850e0", "83da6326-97a6-4088-9453-a1923f573b29"
BUS, STATE = "540b947e-8b40-45bc-a8a2-6a0b894cbda2", "4340a6c5-93fa-4706-972c-7b648008a5a7"
FIELDS = {"desc": (GENERAL, 2), "hardware": (GENERAL, 3), "service": (GENERAL, 6), "cls": (GENERAL, 9),
          "maker": (GENERAL, 13), "friendly": (GENERAL, 14), "told": (BUS, 4), "parent": (STATE, 8),
          "container": ("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", 2), "first": (DATES, 101), "arrival": (DATES, 102),
          "removal": (DATES, 103), "category": ("78c34fc8-104a-4aca-9ea4-524d52996e57", 90)}


def _value(kind, raw):
    if kind == 0x12:  # text
        return raw.decode("utf-16-le", "replace").split("\0")[0].strip()
    if kind == 0x2012:  # list of texts
        return [x for x in raw.decode("utf-16-le", "replace").split("\0") if x]
    if kind == 0x10 and len(raw) >= 8:  # date
        return when(struct.unpack_from("<Q", raw)[0])
    if kind == 0x0D and len(raw) >= 16:  # guid
        return str(uuid.UUID(bytes_le=raw[:16]))
    if kind in (4, 7) and len(raw) >= 4:
        return struct.unpack_from("<I", raw)[0]
    if kind == 0x11 and raw:
        return raw[0] != 0
    return None


def devices():
    """Every device Windows remembers, plugged in or not. Cached for a few seconds."""
    if not WINDOWS:
        return []
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            try:
                _cache["devices"] = _read_devices()
            except (OSError, AttributeError, ValueError):
                _cache["devices"] = []
            _cache["at"] = time.monotonic()
        return [dict(d) for d in _cache["devices"]]


def _ids(api, flags):
    size = ctypes.c_ulong()
    for _ in range(3):  # devices may appear between both calls
        if api.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), None, flags):
            return []
        buffer = ctypes.create_unicode_buffer(size.value + 1024)
        if not api.CM_Get_Device_ID_ListW(None, buffer, size.value + 1024, flags):
            return [x for x in buffer[:size.value + 1024].split("\0") if x]
    return []


def _read_devices():
    api = ctypes.WinDLL("cfgmgr32")
    present = set(_ids(api, 0x100))  # CM_GETIDLIST_FILTER_PRESENT
    keys = {name: _key(*k) for name, k in FIELDS.items()}
    found = []
    for instance in _ids(api, 0) or sorted(present):
        node = ctypes.c_ulong()
        if api.CM_Locate_DevNodeW(ctypes.byref(node), instance, 1):  # 1: also those not plugged in
            continue
        device = {"id": instance, "present": instance in present, "problem": None, "status": 0}
        status, problem = ctypes.c_ulong(), ctypes.c_ulong()
        if device["present"] and not api.CM_Get_DevNode_Status(ctypes.byref(status), ctypes.byref(problem), node, 0):
            device.update(status=status.value, problem=problem.value if status.value & 0x400 else None)
        for name, key in keys.items():
            kind, size = ctypes.c_ulong(), ctypes.c_ulong(2048)
            buffer = ctypes.create_string_buffer(2048)
            answer = api.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(kind), buffer,
                                                  ctypes.byref(size), 0)
            if answer == 0x1A:  # too small for this one
                buffer = ctypes.create_string_buffer(size.value)
                answer = api.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(kind), buffer,
                                                      ctypes.byref(size), 0)
            device[name] = _value(kind.value, buffer.raw[:size.value]) if not answer else None
        device["name"] = device.pop("friendly") or device["desc"] or ""
        device["container"] = (device["container"] or "").lower()
        device["hardware"] = device["hardware"] or []
        found.append(device)
    return found


def containers():
    """{container: {name, category, connected, paired}}: how Windows groups the pieces of one physical device.
    Empty on Windows older than 10 version 1809, which lacks this call."""
    if not WINDOWS:
        return {}
    try:
        api = ctypes.WinDLL("cfgmgr32")
        ask = api.DevGetObjects
    except (OSError, AttributeError):
        return {}

    class Compound(ctypes.Structure):
        _fields_ = [("key", _Key), ("store", ctypes.c_int), ("locale", ctypes.c_wchar_p)]

    class Property(ctypes.Structure):
        _fields_ = [("compound", Compound), ("type", ctypes.c_ulong), ("size", ctypes.c_ulong),
                    ("buffer", ctypes.c_void_p)]

    class Object(ctypes.Structure):
        _fields_ = [("type", ctypes.c_int), ("id", ctypes.c_wchar_p), ("count", ctypes.c_ulong),
                    ("properties", ctypes.POINTER(Property))]

    box = "78c34fc8-104a-4aca-9ea4-524d52996e57"
    wanted = {("b725f130-47ef-101a-a5f1-02608c9eebac", 10): "name"}
    wanted.update({(box, 55): "connected", (box, 56): "paired", (box, 90): "category"})
    asked = (Compound * len(wanted))()
    for i, (guid, pid) in enumerate(wanted):
        asked[i].key = _key(guid, pid)
    count, objects = ctypes.c_ulong(), ctypes.POINTER(Object)()
    if ask(2, 0, len(wanted), asked, 0, None, ctypes.byref(count), ctypes.byref(objects)):  # 2: containers
        return {}
    result = {}
    try:
        for i in range(count.value):
            item = {"name": "", "category": [], "connected": None, "paired": None}
            for j in range(objects[i].count):
                p = objects[i].properties[j]
                guid = str(uuid.UUID(bytes_le=bytes(bytearray(p.compound.key.guid))))
                field = wanted.get((guid, p.compound.key.pid))
                raw = ctypes.string_at(p.buffer, p.size) if p.buffer and p.size else b""
                value = _value(p.type, raw)
                if field and value is not None:
                    item[field] = value
            result[(objects[i].id or "").strip("{}").lower()] = item
    finally:
        api.DevFreeObjects(count, objects)
    return result


def usb_ids(device):
    """('046d', 'c52b', serial or '') from an id like USB\\VID_046D&PID_C52B\\serial."""
    match = re.search(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", device["id"], re.I)
    if not match:
        return None, None, ""
    serial = device["id"].split("\\")[-1]
    return match.group(1).lower(), match.group(2).lower(), "" if "&" in serial else serial


def family(found):
    """{id: device} and {parent id: [children]}, to walk from a device to the pieces inside it."""
    by_id = {d["id"].upper(): d for d in found}
    children = {}
    for d in found:
        if d["parent"]:
            children.setdefault(d["parent"].upper(), []).append(d)
    return by_id, children


def below(device, children):
    """The device and every piece that hangs from it."""
    result, todo = [], [device]
    while todo:
        d = todo.pop()
        result.append(d)
        todo.extend(children.get(d["id"].upper(), []))
    return result


# ---------- Linux ----------

def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read().strip()
    except OSError:
        return None


def linux_usb(root="/sys/bus/usb/devices"):
    """The USB devices plugged in now, with what each part of them says it is."""
    found = []
    for folder in sorted(glob.glob(root + "/*")):
        name = os.path.basename(folder)
        if not re.match(r"^\d+-[\d.]+$", name):
            continue  # usbN are the computer's own sockets; names with ":" are parts of a device
        vid, pid = (read(folder + "/idVendor") or "").lower(), (read(folder + "/idProduct") or "").lower()
        parts = []
        for part in sorted(glob.glob(f"{folder}/{name}:*")):
            parts.append({"class": (read(part + "/bInterfaceClass") or "").lower(),
                          "sub": (read(part + "/bInterfaceSubClass") or "").lower(),
                          "protocol": (read(part + "/bInterfaceProtocol") or "").lower(),
                          "name": read(part + "/interface") or "",
                          "driver": os.path.basename(os.path.realpath(part + "/driver"))
                          if os.path.exists(part + "/driver") else None})
        found.append({"id": name, "vid": vid, "pid": pid, "maker": read(folder + "/manufacturer") or "",
                      "product": read(folder + "/product") or "",
                      "class": (read(folder + "/bDeviceClass") or "").lower(),
                      "removable": read(folder + "/removable") or "unknown", "parts": parts})
    return found


@functools.lru_cache(8)
def linux_names(kind):
    """{vendor: name} and {vendor:device: name} from the system's own pci.ids or usb.ids, as lspci and lsusb do."""
    names = {}
    for path in (f"/usr/share/hwdata/{kind}.ids", f"/usr/share/misc/{kind}.ids", f"/usr/share/{kind}.ids"):
        try:
            with open(path, encoding="utf-8", errors="replace") as file:
                current = None
                for line in file:
                    if line.startswith("C "):
                        break  # the classes at the end don't name products
                    match = re.match(r"^(\t?)([0-9a-f]{4})  (.+)$", line.rstrip("\n"))
                    if match and not match.group(1):
                        current = match.group(2)
                        names[current] = match.group(3)
                    elif match and current:
                        names[f"{current}:{match.group(2)}"] = match.group(3)
            break
        except OSError:
            continue
    return names
