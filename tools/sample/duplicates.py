"""Made-up repeated files for the screenshots, with the shape of pcscopio.duplicates.look()."""
import time

HOME = "C:\\Users\\alex\\"
MB = 2**20
DAY = 86400


def _group(size, why, *files):
    now = time.time()
    return {"size": int(size * MB), "why": why,
            "files": [{"name": name, "folder": HOME + folder, "modified": now - days * DAY} for name, folder, days in files]}


def look():
    groups = [
        _group(4210, ["date", "name"], ("Wedding.mp4", "Videos", 610), ("Wedding.mp4", "OneDrive\\Videos\\2023", 610)),
        _group(2680, ["name"], ("ubuntu-24.04-desktop-amd64.iso", "Downloads", 220),
               ("ubuntu-24.04-desktop-amd64 (1).iso", "Downloads", 95)),
        _group(812, ["date"], ("Holidays in Lisbon.mov", "Desktop", 400), ("IMG_4471.MOV", "Pictures\\Phone", 400)),
        _group(356, ["date", "name"], ("Family photos.zip", "Downloads", 300), ("Family photos.zip", "Documents\\Backup", 300),
               ("Family photos - Copy.zip", "Documents\\Backup", 300)),
        _group(118, ["name"], ("Spotify setup.exe", "Downloads", 520), ("Spotify setup (1).exe", "Downloads", 140),
               ("Spotify setup (2).exe", "Downloads", 30)),
        _group(24.5, ["date", "name"], ("Tax return 2024.pdf", "Documents", 260), ("Tax return 2024.pdf", "Desktop", 260)),
        _group(9.8, ["date", "name"], ("Concert.jpg", "Pictures\\2024", 180), ("Concert.jpg", "OneDrive\\Pictures", 180)),
        _group(8.1, ["date", "name"], ("Beach.jpg", "Pictures\\2024", 181), ("Beach.jpg", "OneDrive\\Pictures", 181)),
        _group(7.6, ["date", "name"], ("Sunset.jpg", "Pictures\\2024", 182), ("Sunset.jpg", "OneDrive\\Pictures", 182)),
    ]
    return {"system": "windows", "roots": [HOME + f for f in ("Desktop", "Documents", "Downloads", "Music",
                                                             "OneDrive", "Pictures", "Videos")],
            "files": 4127, "minimum": MB, "denied": 0, "programs": 6, "cloud": 38, "stopped": False, "seconds": 11.4,
            "total": len(groups), "free": sum(g["size"] * (len(g["files"]) - 1) for g in groups),
            "pairs": [{"folders": [HOME + "OneDrive\\Pictures", HOME + "Pictures\\2024"], "count": 3,
                       "free": int(25.5 * MB)}],
            "groups": groups}
