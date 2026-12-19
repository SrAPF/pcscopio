"""Why is there no sound? Where the sound goes, its volume, and the programs using it. It never changes any of it."""
import json
import os
import shutil
import subprocess
import sys

import psutil

from . import _audio
from .console import bold, mark, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
LOW = 10  # % of volume that is hard to hear on most speakers
LEVELS = ("critical", "warning", "ok")
ODD_OUTPUTS = ("screen", "digital", "virtual", "bluetooth")


def look():
    if WINDOWS:
        data = _audio.look()
        data["service"] = _service("Audiosrv")
    else:
        data = _linux()
    data["system"] = "windows" if WINDOWS else "linux"
    return data


def _service(name):
    try:
        return psutil.win_service_get(name).status()
    except (psutil.Error, OSError):
        return None


# ---------- Linux: PulseAudio or PipeWire, through pactl ----------

def _linux():
    data = {"devices": [], "defaults": {}, "programs": [], "read": False, "tool": bool(shutil.which("pactl"))}
    data["service"] = None
    if not data["tool"]:
        return data
    data["service"] = "running" if _run("info") is not None else "stopped"  # pactl can't reach the sound server
    sinks, sources, inputs = (_pactl("list", what) for what in ("sinks", "sources", "sink-inputs"))
    if sinks is None:
        return data
    data["read"] = True
    for flow, listing in (("output", sinks), ("input", sources or [])):
        for d in listing:
            if flow == "input" and d.get("monitor_source") is not None and str(d.get("name", "")).endswith(".monitor"):
                continue  # the copy of an output that recording programs use, not a microphone
            data["devices"].append(_linux_device(d, flow))
    data["defaults"] = {"output_main": _pactl_text("get-default-sink"), "input_main": _pactl_text("get-default-source")}
    data["defaults"].update(output_calls=data["defaults"]["output_main"], input_calls=data["defaults"]["input_main"])
    names = {d.get("index"): d.get("name") for d in sinks}
    for p in inputs or []:
        props = p.get("properties", {})
        pid = props.get("application.process.id")
        data["programs"].append({
            "pid": int(pid) if str(pid).isdigit() else 0, "device": names.get(p.get("sink"), ""),
            "open": not p.get("corked", False), "playing": not p.get("corked", False), "volume": _percent(p),
            "muted": bool(p.get("mute")), "executable": props.get("application.process.binary", ""),
            "description": props.get("application.name", "")})
    return data


def _linux_device(d, flow):
    name, port = str(d.get("name", "")), str(d.get("active_port") or "")
    ports = {p.get("name"): p for p in d.get("ports", []) if isinstance(p, dict)}
    unplugged = port in ports and ports[port].get("availability") == "not available"
    kind = ("bluetooth" if name.startswith("bluez") else "screen" if "hdmi" in (name + port).lower()
            else "virtual" if "null" in str(d.get("driver", "")).lower() or "null" in name else
            "headphones" if "headphone" in port.lower() else "microphone" if flow == "input" else "speakers")
    state = "unplugged" if unplugged else "active"
    return {"id": name, "flow": flow, "name": d.get("description") or name, "adapter": "", "kind": kind,
            "state": state, "volume": _percent(d), "muted": bool(d.get("mute"))}


def _percent(d):
    values = [str(c.get("value_percent", "")).rstrip("%") for c in (d.get("volume") or {}).values()
              if isinstance(c, dict)]
    values = [int(v) for v in values if v.isdigit()]
    return max(values) if values else None


def _run(*args):
    """pactl in English whatever the language of the system, so that its words can be read."""
    try:
        answer = subprocess.run([shutil.which("pactl") or "pactl", *args], capture_output=True, timeout=5,
                                stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return None
    return answer.stdout.decode("utf-8", "replace") if answer.returncode == 0 else None


def _pactl(*args):
    text = _run("-f", "json", *args)
    try:
        return json.loads(text) if text else None
    except ValueError:
        return None


def _pactl_text(*args):
    return (_run(*args) or "").strip() or None


# ---------- in words ----------

def tell(data, lang):
    devices = {d["id"]: d for d in data["devices"]}
    out = devices.get(data["defaults"].get("output_main"))
    mic = devices.get(data["defaults"].get("input_main"))
    checks = _checks(data, out, mic, devices, lang)
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    level = checks[0]["level"] if checks else "ok"
    first = next((c for c in checks if not c["mic"]), None)  # the microphone matters, but this is about hearing
    if first and first["level"] != "ok":
        headline = first["title"]
    elif out:
        headline = t(lang, "sound.headline_ok", device=_device_name(out))
    else:
        headline = t(lang, "sound.headline_unknown")
    notes = []
    if not WINDOWS and data["system"] == "linux" and not data.get("tool", True):
        notes.append(t(lang, "sound.linux_pactl"))
    elif not data["read"]:
        notes.append(t(lang, "sound.unread"))
    programs = _programs(data, devices, out, lang)
    return {"level": level, "headline": headline, "checks": checks,
            "output": _tell_device(out, lang) if out else None, "programs": programs,
            "outputs": [_tell_device(d, lang, d is out) for d in data["devices"] if d["flow"] == "output"],
            "inputs": [_tell_device(d, lang, d is mic) for d in data["devices"] if d["flow"] == "input"],
            "tips": [t(lang, f"sound.tip.{k}") for k in ("cable", "program", "exclusive", "driver")
                     if data["system"] == "windows" or k in ("cable", "program")],
            "notes": notes, "system": data["system"]}


def _device_name(d):
    return f"{d['name']} ({d['adapter']})" if d["adapter"] and d["adapter"] != d["name"] else d["name"]


def _check(level, key, lang, **values):
    return {"level": level, "mic": key.startswith("mic"), "title": t(lang, f"sound.check.{key}", **values),
            "detail": t(lang, f"sound.check.{key}.detail", **values)}


def _checks(data, out, mic, devices, lang):
    checks = []
    if data["service"] not in (None, "running"):
        checks.append(_check("critical", "service" if data["system"] == "windows" else "server", lang))
    outputs = [d for d in data["devices"] if d["flow"] == "output"]
    if not out:
        if data["read"] or outputs:
            off = [d["name"] for d in outputs if d["state"] in ("disabled", "unplugged")]
            checks.append(_check("critical", "no_output", lang, devices=", ".join(off) or "-"))
        return checks
    name = _device_name(out)
    others = len([d for d in outputs if d["state"] == "active"]) > 1
    if out["kind"] in ODD_OUTPUTS:
        checks.append(_check("warning", "goes_" + out["kind"], lang, device=name))
    else:
        checks.append(_check("ok", "goes" if not others else "goes_choose", lang, device=name))
    if out["muted"]:
        checks.append(_check("critical", "muted", lang, device=name))
    elif out["volume"] == 0:
        checks.append(_check("critical", "zero", lang, device=name))
    elif out["volume"] is not None and out["volume"] < LOW:
        checks.append(_check("warning", "low", lang, device=name, volume=out["volume"]))
    elif out["volume"] is not None:
        checks.append(_check("ok", "volume", lang, volume=out["volume"]))
    seen = set()
    for p in data["programs"]:
        program = _audio.name_of(p, lang)
        if program in seen:
            continue
        if p["muted"] or p["volume"] == 0:
            seen.add(program)
            checks.append(_check("warning", "program_muted" if p["muted"] else "program_zero", lang, program=program))
        elif p["open"] and p["device"] != out["id"] and p["device"] in devices:
            seen.add(program)
            checks.append(_check("warning", "program_elsewhere", lang, program=program,
                                 device=_device_name(devices[p["device"]])))
    calls = devices.get(data["defaults"].get("output_calls"))
    if calls and calls is not out:
        checks.append(_check("ok", "calls", lang, device=_device_name(calls)))
    if mic and mic["muted"]:
        checks.append(_check("warning", "mic_muted", lang, device=_device_name(mic)))
    elif mic and mic["volume"] == 0:
        checks.append(_check("warning", "mic_zero", lang, device=_device_name(mic)))
    return checks


def _tell_device(d, lang, default=False):
    state = d["state"]
    if state == "active" and d["muted"]:
        state = "muted"
    elif state == "unplugged" and d["kind"] == "bluetooth":
        state = "away"
    facts = [t(lang, "sound.kind." + d["kind"]) if d["kind"] in KINDS else ""]
    if d["volume"] is not None and state in ("active", "muted"):
        facts.append(t(lang, "sound.volume_of", volume=d["volume"]))
    return {"id": d["id"], "name": d["name"], "adapter": d["adapter"], "default": default, "volume": d["volume"],
            "muted": bool(d["muted"]), "state": d["state"], "state_text": t(lang, "sound.state." + state),
            "facts": ", ".join(f for f in facts if f), "level": "ok" if d["state"] == "active" else "off"}


KINDS = ("speakers", "headphones", "headset", "line", "microphone", "digital", "screen", "bluetooth", "virtual")


def _programs(data, devices, out, lang):
    merged = {}
    for p in data["programs"]:
        key = (p["pid"], p["device"])
        if key in merged:
            merged[key].update(open=merged[key]["open"] or p["open"], playing=merged[key]["playing"] or p["playing"])
        else:
            merged[key] = dict(p)
    shown = []
    for p in merged.values():
        if not (p["open"] or p["muted"] or p["volume"] == 0):
            continue  # it used sound earlier and has nothing open now
        state = "muted" if p["muted"] else "zero" if p["volume"] == 0 else "playing" if p["playing"] else (
            "open" if p["open"] else "quiet")
        device = devices.get(p["device"])
        shown.append({"name": _audio.name_of(p, lang), "pid": p["pid"], "state": state,
                      "state_text": t(lang, "sound.program." + state, volume=p["volume"]),
                      "device": _device_name(device) if device and device is not out else "",
                      "level": "warning" if state in ("muted", "zero") else "ok"})
    return sorted(shown, key=lambda p: (p["level"] != "warning", p["state"] != "playing", p["name"].lower()))


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for c in told["checks"]:
        print()
        print(f"{mark(c['level'])}  {c['title']}")
        paragraph(c["detail"], 4)
    if told["programs"]:
        print("\n" + bold(t(lang, "sound.programs")))
        for p in told["programs"]:
            print(f"    {p['name']}: {p['state_text']}" + (f" ({p['device']})" if p["device"] else ""))
    for title, listing in (("sound.outputs", told["outputs"]), ("sound.inputs", told["inputs"])):
        shown = listing if everything else [d for d in listing if d["state"] == "active"]
        if shown:
            print("\n" + bold(t(lang, title)))
            for d in shown:
                star = "* " if d["default"] else "  "
                print(f"  {star}{d['name']}" + (f" ({d['adapter']})" if d["adapter"] else "") + f": {d['state_text']}")
    if everything:
        print("\n" + bold(t(lang, "sound.still")))
        for tip in told["tips"]:
            paragraph("- " + tip, 2)
    for note in told["notes"]:
        print()
        paragraph(note)
