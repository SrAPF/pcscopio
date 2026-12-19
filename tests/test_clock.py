"""Tests of "Why is the time wrong?"."""
import copy
import json
import os

import pytest

from pcscopio import clock, texts
from tools.sample import clock as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return clock.tell(data, lang)


def test_the_sample_finds_the_failed_syncs():
    result = told()
    assert result["headline"] == "Its last attempts to set the time failed" and result["level"] == "warning"
    assert "3 hours ago" in result["checks"][0]["detail"] and "time.windows.com" in result["checks"][0]["detail"]
    assert result["time"].endswith("(UTC+01:00).")


@pytest.mark.parametrize("change, headline, level", [
    (lambda d: d["sync"].update(on=False, kind="NoSync"), "The clock doesn't set itself", "critical"),
    (lambda d: d["sync"].update(start="disabled"), "The service that sets the time is disabled", "critical"),
    (lambda d: d["zone"].update(dst_off=True) or d["sync"].update(last_fail=None), "Daylight saving is switched off",
     "warning"),
    (lambda d: d["sync"].update(last_fail=None), "Nothing I can see in the settings would make the time wrong",
     "unknown"),
])
def test_finds_why_the_time_is_wrong(change, headline, level):
    result = told(change)
    assert result["headline"] == headline and result["level"] == level


def test_never_says_the_time_is_right_and_always_mentions_the_battery():
    result = told(lambda d: d["sync"].update(last_fail=None))
    titles = [c["title"] for c in result["checks"]]
    assert "I can't see the clock's battery" in titles and "It last set the time 12 days ago" in titles
    assert "safe" not in json.dumps(result).lower() and "fine" not in json.dumps(result).lower()
    assert any("time.is" in n for n in result["notes"])


def test_no_record_and_domain():
    result = told(lambda d: d["sync"].update(last_ok=None, last_fail=None, kind="NT5DS"))
    titles = [c["title"] for c in result["checks"]]
    assert "The clock sets itself from your organization's network" in titles
    assert "I don't see when it last set the time" in titles


def test_offsets():
    assert clock._utc(3600) == "UTC+01:00" and clock._utc(-16200) == "UTC-04:30" and clock._utc(None) == "UTC?"
    assert clock._servers("time.windows.com,0x9 pool.ntp.org,0x1") == "time.windows.com, pool.ntp.org"


def linux(monkeypatch, shown, daemons=()):
    monkeypatch.setattr(clock, "_timedatectl", lambda: shown)
    monkeypatch.setattr(clock.psutil, "process_iter", lambda attrs: [type("P", (), {"info": {"name": n}})()
                                                                      for n in daemons])
    data = clock.look() if not clock.WINDOWS else dict(sample.look(), system="linux")
    data["sync"] = {"on": None, "kind": None, "server": "", "service": None, "start": None, "synced": None,
                    "last_ok": None, "last_fail": None, "daemon": ""}
    data["zone"] = {"id": "", "name": "", "dst": None, "dst_off": None}
    clock._linux(data)
    return data


def test_reads_timedatectl(monkeypatch):
    data = linux(monkeypatch, {"Timezone": "Europe/Madrid", "LocalRTC": "yes", "CanNTP": "yes", "NTP": "yes",
                               "NTPSynchronized": "no"}, ["systemd-timesyncd"])
    assert data["zone"]["id"] == "Europe/Madrid" and data["rtc_utc"] is False
    result = clock.tell(data, "en")
    assert result["headline"] == "The clock should set itself, but it isn't in sync yet"
    assert "The clock inside the computer keeps local time" in [c["title"] for c in result["checks"]]
    off = linux(monkeypatch, {"Timezone": "UTC", "LocalRTC": "no", "CanNTP": "no", "NTP": "no"})
    assert clock.tell(off, "en")["headline"] == "The clock doesn't set itself"
    other = linux(monkeypatch, {"Timezone": "UTC", "LocalRTC": "no", "CanNTP": "no", "NTP": "no"}, ["ntpd"])
    assert clock.tell(other, "en")["headline"] == "Nothing I can see in the settings would make the time wrong"


@pytest.mark.skipif(os.name == "nt", reason="Linux files")
def test_reads_linux_files_without_timedatectl(monkeypatch, tmp_path):
    (tmp_path / "timezone").write_text("Europe/Lisbon\n")
    (tmp_path / "adjtime").write_text("0.0 0 0.0\n0\nUTC\n")
    monkeypatch.setattr(clock, "_timedatectl", lambda: {})
    data = clock.look()
    clock._linux(data, str(tmp_path), str(tmp_path))
    assert data["zone"]["id"] == "Europe/Lisbon" and data["rtc_utc"] is True


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("clock.")}
    assert en == {k for k in texts.texts("es") if k.startswith("clock.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = clock.look(), sample.look()
    assert set(real) == set(made_up)
    assert set(real["zone"]) == set(made_up["zone"]) and set(real["sync"]) == set(made_up["sync"])
    for lang in texts.LANGUAGES:
        json.dumps(clock.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = clock.look()
    for lang in texts.LANGUAGES:
        clock.show(clock.tell(data, lang), lang, True)
    assert capsys.readouterr().out
