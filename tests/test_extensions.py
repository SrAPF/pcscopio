"""Tests of "Browser extensions" and of the reading of browser profiles."""
import json

from pcscopio import _browsers, extensions, texts
from tools.sample import extensions as sample


def ext(**known):
    values = {"id": "x", "name": {"en": "X", "es": "X"}, "description": {"en": "", "es": ""}, "version": "1",
              "enabled": True, "store": True, "source": "user"}
    values.update(known)
    return extensions._extension(**values)


def test_groups_permissions_into_plain_words():
    assert extensions.groups(ext(hosts=["<all_urls>"], permissions=["history", "storage"]))[:2] == [
        "all_sites", "history"]
    assert extensions.groups(ext(hosts=["*://*/*"])) == ["all_sites"]
    assert extensions.groups(ext(hosts=["https://*.example.com/*"], permissions=["clipboardRead"])) == [
        "clipboard_read", "some_sites"]
    assert extensions.groups(ext(permissions=["storage", "alarms"])) == []


def test_tells_sites_and_warnings():
    told = extensions._tell_extension(ext(hosts=["https://*.example.com/*", "https://docs.example.org/*"],
                                          store=False, source="folder"), {"browser": "chrome", "profile": ""}, "en")
    assert "example.com, docs.example.org" in told["can"][0]
    assert told["level"] == "warning" and "developer mode" in told["warnings"][0]
    forced = extensions._tell_extension(ext(source="policy"), {"browser": "edge", "profile": ""}, "es")
    assert forced["link"] == "hijack" and "norma" in forced["how"]


def test_headline_counts_broad_extensions():
    data = {"system": "linux", "browsers": [{"browser": "chrome", "name": "Google Chrome", "profile": "",
                                             "extensions": [ext(hosts=["<all_urls>"]), ext(id="y")]}]}
    assert extensions.tell(data, "en")["headline"] == "1 of your 2 extensions can read everything on every website"


def profile(home, prefs, manifest=None):
    folder = home / ".config" / "google-chrome" / "Default"
    folder.mkdir(parents=True)
    (home / ".config" / "google-chrome" / "Local State").write_text(json.dumps(
        {"profile": {"info_cache": {"Default": {"name": "Alex"}}}}))
    (folder / "Preferences").write_text(json.dumps({"homepage": "https://example.org"}))
    (folder / "Secure Preferences").write_text(json.dumps(prefs))
    if manifest:
        ext_folder = folder / "Extensions" / "abc" / "1.0_0"
        (ext_folder / "_locales" / "es").mkdir(parents=True)
        (ext_folder / "manifest.json").write_text(json.dumps(manifest))
        (ext_folder / "_locales" / "es" / "messages.json").write_text(json.dumps(
            {"AppName": {"message": "Ayudante"}}), encoding="utf-8")
    return folder


def test_reads_a_chromium_profile(tmp_path):
    folder = profile(tmp_path, {"extensions": {"settings": {
        "abc": {"location": 1, "from_webstore": True, "path": "abc/1.0_0", "disable_reasons": [],
                "active_permissions": {"api": ["tabs"], "explicit_host": ["<all_urls>"], "scriptable_host": []}},
        "pdf": {"location": 5, "path": "x"}}}},
        {"name": "__MSG_appName__", "default_locale": "es", "version": "1.0",
         "chrome_settings_overrides": {"search_provider": {}}})
    found = _browsers.profiles(home=str(tmp_path))
    assert found == [{"browser": "chrome", "name": "Google Chrome", "profile": "Alex", "path": str(folder),
                      "engine": "chromium"}]
    assert _browsers.chromium_preferences(str(folder))["homepage"] == "https://example.org"
    (e,) = extensions._chromium(str(folder))
    assert e["name"]["es"] == "Ayudante" and e["enabled"] and e["store"] and e["overrides"] == ["search"]
    assert e["hosts"] == ["<all_urls>"]


def test_reads_a_firefox_profile(tmp_path):
    root = tmp_path / ".mozilla" / "firefox"
    folder = root / "abcd.default-release"
    folder.mkdir(parents=True)
    (root / "profiles.ini").write_text("[Profile0]\nName=default-release\nIsRelative=1\nPath=abcd.default-release\n")
    (folder / "prefs.js").write_text('user_pref("browser.startup.homepage", "https://example.org");\n'
                                     'user_pref("browser.urlbar.placeholderName", "DuckDuckGo");\n')
    (folder / "extensions.json").write_text(json.dumps({"addons": [
        {"id": "a@b", "type": "extension", "location": "app-profile", "active": True, "userDisabled": False,
         "sourceURI": "https://addons.mozilla.org/firefox/downloads/file/1/a.xpi",
         "defaultLocale": {"name": "Helper"},
         "userPermissions": {"permissions": ["cookies"], "origins": ["<all_urls>"]}},
        {"id": "builtin@mozilla.org", "type": "extension", "location": "app-builtin-addons", "active": True},
        {"id": "theme@x", "type": "theme", "location": "app-profile"}]}))
    (p,) = _browsers.profiles(home=str(tmp_path))
    assert p["engine"] == "firefox" and p["profile"] == "default-release"
    (e,) = extensions._firefox(p["path"])
    assert e["name"]["en"] == "Helper" and e["store"] and extensions.groups(e) == ["all_sites", "cookies"]
    prefs = _browsers.firefox_preferences(p["path"], {"browser.urlbar.placeholderName"})
    assert prefs == {"browser.urlbar.placeholderName": "DuckDuckGo"}


def test_survives_broken_files(tmp_path):
    folder = profile(tmp_path, {})
    (folder / "Secure Preferences").write_text("{not json")
    assert extensions._chromium(str(folder)) == []


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("extensions.")}
    assert en == {k for k in texts.texts("es") if k.startswith("extensions.")}


def test_looks_at_this_computer_and_the_sample_has_its_shape():
    real, made = extensions.look(), sample.look()
    assert set(real) == set(made)
    shape = set(made["browsers"][0]["extensions"][0])
    assert all(set(e) == shape for b in real["browsers"] for e in b["extensions"])
    assert "6" in extensions.tell(made, "en")["headline"]
