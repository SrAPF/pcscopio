"""Tests of "Just installed": dates the system wrote, and what arrived together."""
import json
import time

import pytest

from pcscopio import installed, texts
from tools.sample import installed as sample

APT = """Start-Date: 2026-12-10  10:15:02
Commandline: apt install mediaplayer
Requested-By: alex (1000)
Install: libcodec1:amd64 (1.2-1, automatic), mediaplayer:amd64 (3.0-2), mediaplayer-data:all (3.0-2, automatic)
End-Date: 2026-12-10  10:15:20

Start-Date: 2026-12-11  09:00:00
Upgrade: editor:amd64 (1.0, 1.1)
End-Date: 2026-12-11  09:00:05
"""


def test_reads_apt_history_with_what_came_along():
    items = installed.parse_apt(APT)
    assert [(i["name"], i["dependency"]) for i in items] == [
        ("libcodec1", True), ("mediaplayer", False), ("mediaplayer-data", True)]
    groups = installed.batches(items)
    assert len(groups) == 1 and groups[0]["main"]["name"] == "mediaplayer"
    assert [i["name"] for i in groups[0]["extras"]] == ["libcodec1", "mediaplayer-data"]


def test_dpkg_log_adds_only_what_apt_did_not_show(tmp_path):
    (tmp_path / "var/log").mkdir(parents=True)
    (tmp_path / "var/log/dpkg.log").write_text(
        "2026-12-10 10:15:10 install mediaplayer:amd64 <none> 3.0-2\n"
        "2026-12-12 18:00:00 install chat-app:amd64 <none> 5.1\n"
        "2026-12-12 18:00:01 status installed chat-app:amd64 5.1\n")
    known = {(i["name"], int(i["when"] // 3600)) for i in installed.parse_apt(APT)}
    assert [i["name"] for i in installed.dpkg_log(tmp_path, known)] == ["chat-app"]


def test_bundled_extras_are_from_another_maker_and_close_in_time():
    data = sample.look()
    groups = installed.batches(data["items"])
    first = groups[0]
    assert first["main"]["name"] == "Free Video Converter 4.2"
    assert [i["name"] for i in first["extras"]] == ["Example Browser", "PC Speed Helper"]
    assert [i["name"] for i in first["others"]] == ["ExampleBrowserUpdate"]
    spotify = next(g for g in groups if g["main"]["name"] == "Spotify")
    assert not spotify["extras"] and spotify["others"][0]["kind"] == "startup"


def test_the_same_maker_with_other_words():
    assert installed.maker("Example Software Inc.") == installed.maker("example")
    assert installed.maker("") == ""


def test_an_entry_without_install_date_is_only_about():
    program = {"name": "Tool", "version": "1", "publisher": "Maker", "part": False}
    changed = time.mktime((2026, 12, 10, 14, 30, 0, 0, 0, -1))
    exact = installed.uninstall_item(program, "20261210", changed)
    assert exact["precision"] == "day" and exact["at"] == changed
    later = installed.uninstall_item(program, "20261201", changed)
    assert later["precision"] == "day" and later["at"] is None
    about = installed.uninstall_item(program, None, changed)
    assert about["precision"] == "about" and about["when"] == changed


def test_times_from_browsers_and_snapd():
    assert abs(installed.chromium_time("13412361516470419") - 1767887916.47) < 1
    assert installed.chromium_time("x") is None
    body = json.dumps({"result": [
        {"kind": "install-snap", "status": "Done", "spawn-time": "2026-12-10T10:00:00.5Z",
         "data": {"snap-names": ["notes"]}},
        {"kind": "refresh-snap", "status": "Done", "spawn-time": "2026-12-11T10:00:00Z",
         "data": {"snap-names": ["notes"]}}]}).encode()
    found = installed.read_snap_changes(body)
    assert [i["name"] for i in found] == ["notes"] and found[0]["when"] == 1796896800
    assert installed.read_snap_changes(b"not json") == []


def test_linux_files_by_date(tmp_path):
    home = tmp_path / "home"
    (home / ".config/autostart").mkdir(parents=True)
    (home / ".config/autostart/sync.desktop").write_text("[Desktop Entry]\nName=Sync\nExec=sync-app\n")
    (home / ".config/systemd/user").mkdir(parents=True)
    (home / ".config/systemd/user/backup.service").write_text("[Service]\nExecStart=/opt/b\n")
    (tmp_path / "var/lib/flatpak/app/org.example.Paint").mkdir(parents=True)
    names = {i["name"]: i["kind"] for i in installed._autostart(home) + installed._user_units(home)
             + installed._flatpaks(tmp_path, home)}
    assert names == {"Sync": "autostart", "backup.service": "unit", "org.example.Paint": "flatpak"}


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_tells_the_sample(lang):
    told = installed.tell(sample.look(), lang)
    assert len(told["groups"]) == 6 and told["groups"][0]["extras_note"]
    assert texts.t(lang, "installed.note.bundled") in told["notes"]
    assert all("{" not in g["main"]["how"] + g["main"]["when"] for g in told["groups"])
    rows = [g["main"] for g in told["groups"]]
    assert any(r["part"] for r in rows)


def test_nothing_new():
    data = dict(sample.look(), items=[])
    told = installed.tell(data, "en")
    assert told["headline"] == texts.t("en", "installed.headline.none", days=installed.DAYS) and not told["groups"]


def test_console(capsys):
    installed.show(installed.tell(sample.look(), "es"), "es", False)
    assert "Free Video Converter" in capsys.readouterr().out
