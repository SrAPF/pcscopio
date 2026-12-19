"""Made-up uses of the camera, microphone and location, with the shape of pcscopio.privacy.look()."""
import time

NOW = int(time.time())
HOUR, DAY = 3600, 86400


def _use(kind, key, path="", name="", permission=None, ago=None, lasted=0, now=False):
    start = NOW - ago if ago is not None else None
    return {"id": key, "kind": kind, "path": path, "name": name, "description": "", "company": "",
            "permission": permission, "start": start, "stop": None if now or start is None else start + lasted,
            "now": now}


def look():
    switches = {"device": "allow", "apps": "allow", "desktop": "allow", "policy": None}
    return {"system": "windows", "capabilities": [
        {"id": "webcam", "switches": dict(switches), "apps": [
            _use("desktop", "C:\\Users\\alex\\AppData\\Local\\Discord\\app-1.0.9241\\Discord.exe",
                 "C:\\Users\\alex\\AppData\\Local\\Discord\\app-1.0.9241\\Discord.exe", ago=2 * DAY, lasted=40 * 60),
            _use("store", "Microsoft.WindowsCamera_8wekyb3d8bbwe", name="Camera", permission="allow", ago=9 * DAY,
                 lasted=120),
            _use("desktop", "C:\\Program Files\\Mozilla Firefox\\firefox.exe",
                 "C:\\Program Files\\Mozilla Firefox\\firefox.exe", ago=21 * DAY, lasted=25 * 60),
            _use("store", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm", name="WhatsApp", permission="deny")]},
        {"id": "microphone", "switches": dict(switches), "apps": [
            _use("desktop", "C:\\Users\\alex\\AppData\\Local\\Discord\\app-1.0.9241\\Discord.exe",
                 "C:\\Users\\alex\\AppData\\Local\\Discord\\app-1.0.9241\\Discord.exe", ago=12 * 60, now=True),
            _use("desktop", "C:\\Program Files (x86)\\Steam\\steam.exe", "C:\\Program Files (x86)\\Steam\\steam.exe",
                 ago=3 * DAY, lasted=2 * HOUR),
            _use("store", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm", name="WhatsApp", permission="allow",
                 ago=6 * DAY, lasted=4 * 60),
            _use("desktop", "C:\\Program Files\\Mozilla Firefox\\firefox.exe",
                 "C:\\Program Files\\Mozilla Firefox\\firefox.exe", ago=21 * DAY, lasted=25 * 60)]},
        {"id": "location", "switches": dict(switches, desktop="deny"), "apps": [
            _use("store", "Microsoft.WindowsMaps_8wekyb3d8bbwe", name="Maps", permission="allow", ago=30 * DAY,
                 lasted=60),
            _use("store", "Microsoft.BingWeather_8wekyb3d8bbwe", name="Weather", permission="prompt")]},
    ]}
