"""A made-up protection state for the screenshots, with the shape of pcscopio.protection.look() on Windows."""


def look():
    return {"system": "windows", "laptop": True, "drive": "C:",
            "antivirus": [{"name": "Microsoft Defender Antivirus", "on": True, "current": True}],
            "defender": {"realtime": True, "running": True, "age": 0, "mode": "Normal"},
            "firewall": {"profiles": {"domain": True, "private": True, "public": True}, "others": [],
                         "networks": ["private"]},
            "updates": {"days": 9, "off": False, "restart": True, "paused": None},
            "encryption": 1,
            "backups": {"onedrive": ["desktop", "documents", "pictures"], "file_history": False, "windows7": False,
                        "timeshift": False, "deja_dup": False, "programs": [], "sync": []},
            "smartscreen": "on", "uac": {"lua": 1, "consent": 5, "secure": 1},
            "smb1": {"client": True, "server": False}}


def look_linux():
    return {"system": "linux", "laptop": True,
            "firewall": {"tool": "ufw", "on": False},
            "updates": {"auto": True, "days": 1, "pending": 4, "security": 0, "restart": False},
            "encryption": "disk",
            "backups": {"onedrive": [], "file_history": False, "windows7": False, "timeshift": True,
                        "deja_dup": False, "programs": [], "sync": ["Nextcloud"]},
            "sudo": {"member": True, "password": True, "root": False}}
