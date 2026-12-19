"""What is plugged in by USB, what is built in, and the USB devices plugged in before. It only reads."""
import ctypes
import os
import re

import psutil

from . import _devices
from .console import bold, paragraph
from ._devices import WINDOWS
from .texts import size, t

# Kinds, the most telling first: a phone that also charges is a phone.
KINDS = ("phone", "storage", "camera", "gamepad", "keyboard_mouse", "keyboard", "mouse", "audio", "printer",
         "scanner", "network", "bluetooth", "card", "fingerprint", "serial", "hub", "other")
CLASSES = {"diskdrive": "storage", "keyboard": "keyboard", "mouse": "mouse", "image": "camera", "camera": "camera",
           "xnacomposite": "gamepad", "xboxcomposite": "gamepad", "androidusbdeviceclass": "phone", "media": "audio",
           "audioendpoint": "audio", "printer": "printer", "usbprint": "printer", "net": "network",
           "bluetooth": "bluetooth", "ports": "serial", "smartcardreader": "card", "biometric": "fingerprint"}
CATEGORIES = (("storage", "storage"), ("communication.phone", "phone"), ("input.gaming", "gamepad"),
              ("imaging.scanner", "scanner"), ("imaging", "camera"), ("printfax", "printer"))
SUFFIXES = re.compile(r"\s+(USB Device|SCSI Disk Device|USB SCSI Disk Device)$", re.I)
GENERIC = {"", "mtp", "usb composite device", "usb device", "usb2.0-crw", "usb mass storage device"}
LIMIT = 100  # devices plugged in before: enough to recognise them, not a whole archive


def look():
    found = _windows() if WINDOWS else _linux()
    found["drives"] = _drives()
    return found


def _thing(**known):
    thing = dict.fromkeys(("id", "name", "maker", "first", "arrival", "removal", "problem"))
    thing.update(kinds=[], files=False, present=False, inside=False, labels=[])
    thing.update(known)
    return thing


# ---------- Windows ----------

def _is_usb(d):
    parts = d["id"].upper().split("\\")
    # USB\VID_x&PID_y\serial is a device; with &MI_ or &IG_ it is one part of it; ROOT_HUB is the socket itself.
    return len(parts) == 3 and parts[0] == "USB" and "ROOT_HUB" not in parts[1] \
        and not re.search(r"&(MI|IG)_", parts[1])


def _windows():
    found, boxes = _devices.devices(), _devices.containers()
    by_id, children = _devices.family(found)
    usb = [d for d in found if _is_usb(d)]
    # One physical thing can show up as several USB devices: the same container, or the same serial number.
    groups, owner = [], {}
    for d in usb:
        vid, _, serial = _devices.usb_ids(d)
        keys = [k for k in ((d["container"] if d["container"] not in ("", _devices.HERE) else None),
                            (vid, serial) if serial else None, d["id"]) if k]
        index = next((owner[k] for k in keys if k in owner), None)
        if index is None:
            index = len(groups)
            groups.append([])
        groups[index].append(d)
        for k in keys:
            owner.setdefault(k, index)
    volumes = {}
    for d in found:
        if d["id"].upper().startswith("SWD\\WPDBUSENUM\\") and d["container"] and d["name"]:
            volumes.setdefault(d["container"], []).append(d["name"])
    things = [_group(g, children, boxes, volumes) for g in groups]
    now = [x for x in things if x["present"] and not x["inside"]]
    inside = [x for x in things if x["present"] and x["inside"]]
    before = sorted((x for x in things if not x["present"] and not x["inside"]),
                    key=lambda x: -(x["arrival"] or x["first"] or 0))
    return {"system": "windows", "now": now, "inside": inside, "before": before[:LIMIT], "more": len(before) - LIMIT
            if len(before) > LIMIT else 0, "history": True}


def _parts(device, children):
    """The device and its pieces, stopping at other USB devices plugged into it (a hub holds other things)."""
    result, todo = [], [device]
    while todo:
        d = todo.pop()
        result.append(d)
        # Bluetooth devices hang from the adapter, but they are not plugged in by USB.
        todo.extend(c for c in children.get(d["id"].upper(), [])
                    if not _is_usb(c) and not c["id"].upper().startswith("BTH"))
    return result


def _group(group, children, boxes, volumes):
    parts = [p for d in group for p in _parts(d, children)]
    container = next((d["container"] for d in group if d["container"]), "")
    box = boxes.get(container, {})
    kinds = set()
    for category in box.get("category") or []:
        kinds.update(k for prefix, k in CATEGORIES if category.lower().startswith(prefix))
    for p in parts:
        cls = (p["cls"] or "").lower()
        if cls in CLASSES:
            kinds.add(CLASSES[cls])
        elif cls == "wpd":
            kinds.add("phone" if "storage" not in kinds else "storage")
        if (p["service"] or "").lower() in ("usbhub", "usbhub3"):
            kinds.add("hub")
        if (p["service"] or "").lower() == "uaspstor":
            kinds.add("storage")
    if {"keyboard", "mouse"} <= kinds:
        kinds -= {"keyboard", "mouse"}
        kinds.add("keyboard_mouse")
    if "phone" in kinds:
        kinds.discard("storage")
    names = [p["name"] for p in parts if (p["cls"] or "").lower() == "wpd"]
    names += [SUFFIXES.sub("", p["name"]) for p in parts if (p["cls"] or "").lower() == "diskdrive"]
    names += [d["told"] for d in group if d["told"]] + [box.get("name") or ""] + [d["name"] for d in group]
    name = next((n.strip() for n in names if n and n.strip().lower() not in GENERIC), "")
    vid = _devices.usb_ids(group[0])[0]
    present = [p for p in parts if p["present"]]
    problems = [p["problem"] for p in present if p["problem"]]
    stamps = lambda field: [d[field] for d in group if d[field]]
    return _thing(id=group[0]["id"], name=name, maker=_devices.vendor(vid),
                  kinds=sorted(kinds or {"other"}, key=KINDS.index),
                  files=any((p["cls"] or "").lower() == "wpd" for p in (present or parts)),
                  present=any(d["present"] for d in group), inside=container in ("", _devices.HERE),
                  labels=sorted(set(volumes.get(container, []))) if container != _devices.HERE else [],
                  first=min(stamps("first"), default=None), arrival=max(stamps("arrival"), default=None),
                  removal=max(stamps("removal"), default=None), problem=problems[0] if problems else None)


# ---------- Linux ----------

INTERFACES = {"08": "storage", "0e": "camera", "06": "camera", "01": "audio", "09": "hub", "07": "printer",
              "0b": "card", "e0": "bluetooth"}


def _linux(root="/sys/bus/usb/devices"):
    things = []
    for d in _devices.linux_usb(root):
        kinds = set()
        for part in d["parts"]:
            if part["class"] == "03":
                kinds.add({"01": "keyboard", "02": "mouse"}.get(part["protocol"], "other"))
            elif part["class"] in ("02", "0a"):
                kinds.add("network" if part["sub"] in ("06", "0d", "0e") else "serial")
            elif part["class"] == "ff" and re.search(r"\bmtp\b|\badb\b", part["name"], re.I):
                kinds.add("phone")
            elif part["class"] in INTERFACES:
                kinds.add(INTERFACES[part["class"]])
        if d["class"] == "09":
            kinds.add("hub")
        if {"keyboard", "mouse"} <= kinds:
            kinds -= {"keyboard", "mouse"}
            kinds.add("keyboard_mouse")
        if "phone" in kinds:
            kinds -= {"camera", "storage"}
        kinds = sorted(kinds - {"other"} or {"other"}, key=KINDS.index)
        files = any(re.search(r"\bmtp\b", p["name"], re.I) or p["class"] == "06" for p in d["parts"])
        things.append(_thing(id=d["id"], name=d["product"], maker=d["maker"] or _devices.vendor(d["vid"]), kinds=kinds,
                             files=files, present=True, inside=d["removable"] == "fixed"))
    return {"system": "linux", "now": [x for x in things if not x["inside"]],
            "inside": [x for x in things if x["inside"]], "before": [], "more": 0, "history": False}


# ---------- drives you can open ----------

def _drives():
    drives = []
    try:
        partitions = psutil.disk_partitions(all=False)
    except (OSError, psutil.Error):
        return drives
    for p in partitions:
        if WINDOWS:
            if "removable" not in p.opts:
                continue
        else:
            name = os.path.basename(os.path.realpath(p.device))
            if "/usb" not in os.path.realpath(f"/sys/class/block/{name}"):
                continue
        try:
            total = psutil.disk_usage(p.mountpoint).total
        except (OSError, psutil.Error):
            continue  # a card reader with no card in it
        drives.append({"name": p.mountpoint.rstrip("\\") if WINDOWS else p.mountpoint, "label": _label(p.mountpoint),
                       "size": total})
    return drives


def _label(mountpoint):
    if not WINDOWS:
        return os.path.basename(mountpoint.rstrip("/"))
    label = ctypes.create_unicode_buffer(261)
    if ctypes.windll.kernel32.GetVolumeInformationW(mountpoint, label, 261, None, None, None, None, 0):
        return label.value
    return ""


# ---------- in words ----------

def tell(data, lang):
    months = t(lang, "usb.months").split()
    now = [_tell(x, lang, months) for x in data["now"]]
    broken = [x for x in now if x["problem"]]
    if broken:
        headline = t(lang, "usb.headline_broken", name=broken[0]["name"])
    elif now:
        headline = t(lang, "usb.headline_one" if len(now) == 1 else "usb.headline", n=len(now))
    else:
        headline = t(lang, "usb.headline_none")
    notes = []
    if data["system"] == "windows" and any("storage" in x["kinds"] for x in data["now"]):
        notes.append(t(lang, "usb.safely"))
    if not data["history"]:
        notes.append(t(lang, "usb.linux_history"))
    drives = [{"name": d["name"], "label": d["label"], "size": size(d["size"], lang)} for d in data["drives"]]
    return {"headline": headline, "intro": t(lang, "usb.intro"), "now": now,
            "inside": [_tell(x, lang, months) for x in data["inside"]],
            "before": [_tell(x, lang, months) for x in data["before"]], "drives": drives,
            "before_title": t(lang, "usb.before_title"),
            "before_note": t(lang, "usb.before_note") if data["history"] and data["before"] else
            t(lang, "usb.before_none") if data["history"] else "",
            "more": t(lang, "usb.more", n=data["more"]) if data["more"] else "", "notes": notes}


def _tell(x, lang, months):
    kind = x["kinds"][0]
    key = kind if kind != "phone" else "phone_any" if not x["present"] else "phone_files" if x["files"] else "phone"
    name = x["name"] or t(lang, "usb.unnamed")
    facts = []
    if x["maker"]:
        facts.append([t(lang, "usb.fact.maker"), x["maker"]])
    if len(x["kinds"]) > 1:
        facts.append([t(lang, "usb.fact.also"), ", ".join(t(lang, "usb.also." + k) for k in x["kinds"][1:])])
    if x["labels"]:
        facts.append([t(lang, "usb.fact.labels"), ", ".join(x["labels"])])
    if x["present"] and x["arrival"]:
        facts.append([t(lang, "usb.fact.since"), _devices.day(x["arrival"], months, True)])
    if not x["present"] and (x["arrival"] or x["removal"]):
        facts.append([t(lang, "usb.fact.last"), _devices.day(x["removal"] or x["arrival"], months, True)])
    if x["first"]:
        facts.append([t(lang, "usb.fact.first"), _devices.day(x["first"], months)])
    last = x["removal"] or x["arrival"] or x["first"]
    return {"id": x["id"], "name": name, "kinds": x["kinds"], "what": t(lang, "usb.kind." + key), "facts": facts,
            "problem": x["problem"], "warning": t(lang, "usb.problem", code=x["problem"]) if x["problem"] else "",
            "when": _devices.day(last, months) if not x["present"] else ""}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for x in told["now"]:
        print()
        print(bold(x["name"]) + "  " + x["what"])
        if x["warning"]:
            paragraph("!! " + x["warning"], 4)
        for label, value in x["facts"]:
            print(f"    {label}: {value}")
    if told["drives"]:
        print("\n" + bold(t(lang, "usb.drives")))
        for d in told["drives"]:
            print(f"    {d['name']}  {d['label']}  {d['size']}")
    if everything and told["inside"]:
        print("\n" + bold(t(lang, "usb.inside_title")))
        for x in told["inside"]:
            print(f"    {x['name']}: {x['what']}")
    if told["before"]:
        print("\n" + bold(told["before_title"]))
        for x in told["before"] if everything else told["before"][:10]:
            print(f"    {x['when']:>12}  {x['name']}: {x['what']}")
    for note in [told["before_note"], told["more"], *told["notes"]]:
        if note:
            print()
            paragraph(note)
