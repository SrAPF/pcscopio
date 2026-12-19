"""The PATH and the programs a console finds through it, shared by the versions and path screens. It only reads."""
import ctypes
import functools
import os
import re
import stat
import struct
import subprocess
import sys
import threading
import time

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

SESSION = "SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Environment"
LIBRARIES = (".dll",)
FRESH = 5  # seconds

_listings, _runs, _lock = {}, {}, threading.Lock()


def registry_values(root, path, view=0):
    """{name: value} of a registry key; empty if it doesn't exist or can't be read."""
    result = {}
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                result[name] = value
    except OSError:
        pass
    return result


def registry_keys(root, path, view=0):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def environment():
    """(system variables, the person's variables) as saved, before expanding. Linux: ({}, the process's)."""
    if not WINDOWS:
        return {}, dict(os.environ)
    system = registry_values(winreg.HKEY_LOCAL_MACHINE, SESSION)
    person = registry_values(winreg.HKEY_CURRENT_USER, "Environment")
    return ({k: v for k, v in system.items() if isinstance(v, str)},
            {k: v for k, v in person.items() if isinstance(v, str)})


def expander(system, person):
    """A function that expands %NAME% the way Windows does for a new console: the person's variables win."""
    known = {k.upper(): v for k, v in os.environ.items()}

    def expand(text):
        return re.sub(r"%([^%;]+)%", lambda m: known.get(m.group(1).upper(), m.group(0)), text)
    for variables in (system, person):
        for k, v in variables.items():
            if k.upper() != "PATH":
                known[k.upper()] = expand(v)
    return expand


def parts():
    """The PATH a new console gets, in order: [{"from", "raw", "folder"}].

    Windows builds it from the system part and then the person's part, both kept in the registry.
    Linux has no such place: it is what PCscopio received, which comes from the files a session reads.
    """
    if not WINDOWS:
        return [{"from": "process", "raw": p, "folder": p} for p in os.environ.get("PATH", "").split(os.pathsep)]
    system, person = environment()
    expand = expander(system, person)
    found = []
    for origin, variables in (("system", system), ("user", person)):
        value = next((v for k, v in variables.items() if k.upper() == "PATH"), "")
        if value:
            found += [{"from": origin, "raw": p, "folder": expand(p)} for p in value.split(";")]
    if not found:
        found = [{"from": "process", "raw": p, "folder": p} for p in os.environ.get("PATH", "").split(";")]
    while found and not found[-1]["raw"].strip():
        found.pop()  # a ";" at the end is usual and harmless
    return found


def clean(folder):
    """The folder as the system uses it, without quotes or spaces around."""
    return folder.strip().strip('"').strip() if WINDOWS else folder


def same(folder):
    """A key to know when two entries are the same folder."""
    folder = clean(folder)
    if WINDOWS:
        return os.path.normcase(os.path.normpath(folder)) if folder else ""
    return os.path.normpath(folder) if folder else ""


def extensions():
    """What Windows adds when looking for a typed command, in order."""
    value = os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD"
    return [e.lower() for e in value.split(";") if e.startswith(".")]


def listing(folder):
    """{"programs": {command: file name}, "libraries": n} of a folder; None if it can't be read.

    Cached until the folder changes: its date changes when a file is added or removed.
    """
    folder = clean(folder)
    if not folder or not os.path.isabs(folder):
        return None
    with _lock:
        cached = _listings.get(folder)
    # One look asks for the same folder many times: its date is checked again only after a few seconds.
    if cached and time.monotonic() - cached[2] < FRESH:
        return cached[1]
    try:
        changed = os.stat(folder).st_mtime_ns
    except OSError:
        return None
    found = cached[1] if cached and cached[0] == changed else _read_folder(folder)
    with _lock:
        _listings[folder] = (changed, found, time.monotonic())
    return found


def _read_folder(folder):
    programs, libraries = {}, 0
    order = extensions()
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return None
    if WINDOWS:
        best = {}
        for e in entries:
            stem, extension = os.path.splitext(e.name.lower())
            if extension in LIBRARIES:
                libraries += 1
            elif extension in order and _is_file(e):
                rank = order.index(extension)
                if stem not in best or rank < best[stem][0]:
                    best[stem] = (rank, e.name)  # git.exe is found before git.cmd
        programs = {stem: name for stem, (_, name) in best.items()}
    else:
        # On a Windows disk seen from WSL every file looks runnable, and asking file by file takes seconds.
        windows_disk = from_windows(folder)
        for e in entries:
            if _is_file(e) and (windows_disk or os.access(e.path, os.X_OK)):
                programs[e.name] = e.name
    return {"programs": programs, "libraries": libraries}


@functools.lru_cache(None)
def _mounts():
    """[(folder, kind of file system)] of Linux, the longest first."""
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="replace") as file:
            found = [line.split()[1:3] for line in file if len(line.split()) > 2]
    except OSError:
        return []
    return sorted(((m.replace("\\040", " "), kind) for m, kind in found), key=lambda m: -len(m[0]))


def from_windows(folder):
    """Linux in WSL: a folder of a Windows disk, which has Windows permissions, not Linux ones."""
    if WINDOWS:
        return False
    for mount, kind in _mounts():
        if folder == mount or folder.startswith(mount.rstrip("/") + "/"):
            return kind in ("9p", "drvfs", "v9fs")
    return False


def _is_file(entry):
    try:
        return entry.is_file()
    except OSError:
        return False


def find(command, folders):
    """Every copy of a command, in the order a console looks for it."""
    name = command.lower() if WINDOWS else command
    found, seen = [], set()
    for folder in folders:
        key = same(folder)
        if key in seen:
            continue
        seen.add(key)
        inside = listing(folder)
        if inside and name in inside["programs"]:
            found.append(os.path.join(clean(folder), inside["programs"][name]))
    return found


def which(command, folders):
    found = find(command, folders)
    return found[0] if found else ""


def console_folders():
    return [p["folder"] for p in parts()]


def exists(path):
    """True or False when it is certain; None when it can't be told (a disk not plugged in, no permission)."""
    path = clean(path)
    if not path or not os.path.isabs(path):
        return None
    drive = os.path.splitdrive(path)[0]
    if WINDOWS and drive and not os.path.exists(drive + os.sep):
        return None
    try:
        os.stat(path)
        return True
    except (FileNotFoundError, NotADirectoryError):
        return False
    except (OSError, ValueError):
        return None


def others_can_write(folder):
    """Linux: "anyone" if every user can put a program there, "other" if another user owns it, else ""."""
    if from_windows(folder):
        return ""  # its permissions are Windows', and Linux shows them all as open
    try:
        info = os.stat(clean(folder))
    except OSError:
        return ""
    if info.st_mode & stat.S_IWOTH:
        return "anyone"
    if hasattr(os, "getuid") and info.st_uid not in (0, os.getuid()) and info.st_mode & stat.S_IWUSR:
        return "other"
    return ""


# ---------- versions, without running anything when it can be avoided ----------

def file_version(path):
    """The version written inside a Windows program, such as "3.10.11". Empty if it has none."""
    if not WINDOWS or not path:
        return ""
    api = ctypes.windll.version
    length = api.GetFileVersionInfoSizeW(path, None)
    if not length:
        return ""
    data = ctypes.create_string_buffer(length)
    if not api.GetFileVersionInfoW(path, 0, length, data):
        return ""
    pointer, size = ctypes.c_void_p(), ctypes.c_uint()
    if api.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(pointer), ctypes.byref(size)) and size.value:
        language, codepage = (ctypes.c_ushort * 2).from_address(pointer.value)
        key = f"\\StringFileInfo\\{language:04x}{codepage:04x}\\ProductVersion"
        if api.VerQueryValueW(data, key, ctypes.byref(pointer), ctypes.byref(size)) and size.value:
            found = version_in(ctypes.wstring_at(pointer.value))
            if found:
                return found
    if api.VerQueryValueW(data, "\\", ctypes.byref(pointer), ctypes.byref(size)) and size.value >= 52:
        fixed = struct.unpack_from("<13I", ctypes.string_at(pointer.value, 52))
        return f"{fixed[4] >> 16}.{fixed[4] & 0xFFFF}.{fixed[5] >> 16}"
    return ""


def version_in(text):
    """The first version number in a text: "git version 2.43.0.windows.1" -> "2.43.0"."""
    m = re.search(r"(?<![\w.])v?(\d+\.\d+(?:\.\d+)?)", text or "")
    return m.group(1) if m else ""


def alias(path):
    """Where a Microsoft Store shortcut (an "app execution alias") leads: (package, app, program), or None.

    They are empty files in WindowsApps that Windows replaces with another program when they are run.
    """
    if not WINDOWS:
        return None
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = w.HANDLE
    kernel.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    kernel.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, w.LPVOID, w.DWORD,
                                       ctypes.POINTER(w.DWORD), w.LPVOID]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    # Access 0 and "open the link itself": enough to read where it points without opening what it points to.
    handle = kernel.CreateFileW(path, 0, 7, None, 3, 0x00200000 | 0x02000000, None)
    if handle in (None, w.HANDLE(-1).value):
        return None
    try:
        out, got = ctypes.create_string_buffer(16384), w.DWORD()
        if not kernel.DeviceIoControl(handle, 0x900A8, None, 0, out, 16384, ctypes.byref(got), None):
            return None
    finally:
        kernel.CloseHandle(handle)
    tag, length = struct.unpack_from("<IH", out.raw)
    if tag != 0x8000001B:
        return None
    words = out.raw[12:8 + length].decode("utf-16-le", "replace").split("\0")
    return tuple(words[:3]) if len(words) >= 3 else None


def run_version(program, arguments=("--version",)):
    """What a program says about its version, when nothing else tells. Cached until the file changes.

    Only for programs already found; with the full path, no window, no shell and a time limit.
    """
    try:
        info = os.stat(program)
    except OSError:
        return ""
    key = (program, tuple(arguments), info.st_mtime_ns, info.st_size)
    with _lock:
        if key in _runs:
            return _runs[key]
    text = ""
    try:
        done = subprocess.run([program, *arguments], capture_output=True, timeout=5, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
        text = (done.stdout or done.stderr).decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    with _lock:
        _runs[key] = text
    return text


def read_text(path, limit=65536):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read(limit)
    except OSError:
        return ""
