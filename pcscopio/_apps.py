"""Installed programs as Windows lists them in its Uninstall keys, with version and for whom: shared by Outdated and
Sources. It only reads the registry, cached for a while."""
import threading
import time

from .monitor import WINDOWS
from .unused import PARTS, UNINSTALL

if WINDOWS:
    import winreg

CACHE = 600  # seconds: programs are installed rarely
_cache = {"at": -CACHE, "data": None}
_lock = threading.Lock()


def installed():
    """[{name, version, publisher, scope ("machine" or "user"), steam, part}], or [] off Windows."""
    if not WINDOWS:
        return []
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _read()
            _cache["at"] = time.monotonic()
        return [dict(p) for p in _cache["data"]]


def _read():
    found, seen = [], set()
    places = [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "machine"),
              (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "machine"), (winreg.HKEY_CURRENT_USER, 0, "user")]
    for root, view, scope in places:
        try:
            key = winreg.OpenKey(root, UNINSTALL, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, sub) as entry:
                        values = {}
                        for j in range(winreg.QueryInfoKey(entry)[1]):
                            value_name, value, _ = winreg.EnumValue(entry, j)
                            values[value_name] = value
                except OSError:
                    continue
                program = entry_of(sub, values, scope)
                if program and (program["name"].lower(), program["version"], scope) not in seen:
                    seen.add((program["name"].lower(), program["version"], scope))
                    found.append(program)
    return found


def entry_of(key_name, values, scope):
    """One Uninstall entry as a program, or None for updates and hidden pieces, the same ones Unused leaves out."""
    name = str(values.get("DisplayName") or "").strip()
    if (not name or values.get("SystemComponent") == 1 or values.get("ParentKeyName")
            or not values.get("UninstallString")
            or str(values.get("ReleaseType", "")).lower() in ("update", "hotfix", "security update")):
        return None
    return {"name": name, "version": str(values.get("DisplayVersion") or "").strip(),
            "publisher": str(values.get("Publisher") or "").strip(), "scope": scope,
            "steam": key_name.startswith("Steam App "), "part": bool(PARTS.search(name))}
