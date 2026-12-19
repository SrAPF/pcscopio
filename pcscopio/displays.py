"""Screens: whether each monitor runs at its sharpest resolution and its fastest refresh rate. It only looks.

The screen is called "screens", but pcscopio/screens.py is the list of screens, so its module has this name.
"""
import glob
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time

from .console import bold, mark, paragraph
from .texts import number, t, texts

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import ctypes
    import winreg
    from ctypes import wintypes as w

CACHE = 5        # seconds
SLACK = 3        # Hz: 59.94 and 60 are the same thing to the eye
FAST = 100       # Hz: below this, a "maximum" in the monitor's own description is usually just a tolerance
CONNECTIONS = {-1: "other", 0: "vga", 4: "dvi", 5: "hdmi", 6: "internal", 10: "displayport", 11: "internal",
               13: "internal", 15: "wireless", 16: "usb", 17: "virtual", 0x80000000: "internal"}
LEVELS = ("critical", "warning", "ok")

_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            monitors, note = _windows() if WINDOWS else _linux()
            _cache["data"] = {"system": "windows" if WINDOWS else "linux", "monitors": monitors, "note": note}
            _cache["at"] = time.monotonic()
        return _cache["data"]


def _monitor(**known):
    """One monitor. None means it didn't say. Sizes are [width, height] as the monitor stands, without rotation."""
    monitor = {"id": "", "name": "", "builtin": False, "connection": None, "primary": False, "size": None,
               "refresh": None, "rotated": False, "scale": None, "hdr": None, "native": None, "fastest": None,
               "fastest_native": None, "promised": None}
    monitor.update(known)
    return monitor


# ---------- the monitor's own description (EDID) ----------

def edid(data):
    """{name, native: [w, h] or None, promised: highest refresh it claims or None} from the 128 first bytes."""
    found = {"name": "", "native": None, "promised": None}
    if len(data) < 128 or data[:8] != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return found
    for at in (54, 72, 90, 108):
        block = data[at:at + 18]
        if block[0] or block[1]:  # a timing: the first one is the monitor's own resolution
            if found["native"] is None:
                found["native"] = [block[2] | (block[4] & 0xF0) << 4, block[5] | (block[7] & 0xF0) << 4]
        elif block[3] == 0xFC:
            found["name"] = block[5:18].split(b"\n")[0].decode("ascii", "replace").strip()
        elif block[3] == 0xFD:
            found["promised"] = block[6] + (255 if block[4] & 0x02 else 0)
    return found


# ---------- Windows ----------

def _windows():
    user = ctypes.WinDLL("user32", use_last_error=True)
    paths, count = _display_paths(user)
    if paths is None:
        return [], "unread"
    scales = _scales(user)
    monitors = []
    for i in range(count):
        raw = paths[i * 72:(i + 1) * 72]
        source_luid, source_id = raw[0:8], struct.unpack_from("<I", raw, 8)[0]
        target_luid = raw[20:28]
        target_id, _, technology, rotation, _, numerator, denominator = struct.unpack_from("<IIiIIII", raw, 28)
        gdi = _device_info(user, 1, 84, source_luid, source_id)
        target = _device_info(user, 2, 420, target_luid, target_id)
        colour = _device_info(user, 9, 32, target_luid, target_id)
        if not gdi:
            continue
        gdi_name = gdi[20:84].decode("utf-16-le").split("\0")[0]
        friendly = target[36:164].decode("utf-16-le").split("\0")[0] if target else ""
        device_path = target[164:420].decode("utf-16-le").split("\0")[0] if target else ""
        described = edid(_registry_edid(device_path))
        connection = CONNECTIONS.get(technology if technology == -1 else technology & 0xFFFFFFFF, "other")
        hdr = None
        if colour:
            bits = struct.unpack_from("<I", colour, 20)[0]
            hdr = "on" if bits & 2 else "off" if bits & 1 else "no"
        modes, current = _modes(user, gdi_name)
        if not current:
            continue
        rotated, size = rotation in (2, 4), current[:2]  # _modes already turned it upright
        refresh = round(numerator / denominator, 2) if denominator else float(current[2])
        native = described["native"] or (max(modes, key=lambda m: m[0] * m[1])[:2] if modes else None)
        monitors.append(_monitor(
            id=gdi_name, name=friendly or described["name"], builtin=connection == "internal",
            connection=connection, primary=scales.get(gdi_name, (None, False))[1], size=size, refresh=refresh,
            rotated=rotated, scale=scales.get(gdi_name, (None, False))[0], hdr=hdr, native=native,
            fastest=max((m[2] for m in modes if m[:2] == current[:2]), default=None),
            fastest_native=max((m[2] for m in modes if native and m[:2] == native), default=None),
            promised=described["promised"]))
    return monitors, None


def _display_paths(user):
    paths_n, modes_n = w.UINT(), w.UINT()
    for _ in range(3):  # the layout can change between both calls, when a monitor is plugged in
        if user.GetDisplayConfigBufferSizes(2, ctypes.byref(paths_n), ctypes.byref(modes_n)):
            return None, 0
        paths = ctypes.create_string_buffer(72 * paths_n.value)
        modes = ctypes.create_string_buffer(64 * modes_n.value)
        answer = user.QueryDisplayConfig(2, ctypes.byref(paths_n), paths, ctypes.byref(modes_n), modes, None)
        if answer == 0:
            return paths.raw, paths_n.value
        if answer != 122:  # anything but "the buffer is too small"
            return None, 0
    return None, 0


def _device_info(user, kind, length, luid, ident):
    request = ctypes.create_string_buffer(length)
    struct.pack_into("<II8sI", request, 0, kind, length, luid, ident)
    return request.raw if user.DisplayConfigGetDeviceInfo(request) == 0 else None


def _registry_edid(device_path):
    """\\\\?\\DISPLAY#LEN9052#5&1b606931&0&UID256#{...} -> the EDID Windows keeps for that monitor."""
    parts = device_path.split("#")
    if len(parts) < 3:
        return b""
    try:
        key = f"SYSTEM\\CurrentControlSet\\Enum\\DISPLAY\\{parts[1]}\\{parts[2]}\\Device Parameters"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
            value = winreg.QueryValueEx(k, "EDID")[0]
            return value if isinstance(value, bytes) else b""
    except OSError:
        return b""


class _DevMode(ctypes.Structure if WINDOWS else object):
    if WINDOWS:
        _fields_ = [("name", w.WCHAR * 32), ("spec", w.WORD), ("driver", w.WORD), ("size", w.WORD),
                    ("extra", w.WORD), ("fields", w.DWORD), ("x", ctypes.c_long), ("y", ctypes.c_long),
                    ("orientation", w.DWORD), ("fixed", w.DWORD), ("color", ctypes.c_short),
                    ("duplex", ctypes.c_short), ("yres", ctypes.c_short), ("tt", ctypes.c_short),
                    ("collate", ctypes.c_short), ("form", w.WCHAR * 32), ("logpixels", w.WORD), ("bits", w.DWORD),
                    ("width", w.DWORD), ("height", w.DWORD), ("flags", w.DWORD), ("frequency", w.DWORD),
                    ("rest", w.DWORD * 8)]


def _modes(user, gdi_name):
    """Every mode the driver offers for this monitor, as (width, height, Hz), and the current one."""
    mode = _DevMode(size=ctypes.sizeof(_DevMode))
    current = None
    if user.EnumDisplaySettingsExW(gdi_name, -1, ctypes.byref(mode), 0):  # ENUM_CURRENT_SETTINGS
        current = (mode.width, mode.height, mode.frequency)
    found = set()
    for i in range(2000):
        if not user.EnumDisplaySettingsExW(gdi_name, i, ctypes.byref(mode), 0):
            break
        if mode.bits >= 24 and not mode.flags & 2:  # not interlaced
            found.add((mode.width, mode.height, mode.frequency))
    rotated = current and current[1] > current[0] and any(m[0] > m[1] for m in found)
    if rotated:  # in portrait Windows lists the modes turned too: compare them the same way
        current = (current[1], current[0], current[2])
        found = {(m[1], m[0], m[2]) if m[1] > m[0] else m for m in found}
    return [list(m) for m in found], list(current) if current else None


def _scales(user):
    """{"\\\\.\\DISPLAY1": (125, primary)}. The real size of text needs this thread to see real pixels for a moment."""
    found = {}
    shcore = getattr(ctypes.windll, "shcore", None)
    try:
        user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        before = user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # per monitor, version 2
    except AttributeError:
        return found  # Windows 10 before 2016

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD),
                    ("device", w.WCHAR * 32)]

    def each(handle, _dc, _rect, _data):
        info = Info(size=ctypes.sizeof(Info))
        x, y = w.UINT(), w.UINT()
        if user.GetMonitorInfoW(handle, ctypes.byref(info)) and shcore and not shcore.GetDpiForMonitor(
                handle, 0, ctypes.byref(x), ctypes.byref(y)):
            found[info.device] = (round(x.value * 100 / 96), bool(info.flags & 1))
        return True
    try:
        callback = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)(each)
        user.EnumDisplayMonitors(None, None, callback, 0)
    finally:
        if before:
            user.SetThreadDpiAwarenessContext(ctypes.c_void_p(before))
    return found


# ---------- Linux: xrandr on X11, else what the kernel knows ----------

def _linux():
    if os.environ.get("DISPLAY") and shutil.which("xrandr"):
        text = _xrandr()
        monitors = parse_xrandr(text) if text else []
        if monitors and not all(m["id"].startswith("XWAYLAND") for m in monitors):
            return monitors, None
    monitors = _drm()
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or os.environ.get("WAYLAND_DISPLAY")
    return monitors, "wayland" if wayland else "no_xrandr" if monitors else "nothing"


def _xrandr():
    try:
        answer = subprocess.run([shutil.which("xrandr"), "--query"], capture_output=True, timeout=5,
                                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.decode("utf-8", "replace") if answer.returncode == 0 else None


def parse_xrandr(text):
    monitors, current = [], None
    for line in text.splitlines():
        head = re.match(r"^(\S+) connected( primary)? ?(\d+)x(\d+)\+\d+\+\d+ ?(left|right|inverted|normal)? ?", line)
        if head:
            name = head.group(1)
            rotated = head.group(5) in ("left", "right")
            size = [int(head.group(3)), int(head.group(4))]
            current = _monitor(id=name, name=name, builtin=name.lower().startswith(("edp", "lvds", "dsi")),
                               connection="internal" if name.lower().startswith(("edp", "lvds", "dsi")) else
                               "hdmi" if "hdmi" in name.lower() else "displayport" if name.lower().startswith("dp")
                               else "other", primary=bool(head.group(2)),
                               size=size[::-1] if rotated else size, rotated=rotated, modes=[])
            monitors.append(current)
            continue
        if re.match(r"^\S", line):
            current = None
            continue
        mode = re.match(r"^\s+(\d+)x(\d+)(i?)\s+(.*)$", line)
        if current is None or not mode or mode.group(3):
            continue
        width, height = int(mode.group(1)), int(mode.group(2))
        for rate, marks in re.findall(r"(\d+\.\d+)([*+ ]*)", mode.group(4)):
            current["modes"].append((width, height, float(rate)))
            if "*" in marks:
                current["refresh"] = round(float(rate), 2)
            if "+" in marks:
                current["native"] = [width, height]
    for m in monitors:
        modes = m.pop("modes")
        if not m["native"] and modes:
            m["native"] = list(max(modes, key=lambda x: x[0] * x[1])[:2])
        m["fastest"] = max((r for x, y, r in modes if [x, y] == m["size"]), default=None)
        m["fastest_native"] = max((r for x, y, r in modes if [x, y] == m["native"]), default=None)
    return monitors


def _drm(root="/sys/class/drm"):
    monitors = []
    for folder in sorted(glob.glob(root + "/card*-*")):
        try:
            with open(folder + "/status", encoding="ascii") as file:
                if file.read().strip() != "connected":
                    continue
            with open(folder + "/edid", "rb") as file:
                described = edid(file.read())
        except OSError:
            continue
        name = os.path.basename(folder).split("-", 1)[1]
        builtin = name.lower().startswith(("edp", "lvds", "dsi"))
        monitors.append(_monitor(id=name, name=described["name"] or name, builtin=builtin,
                                 connection="internal" if builtin else "hdmi" if "hdmi" in name.lower() else
                                 "displayport" if name.lower().startswith("dp") else "other",
                                 native=described["native"], promised=described["promised"]))
    return monitors


# ---------- in words ----------

def tell(data, lang):
    monitors = [_tell_monitor(m, data["system"], lang) for m in data["monitors"]]
    worst = min(monitors, key=lambda m: LEVELS.index(m["level"]), default=None)
    if not monitors:
        headline = t(lang, "screens.headline_nothing")
    elif worst["level"] != "ok":
        headline = worst["findings"][0]["title"]
    elif any(m["size"] for m in data["monitors"]):
        headline = t(lang, "screens.headline_ok" if len(monitors) == 1 else "screens.headline_ok_many")
    else:
        headline = t(lang, "screens.headline_unknown")
    notes = [t(lang, "screens.note." + data["note"])] if data["note"] else []
    return {"level": worst["level"] if worst else "ok", "headline": headline, "monitors": monitors, "notes": notes,
            "system": data["system"]}


def _resolution(size, lang):
    return f"{size[0]} × {size[1]}"


def _hz(value, lang):
    return number(value, lang, 0 if abs(value - round(value)) < 0.05 else 2) + " Hz"


def _tell_monitor(m, system, lang):
    name = m["name"] or t(lang, "screens.builtin" if m["builtin"] else "screens.unnamed")
    where = "windows" if system == "windows" else "linux"
    findings = []
    native, size = m["native"], m["size"]
    if size and native and size != native and size[0] * size[1] < native[0] * native[1]:
        findings.append(_finding("warning", "blurry", where, lang, now=_resolution(size, lang),
                                 native=_resolution(native, lang)))
    if m["refresh"] and m["fastest"] and m["fastest"] - m["refresh"] > SLACK:
        findings.append(_finding("warning", "slow", where, lang, now=_hz(m["refresh"], lang),
                                 fastest=_hz(m["fastest"], lang)))
    elif m["refresh"] and m["fastest_native"] and size != native and m["fastest_native"] - m["refresh"] > SLACK:
        findings.append(_finding("warning", "slow", where, lang, now=_hz(m["refresh"], lang),
                                 fastest=_hz(m["fastest_native"], lang)))
    elif (m["promised"] and m["promised"] >= FAST and m["refresh"] and m["fastest"]
          and m["promised"] - m["fastest"] > 10 and not m["builtin"]):
        findings.append(_finding("warning", "cable", where, lang, now=_hz(m["refresh"], lang),
                                 promised=_hz(m["promised"], lang)))
    if m["hdr"] == "off":
        findings.append(_finding("ok", "hdr_off", where, lang))
    if m["scale"] and m["scale"] > 100:
        findings.append(_finding("ok", "scale", where, lang, scale=m["scale"]))
    if size and not any(f["level"] != "ok" for f in findings):
        findings.insert(0, _finding("ok", "best", where, lang))
    elif not size:
        findings.append(_finding("ok", "unknown_now", where, lang))
    findings.sort(key=lambda f: LEVELS.index(f["level"]))
    facts = []
    if size:
        facts.append([t(lang, "screens.fact.resolution"), _resolution(size, lang)])
    if native:
        facts.append([t(lang, "screens.fact.native"), _resolution(native, lang)])
    if m["refresh"]:
        facts.append([t(lang, "screens.fact.refresh"), _hz(m["refresh"], lang)])
    best = m["fastest"] if m["fastest"] and size == native else m["fastest_native"] or m["fastest"]
    if best:
        facts.append([t(lang, "screens.fact.fastest"), _hz(best, lang)])
    if m["scale"]:
        facts.append([t(lang, "screens.fact.scale"), f"{m['scale']}" + (" %" if lang == "es" else "%")])
    if m["hdr"]:
        facts.append([t(lang, "screens.fact.hdr"), t(lang, "screens.hdr." + m["hdr"])])
    if m["connection"]:
        facts.append([t(lang, "screens.fact.connection"), t(lang, "screens.connection." + m["connection"])])
    return {"id": m["id"], "name": name, "primary": m["primary"], "level": findings[0]["level"],
            "findings": findings, "facts": facts, "size": size}


def _finding(level, key, where, lang, **values):
    return {"level": level, "title": t(lang, f"screens.{key}", **values),
            "detail": t(lang, f"screens.{key}.detail", **values),
            "where": t(lang, f"screens.{key}.{where}", **values) if f"screens.{key}.{where}" in texts(lang) else ""}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for m in told["monitors"]:
        print("\n" + bold(m["name"]) + (f"  ({t(lang, 'screens.primary')})" if m["primary"] else ""))
        for f in m["findings"]:
            print(f"  {mark(f['level'])}  {f['title']}")
            paragraph(" ".join(x for x in (f["detail"], f["where"]) if x), 6)
        for label, value in m["facts"] if everything else []:
            print(f"      {label}: {value}")
    for note in told["notes"]:
        print()
        paragraph(note)
