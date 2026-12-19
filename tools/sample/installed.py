"""Made-up recent installations for the screenshots, with the shape of pcscopio.installed.look()."""
import time

from pcscopio.installed import DAYS, _item


def look():
    now = time.time()

    def ago(days, minutes=0):
        return now - days * 86400 - minutes * 60

    free = ago(2, 30)  # a free video converter that brought two extras along
    items = [
        _item("program", "Free Video Converter 4.2", free, "minute", publisher="Example Media Ltd.", detail="4.2"),
        _item("program", "Example Browser", free + 120, "minute", publisher="Sample Browsers Inc.", detail="118.0"),
        _item("program", "PC Speed Helper", free + 200, "minute", publisher="Helpful Tools S.L.", detail="1.0.3"),
        _item("task", "ExampleBrowserUpdate", free + 130, "minute", publisher="Sample Browsers Inc."),
        _item("program", "Spotify", ago(5, 10), "about", publisher="Spotify AB", detail="1.2.50"),
        _item("startup", "Spotify", ago(5, 9), "about", publisher="Spotify AB",
              detail="C:\\Users\\alex\\AppData\\Roaming\\Spotify\\Spotify.exe"),
        _item("part", "Microsoft Visual C++ 2015-2022 Redistributable (x64)", ago(9), "day",
              publisher="Microsoft Corporation", part=True, detail="14.40"),
        _item("store", "WhatsApp", ago(12, 300), "about", publisher="5319275A"),
        _item("extension", "Dark Reader", ago(16, 45), "minute", detail="Firefox (default-release)", browser="firefox"),
        _item("program", "LibreOffice 24.8", ago(23), "day", publisher="The Document Foundation", detail="24.8.2"),
    ]
    items.sort(key=lambda i: -i["when"])
    return {"system": "windows", "since": now - DAYS * 86400, "items": items, "admin": False, "checked": now}
