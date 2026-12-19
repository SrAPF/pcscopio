"""Made-up time in front of each program for the screenshots, with the shape of pcscopio.timespent.look()."""
import time

from pcscopio.timespent import _program

# name, path, hours in front, times opened, days since last used
PROGRAMS = [
    ("catalog:firefox", "C:\\Program Files\\Mozilla Firefox\\firefox.exe", 41.5, 63, 0),
    ("Visual Studio Code", "C:\\Users\\alex\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe", 22.2, 18, 0),
    ("Spotify", "", 9.4, 25, 1), ("Discord", "", 6.1, 30, 0),
    ("windows:explorer", "", 3.3, 41, 0), ("Steam", "", 2.8, 6, 3),
    ("Microsoft Excel", "C:\\Program Files\\Microsoft Office\\root\\Office16\\EXCEL.EXE", 1.9, 7, 5),
    ("WhatsApp", "", 1.2, 22, 0), ("Photos", "", .6, 14, 2), ("VLC media player", "", .4, 3, 9),
    ("PhotoSync", "", .1, 2, 20), ("Notepad", "", .05, 9, 1),
]


def look():
    now = time.time()
    programs = [_program(name, path=path, focus=hours * 3600, runs=runs, last=now - days * 86400 - 1800)
                for name, path, hours, runs, days in PROGRAMS]
    return {"system": "windows", "source": "userassist", "programs": programs, "oldest": now - 410 * 86400,
            "tracking": True, "checked": now}
