"""Tests of "Time spent": reading Windows' UserAssist records and the Linux desktops' scores."""
import codecs
import sqlite3
import struct
import time

import pytest

from pcscopio import texts, timespent, unused
from tools.sample import timespent as sample


def record(runs, focus_ms, last=None):
    data = bytearray(72)
    struct.pack_into("<III", data, 4, runs, runs * 3, focus_ms)
    if last:
        struct.pack_into("<Q", data, 60, int((last + unused.EPOCH) * 10**7))
    return bytes(data)


def test_reads_the_72_byte_records():
    now = time.time()
    values = [(codecs.encode("UEME_CTLSESSION", "rot13"), bytes(1612)),
              (codecs.encode("C:\\Apps\\editor.exe", "rot13"), record(5, 90000, now - 3600)),
              (codecs.encode("Some.App", "rot13"), record(0, 0)),       # never opened nor in front
              (codecs.encode("Short.Value", "rot13"), b"\x00" * 16)]   # the layout of older Windows
    found = timespent.read_records(values)
    assert len(found) == 1
    assert found[0]["what"] == "C:\\Apps\\editor.exe" and found[0]["runs"] == 5 and found[0]["focus"] == 90
    assert abs(found[0]["last"] - (now - 3600)) < 1


def test_names_without_the_maker():
    assert timespent._readable("Company.SomeApp") == "Some App"
    assert timespent._readable("Valve.Steam.Client") == "Steam Client"
    assert timespent._readable("electron.app.Vault") == "Vault"
    assert timespent._readable("tool") == "tool"


def test_finds_the_shortcut_with_exactly_that_app_id():
    def lnk(app):
        return b"junk" + struct.pack("<I", len(app) + 1) + app.encode("utf-16-le") + b"\0\0" + b"more"
    shortcuts = [{"name": "Web app", "target": "", "data": lnk("Browser._crx_abc")},
                 {"name": "Browser", "target": "C:\\B\\browser.exe", "data": lnk("Browser")}]
    assert timespent._shortcut_of("Browser", shortcuts)["name"] == "Browser"
    assert timespent._shortcut_of("Other", shortcuts) is None


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_tells_the_sample(lang):
    told = timespent.tell(sample.look(), lang)
    assert "Firefox" in told["headline"] and told["programs"][0]["share"] == 1
    assert told["programs"][4]["name"] == texts.t(lang, "timespent.app.explorer")
    assert len(told["facts"]) == 3 and len(told["notes"]) == 3
    assert "{" not in " ".join(told["notes"])


def test_says_when_tracking_is_off_and_when_there_is_nothing():
    data = dict(sample.look(), tracking=False)
    assert texts.t("en", "timespent.note.off") in timespent.tell(data, "en")["notes"]
    empty = dict(data, programs=[], oldest=None)
    assert timespent.tell(empty, "en")["headline"] == texts.t("en", "timespent.headline.none.windows")


def test_reads_gnome_scores(tmp_path):
    folder = tmp_path / ".local/share/gnome-shell"
    folder.mkdir(parents=True)
    (folder / "application_state").write_text(
        '<?xml version="1.0"?><application-state><context id="">'
        '<application id="editor.desktop" score="12" last-seen="1700000000"/>'
        '<application id="mail.desktop" score="40" last-seen="1700000500"/></context></application-state>')
    data = timespent._linux(str(tmp_path))
    assert data["source"] == "gnome" and [p["app"] for p in data["programs"]] == ["mail.desktop", "editor.desktop"]
    told = timespent.tell(dict(data, checked=time.time()), "en")
    assert told["headline"] == texts.t("en", "timespent.headline.linux", name="mail")
    assert told["notes"] == [texts.t("en", "timespent.note.linux.gnome")]


def test_reads_kde_scores(tmp_path):
    folder = tmp_path / ".local/share/kactivitymanagerd/resources"
    folder.mkdir(parents=True)
    with sqlite3.connect(folder / "database") as db:
        db.execute("CREATE TABLE ResourceScoreCache (usedActivity TEXT, initiatingAgent TEXT, targettedResource TEXT,"
                   " scoreType INTEGER, cachedScore FLOAT, firstUpdate INTEGER, lastUpdate INTEGER)")
        db.executemany("INSERT INTO ResourceScoreCache VALUES (?, ?, ?, 0, ?, 0, ?)",
                       [("a", "x", "applications:files.desktop", 3.5, 1700000000),
                        ("b", "x", "applications:files.desktop", 1.5, 1700000900),
                        ("a", "x", "file:///home/alex/notes.txt", 9, 1700000000)])
    db.close()
    data = timespent._linux(str(tmp_path))
    assert data["source"] == "kde" and len(data["programs"]) == 1
    assert data["programs"][0]["score"] == 5 and data["programs"][0]["last"] == 1700000900


def test_linux_without_a_record(tmp_path):
    data = timespent._linux(str(tmp_path))
    assert data["source"] is None and not data["programs"]
    told = timespent.tell(dict(data, checked=time.time()), "es")
    assert told["notes"] == [texts.t("es", "timespent.note.linux.none")]


def test_console(capsys):
    timespent.show(timespent.tell(sample.look(), "en"), "en", True)
    assert "Firefox" in capsys.readouterr().out
