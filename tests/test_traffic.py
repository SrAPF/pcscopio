"""Tests of "Which programs use the internet?"."""
import pytest

from pcscopio import texts, traffic
from tools.sample import traffic as sample


def test_adds_up_the_history_over_all_networks():
    rows = [{"n": 1, "i": "a", "d": 10, "u": 1}, {"n": 2, "i": "a", "d": 5, "u": 0},
            {"n": 3, "i": "", "d": 100, "u": 0}, {"n": 4, "i": "b", "d": 0, "u": 0}, "junk",
            {"n": 1, "all": 1, "d": 200, "u": 1}]
    h = traffic.history(rows)
    assert h["programs"] == [{"id": "", "down": 100, "up": 0}, {"id": "a", "down": 15, "up": 1}]
    assert h["networks"] == 3 and not h["failed"] and (h["down"], h["up"]) == (200, 1)


def test_names_the_programs_windows_counts(monkeypatch):
    monkeypatch.setattr(traffic, "_drives", lambda: {"\\device\\harddiskvolume3": "C:"})
    monkeypatch.setattr(traffic, "_store_names", lambda: {"spotifyab.spotifymusic_zpdnekdrzrea0": "Spotify"})
    assert traffic.app_name("", "en") == ("Windows and its services", "")
    assert traffic.app_name("System", "es")[0] == "Windows y sus servicios"
    firefox = traffic.app_name("\\device\\harddiskvolume3\\program files\\mozilla firefox\\firefox.exe", "en")
    assert firefox == ("Firefox", "C:\\program files\\mozilla firefox\\firefox.exe")
    assert traffic.app_name("\\device\\x\\tool.exe", "en") == ("tool.exe", "\\device\\x\\tool.exe")
    assert traffic.app_name("SpotifyAB.SpotifyMusic_zpdnekdrzrea0", "en") == ("Spotify", "")
    assert traffic.app_name("Microsoft.WindowsStore_8wekyb3d8bbwe", "en") == ("WindowsStore", "")


def test_a_drive_is_not_mistaken_for_a_longer_one():
    drives = {"\\device\\harddiskvolume1": "D:", "\\device\\harddiskvolume12": "E:"}
    assert traffic.drive_path("\\device\\harddiskvolume12\\a.exe", drives) == "E:\\a.exe"


def test_the_sample_in_words():
    told = traffic.tell(sample.look(), "en")
    assert told["headline"].startswith("Steam used the most internet: 31.5 GB in 30 days")
    assert "over 3 networks" in told["summary"] and told["live"] is None
    assert "another 3.5 GB" in told["summary"]
    rows = told["history"]["rows"]
    assert rows[0]["bar"] == 1 and rows[0]["detail"] == "31.2 GB received, 307 MB sent"
    bars = [r["bar"] for r in rows + told["history"]["more"]]
    assert bars == sorted(bars, reverse=True) and len(rows) == 10


def test_tells_honestly_when_there_is_no_record():
    empty = {"failed": False, "networks": 0, "programs": []}
    told = traffic.tell({"system": "windows", "live": None, "history": dict(empty, service="stopped")}, "es")
    assert "DusmSvc" in told["summary"] and told["history"] is None
    told = traffic.tell({"system": "windows", "live": None, "history": dict(empty, service="running")}, "en")
    assert told["headline"].startswith("Windows has no record")
    told = traffic.tell({"system": "windows", "live": None, "history": dict(empty, failed=True)}, "en")
    assert "didn't let me" in told["headline"]


def test_on_linux_it_measures_live_and_explains_nethogs():
    told = traffic.tell(sample.linux(), "en")
    assert told["headline"].startswith("Right now:") and len(told["live"]["down"]) == 60
    assert told["programs"][0]["name"] == "Firefox" and told["programs"][-1]["name"] == "photosync"
    assert any("sudo nethogs" in n for n in told["notes"]) and told["history"] is None


@pytest.mark.skipif(traffic.WINDOWS, reason="the live measurement is only for Linux")
def test_measures_this_computer_and_forgets_after_a_while():
    first = traffic.look()
    assert set(first) == set(sample.look()) and set(first["live"]) == set(sample.linux()["live"])
    assert first["live"]["samples"] or not first["live"]["adapter"]
    traffic._state["last"] -= traffic.RESET + 1
    assert traffic.look()["live"]["seconds"] <= 2


@pytest.mark.skipif(not traffic.WINDOWS, reason="the record of data use is only on Windows")
def test_reads_the_record_windows_keeps(monkeypatch):
    monkeypatch.setattr(traffic, "_powershell", lambda script: [{"n": 1, "i": "", "d": 5, "u": 1}])
    monkeypatch.setattr(traffic, "_history", {"at": None, "data": None, "running": False})
    first = traffic.look()
    assert set(first) == set(sample.look())
    h = first["history"]
    assert h["programs"] == [{"id": "", "down": 5, "up": 1}] and set(h) == set(sample.look()["history"])


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("traffic.")}
    assert en == {k for k in texts.texts("es") if k.startswith("traffic.")}
