"""Why does the keyboard type the wrong characters? The layouts installed, the shortcut that switches them, and the keys
and accessibility options that change what keys do. It only reads: it never switches anything."""
import ctypes
import functools
import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import _security
from .console import bold, mark, paragraph
from .texts import t, texts

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg
LEVELS = ("critical", "warning", "unknown", "ok")
LAYOUTS = "SYSTEM\\CurrentControlSet\\Control\\Keyboard Layouts"
SWITCHES = {"1": "alt_shift", "2": "ctrl_shift", "4": "grave"}  # "3" is no shortcut at all
CACHE = 30  # seconds: the Linux settings are read with programs, and change rarely
GRP = re.compile(r"^grp:(\w+)$")

_cache, _lock = {"at": -CACHE, "data": None}, threading.Lock()


def look():
    data = _windows() if WINDOWS else _linux_cached()
    data["system"] = "windows" if WINDOWS else "linux"
    return data


def _empty():
    return {"layouts": [], "current": None, "switch": {"language": None, "layout": None}, "options": [],
            "caps": None, "num": None, "filter": None, "sticky": None, "source": None, "desktop": ""}


# ---------- Windows ----------

def _windows():
    data = _empty()
    user = ctypes.windll.user32
    try:
        count = user.GetKeyboardLayoutList(0, None)
        handles = (ctypes.c_void_p * max(count, 1))()
        count = user.GetKeyboardLayoutList(count, handles)
        window = user.GetForegroundWindow()
        user.GetKeyboardLayout.restype = ctypes.c_void_p
        current = user.GetKeyboardLayout(user.GetWindowThreadProcessId(window, None)) if window else None
    except (OSError, AttributeError):
        count, handles, current = 0, [], None
    for handle in handles[:count]:
        handle = handle or 0
        klid = _klid(handle)
        data["layouts"].append({"id": f"{handle & 0xFFFFFFFF:08x}", "language": _language(handle & 0xFFFF),
                                "name": _layout_name(klid), "code": klid})
    if current:
        data["current"] = f"{current & 0xFFFFFFFF:08x}"
    toggle = _security.values("Keyboard Layout\\Toggle", winreg.HKEY_CURRENT_USER)
    language = toggle.get("Language Hotkey", toggle.get("Hotkey"))
    data["switch"] = {"language": str(language) if language is not None else None,
                      "layout": str(toggle["Layout Hotkey"]) if "Layout Hotkey" in toggle else None}
    data["caps"], data["num"] = bool(user.GetKeyState(0x14) & 1), bool(user.GetKeyState(0x90) & 1)
    data["filter"], data["sticky"] = _accessibility(0x0032, 6), _accessibility(0x003A, 2)
    data["source"] = "windows"
    return data


def _klid(handle):
    """The registry name of a layout ("0000040a") from its handle: the high half names it, or points to it."""
    high = (handle >> 16) & 0xFFFF
    if high & 0xF000 == 0xF000:  # a variant: its number is kept as "Layout Id" in the registry
        return _by_layout_id(f"{high & 0x0FFF:04x}") or f"{handle & 0xFFFF:08x}"
    if high & 0xF000 == 0xE000:  # an input method (Chinese, Japanese...), named by the whole handle
        return f"{handle & 0xFFFFFFFF:08x}"
    return f"{high:08x}"


@functools.lru_cache(None)
def _by_layout_id(number):
    for klid in _security.subkeys(LAYOUTS):
        if str(_security.values(LAYOUTS + "\\" + klid).get("Layout Id", "")).lower() == number:
            return klid.lower()
    return None


@functools.lru_cache(None)
def _layout_name(klid):
    """The name Windows' settings show, in the language of Windows; the English one if that can't be read."""
    values = _security.values(LAYOUTS + "\\" + klid)
    shown = values.get("Layout Display Name")
    if isinstance(shown, str) and shown.startswith("@"):
        out = ctypes.create_unicode_buffer(512)
        if ctypes.windll.shlwapi.SHLoadIndirectString(shown, out, 512, None) == 0 and out.value:
            return out.value
    return values.get("Layout Text") or klid


@functools.lru_cache(None)
def _language(lcid):
    name = ctypes.create_unicode_buffer(85)
    if not ctypes.windll.kernel32.LCIDToLocaleName(lcid, name, 85, 0):
        return ""
    shown = ctypes.create_unicode_buffer(256)
    if ctypes.windll.kernel32.GetLocaleInfoEx(name.value, 0x2, shown, 256):  # LOCALE_SLOCALIZEDDISPLAYNAME
        return shown.value
    return name.value


def _accessibility(action, fields):
    """Whether Filter Keys (or Sticky Keys) is on: the first flag of their settings."""
    settings = (ctypes.c_uint32 * fields)(4 * fields)
    if not ctypes.windll.user32.SystemParametersInfoW(action, 4 * fields, settings, 0):
        return None
    return bool(settings[1] & 1)


# ---------- Linux ----------

def _linux_cached():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE or _cache["data"] is None:
            _cache["data"], _cache["at"] = _linux(), time.monotonic()
        return dict(_cache["data"])


def _linux(home=None, etc="/etc", leds="/sys/class/leds"):
    data = _empty()
    home = home or os.path.expanduser("~")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    found = None
    if "kde" in desktop or "plasma" in desktop:
        found = _kde(home)
    elif shutil.which("gsettings") and any(d in desktop for d in ("gnome", "unity", "budgie", "pantheon")):
        found = _gnome()
    if not found:
        found = _system(etc)
    data.update(found or {})
    data["desktop"] = desktop
    data["caps"], data["num"] = _led(leds, "capslock"), _led(leds, "numlock")
    return data


def _xkb(layouts, variants=""):
    names = _xkb_names()
    pairs = zip(_split(layouts), _split(variants) + [""] * len(_split(layouts)))
    return [{"id": f"{lay}({var})" if var else lay, "language": "", "name": names.get(lay, lay),
             "code": f"{lay} {var}".strip()} for lay, var in pairs]


def _split(text):
    return [x.strip() for x in (text or "").split(",")] if (text or "").strip() else []


def _options(text):
    return [o for o in _split(text) if o]


def _system(etc):
    """The keyboard of the whole system, from the files localectl and the installer write."""
    values = {}
    for name in ("default/keyboard", "vconsole.conf"):
        for line in (_security.read(f"{etc}/{name}") or "").splitlines():
            match = re.match(r'^\s*(XKBLAYOUT|XKBVARIANT|XKBOPTIONS|KEYMAP)\s*=\s*"?([^"#]*)"?', line)
            if match and match.group(2).strip():
                values.setdefault(match.group(1), match.group(2).strip())
    for match in re.finditer(r'Option\s+"Xkb(Layout|Variant|Options)"\s+"([^"]*)"',
                             _security.read(f"{etc}/X11/xorg.conf.d/00-keyboard.conf") or ""):
        values.setdefault("XKB" + match.group(1).upper(), match.group(2))
    if not values:
        values = _localectl()
    layouts = values.get("XKBLAYOUT") or values.get("KEYMAP")
    if not layouts:
        return None
    return {"layouts": _xkb(layouts, values.get("XKBVARIANT")), "options": _options(values.get("XKBOPTIONS")),
            "source": "system"}


def _localectl():
    program = shutil.which("localectl")
    if not program:
        return {}
    text = _run([program, "status"])
    labels = {"X11 Layout": "XKBLAYOUT", "X11 Variant": "XKBVARIANT", "X11 Options": "XKBOPTIONS",
              "VC Keymap": "KEYMAP"}
    values = {}
    for line in text.splitlines():
        label, _, value = line.partition(":")
        if label.strip() in labels and value.strip() and value.strip() != "(unset)":
            values[labels[label.strip()]] = value.strip()
    return values


def _run(command):
    """A program's answer in English, so its labels can be read. Empty if it fails."""
    try:
        done = subprocess.run(command, capture_output=True, timeout=5, stdin=subprocess.DEVNULL,
                              env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else ""


def _gnome():
    program = shutil.which("gsettings")
    settings = {}
    for schema in ("org.gnome.desktop.input-sources", "org.gnome.desktop.a11y.keyboard"):
        for line in _run([program, "list-recursively", schema]).splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3:
                settings[parts[1]] = parts[2]
    sources = re.findall(r"\('(\w+)', '([^']*)'\)", settings.get("sources", ""))
    if not sources:
        return None
    names = _xkb_names()
    layouts = []
    for kind, code in sources:
        lay, _, var = code.partition("+")
        name = names.get(lay, code) if kind == "xkb" else code  # "ibus": an input method, named by itself
        layouts.append({"id": code, "language": "", "name": name, "code": code.replace("+", " ")})
    recent = re.findall(r"\('\w+', '([^']*)'\)", settings.get("mru-sources", ""))
    return {"layouts": layouts, "current": recent[0] if recent else None, "source": "gnome",
            "options": re.findall(r"'([^']+)'", settings.get("xkb-options", "")),
            "sticky": settings.get("stickykeys-enable") == "true" if "stickykeys-enable" in settings else None,
            "filter": (settings.get("slowkeys-enable") == "true" or settings.get("bouncekeys-enable") == "true")
            if "slowkeys-enable" in settings else None}


def _ini(text):
    found, section = {}, ""
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif "=" in line:
            key, _, value = line.partition("=")
            found[(section, key.strip())] = value.strip()
    return found


def _kde(home):
    layout = _ini(_security.read(home + "/.config/kxkbrc"))
    access = _ini(_security.read(home + "/.config/kaccessrc"))
    if layout.get(("Layout", "Use")) != "true" or not layout.get(("Layout", "LayoutList")):
        return None  # KDE leaves the keyboard to the system
    return {"layouts": _xkb(layout[("Layout", "LayoutList")], layout.get(("Layout", "VariantList"))),
            "options": _options(layout.get(("Layout", "Options"))), "source": "kde",
            "sticky": access.get(("Keyboard", "StickyKeys")) == "true" if access else None,
            "filter": access.get(("Keyboard", "SlowKeys")) == "true" or access.get(("Keyboard", "BounceKeys")) == "true"
            if access else None}


def _led(folder, which):
    """Caps Lock and Num Lock light up a LED that anyone may read, one per keyboard plugged in."""
    states = [_security.read(path) for path in glob.glob(f"{folder}/*{which}/brightness")]  # "input3::capslock"
    states = [s.strip() for s in states if s and s.strip().isdigit()]
    return any(s != "0" for s in states) if states else None


@functools.lru_cache(None)
def _xkb_names(path="/usr/share/X11/xkb/rules/evdev.lst"):
    names, inside = {}, False
    for line in (_security.read(path) or "").splitlines():
        if line.startswith("!"):
            inside = line.strip() == "! layout"
        elif inside and line.strip():
            code, _, name = line.strip().partition(" ")
            names[code] = name.strip()
    return names


# ---------- in words ----------

def tell(data, lang):
    names = [x["name"] for x in data["layouts"]]
    # The same layout under two languages ("US" for English and for Spanish) needs its language to tell them apart.
    layouts = [dict(x, now=x["id"] == data["current"], shown=f"{x['name']} ({x['language']})"
                    if x["language"] and names.count(x["name"]) > 1 else x["name"]) for x in data["layouts"]]
    current = next((x for x in layouts if x["now"]), None)
    checks = _checks(data, layouts, current, lang)
    checks.sort(key=lambda c: LEVELS.index(c["level"]))
    first = next((c for c in checks if c["level"] in ("critical", "warning")), None)
    if first:
        headline = first["title"]
    elif len(layouts) == 1:
        headline = t(lang, "keyboard.headline_one", name=layouts[0]["shown"])
    else:
        headline = t(lang, "keyboard.headline_unknown")
    return {"level": checks[0]["level"] if checks else "unknown", "headline": headline, "checks": checks,
            "layouts": [{"name": x["name"], "language": x["language"], "code": x["code"], "now": x["now"]}
                        for x in layouts],
            "shortcuts": _shortcuts(data, lang), "notes": [t(lang, "keyboard.note." + data["system"])],
            "system": data["system"]}


def _check(level, key, lang, **values):
    return {"level": level, "title": t(lang, f"keyboard.check.{key}", **values),
            "detail": t(lang, f"keyboard.check.{key}.detail", **values)}


def _shortcuts(data, lang):
    """Every key combination that switches layout, in words."""
    found = []
    if data["system"] == "windows":
        found.append(t(lang, "keyboard.switch.win_space"))
        languages = {x["language"] for x in data["layouts"]}
        language, layout = data["switch"]["language"] or "1", data["switch"]["layout"] or "2"
        if language in SWITCHES and len(languages) > 1:
            found.append(t(lang, "keyboard.switch.language", keys=t(lang, "keyboard.key." + SWITCHES[language])))
        if layout in SWITCHES and len(languages) < len(data["layouts"]):
            found.append(t(lang, "keyboard.switch.layout", keys=t(lang, "keyboard.key." + SWITCHES[layout])))
        return found
    if data["source"] == "gnome":
        found.append(t(lang, "keyboard.switch.gnome"))
    for option in data["options"]:
        match = GRP.match(option)
        if match:
            key = "keyboard.grp." + match.group(1)
            keys = t(lang, key) if key in texts(lang) else option
            found.append(t(lang, "keyboard.switch.grp", keys=keys))
    return found


def _checks(data, layouts, current, lang):
    windows_ = data["system"] == "windows"
    checks = []
    if data["filter"]:
        checks.append(_check("critical", "filter_" + data["system"], lang))
    if len(layouts) > 1:
        shortcuts = _shortcuts(data, lang)
        keys = " / ".join(shortcuts) if shortcuts else t(lang, "keyboard.no_shortcut")
        names = ", ".join(x["shown"] for x in layouts)
        if current:
            checks.append(_check("warning", "several_now_" + data["system"], lang, n=len(layouts), names=names,
                                 keys=keys, now=current["shown"]))
        else:
            checks.append(_check("warning", "several_" + data["system"], lang, n=len(layouts), names=names,
                                 keys=keys))
    elif layouts:
        checks.append(_check("ok", "one_" + data["system"], lang, name=layouts[0]["shown"]))
    else:
        checks.append(_check("unknown", "no_layouts", lang))
    if data["caps"]:
        checks.append(_check("warning", "caps", lang))
    elif data["caps"] is False:
        checks.append(_check("ok", "caps_off", lang))
    if data["sticky"]:
        checks.append(_check("warning", "sticky_" + data["system"], lang))
    if data["num"] is False:
        checks.append(_check("unknown", "num_off", lang))
    elif data["num"]:
        checks.append(_check("ok", "num_on", lang))
    if data["filter"] is False and data["sticky"] is False:
        checks.append(_check("ok", "access_off_" + data["system"], lang))
    if not windows_ and data["source"] in ("system", None) and data["desktop"]:
        checks.append(_check("unknown", "desktop_linux", lang))
    checks.append(_check("unknown", "hardware", lang))
    return checks


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    for c in told["checks"]:
        print()
        print(f"{mark(c['level']) if c['level'] != 'unknown' else ' ?'}  {c['title']}")
        paragraph(c["detail"], 4)
    if told["layouts"]:
        print("\n" + bold(t(lang, "keyboard.layouts")))
        for x in told["layouts"]:
            extra = [x["language"]] + ([x["code"]] if everything else [])
            print(("  * " if x["now"] else "    ") + x["name"] + "".join(f" ({e})" for e in extra if e))
    if told["shortcuts"]:
        print("\n" + bold(t(lang, "keyboard.shortcuts")))
        for s in told["shortcuts"]:
            paragraph("- " + s, 4)
    for note in told["notes"]:
        print()
        paragraph(note)
