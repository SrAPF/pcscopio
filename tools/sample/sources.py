"""Made-up sources for the screenshots, with the shape of pcscopio.sources.look()."""
import time

from pcscopio.sources import _group


def _items(*pairs):
    return [{"name": name, "detail": detail} for name, detail in pairs]


def look():
    machine = _items(
        ("Mozilla Firefox (x64 es-ES)", "Mozilla"), ("Adobe Photoshop Elements 2023", "Adobe"),
        ("GIMP 2.10.38", "The GIMP Team"), ("CCleaner", "Piriform Software"), ("HP Smart Setup", "HP Inc."),
        ("Audacity 3.6.4", "Audacity Team"), ("VLC media player", "VideoLAN"),
        ("LibreOffice 24.8.2.1", "The Document Foundation"), ("Steam", "Valve Corporation"),
        ("Logi Options+", "Logitech"), ("7-Zip 24.08 (x64)", "Igor Pavlov"), ("Google Chrome", "Google LLC"),
        ("NVIDIA App 11.0.1.163", "NVIDIA Corporation"), ("Git", "The Git Development Community"),
        ("Microsoft Office Home and Student 2016 - en-us", "Microsoft Corporation"),
        ("PhotoSync Companion", "touchbyte GmbH"), ("Python 3.9.13 (64-bit)", "Python Software Foundation"))
    user = _items(("Microsoft Visual Studio Code (User)", "Microsoft Corporation"), ("Discord", "Discord Inc."),
                  ("Spotify", "Spotify AB"), ("Zoom Workplace", "Zoom Video Communications, Inc."),
                  ("Microsoft OneDrive", "Microsoft Corporation"))
    groups = [
        _group("store", _items(("WhatsApp", ""), ("Netflix", ""), ("Spotify Music", ""), ("iCloud", ""))),
        _group("outside", []),
        _group("machine", machine), _group("user", user),
        _group("steam", _items(("Red Dead Redemption 2", "Rockstar Games"), ("Cities: Skylines", "Colossal Order Ltd."),
                               ("Portal 2", "Valve"))),
        _group("winget", _items(("7-Zip", ""), ("Git", ""), ("Google Chrome", ""),
                                ("Microsoft Visual Studio Code", ""))),
        _group("scoop", []), _group("chocolatey", []),
    ]
    return {"system": "windows", "groups": groups, "builtin": 46, "store_read": True, "winget": "read", "parts": 28,
            "repos": [], "remotes": [], "manager": "", "checked": time.time()}
