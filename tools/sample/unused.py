"""Made-up installed programs for the screenshots, with the shape of pcscopio.unused.look()."""
import time

from pcscopio.unused import _program

DAY = 86400
MB = 2**20
FILES = "C:\\Program Files\\"


def look():
    now = time.time()

    def ago(days):
        return now - days * DAY if days is not None else None

    def desktop(name, publisher, mb, installed, used, folder, now_open=False):
        return dict(_program("desktop", name, publisher=publisher, size=int(mb * MB) if mb else None,
                             installed=ago(installed), last_used=ago(used), folders=[FILES + folder]), now=now_open)

    def steam(name, appid, gb, played):
        return _program("steam", name, size=int(gb * 1024 * MB), last_used=ago(played), package=appid,
                        folders=[f"D:\\SteamLibrary\\steamapps\\common\\{name}"])

    programs = [
        steam("Red Dead Redemption 2", "1174180", 119.4, 410), steam("Cities: Skylines", "255710", 9.6, 260),
        steam("Portal 2", "620", 12.3, 12),
        desktop("Adobe Photoshop Elements 2023", "Adobe", 3870, 700, 380, "Adobe\\Photoshop Elements 2023"),
        desktop("Zoom Workplace", "Zoom Video Communications, Inc.", 412, 900, 150, "Zoom"),
        desktop("GIMP 2.10.38", "The GIMP Team", 345, 500, 200, "GIMP 2"),
        desktop("CCleaner", "Piriform Software", 96, 820, None, "CCleaner"),
        desktop("HP Smart Setup", "HP Inc.", 58, 640, None, "HP\\Smart Setup"),
        desktop("Audacity 3.6.4", "Audacity Team", 91, 400, 330, "Audacity"),
        desktop("Mozilla Firefox", "Mozilla", 254, 600, 0, "Mozilla Firefox", True),
        desktop("Spotify", "Spotify AB", 410, 640, 1, "Spotify"),
        desktop("VLC media player", "VideoLAN", 172, 700, 9, "VideoLAN\\VLC"),
        desktop("LibreOffice 24.8", "The Document Foundation", 1210, 300, 21, "LibreOffice"),
        desktop("Discord", "Discord Inc.", 108, 500, 0, "Discord", True),
        _program("store", "WhatsApp", size=219 * MB, installed=ago(200), last_used=ago(2),
                 folders=[FILES + "WindowsApps\\5319275A.WhatsAppDesktop_2.2645.101.0_x64__cv1g1gvanyjgm"],
                 package="5319275A.WhatsAppDesktop_cv1g1gvanyjgm"),
    ]
    return {"system": "windows", "programs": programs, "parts": 23, "since": ago(1100), "store": True,
            "manager": None, "checked": now}
