"""Where browsers keep their profiles, and the few settings files PCscopio reads from them.

Only settings and extension lists: never cookies, history, passwords or anything typed into a website.
"""
import configparser
import glob
import json
import os
import re
import sys

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

# id, name, folder on Windows (from an environment variable), folders on Linux (from the home folder)
CHROMIUM = (
    ("chrome", "Google Chrome", ("LOCALAPPDATA", "Google/Chrome/User Data"),
     (".config/google-chrome", ".var/app/com.google.Chrome/config/google-chrome")),
    ("chromium", "Chromium", ("LOCALAPPDATA", "Chromium/User Data"),
     (".config/chromium", "snap/chromium/common/chromium", ".var/app/org.chromium.Chromium/config/chromium")),
    ("edge", "Microsoft Edge", ("LOCALAPPDATA", "Microsoft/Edge/User Data"),
     (".config/microsoft-edge", ".var/app/com.microsoft.Edge/config/microsoft-edge")),
    ("brave", "Brave", ("LOCALAPPDATA", "BraveSoftware/Brave-Browser/User Data"),
     (".config/BraveSoftware/Brave-Browser", ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser")),
    ("vivaldi", "Vivaldi", ("LOCALAPPDATA", "Vivaldi/User Data"), (".config/vivaldi",)),
    ("opera", "Opera", ("APPDATA", "Opera Software/Opera Stable"), (".config/opera",)),
    ("opera-gx", "Opera GX", ("APPDATA", "Opera Software/Opera GX Stable"), ()),
    ("yandex", "Yandex Browser", ("LOCALAPPDATA", "Yandex/YandexBrowser/User Data"), (".config/yandex-browser",)),
    ("comet", "Comet", ("LOCALAPPDATA", "Perplexity/Comet/User Data"), ()),
)
FIREFOX = (("APPDATA", "Mozilla/Firefox"),
           (".mozilla/firefox", "snap/firefox/common/.mozilla/firefox",
            ".var/app/org.mozilla.firefox/.mozilla/firefox"))
# Where each browser reads the rules a company (or an unwanted program) can impose on it.
POLICIES = {
    "chrome": ("Google\\Chrome", ("/etc/opt/chrome/policies/managed",)),
    "chromium": ("Chromium", ("/etc/chromium/policies/managed", "/etc/chromium-browser/policies/managed")),
    "edge": ("Microsoft\\Edge", ("/etc/opt/edge/policies/managed",)),
    "brave": ("BraveSoftware\\Brave", ("/etc/brave/policies/managed",)),
    "firefox": ("Mozilla\\Firefox", ("/etc/firefox/policies", "/usr/lib/firefox/distribution",
                                     "/usr/lib64/firefox/distribution")),
}
MAX_FILE = 50 * 2**20  # a settings file bigger than this is not what we think it is


def profiles(home=None):
    """Every browser profile found: {browser, name, profile, path, engine}."""
    found = []
    for browser, name, (variable, windows), linux in CHROMIUM:
        for root in _places(variable, windows, linux, home):
            for folder, profile in _chromium_profiles(root):
                found.append({"browser": browser, "name": name, "profile": profile, "path": folder,
                              "engine": "chromium"})
    for root in _places(*FIREFOX[0], FIREFOX[1], home):
        for folder, profile in _firefox_profiles(root):
            found.append({"browser": "firefox", "name": "Firefox", "profile": profile, "path": folder,
                          "engine": "firefox"})
    return found


def _places(variable, windows, linux, home):
    if WINDOWS and home is None:
        base = os.environ.get(variable)
        candidates = [os.path.join(base, windows)] if base else []
    else:
        home = home or os.path.expanduser("~")
        candidates = [os.path.join(home, p) for p in linux]
    return [os.path.normpath(c) for c in candidates if os.path.isdir(c)]


def _chromium_profiles(root):
    state = read_json(os.path.join(root, "Local State"))
    cache = state.get("profile", {}).get("info_cache", {}) if isinstance(state.get("profile"), dict) else {}
    folders = list(cache) if isinstance(cache, dict) and cache else [
        os.path.basename(p) for p in sorted(glob.glob(os.path.join(root, "Default")) +
                                             glob.glob(os.path.join(root, "Profile *")))]
    found = []
    for folder in folders:
        path = os.path.join(root, folder)
        if os.path.isfile(os.path.join(path, "Preferences")):
            about = cache.get(folder) if isinstance(cache, dict) else None
            found.append((path, about.get("name", folder) if isinstance(about, dict) else folder))
    if not found and os.path.isfile(os.path.join(root, "Preferences")):  # older Opera: the folder is the profile
        found.append((root, ""))
    return found


def _firefox_profiles(root):
    ini = configparser.RawConfigParser()
    try:
        ini.read(os.path.join(root, "profiles.ini"), encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError):
        pass
    found = []
    for section in ini.sections():
        if not section.startswith("Profile") or "Path" not in ini[section]:
            continue
        path = ini[section]["Path"]
        path = os.path.join(root, path) if ini[section].get("IsRelative", "1") == "1" else path
        if os.path.isfile(os.path.join(path, "prefs.js")):
            found.append((os.path.normpath(path), ini[section].get("Name", "")))
    if not found:  # no profiles.ini: look for the folders themselves
        for path in sorted(glob.glob(os.path.join(root, "Profiles", "*")) + glob.glob(os.path.join(root, "*.*"))):
            if os.path.isfile(os.path.join(path, "prefs.js")):
                found.append((os.path.normpath(path), os.path.basename(path).partition(".")[2]))
    return found


def read_json(path):
    """A JSON file, or {} if it is missing, too big, not allowed or not JSON."""
    try:
        if os.path.getsize(path) > MAX_FILE:
            return {}
        with open(path, encoding="utf-8-sig") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def chromium_preferences(path):
    """Preferences and Secure Preferences together: Chromium keeps the protected settings in the second one."""
    merged = read_json(os.path.join(path, "Preferences"))
    _merge(merged, read_json(os.path.join(path, "Secure Preferences")))
    return merged


def _merge(into, other):
    for key, value in other.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            _merge(into[key], value)
        else:
            into[key] = value


def dig(data, *keys, default=None):
    for key in keys:
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


PREF = re.compile(r'^\s*user_pref\("([^"]+)",\s*(.+?)\);\s*$')


def firefox_preferences(path, wanted):
    """Only the settings in `wanted` from prefs.js (and user.js, which wins when Firefox starts)."""
    result = {}
    for name in ("prefs.js", "user.js"):
        try:
            if os.path.getsize(os.path.join(path, name)) > MAX_FILE:
                continue
            with open(os.path.join(path, name), encoding="utf-8", errors="replace") as file:
                for line in file:
                    m = PREF.match(line)
                    if m and m.group(1) in wanted:
                        try:
                            result[m.group(1)] = json.loads(m.group(2))
                        except ValueError:
                            pass
        except OSError:
            continue
    return result


def policies(browser):
    """The rules a browser must follow, as {name: value}. Lists come as lists."""
    if browser not in POLICIES:
        return {}
    key, folders = POLICIES[browser]
    found = {}
    if WINDOWS:
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):  # the computer's rules win
            found.update(_registry_tree(root, "Software\\Policies\\" + key))
        return found
    for folder in folders:
        for file in sorted(glob.glob(os.path.join(folder, "*.json"))):
            data = read_json(file)
            found.update(data.get("policies", {}) if browser == "firefox" and isinstance(data.get("policies"), dict)
                         else data)
    return found


def _registry_tree(root, path, depth=0):
    """A policy key as a dict. A subkey with values named 1, 2, 3... is a list, as Chromium writes them."""
    found = {}
    try:
        with winreg.OpenKey(root, path) as key:
            values, subkeys = winreg.QueryInfoKey(key)[1], winreg.QueryInfoKey(key)[0]
            for i in range(values):
                name, value, _ = winreg.EnumValue(key, i)
                found[name] = value
            names = [winreg.EnumKey(key, i) for i in range(subkeys)]
    except OSError:
        return found
    for name in names if depth < 3 else []:
        inner = _registry_tree(root, path + "\\" + name, depth + 1)
        if inner and all(k.isdigit() for k in inner):
            inner = [inner[k] for k in sorted(inner, key=int)]
        found[name] = inner
    return found


# ---------- extensions ----------

def chromium_extensions(path):
    """{id: settings} as the profile keeps them, without the browser's own hidden parts."""
    settings = dig(chromium_preferences(path), "extensions", "settings", default={})
    return {k: v for k, v in settings.items() if isinstance(v, dict) and v.get("location") not in (5, None)}


def chromium_manifest(path, extension_id, settings):
    """manifest.json of an extension, from its folder; the copy in the settings if the folder can't be read."""
    folder = settings.get("path") or ""
    if folder and not os.path.isabs(folder):
        folder = os.path.join(path, "Extensions", folder)
    manifest = read_json(os.path.join(folder, "manifest.json")) if folder else {}
    return (manifest or settings.get("manifest") or {}), folder


def localised(text, folder, manifest, lang):
    """Resolves names such as __MSG_appName__ with the extension's own translations."""
    m = re.fullmatch(r"__MSG_(\w+)__", text or "")
    if not m:
        return text or ""
    wanted = m.group(1).lower()
    for locale in (lang, manifest.get("default_locale"), "en", "en_US"):
        if not locale or not folder:
            continue
        messages = read_json(os.path.join(folder, "_locales", locale, "messages.json"))
        for key, value in messages.items():
            if key.lower() == wanted and isinstance(value, dict) and value.get("message"):
                return value["message"]
    return ""


def firefox_extensions(path):
    """The extensions of a Firefox profile, without the ones that are part of Firefox itself."""
    addons = read_json(os.path.join(path, "extensions.json")).get("addons", [])
    found = {}
    for a in addons if isinstance(addons, list) else []:
        if not isinstance(a, dict) or a.get("type") != "extension" or a.get("hidden") or a.get("isSystem"):
            continue
        if str(a.get("location", "")).startswith(("app-builtin", "app-system")):
            continue
        found.setdefault(a.get("id"), a)
    return list(found.values())
