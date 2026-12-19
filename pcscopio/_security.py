"""Helpers shared by the Security screens (protection, accounts, shared): the registry, the local accounts and shares
through netapi32, share permissions, PowerShell for what has no simpler way, and Linux groups."""
import ctypes
import json
import os
import struct
import subprocess
import sys
import time

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
    from ctypes import wintypes as w

# Well-known groups, by their SID: the same in every language, unlike their names.
EVERYONE, ANONYMOUS, AUTHENTICATED = "S-1-1-0", "S-1-5-7", "S-1-5-11"
ADMINISTRATORS, USERS, GUESTS = "S-1-5-32-544", "S-1-5-32-545", "S-1-5-32-546"
WELL_KNOWN = {EVERYONE: "everyone", ANONYMOUS: "anonymous", AUTHENTICATED: "authenticated",
              ADMINISTRATORS: "administrators", USERS: "users", GUESTS: "guests"}
# What a share lets each one do. Windows shows these three as checkboxes.
FULL, CHANGE, READ = 0x1F01FF, 0x1301BF, 0x1200A9


# ---------- registry ----------

def values(path, root=None):
    """{name: value} of a registry key under HKLM (or `root`); empty if it doesn't exist or can't be read."""
    result = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE if root is None else root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                result[name] = value
    except OSError:
        pass
    return result


def subkeys(path, root=None):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE if root is None else root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def exists(path, root=None):
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE if root is None else root, path))
        return True
    except OSError:
        return False


# ---------- PowerShell, only for what has no other way ----------

def powershell(script, timeout=60):
    """Runs a script that prints JSON, and returns it parsed, or None. It reads values, never translated text."""
    program = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "WindowsPowerShell", "v1.0",
                           "powershell.exe")
    script = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; $ErrorActionPreference = 'SilentlyContinue'\n" + script
    try:
        done = subprocess.run([program, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                               script], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        return json.loads(done.stdout.decode("utf-8-sig", "replace") or "null")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def as_list(value):
    """ConvertTo-Json writes a list of one as the thing alone, and an empty list as nothing."""
    return [] if value is None else value if isinstance(value, list) else [value]


NETWORK_CATEGORIES = {0: "public", 1: "private", 2: "domain"}
_networks = {"at": -600.0, "value": None}


def networks():
    """The networks connected now, as public, private or domain, cached for a minute. None if unknown."""
    if WINDOWS and time.monotonic() - _networks["at"] >= 60:
        found = powershell("ConvertTo-Json -Compress -InputObject @(Get-NetConnectionProfile | "
                           "ForEach-Object { [int]$_.NetworkCategory })", 20)
        _networks["value"] = None if found is None else sorted(
            {NETWORK_CATEGORIES.get(c, "public") for c in as_list(found) if isinstance(c, int)})
        _networks["at"] = time.monotonic()
    return _networks["value"]


# ---------- local accounts (netapi32) ----------

UF_DISABLED, UF_LOCKED, UF_NO_PASSWORD_NEEDED, UF_NEVER_EXPIRES = 0x2, 0x10, 0x20, 0x10000
BUILT_IN = {500: "administrator", 501: "guest", 503: "default", 504: "wdag"}


def _netapi():
    net = ctypes.WinDLL("netapi32")
    net.NetUserEnum.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.POINTER(ctypes.c_void_p), w.DWORD,
                                ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    net.NetUserGetInfo.argtypes = [w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p)]
    net.NetShareEnum.argtypes = [w.LPWSTR, w.DWORD, ctypes.POINTER(ctypes.c_void_p), w.DWORD,
                                 ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    net.NetApiBufferFree.argtypes = [ctypes.c_void_p]
    return net


def _enumerate(call, structure):
    """Calls a Net*Enum function and returns copies of what it found, or None if Windows said no."""
    net = _netapi()
    buffer, read, total, resume = ctypes.c_void_p(), w.DWORD(), w.DWORD(), w.DWORD()
    if call(net, ctypes.byref(buffer), ctypes.byref(read), ctypes.byref(total), ctypes.byref(resume)) != 0:
        return None
    try:
        items = ctypes.cast(buffer, ctypes.POINTER(structure))
        return [{name: getattr(items[i], name) for name, _ in structure._fields_} for i in range(read.value)]
    finally:
        net.NetApiBufferFree(buffer)


def users():
    """The local accounts (USER_INFO_3): name, rid, flags, priv (2 = administrator), password age, profile..."""
    class Info(ctypes.Structure):
        _fields_ = [("name", w.LPWSTR), ("password", w.LPWSTR), ("password_age", w.DWORD), ("priv", w.DWORD),
                    ("home_dir", w.LPWSTR), ("comment", w.LPWSTR), ("flags", w.DWORD), ("script_path", w.LPWSTR),
                    ("auth_flags", w.DWORD), ("full_name", w.LPWSTR), ("usr_comment", w.LPWSTR), ("parms", w.LPWSTR),
                    ("workstations", w.LPWSTR), ("last_logon", w.DWORD), ("last_logoff", w.DWORD),
                    ("acct_expires", w.DWORD), ("max_storage", w.DWORD), ("units_per_week", w.DWORD),
                    ("logon_hours", ctypes.c_void_p), ("bad_pw_count", w.DWORD), ("num_logons", w.DWORD),
                    ("logon_server", w.LPWSTR), ("country_code", w.DWORD), ("code_page", w.DWORD),
                    ("user_id", w.DWORD), ("primary_group_id", w.DWORD), ("profile", w.LPWSTR),
                    ("home_dir_drive", w.LPWSTR), ("password_expired", w.DWORD)]
    # 2 = FILTER_NORMAL_ACCOUNT: people, not the accounts other computers use to trust this one.
    found = _enumerate(lambda net, *out: net.NetUserEnum(None, 3, 2, out[0], 0xFFFFFFFF, *out[1:]), Info)
    if found is None:
        return None
    return [{k: u[k] for k in ("name", "full_name", "priv", "flags", "password_age", "last_logon", "num_logons",
                               "user_id")} for u in found]


def microsoft_account(name):
    """True if the account signs in with a Microsoft account (USER_INFO_24), None if Windows didn't say."""
    class Info(ctypes.Structure):
        _fields_ = [("internet_identity", w.BOOL), ("flags", w.DWORD), ("provider", w.LPWSTR),
                    ("principal", w.LPWSTR), ("sid", ctypes.c_void_p)]
    net, buffer = _netapi(), ctypes.c_void_p()
    if net.NetUserGetInfo(None, name, 24, ctypes.byref(buffer)) != 0:
        return None
    try:
        return bool(ctypes.cast(buffer, ctypes.POINTER(Info))[0].internet_identity)
    finally:
        net.NetApiBufferFree(buffer)


def sid_of(name):
    """'S-1-5-21-...' for a local account name, or None."""
    advapi = ctypes.WinDLL("advapi32")
    sid, size, domain, domain_size, use = ctypes.create_string_buffer(68), w.DWORD(68), ctypes.create_unicode_buffer(256), \
        w.DWORD(256), w.DWORD()
    if not advapi.LookupAccountNameW(None, name, sid, ctypes.byref(size), domain, ctypes.byref(domain_size),
                                     ctypes.byref(use)):
        return None
    return parse_sid(sid.raw[:size.value])


def name_of(sid):
    """The name of a SID in this computer's language, or the SID itself."""
    advapi, kernel = ctypes.WinDLL("advapi32"), ctypes.WinDLL("kernel32")
    pointer = ctypes.c_void_p()
    if not advapi.ConvertStringSidToSidW(sid, ctypes.byref(pointer)):
        return sid
    try:
        name, size, domain, domain_size, use = ctypes.create_unicode_buffer(256), w.DWORD(256), \
            ctypes.create_unicode_buffer(256), w.DWORD(256), w.DWORD()
        if advapi.LookupAccountSidW(None, pointer, name, ctypes.byref(size), domain, ctypes.byref(domain_size),
                                    ctypes.byref(use)):
            return name.value
        return sid
    finally:
        kernel.LocalFree(pointer)


def profiles():
    """{SID: last time its profile was loaded or unloaded, as seconds since 1970}: when it was last used here."""
    result = {}
    base = "SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList"
    for sid in subkeys(base):
        v = values(base + "\\" + sid)
        times = [(v.get(f"LocalProfile{kind}TimeHigh") or 0) << 32 | (v.get(f"LocalProfile{kind}TimeLow") or 0)
                 for kind in ("Load", "Unload")]
        newest = max(times)
        result[sid] = newest / 10**7 - 11644473600 if newest else None
    return result


# ---------- shares ----------

def shares():
    """Every share of this computer (SHARE_INFO_2): name, type, remark, path, current_uses. None if Windows said no."""
    class Info(ctypes.Structure):
        _fields_ = [("netname", w.LPWSTR), ("type", w.DWORD), ("remark", w.LPWSTR), ("permissions", w.DWORD),
                    ("max_uses", w.DWORD), ("current_uses", w.DWORD), ("path", w.LPWSTR), ("passwd", w.LPWSTR)]

    class Basic(ctypes.Structure):
        _fields_ = [("netname", w.LPWSTR), ("type", w.DWORD), ("remark", w.LPWSTR)]
    for level, structure in ((2, Info), (1, Basic)):  # level 2 holds the folder; older systems keep it for admins
        found = _enumerate(lambda net, *out: net.NetShareEnum(None, level, out[0], 0xFFFFFFFF, *out[1:]), structure)
        if found is not None:
            return [{"name": s["netname"], "type": s["type"], "remark": s["remark"] or "", "path": s.get("path"),
                     "uses": s.get("current_uses")} for s in found]
    return None


def parse_sid(data, at=0):
    """A binary SID -> 'S-1-5-32-544'."""
    count = data[at + 1]
    authority = int.from_bytes(data[at + 2:at + 8], "big")
    parts = struct.unpack_from(f"<{count}I", data, at + 8)
    return "S-" + "-".join(map(str, (data[at], authority, *parts)))


def allowed(descriptor):
    """[(SID, access mask)] allowed by a self-relative security descriptor; denials are left out. None if unreadable."""
    try:
        dacl = struct.unpack_from("<I", descriptor, 16)[0]
        if not dacl:
            return [(EVERYONE, FULL)]  # no list at all means no limits
        count = struct.unpack_from("<H", descriptor, dacl + 4)[0]
        at, result = dacl + 8, []
        for _ in range(count):
            kind, _, length, mask = struct.unpack_from("<BBHI", descriptor, at)
            if kind == 0:  # ACCESS_ALLOWED_ACE
                result.append((parse_sid(descriptor, at + 8), mask))
            at += length
        return result
    except (struct.error, IndexError):
        return None


def access(mask):
    """'full', 'change' or 'read', the same three steps Windows shows."""
    if mask & FULL == FULL or mask & 0x10000000:
        return "full"
    if mask & 0x2 or mask & 0x40000000:  # FILE_WRITE_DATA or GENERIC_WRITE
        return "change"
    return "read"


# ---------- Linux ----------

def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return file.read()
    except OSError:
        return None


def groups(path="/etc/group"):
    """{group name: (gid, [members])} from /etc/group."""
    result = {}
    for line in (read(path) or "").splitlines():
        parts = line.split(":")
        if len(parts) >= 4 and parts[2].isdigit():
            result[parts[0]] = (int(parts[2]), [m for m in parts[3].split(",") if m])
    return result


ADMIN_GROUPS = ("sudo", "wheel", "admin")
