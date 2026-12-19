"""The extensions installed in each browser and what each one can see. It only reads the browsers' own lists."""
import re
import sys
import urllib.parse

from . import _browsers
from .console import bold, paragraph
from .texts import LANGUAGES, t

# Where Chromium says an extension came from.
SOURCES = {1: "user", 2: "program", 3: "program", 4: "folder", 6: "program", 7: "policy", 8: "command", 9: "policy"}
STORES = ("clients2.google.com", "edge.microsoft.com", "extension-updates.opera.com", "addons.mozilla.org",
          "chromewebstore.googleapis.com")
# Permission names -> one plain group each. Those that are left out reveal nothing about the person.
GROUPS = {
    "history": "history", "topSites": "history", "sessions": "history",
    "tabs": "tabs", "webNavigation": "tabs",
    "clipboardRead": "clipboard_read", "clipboardWrite": "clipboard_write",
    "cookies": "cookies",
    "webRequest": "requests", "webRequestBlocking": "requests", "declarativeNetRequest": "block",
    "declarativeNetRequestWithHostAccess": "block", "webRequestAuthProvider": "requests",
    "proxy": "proxy", "debugger": "debugger", "downloads": "downloads", "downloads.open": "downloads",
    "bookmarks": "bookmarks", "management": "management", "nativeMessaging": "native", "privacy": "privacy",
    "contentSettings": "content_settings", "geolocation": "location", "desktopCapture": "capture",
    "tabCapture": "capture", "identity.email": "email", "browsingData": "browsing_data",
    "notifications": "notifications", "userScripts": "scripts",
}
# The order in which they are told: what can see the most, first.
ORDER = ("all_sites", "proxy", "debugger", "history", "clipboard_read", "cookies", "capture", "management",
         "native", "tabs", "requests", "privacy", "content_settings", "browsing_data", "downloads", "bookmarks",
         "location", "email", "scripts", "some_sites", "block", "clipboard_write", "notifications")
BROAD = {"all_sites", "proxy", "debugger"}
OVERRIDES = ("search", "homepage", "startup", "newtab")
PAGES = {"chrome": "chrome://extensions", "chromium": "chrome://extensions", "edge": "edge://extensions",
         "brave": "brave://extensions", "vivaldi": "vivaldi://extensions", "opera": "opera://extensions",
         "opera-gx": "opera://extensions", "yandex": "browser://extensions", "comet": "chrome://extensions",
         "firefox": "about:addons"}


def look():
    found = []
    for p in _browsers.profiles():
        read = _chromium if p["engine"] == "chromium" else _firefox
        found.append({"browser": p["browser"], "name": p["name"], "profile": p["profile"],
                      "extensions": read(p["path"])})
    return {"system": "windows" if sys.platform == "win32" else "linux", "browsers": found}


def _extension(**known):
    fields = ("id", "name", "description", "version", "enabled", "store", "source", "permissions", "hosts",
              "overrides", "withheld")
    extension = dict.fromkeys(fields)
    extension.update(permissions=[], hosts=[], overrides=[], withheld=False)
    extension.update(known)
    return extension


def _chromium(path):
    found = []
    for eid, s in _browsers.chromium_extensions(path).items():
        if s.get("location") == 10:
            continue  # part of the browser itself
        manifest, folder = _browsers.chromium_manifest(path, eid, s)
        # Its own translations, in each language PCscopio speaks.
        name = {lang: _browsers.localised(manifest.get("name"), folder, manifest, lang) or _browsers.dig(
            s, "manifest", "name", default="") or eid for lang in LANGUAGES}
        description = {lang: _browsers.localised(manifest.get("description"), folder, manifest, lang)
                       for lang in LANGUAGES}
        active = s.get("active_permissions")
        if isinstance(active, dict):
            api = [p for p in active.get("api", []) if isinstance(p, str)]
            hosts = list(active.get("explicit_host", [])) + list(active.get("scriptable_host", []))
        else:
            api = [p for p in manifest.get("permissions", []) if isinstance(p, str)]
            hosts = [p for p in api if "/" in p or p == "<all_urls>"] + list(manifest.get("host_permissions", []))
            scripts = manifest.get("content_scripts")
            for script in scripts if isinstance(scripts, list) else []:
                hosts += script.get("matches", []) if isinstance(script, dict) else []
        reasons = s.get("disable_reasons")
        enabled = s.get("state") == 1 if "state" in s else not reasons
        update = urllib.parse.urlsplit(str(manifest.get("update_url", ""))).hostname or ""
        source = "default" if s.get("was_installed_by_default") else SOURCES.get(s.get("location"), "unknown")
        settings = manifest.get("chrome_settings_overrides") or {}
        overrides = [o for o, there in (("search", "search_provider" in settings), ("homepage", "homepage" in settings),
                                         ("startup", "startup_pages" in settings),
                                         ("newtab", "newtab" in (manifest.get("chrome_url_overrides") or {})))
                     if there]
        found.append(_extension(
            id=eid, name=name, description=description, version=str(manifest.get("version", "")), enabled=enabled,
            store=bool(s.get("from_webstore")) or update in STORES, source=source,
            permissions=sorted(set(api)), hosts=sorted(set(h for h in hosts if isinstance(h, str))),
            overrides=overrides, withheld=bool(s.get("withholding_permissions"))))
    return found


def _firefox(path):
    found = []
    for a in _browsers.firefox_extensions(path):
        locale = a.get("defaultLocale") if isinstance(a.get("defaultLocale"), dict) else {}
        permissions = a.get("userPermissions") if isinstance(a.get("userPermissions"), dict) else {}
        source_uri = urllib.parse.urlsplit(str(a.get("sourceURI") or "")).hostname or ""
        location = str(a.get("location", ""))
        source = "program" if a.get("foreignInstall") or location != "app-profile" else "user"
        found.append(_extension(
            id=str(a.get("id", "")), name=dict.fromkeys(LANGUAGES, locale.get("name") or str(a.get("id", ""))),
            description=dict.fromkeys(LANGUAGES, locale.get("description") or ""), version=str(a.get("version", "")),
            enabled=bool(a.get("active")) and not a.get("userDisabled"),
            store=source_uri in STORES, source=source,
            permissions=sorted(p for p in permissions.get("permissions", []) if isinstance(p, str)),
            hosts=sorted(h for h in permissions.get("origins", []) if isinstance(h, str))))
    return found


# ---------- in words ----------

def groups(extension):
    """The plain groups of what it can do, most revealing first."""
    found = {GROUPS[p] for p in extension["permissions"] if p in GROUPS}
    sites = [h for h in extension["hosts"] if not h.startswith(("chrome:", "about:", "moz-extension:", "edge:"))]
    if any(_everywhere(h) for h in sites) or "<all_urls>" in extension["permissions"]:
        found.add("all_sites")
    elif sites:
        found.add("some_sites")
    if "all_sites" in found:
        found -= {"some_sites"}
    return [g for g in ORDER if g in found]


def _everywhere(pattern):
    if pattern in ("<all_urls>", "*://*/*", "file:///*"):
        return True
    m = re.match(r"^[a-z*]+://([^/]*)/", pattern)
    return bool(m) and m.group(1) in ("*", "*:*")


def sites(extension, limit=4):
    names = []
    for h in extension["hosts"]:
        m = re.match(r"^[a-z*]+://(?:\*\.)?([^/:]+)", h)
        if m and m.group(1) != "*" and m.group(1) not in names:
            names.append(m.group(1))
    return names[:limit], max(len(names) - limit, 0)


def tell(data, lang):
    browsers, total, broad, odd = [], 0, 0, 0
    for b in data["browsers"]:
        if not b["extensions"]:
            continue
        title = t(lang, "extensions.profile", browser=b["name"], profile=b["profile"]) if b["profile"] and len(
            [x for x in data["browsers"] if x["browser"] == b["browser"]]) > 1 else b["name"]
        cards = [_tell_extension(e, b, lang) for e in b["extensions"]]
        cards.sort(key=lambda c: (not c["enabled"], not c["warnings"], not c["broad"], c["name"].lower()))
        browsers.append({"id": f"{b['browser']}:{b['profile']}", "title": title, "extensions": cards})
        total += len(cards)
        broad += sum(c["broad"] and c["enabled"] for c in cards)
        odd += sum(bool(c["warnings"]) for c in cards)
    if not data["browsers"]:
        headline = t(lang, "extensions.headline.no_browsers")
    elif not total:
        headline = t(lang, "extensions.headline.none")
    elif broad:
        headline = t(lang, "extensions.headline.broad." + ("one" if broad == 1 else "many"), n=broad, total=total)
    else:
        headline = t(lang, "extensions.headline.some." + ("one" if total == 1 else "many"), n=total)
    summary = t(lang, "extensions.odd." + ("one" if odd == 1 else "many"), n=odd) if odd else ""
    return {"headline": headline, "summary": summary, "browsers": browsers, "note": t(lang, "extensions.note")}


def _tell_extension(e, b, lang):
    name, description = e["name"].get(lang, ""), e["description"].get(lang, "")
    found = groups(e)
    names, more = sites(e)
    can = []
    for g in found:
        if g == "some_sites":
            listed = ", ".join(names) + (t(lang, "extensions.more_sites", n=more) if more else "")
            can.append(t(lang, "extensions.can.some_sites", sites=listed))
        else:
            can.append(t(lang, "extensions.can." + g))
    if e["withheld"]:
        can.append(t(lang, "extensions.withheld"))
    warnings = []
    if e["source"] in ("folder", "command", "policy"):
        warnings.append(t(lang, "extensions.source." + e["source"]))
    elif e["source"] == "program" and not e["store"]:
        warnings.append(t(lang, "extensions.not_store_program"))
    elif not e["store"] and e["source"] != "default":
        warnings.append(t(lang, "extensions.not_store"))
    for o in e["overrides"]:
        warnings.append(t(lang, "extensions.override." + o))
    facts = [t(lang, "extensions.on" if e["enabled"] else "extensions.off")]
    if e["store"]:
        facts.append(t(lang, "extensions.store." + ("firefox" if b["browser"] == "firefox" else "chromium")))
    if e["source"] in ("program", "default", "user") and not (e["source"] == "user" and e["store"]):
        facts.append(t(lang, "extensions.source." + e["source"]))
    page = PAGES.get(b["browser"], "chrome://extensions")
    how = t(lang, "extensions.how.policy" if e["source"] == "policy" else "extensions.how", page=page, name=name)
    broad = bool(BROAD & set(found))
    return {"id": f"{b['browser']}:{b['profile']}:{e['id']}", "name": name, "enabled": e["enabled"],
            "broad": broad, "level": "warning" if warnings or broad and e["enabled"] else "ok",
            "summary": t(lang, "extensions.summary.off") if not e["enabled"] else
            t(lang, "extensions.summary.everything") if "all_sites" in found else
            t(lang, "extensions.summary.little") if not can else "",
            "what": description or t(lang, "extensions.no_description"),
            "can": can, "warnings": warnings, "facts": facts, "how": how,
            "link": "hijack" if e["source"] == "policy" else "",
            "technical": [f"id: {e['id']}", f"{t(lang, 'extensions.version')}: {e['version']}"] +
            ([", ".join(e["permissions"])] if e["permissions"] else []) + e["hosts"][:20]}


# ---------- console ----------

def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for b in told["browsers"]:
        print("\n" + bold(b["title"]))
        for e in b["extensions"]:
            if not everything and not e["enabled"]:
                continue
            print(f"  {'!! ' if e['level'] != 'ok' else ''}{bold(e['name'])}" + (
                "" if e["enabled"] else f"  ({t(lang, 'extensions.off')})"))
            for w in e["warnings"]:
                paragraph("!! " + w, 4)
            for c in e["can"] if everything else e["can"][:3]:
                paragraph("- " + c, 4)
            if everything:
                paragraph(e["how"], 4)
    print()
    paragraph(told["note"])
