"""Why doesn't the camera work? Whether there is one, its driver, the privacy switches and who is holding it. It only
reads: it never switches anything on or off."""
import glob
import os
import sys

from . import _devices, _security, privacy, problems
from .console import bold, mark, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
LEVELS = ("critical", "warning", "unknown", "ok")
VIDEO_CLASS = "0e"  # what a USB camera says it is


def look():
    data = {"system": "windows" if WINDOWS else "linux", "cameras": [], "unbound": [], "frameserver": None,
            "switches": None, "apps": [], "group": None}
    if WINDOWS:
        data["cameras"] = _windows_cameras(_devices.devices())
        # Cameras reach programs through this service; it starts by itself when needed, unless it is disabled.
        data["frameserver"] = _security.values("SYSTEM\\CurrentControlSet\\Services\\FrameServer").get("Start")
    else:
        data["cameras"], data["unbound"] = _linux_cameras(), _unbound(_devices.linux_usb())
        data["group"] = _video_group()
    webcam = next(c for c in privacy.look()["capabilities"] if c["id"] == "webcam")
    data["switches"] = webcam["switches"] if WINDOWS else None
    data["apps"] = webcam["apps"]
    return data


def _camera(id_, name, present=True, problem=None, virtual=False, driver="", readable=None, nodes=()):
    return {"id": id_, "name": name, "present": present, "problem": problem, "virtual": virtual,
            "driver": driver or "", "readable": readable, "nodes": list(nodes)}


def _windows_cameras(devices):
    found = []
    for d in devices:
        name = d["name"] or d["told"] or ""
        # "Image" also holds scanners: only the ones with the camera driver of Windows, or that say they are one.
        if d["cls"] == "Camera" or d["cls"] == "Image" and (d["service"] == "usbvideo" or "cam" in name.lower()):
            problem = d["problem"] if d["problem"] != _devices.NOT_THERE else None
            found.append(_camera(d["id"], name, d["present"], problem, d["id"].upper().startswith(("ROOT\\", "SWD\\")),
                                 d["service"] or ""))
    return sorted(found, key=lambda c: (not c["present"], c["virtual"], c["name"].lower()))


def _linux_cameras(root="/sys/class/video4linux", dev="/dev"):
    groups = {}
    for folder in sorted(glob.glob(root + "/video*")):
        node = dev + "/" + os.path.basename(folder)
        # A camera usually makes two or more of these (picture and extra data): they share the same device.
        parent = os.path.realpath(folder + "/device") if os.path.exists(folder + "/device") else folder
        driver = os.path.basename(os.path.realpath(folder + "/device/driver")) \
            if os.path.exists(folder + "/device/driver") else ""
        camera = groups.setdefault(parent, _camera(os.path.basename(folder), _devices.read(folder + "/name") or "",
                                                   driver=driver, virtual=driver == "v4l2loopback", readable=False))
        camera["nodes"].append(node)
        camera["readable"] = camera["readable"] or os.access(node, os.R_OK | os.W_OK)
    return list(groups.values())


def _unbound(usb):
    """USB cameras plugged in whose picture part has no driver: Linux sees them but can't use them."""
    names = []
    for d in usb:
        if any(p["class"] == VIDEO_CLASS and not p["driver"] for p in d["parts"]):
            names.append(d["product"] or _devices.vendor(d["vid"]) or f"USB {d['vid']}:{d['pid']}")
    return names


def _video_group():
    members = _security.groups()
    if "video" not in members:
        return {"exists": False, "member": False, "listed": False}
    gid, names = members["video"]
    try:
        mine = gid in os.getgroups()
    except OSError:
        mine = False
    # Joining a group only counts after signing in again: listed but not yet a member.
    return {"exists": True, "member": mine, "listed": os.environ.get("USER", "") in names}


# ---------- in words ----------

def tell(data, lang):
    windows_ = data["system"] == "windows"
    apps = [privacy._tell_app(a, "webcam", lang) for a in data["apps"]]
    apps = sorted([a for a in apps if a["used"] or a["now"]], key=lambda a: (not a["now"], -(a["start"] or 0)))
    checks = _checks(data, apps, lang)
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    first = next((c for c in checks if c["level"] in ("critical", "warning")), None)
    real = [c for c in data["cameras"] if c["present"] and not c["virtual"]]
    if first:
        headline = first["title"]
    elif real:
        headline = t(lang, "camera.headline_ok", name=real[0]["name"] or t(lang, "camera.unnamed"))
    else:
        headline = t(lang, "camera.headline_unknown")
    cameras = [_tell_camera(c, windows_, lang) for c in data["cameras"] if c["present"]]
    notes = [t(lang, "camera.note." + data["system"])]
    return {"level": checks[0]["level"] if checks else "unknown", "headline": headline, "checks": checks,
            "cameras": cameras, "apps": [{"name": a["name"], "when": a["when"], "now": a["now"]} for a in apps[:10]],
            "notes": notes, "system": data["system"]}


def _check(level, key, lang, **values):
    return {"level": level, "title": t(lang, f"camera.check.{key}", **values),
            "detail": t(lang, f"camera.check.{key}.detail", **values)}


def _names(names, lang):
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else t(lang, "camera.and", first=", ".join(names[:-1]), last=names[-1])


def _checks(data, apps, lang):
    windows_ = data["system"] == "windows"
    checks = []
    present = [c for c in data["cameras"] if c["present"]]
    real = [c for c in present if not c["virtual"]]
    if not real:
        away = [c["name"] for c in data["cameras"] if not c["present"] and not c["virtual"] and c["name"]]
        if data["unbound"]:
            checks.append(_check("critical", "no_driver_linux", lang, names=_names(data["unbound"], lang)))
        elif away:
            checks.append(_check("critical", "away", lang, names=_names(away[:3], lang)))
        else:
            checks.append(_check("critical", "none_" + data["system"], lang))
        if present:
            checks.append(_check("warning", "only_virtual", lang, names=_names([c["name"] for c in present], lang)))
    for c in real:
        name = c["name"] or t(lang, "camera.unnamed")
        if c["problem"] == _devices.DISABLED:
            checks.append(_check("critical", "disabled", lang, name=name))
        elif c["problem"]:
            title, advice = problems.codes().get(str(c["problem"]), {}).get(lang) or (
                t(lang, "camera.problem_unknown"), t(lang, "camera.problem_unknown_do"))
            checks.append({"level": "critical", "title": t(lang, "camera.check.problem", name=name, what=title),
                           "detail": advice})
        elif not windows_ and not c["readable"]:
            group = data["group"] or {}
            key = ("denied_member" if group.get("member") else "denied_relogin" if group.get("listed")
                   else "denied" if group.get("exists") else "denied_nogroup")
            checks.append(_check("critical", key, lang, name=name))
        elif not windows_:
            checks.append(_check("ok", "works_linux", lang, name=name, driver=c["driver"] or "?"))
        else:
            checks.append(_check("ok", "works", lang, name=name))
    # Another program holding it is the most common cause, so it comes before the other warnings.
    now = [a["name"] for a in apps if a["now"]]
    if now:
        checks.append(_check("warning", "in_use", lang, names=_names(now, lang)))
    elif windows_:
        last = next((a for a in apps if a["used"]), None)
        if last:
            checks.append(_check("ok", "last", lang, name=last["name"], when=last["when"]))
    if windows_ and data["frameserver"] == 4:
        checks.append(_check("critical", "frameserver", lang))
    if windows_:
        checks.extend(_switches(data, lang))
    if not windows_:
        checks.append(_check("unknown", "others_linux", lang))
    checks.append(_check("unknown", "cover", lang))
    return checks


def _switches(data, lang):
    s = data["switches"] or {}
    if s.get("policy") == 2:
        return [_check("critical", "policy", lang)]
    if s.get("device") == "deny":
        return [_check("critical", "device_off", lang)]
    found = []
    if s.get("apps") == "deny":
        found.append(_check("critical", "apps_off", lang))
    if s.get("desktop") == "deny":
        found.append(_check("critical", "desktop_off", lang))
    if not found:
        found.append(_check("ok", "switches_on", lang))
    if s.get("apps") != "deny":
        denied = [privacy._tell_app(a, "webcam", lang)["name"] for a in data["apps"]
                  if a["kind"] == "store" and a["permission"] == "deny"]
        if denied:
            found.append(_check("warning", "apps_denied", lang, names=_names(denied, lang)))
    return found


def _tell_camera(c, windows_, lang):
    if c["problem"] == _devices.DISABLED:
        state = "disabled"
    elif c["problem"]:
        state = "problem"
    elif not windows_ and not c["readable"]:
        state = "denied"
    else:
        state = "virtual" if c["virtual"] else "ready"
    facts = [t(lang, "camera.driver", driver=c["driver"])] if c["driver"] else []
    facts += c["nodes"]
    return {"name": c["name"] or t(lang, "camera.unnamed"), "state": state,
            "state_text": t(lang, "camera.state." + state), "facts": " · ".join(facts),
            "level": "ok" if state in ("ready", "virtual") else "critical"}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for c in told["checks"]:
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {c['title']}")
        paragraph(c["detail"], 4)
    if told["cameras"]:
        print("\n" + bold(t(lang, "camera.cameras")))
        for c in told["cameras"]:
            print(f"    {c['name']}: {c['state_text']}" + (f" ({c['facts']})" if everything and c["facts"] else ""))
    if told["apps"]:
        print("\n" + bold(t(lang, "camera.apps")))
        for a in told["apps"] if everything else told["apps"][:5]:
            print(f"    {a['when']:>16}  {a['name']}")
    for note in told["notes"]:
        print()
        paragraph(note)
