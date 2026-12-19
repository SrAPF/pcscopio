"""Tests of "How healthy are the disks and the battery?"."""
import json

import pytest

from pcscopio import health, texts
from pcscopio.monitor import WINDOWS
from tools.sample import health as sample


def disk(**known):
    values = {"id": "0", "model": "Some Disk", "kind": "hdd", "letters": ["C:"], "read": True, "failing": False}
    values.update(known)
    return health._disk(**values)


def level(**known):
    return health._tell_disk(disk(**known), "en")["level"]


@pytest.mark.parametrize("known, expected", [
    ({}, "ok"),
    ({"failing": True}, "critical"),
    ({"pending": 3}, "critical"),
    ({"uncorrectable": 1, "reallocated": 0}, "critical"),
    ({"kind": "nvme", "media_errors": 2}, "critical"),
    ({"kind": "nvme", "warning": 0x04}, "critical"),
    ({"kind": "nvme", "spare": 5, "spare_limit": 10}, "critical"),
    ({"kind": "ssd", "used": 100}, "critical"),
    ({"reallocated": 8}, "warning"),
    ({"kind": "ssd", "used": 85}, "warning"),
    ({"temperature": 58}, "warning"),
    ({"kind": "nvme", "temperature": 58}, "ok"),
    ({"kind": "nvme", "warning": 0x02, "temperature": 75}, "warning"),
    ({"cable_errors": 40}, "warning"),
    ({"read": False}, "unknown"),
    ({"read": False, "usb": True}, "unknown"),
    ({"kind": "virtual", "read": False}, "unknown"),
])
def test_judges_disks(known, expected):
    assert level(**known) == expected


def test_the_worst_comes_first_in_the_headline():
    told = health.tell({"system": "windows", "battery": None, "disks": [disk(), disk(id="1", letters=["D:"], pending=2)]},
                       "en")
    assert told["level"] == "critical" and "D:" in told["headline"]
    assert any("battery" in n for n in told["notes"])


@pytest.mark.parametrize("full, expected", [(44000, "ok"), (35000, "warning"), (20000, "critical"), (None, "unknown")])
def test_judges_the_battery(full, expected):
    battery = {"percent": 50, "plugged": True, "left": None, "design": 45000, "full": full, "cycles": 300}
    told = health._tell_battery(battery, "es")
    assert told["level"] == expected
    if full:
        assert told["health"] == round(full * 100 / 45000) and str(told["health"]) in told["title"]


def test_never_says_more_than_100_percent():
    told = health._tell_battery({"percent": 99, "plugged": True, "left": None, "design": 40000, "full": 41000,
                                 "cycles": 3}, "en")
    assert told["health"] == 100 and told["level"] == "ok"


def test_linux_says_how_to_see_more():
    told = health.tell({"system": "linux", "battery": None, "disks": [disk(read=False)]}, "en")
    assert any("sudo smartctl" in n for n in told["notes"])


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("health.")}
    es = {k for k in texts.texts("es") if k.startswith("health.")}
    assert en == es


def test_the_sample_has_the_same_shape_and_tells_something():
    data = sample.look()
    real = health.look()
    assert set(data) == set(real) and set(data["battery"]) == set(health._battery() or data["battery"])
    for d in data["disks"] + real["disks"]:
        assert set(d) == set(health._disk())
    for lang in texts.LANGUAGES:
        told = health.tell(data, lang)
        assert told["level"] == "warning" and told["battery"]["health"] == 71
        json.dumps(told)


def test_reads_this_computer_without_failing(capsys):
    data = health.look()
    for lang in texts.LANGUAGES:
        health.show(health.tell(data, lang), lang, True)
    assert capsys.readouterr().out


@pytest.mark.skipif(not WINDOWS, reason="only Windows answers through these calls")
def test_finds_the_system_disk_on_windows():
    letters = [letter for d in health.look()["disks"] for letter in d["letters"]]
    assert "C:" in letters


def test_reads_linux_batteries(tmp_path):
    folder = tmp_path / "BAT0"
    folder.mkdir()
    for name, value in {"energy_full_design": "50000000", "energy_full": "40000000", "cycle_count": "321"}.items():
        (folder / name).write_text(value + "\n")
    assert health._linux_battery(str(tmp_path)) == {"design": 50000000, "full": 40000000, "cycles": 321}
    assert health._linux_battery(str(tmp_path / "nothing")) is None


def test_never_says_healthy_when_it_could_not_look():
    told = health.tell({"system": "linux", "battery": None, "disks": [disk(id="sda", letters=["/"], read=False)]}, "en")
    assert told["headline"] == "I can't see the health of your disks"
    assert told["disks"][0]["name"] == "Disk sda"
    told = health.tell({"system": "windows", "battery": None, "disks": [disk(), disk(id="1", letters=[], read=False)]},
                       "en")
    assert told["headline"] == "What I can see looks healthy" and told["disks"][1]["name"] == "The disk Some Disk"
