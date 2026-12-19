"""Things only Windows has: the details inside an .exe file, and services."""
import ctypes
import functools
import struct
import sys

import psutil


@functools.lru_cache(4096)
def exe_details(path):
    """(description, company) as claimed by the file itself. It can lie."""
    if sys.platform != "win32" or not path:
        return "", ""
    api = ctypes.windll.version
    length = api.GetFileVersionInfoSizeW(path, None)
    if not length:
        return "", ""
    data = ctypes.create_string_buffer(length)
    if not api.GetFileVersionInfoW(path, 0, length, data):
        return "", ""

    def read(key):
        pointer, size = ctypes.c_void_p(), ctypes.c_uint()
        if api.VerQueryValueW(data, key, ctypes.byref(pointer), ctypes.byref(size)) and size.value:
            return pointer
        return None

    translation = read("\\VarFileInfo\\Translation")
    if not translation:
        return "", ""
    language, codepage = (ctypes.c_ushort * 2).from_address(translation.value)

    def text(field):
        pointer = read(f"\\StringFileInfo\\{language:04x}{codepage:04x}\\{field}")
        return ctypes.wstring_at(pointer.value).strip() if pointer else ""

    return text("FileDescription"), text("CompanyName")


def private_memory():
    """{pid: bytes that only that process uses}, the figure Task Manager shows. Empty if Windows doesn't say."""
    if sys.platform != "win32" or sys.maxsize < 2**32:
        return {}  # the positions below are those of 64-bit Windows
    size, code = ctypes.c_ulong(2**20), 0xC0000004
    while code == 0xC0000004:  # not enough room: new processes may have appeared meanwhile
        size.value += 2**16
        data = ctypes.create_string_buffer(size.value)
        code = ctypes.windll.ntdll.NtQuerySystemInformation(5, data, size.value, ctypes.byref(size)) & 0xFFFFFFFF
    result, at = {}, 0
    while not code:
        step, _, own = struct.unpack_from("<IIq", data, at)
        result[struct.unpack_from("<Q", data, at + 0x50)[0]] = own
        if not step:
            break
        at += step
    return result


def services():
    """{pid: [names of the services running inside it]}"""
    result = {}
    if sys.platform != "win32":
        return result
    for service in psutil.win_service_iter():
        try:
            pid = service.pid()
            if pid:
                result.setdefault(pid, []).append(service.display_name())
        except (psutil.Error, OSError):
            continue
    return result
