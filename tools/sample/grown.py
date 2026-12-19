"""Made-up folders that grew, for the screenshots, with the shape of pcscopio.grown.look()."""
HOME = "C:\\Users\\alex"
MB = 2**20


def _row(path, mb, new_mb, entry="", inside="", rest=False, biggest=None):
    full = path if path.startswith("C:") else HOME + "\\" + path
    return {"path": full, "shown": full.replace(HOME, "~"), "size": int(mb * MB), "new": int(new_mb * MB),
            "rest": rest, "entry": entry, "inside": inside, "program": "",
            "biggest": None if rest else {"name": biggest[0], "size": int(biggest[1] * MB), "new": biggest[2]}
            if biggest else {"name": "data_1", "size": 6 * MB, "new": True}}


def look():
    rows = [
        _row("Downloads", 6820, 6820, "downloads", biggest=("ubuntu-24.04-desktop-amd64.iso", 5900, True)),
        _row("AppData\\Local\\Packages\\CanonicalGroupLimited.Ubuntu_79rhkp1fndgsc", 4210, 0, "wsl",
             biggest=("ext4.vhdx", 4210, False)),
        _row("AppData\\Local\\Temp", 1930, 1880, "temp", biggest=("setup-installer.exe", 260, True)),
        _row("C:\\Windows\\SoftwareDistribution", 1210, 1210, "windows-update",
             biggest=("windows11.0-kb.cab", 840, True)),
        _row("AppData\\Local\\Google\\Chrome\\User Data\\Default\\Cache", 610, 540, "browser-cache"),
        _row("OneDrive", 455, 430, "onedrive", biggest=("Holidays.mp4", 380, True)),
        _row("Videos\\Phone", 318, 318, inside="videos", biggest=("VID_20261214.mp4", 212, True)),
        _row("AppData\\Local\\Microsoft\\Outlook", 140, 0, inside="appdata",
             biggest=("alex@example.com.ost", 140, False)),
        _row("AppData\\Local\\npm-cache", 96, 96, "npm"),
        _row("Documents", 64, 41, "documents", rest=True),
    ]
    return {"system": "windows", "days": 7, "limit": 20, "seconds": 14.2, "stopped": False,
            "roots": [HOME, "C:\\ProgramData", "C:\\Windows\\SoftwareDistribution"],
            "files": 486213, "folders": 61480,
            "denied": 37, "recent_files": 21894, "recent": sum(r["size"] for r in rows) + 210 * MB,
            "new": sum(r["new"] for r in rows) + 120 * MB, "rows": rows}
