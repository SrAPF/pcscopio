"""Tests of "Which programs and websites may send me notifications?"."""
import json
import sqlite3
import struct

from pcscopio import notifications, texts
from tools.sample import notifications as sample


def test_windows_app_settings():
    filetime = (1700000000 + 11644473600) * 10**7
    a = notifications.windows_app("Contoso.Chat_abc!App", {"Enabled": 0, "LastNotificationAddedTime": filetime,
                                                           "ShowInActionCenter": 0}, {"contoso.chat_abc": "Chat"})
    assert (a["name"], a["kind"], a["on"], a["center"], round(a["last"]), a["guessed"]) == \
        ("Chat", "store", False, False, 1700000000, False)
    b = notifications.windows_app("Windows.SystemToast.AutoPlay", {}, {"windows.systemtoast.autoplay": "AutoPlay"}, 2)
    assert (b["kind"], b["on"], b["center"], b["last"], b["kept"]) == ("windows", True, None, None, 2)
    tray = notifications.windows_app(notifications.TRAY + "123", {}, {})
    assert (tray["kind"], tray["name"]) == ("tray", "")


def test_guesses_names():
    assert notifications.guess_name("org.example.signal-desktop") == "signal desktop"
    assert notifications.guess_name("Contoso.PhotoEditor_8wekyb!App") == "Photo Editor"
    assert notifications.guess_name("contoso.suite_8wekyb!contoso.suite.mail") == "Mail"


def test_reads_the_app_id_of_a_shortcut():
    text = "Contoso.Chat".encode("utf-16-le") + b"\0\0"
    value = struct.pack("<IIBHHI", 0, 5, 0, 0x1F, 0, len(text) // 2) + text
    value = struct.pack("<I", len(value)) + value[4:]
    data = b"L\0\0\0" + b"\0" * 80 + notifications.AUMID_FORMAT + value + b"\0" * 4
    assert notifications.shortcut_aumid(data) == "Contoso.Chat"
    assert notifications.shortcut_aumid(b"no property store here") == ""


def test_browser_sites(tmp_path):
    prefs = {"profile": {"content_settings": {"exceptions": {"notifications": {
        "https://news.example.com:443,*": {"setting": 1}, "https://blocked.example.com:443,*": {"setting": 2},
        "http://old.example.com:80,*": {"setting": 1}, "https://port.example.com:8443,*": {"setting": 1}}}}}}
    (tmp_path / "Preferences").write_text(json.dumps(prefs), "utf-8")
    assert sorted(notifications.chromium_sites(str(tmp_path))) == \
        ["http://old.example.com", "https://news.example.com", "https://port.example.com:8443"]
    db = sqlite3.connect(str(tmp_path / "permissions.sqlite"))
    db.execute("CREATE TABLE moz_perms (id INTEGER, origin TEXT, type TEXT, permission INTEGER)")
    db.executemany("INSERT INTO moz_perms VALUES (?, ?, ?, ?)", [
        (1, "https://a.example.com", "desktop-notification", 1),
        (2, "https://b.example.com", "desktop-notification", 2),
        (3, "https://c.example.com", "geo", 1)])
    db.commit()
    db.close()
    assert notifications.firefox_sites(str(tmp_path)) == ["https://a.example.com"]
    assert notifications.firefox_sites(str(tmp_path / "none")) == []


def test_gnome_and_kde(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path))
    (tmp_path / "applications").mkdir()
    (tmp_path / "applications" / "org.example.Mail.desktop").write_text("[Desktop Entry]\nName=Mail\n", "utf-8")
    data = {"apps": []}
    notifications.gnome(data, "[/]\nshow-banners=false\n\n[application/org-example-mail]\n"
                              "application-id='org.example.Mail.desktop'\nenable=false\n\n"
                              "[application/org-example-chat]\napplication-id='org.example.Chat.desktop'\n")
    assert data["toasts"] is False and data["readable"]
    assert [(a["name"], a["on"]) for a in data["apps"]] == [("Mail", False), ("Chat", True)]
    rc = tmp_path / "plasmanotifyrc"
    rc.write_text("[Applications][org.kde.konsole]\nSeen=true\nShowPopups=false\n\n"
                  "[Services][org.kde.kdeconnect]\nShowInHistory=false\n", "utf-8")
    data = {"apps": []}
    notifications.kde(data, str(rc))
    assert [(a["id"], a["on"], a["center"]) for a in data["apps"]] == \
        [("org.kde.konsole", False, True), ("org.kde.kdeconnect", True, False)]


def test_tells_the_sample_in_both_languages():
    for lang in texts.LANGUAGES:
        told = notifications.tell(sample.look(), lang)
        assert "5" in told["headline"] and "3" in told["headline"]
        assert [s["id"] for s in told["sections"]] == ["on", "off", "windows", "tray"]
        assert len(told["browsers"]) == 2 and len(told["findings"]) == 3
        assert "://settings/content/notifications" in told["browsers"][1]["how"]
    data = sample.look()
    data["toasts"] = False
    assert notifications.tell(data, "en")["headline"] == texts.t("en", "notifications.headline.off")
    empty = {"system": "linux", "readable": False, "toasts": None, "lock_screen": None, "apps": [],
             "kept_read": False, "desktop": "", "sites": [], "browsers": 0}
    assert notifications.tell(empty, "es")["headline"] == texts.t("es", "notifications.headline.unreadable")


def test_never_reads_notification_text():
    source = (notifications.__file__)
    with open(source, encoding="utf-8") as file:
        code = file.read()
    assert "Payload" not in code and "SELECT *" not in code.upper()


def test_texts_match():
    en, es = (texts.texts(lang) for lang in texts.LANGUAGES)
    assert {k for k in en if k.startswith("notifications.")} == {k for k in es if k.startswith("notifications.")}


def test_console(capsys):
    notifications.show(notifications.tell(sample.look(), "en"), "en", False)
    out = capsys.readouterr().out
    assert "Discord" in out and "win-prize-now" in out


def test_real_look_does_not_fail():
    data = notifications.look()
    assert data["system"] in ("windows", "linux") and isinstance(data["apps"], list)
