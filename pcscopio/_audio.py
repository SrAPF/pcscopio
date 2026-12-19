"""Sound devices and the programs using them, as Windows' own sound mixer sees them. Shared by sound and sleep.

It talks to the Windows audio service through COM, with ctypes. It only asks: it never sets a volume or a device.
"""
import ctypes
import sys
import uuid

import psutil

from . import windows
from .catalog import catalog

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
    from ctypes import wintypes as w

ENDPOINTS = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\MMDevices\\Audio\\"
NAME = "{a45c254e-df1c-4efd-8020-67d146a850e0},2"
ADAPTER = "{b3f8fa53-0004-438e-9003-51a46e139bfc},6"
BUS = "{a45c254e-df1c-4efd-8020-67d146a850e0},24"
FORM = "{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},0"
FORMS = {1: "speakers", 2: "line", 3: "headphones", 4: "microphone", 5: "headset", 6: "headset", 8: "digital",
         9: "screen"}
STATES = {1: "active", 2: "disabled", 4: "missing", 8: "unplugged"}

ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E"
IIDS = {"enumerator": "A95664D2-9614-4F35-A746-DE8DB63617E6", "volume": "5CDF2C82-841E-4546-9722-0CF74078229A",
        "sessions": "77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F", "control2": "bfb7ff88-7239-4fc9-8fa2-07c950be9c6d",
        "simple": "87CE5498-68D6-44E5-9215-6DA47EF883D8", "meter": "C02216F6-8C67-4B5B-9D00-D008E73E0064"}


def look():
    """{"devices": [...], "defaults": {...}, "programs": [...], "read": whether Windows answered}"""
    devices = {d["id"]: d for d in _registry()}
    result = {"devices": [], "defaults": {}, "programs": [], "read": False}
    try:
        with _Com() as com:
            _ask(com, devices, result)
            result["read"] = True
    except (OSError, AttributeError):
        pass  # the audio service may be stopped: the registry still tells the devices
    result["devices"] = sorted(devices.values(), key=lambda d: (d["flow"], d["state"] != "active", d["name"].lower()))
    return result


def _registry():
    found = []
    for flow in ("output", "input"):
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ENDPOINTS + ("Render" if flow == "output" else "Capture"))
        except OSError:
            continue
        with key:
            for i in range(512):
                try:
                    guid = winreg.EnumKey(key, i)
                except OSError:
                    break
                device = _device(key, guid, flow)
                if device:
                    found.append(device)
    return found


def _device(parent, guid, flow):
    def value(key, name):
        try:
            return winreg.QueryValueEx(key, name)[0]
        except OSError:
            return None
    try:
        with winreg.OpenKey(parent, guid) as key:
            state = value(key, "DeviceState") or 0
            with winreg.OpenKey(key, "Properties") as properties:
                name, adapter = value(properties, NAME) or "", value(properties, ADAPTER) or ""
                bus, form = str(value(properties, BUS) or "").upper(), value(properties, FORM)
    except OSError:
        return None
    if state & 0xF not in STATES or state & 0xF == 4:
        return None  # gone long ago: Windows keeps them, but they are of no use to the person
    kind = "bluetooth" if bus.startswith("BTH") else "virtual" if bus == "ROOT" else FORMS.get(form, "other")
    # The highest bits mark endpoints Windows hides; the sound service will say their real state.
    return {"id": ("{0.0.0.00000000}." if flow == "output" else "{0.0.1.00000000}.") + guid.lower(), "flow": flow,
            "name": name, "adapter": adapter, "kind": kind, "state": "disabled" if state >> 28 else STATES[state & 0xF],
            "volume": None, "muted": None}


# ---------- COM, by hand ----------

class _Com:
    """Opens COM for this thread and releases every object it was given, whatever happens."""

    def __enter__(self):
        self.ole = ctypes.OleDLL("ole32")
        self.ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        try:
            self.ole.CoInitializeEx(None, 0)
            self.started = True
        except OSError:
            self.started = False  # the thread already has COM in another mode: use it as it is
        self.objects = []
        return self

    def __exit__(self, *_):
        for obj in reversed(self.objects):
            _vtable(obj, 2, ctypes.c_ulong)(obj)
        if self.started:
            self.ole.CoUninitialize()

    def keep(self, pointer):
        if pointer.value:
            self.objects.append(pointer.value)
        return pointer.value

    def create(self, clsid, iid):
        out = ctypes.c_void_p()
        self.ole.CoCreateInstance(_guid(clsid), None, 1, _guid(iid), ctypes.byref(out))
        return self.keep(out)

    def get(self, obj, index, *args):
        """Calls a method whose last argument receives a new object."""
        out = ctypes.c_void_p()
        call(obj, index, *args, ctypes.byref(out))
        return self.keep(out)

    def query(self, obj, iid):
        return self.get(obj, 0, _guid(iid))

    def activate(self, device, iid):
        return self.get(device, 3, _guid(iid), w.DWORD(23), None)  # CLSCTX_ALL

    def text(self, obj, index):
        out = ctypes.c_void_p()
        call(obj, index, ctypes.byref(out))
        value = ctypes.wstring_at(out.value) if out.value else ""
        self.ole.CoTaskMemFree(out)
        return value


def _guid(text):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _vtable(obj, index, restype, *types):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *types)(table[index])


def call(obj, index, *args):
    """Calls method number `index`. An HRESULT that is an error becomes an OSError."""
    types = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
    return _vtable(obj, index, ctypes.HRESULT, *types)(obj, *args)


def _number(obj, index, kind):
    out = kind()
    call(obj, index, ctypes.byref(out))
    return out.value


def _ask(com, devices, result):
    enumerator = com.create(ENUMERATOR, IIDS["enumerator"])
    for device in devices.values():
        try:
            handle = com.get(enumerator, 5, ctypes.c_wchar_p(device["id"]))
            device["state"] = STATES.get(_number(handle, 6, w.DWORD), device["state"])
        except OSError:
            continue
        if device["state"] != "active":
            continue
        try:
            volume = com.activate(handle, IIDS["volume"])
            device["volume"] = round(_number(volume, 9, ctypes.c_float) * 100)
            device["muted"] = bool(_number(volume, 15, w.BOOL))
        except OSError:
            pass
        if device["flow"] == "output":
            result["programs"] += _sessions(com, handle, device["id"])
    for flow, number in (("output", 0), ("input", 1)):
        for role, which in (("main", 0), ("calls", 2)):
            try:
                handle = com.get(enumerator, 4, ctypes.c_int(number), ctypes.c_int(which))
                result["defaults"][f"{flow}_{role}"] = com.text(handle, 5).lower()
            except OSError:
                result["defaults"][f"{flow}_{role}"] = None  # there is none: nothing is plugged in or switched on


def _sessions(com, device, device_id):
    found = []
    try:
        listing = com.get(com.activate(device, IIDS["sessions"]), 5)
        count = _number(listing, 3, ctypes.c_int)
    except OSError:
        return found
    for i in range(count):
        try:
            control = com.get(listing, 4, ctypes.c_int(i))
            state = _number(control, 3, ctypes.c_int)
            extra = com.query(control, IIDS["control2"])
            if state == 2 or call(extra, 15) == 0:  # expired, or the sounds of Windows itself
                continue
            pid = _number(extra, 14, w.DWORD)
            simple, meter = com.query(control, IIDS["simple"]), com.query(control, IIDS["meter"])
            found.append({"pid": pid, "device": device_id, "open": state == 1,
                          "playing": _number(meter, 3, ctypes.c_float) > 0.0005,
                          "volume": round(_number(simple, 4, ctypes.c_float) * 100),
                          "muted": bool(_number(simple, 6, w.BOOL)), **program(pid)})
        except OSError:
            continue
    return found


def program(pid):
    """What the person would call the program behind a process: its executable and the description inside it."""
    try:
        process = psutil.Process(pid)
        executable, path = process.name(), process.exe()
    except (psutil.Error, OSError):
        return {"executable": "", "description": ""}
    return {"executable": executable, "description": windows.exe_details(path)[0] if WINDOWS else ""}


def name_of(p, lang):
    entry = catalog().find(p["executable"]) if p["executable"] else None
    if entry:
        return entry["name"][lang]
    return p["description"] or p["executable"] or "?"
