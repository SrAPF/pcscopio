"""Made-up programs and websites that may send notifications, with the shape of pcscopio.notifications.look()."""
import time

from pcscopio.notifications import TRAY, app

HOUR, DAY = 3600, 86400


def look():
    now = time.time()
    apps = [app("com.squirrel.Discord.Discord", "Discord", last=now - 2 * HOUR, kept=3),
            app("5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App", "WhatsApp", "store", last=now - 5 * HOUR, kept=6),
            app("Mozilla.Firefox", "Firefox", last=now - 3 * DAY),
            app("Microsoft.WindowsStore_8wekyb3d8bbwe!App", "Microsoft Store", "store", last=now - 9 * DAY),
            app("Spotify.Spotify", "Spotify", on=False, last=now - 40 * DAY),
            app("Microsoft.Office.OUTLOOK.EXE.15", "Outlook", last=now - DAY, center=False),
            app("Contoso.PhotoTool", "Photo Tool", on=False, last=now - 90 * DAY, guessed=True),
            app("Windows.SystemToast.WindowsUpdate.MoNotification2", "Windows Update", "windows", last=now - 4 * DAY),
            app("Windows.Defender.SecurityCenter", "Windows Security", "windows", last=now - 12 * DAY, kept=1),
            app("Windows.SystemToast.AutoPlay", "AutoPlay", "windows", last=now - 20 * DAY),
            app(TRAY + "1234567890", "", "tray", last=now - 30 * DAY, guessed=True)]
    sites = [{"browser": "firefox", "name": "Firefox", "profile": "default-release", "origin": origin}
             for origin in ("https://calendar.example.com", "https://win-prize-now.example.net")]
    sites.append({"browser": "edge", "name": "Microsoft Edge", "profile": "Alex", "origin": "https://mail.example.org"})
    return {"system": "windows", "readable": True, "toasts": True, "lock_screen": True, "apps": apps,
            "kept_read": True, "desktop": "", "sites": sites, "browsers": 2}
