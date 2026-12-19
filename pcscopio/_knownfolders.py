"""Where Windows keeps the person's folders, such as Documents, wherever they have been moved to."""
import ctypes
import functools
import sys
import uuid

WINDOWS = sys.platform == "win32"

DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"
PICTURES = "33E28130-4E1E-4676-835A-98395C3BC3BB"
VIDEOS = "18989B1D-99B5-455B-841C-AB7C74E4DDFC"
MUSIC = "4BD8D571-6D19-48D3-BE97-422220080E43"
DOWNLOADS = "374DE290-123F-4565-9164-39C4925E467B"
DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"


@functools.lru_cache(64)
def known_folder(guid):
    """The path of a folder Windows knows by its GUID, or "" if it doesn't exist here."""
    if not WINDOWS:
        return ""
    try:
        wanted = ctypes.create_string_buffer(uuid.UUID(guid.strip("{}")).bytes_le, 16)
    except ValueError:
        return ""
    found = ctypes.c_wchar_p()
    shell = ctypes.windll.shell32
    shell.SHGetKnownFolderPath.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                           ctypes.POINTER(ctypes.c_wchar_p)]
    try:
        if shell.SHGetKnownFolderPath(wanted, 0, None, ctypes.byref(found)) != 0:
            return ""
        return found.value or ""
    finally:
        ctypes.windll.ole32.CoTaskMemFree(found)
