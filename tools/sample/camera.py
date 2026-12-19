"""Made-up cameras and their use, with the shape of pcscopio.camera.look(): Discord is holding the camera."""
import time

NOW = int(time.time())
DAY = 86400
DISCORD = "C:\\Users\\alex\\AppData\\Local\\Discord\\app-1.0.9241\\Discord.exe"
FIREFOX = "C:\\Program Files\\Mozilla Firefox\\firefox.exe"


def _camera(id_, name, present=True, problem=None, virtual=False, driver="usbvideo"):
    return {"id": id_, "name": name, "present": present, "problem": problem, "virtual": virtual, "driver": driver,
            "readable": None, "nodes": []}


def _use(kind, key, path="", name="", permission=None, ago=None, lasted=0, now=False):
    start = NOW - ago if ago is not None else None
    return {"id": key, "kind": kind, "path": path, "name": name, "description": "", "company": "",
            "permission": permission, "start": start, "stop": None if now or start is None else start + lasted,
            "now": now}


def look():
    return {
        "system": "windows", "frameserver": 3, "unbound": [], "group": None,
        "cameras": [
            _camera("USB\\VID_04F2&PID_B6D9&MI_00\\6&2A31C5F&0&0000", "Integrated Webcam"),
            _camera("USB\\VID_046D&PID_085E&MI_00\\7&1B2F44C1&0&0000", "Logitech BRIO", present=False),
        ],
        "switches": {"device": "allow", "apps": "allow", "desktop": "allow", "policy": None},
        "apps": [
            _use("desktop", DISCORD, DISCORD, ago=25 * 60, now=True),
            _use("store", "Microsoft.WindowsCamera_8wekyb3d8bbwe", name="Camera", permission="allow", ago=9 * DAY,
                 lasted=120),
            _use("desktop", FIREFOX, FIREFOX, ago=21 * DAY, lasted=25 * 60),
            _use("store", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm", name="WhatsApp", permission="deny"),
        ],
    }
