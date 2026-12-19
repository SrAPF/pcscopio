"""Made-up data for the screenshots, with the same shape as pcscopio.startup.look()."""

APPS = "C:\\Users\\alex\\AppData\\Local\\"
FILES = "C:\\Program Files\\"


def _item(kind, name, program, arguments="", event="logon", on=True, folder="", missing=False, description=""):
    return {"kind": kind, "name": name, "program": program, "arguments": arguments, "when": [{"event": event}],
            "on": on, "folder": folder, "description": "" if missing else description or name, "company": "",
            "missing": missing}


def look():
    return {"windows": True, "admin": False, "failed": [], "system": {"services": 71, "tasks": 138}, "items": [
        _item("run", "Spotify", APPS + "Spotify\\Spotify.exe", "--autostart --minimized"),
        _item("run", "Steam", "C:\\Program Files (x86)\\Steam\\steam.exe", "-silent"),
        _item("run", "Discord", APPS + "Discord\\Update.exe", "--processStart Discord.exe"),
        _item("run", "OneDrive", APPS + "Microsoft\\OneDrive\\OneDrive.exe", "/background"),
        _item("run", "EpicGamesLauncher", "C:\\Program Files (x86)\\Epic Games\\Launcher\\EpicGamesLauncher.exe",
              "-silent", on=False),
        _item("run", "Teams", APPS + "Microsoft\\WindowsApps\\ms-teams.exe", on=False, description="Microsoft Teams"),
        _item("run", "SecurityHealth", "C:\\Windows\\System32\\SecurityHealthSystray.exe",
              description="Windows Security notification icon"),
        _item("run", "PhotoFrame", "C:\\Users\\alex\\Downloads\\PhotoFrame\\photoframe.exe"),
        _item("store", "WhatsApp", FILES + "WindowsApps\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm", on=False),
        _item("service", "NVIDIA Display Container LS", FILES + "NVIDIA Corporation\\NVDisplay.Container.exe",
              event="boot"),
        _item("service", "Realtek Audio Universal Service", "C:\\Windows\\System32\\RtkAudUService64.exe",
              event="boot"),
        _item("service", "Adobe Acrobat Update Service",
              "C:\\Program Files (x86)\\Common Files\\Adobe\\ARM\\armsvc.exe", event="boot"),
        _item("service", "Old Printer Helper", FILES + "Old Printer\\helper.exe", event="boot", missing=True),
        _item("task", "GoogleUpdaterTask", "C:\\Program Files (x86)\\Google\\GoogleUpdater\\updater.exe", "--wake",
              "hourly", folder="\\GoogleSystem\\GoogleUpdater"),
        _item("task", "Firefox Default Browser Agent", FILES + "Mozilla Firefox\\default-browser-agent.exe", "do-task",
              "daily", folder="\\Mozilla"),
    ]}
