"""Tests of "Why is it slow?"."""
import copy
import json
import os
import pathlib
import re

import pytest

from pcscopio import slow, texts, windows
from pcscopio.monitor import WINDOWS
from tools.sample import slow as sample

ROOT = pathlib.Path(__file__).parent.parent
MB = 2**20


@pytest.fixture
def data():
    return copy.deepcopy(sample.look())


def calm(data):
    """Turns the sample into a quiet computer."""
    s = data["samples"]
    s.update(cpu=[5.0] * 30, memory=[50.0] * 30, paging=[0.0] * 30, disk_busy=[3.0] * 30,
             disk_read=[0.0] * 30, disk_write=[MB] * 30, net_recv=[0.0] * 30, net_sent=[0.0] * 30,
             speed=[100.0] * 30, temperature=[50.0] * 30)
    for g in data["groups"]:
        g["cpu"], g["io"] = [0.5] * 30, [0] * 30
    data["uptime"], data["disks"] = 3600, [{"name": "C:", "total": 100, "free": 50}]
    return data


def ids(told):
    return [f["id"] for f in told["findings"]]


def test_the_sample_blames_onedrive_and_the_memory(data):
    told = slow.tell(data, "en")
    assert told["level"] == "critical" and told["headline"] == "OneDrive was keeping the disk busy"
    assert ids(told) == ["disk_critical", "swapping"]
    disk, memory = told["findings"]
    assert [w["program"] for w in disk["who"]][:2] == ["onedrive", "defender"]
    assert "cloud" in disk["who"][0]["text"] and "pause syncing" in disk["who"][0]["tip"]
    assert memory["who"][0]["program"] == "firefox" and memory["view"] == "memory"
    assert {h["id"] for h in told["hints"]} >= {"restart_windows", "disk_full"}


def test_a_quiet_computer(data):
    told = slow.tell(calm(data), "en")
    assert told["level"] == "ok" and not told["findings"]
    assert told["headline"] == "Nothing was slowing it down during these 30 seconds"
    assert [h["id"] for h in told["hints"]] == ["try_again", "startup"]


def test_the_processor_at_its_limit(data):
    data = calm(data)
    data["samples"]["cpu"] = [96.0] * 30
    data["groups"][3]["cpu"] = [70.0] * 30  # Visual Studio Code
    told = slow.tell(data, "en")
    assert ids(told) == ["cpu_critical"] and told["level"] == "critical"
    assert told["findings"][0]["who"][0]["program"] == "vscode"
    assert told["headline"] == "Visual Studio Code was keeping the processor busy"
    assert told["timeline"]["lanes"][0]["culprit"]["values"] == [70] * 30


def test_one_greedy_program_is_mentioned_even_if_the_rest_is_calm(data):
    data = calm(data)
    data["samples"]["cpu"] = [45.0] * 30
    data["groups"][2]["cpu"] = [42.0] * 30
    assert ids(slow.tell(data, "en")) == ["cpu_warning"]


def test_full_memory_with_and_without_the_disk(data):
    data = calm(data)
    data["samples"]["memory"] = [93.0] * 30
    assert ids(slow.tell(data, "en")) == ["memory_full"]
    data["samples"]["paging"] = None  # some computers don't say
    assert ids(slow.tell(data, "en")) == ["memory_full"]
    data["samples"]["paging"] = [5.0 * MB] * 30
    told = slow.tell(data, "es")
    assert ids(told) == ["swapping"] and "Windows tiró del disco" in told["findings"][0]["title"]


def test_slowed_down_only_counts_while_busy(data):
    data = calm(data)
    data["samples"]["speed"] = [45.0] * 30
    assert not ids(slow.tell(data, "en"))  # idle processors slow down to save energy, as they should
    data["samples"]["cpu"] = [50.0] * 30
    assert ids(slow.tell(data, "en")) == ["slowed_unknown"]
    data["power"]["plan"] = "efficiency"
    assert ids(slow.tell(data, "en")) == ["slowed_saving"]
    data["samples"]["limit"] = [80.0] * 30
    told = slow.tell(data, "en")
    assert ids(told) == ["slowed_hot"]
    assert told["findings"][0]["title"] == "The processor slowed down because it was hot"


def test_heat_is_a_problem_only_when_it_slows_things_down(data):
    data = calm(data)
    data["samples"]["temperature"] = [97.0] * 30
    told = slow.tell(data, "en")
    assert not told["findings"] and "warm" in [h["id"] for h in told["hints"]]
    data["samples"]["limit"] = [90.0] * 30
    told = slow.tell(data, "en")
    assert ids(told) == ["hot"] and "warm" not in [h["id"] for h in told["hints"]]
    linux = calm(copy.deepcopy(sample.look()))
    linux.update(system="linux", hot=85.0)
    linux["samples"].update(temperature=[88.0] * 30, limit=None)
    assert ids(slow.tell(linux, "en")) == ["hot"]


def test_without_disk_counters_it_says_how_much_moved(data):
    data = calm(data)
    data["samples"]["disk_busy"] = None
    data["groups"][0]["io"] = [30 * MB] * 30  # OneDrive
    told = slow.tell(data, "en")
    assert ids(told) == ["data"] and told["headline"] == "OneDrive was reading and writing a lot of data"
    assert "the disk moved" in told["summary"]
    assert any("how busy the disk was" in n for n in told["notes"])
    disk = told["timeline"]["lanes"][1]
    assert disk["id"] == "disk" and max(disk["values"]) == 100 and disk["culprit"]["values"][0] > 0


def test_honest_about_what_it_couldnt_see(data):
    data = calm(data)
    data.update(system="linux", denied=12, stopped=True, seconds=9)
    data["samples"]["temperature"] = None
    told = slow.tell(data, "en")
    assert told["summary"].startswith("You stopped me after 9 seconds.")
    assert any("12 programs" in n for n in told["notes"])
    assert any("temperature" in n for n in told["notes"])


def test_svchost_says_which_services(data):
    data = calm(data)
    data["samples"]["cpu"] = [90.0] * 30
    svchost = next(g for g in data["groups"] if g["id"] == "svchost")
    svchost.update(cpu=[60.0] * 30, services=["Windows Update"])
    who = slow.tell(data, "en")["findings"][0]["who"][0]
    assert who["program"] == "svchost" and "Windows Update" in who["text"]


def test_both_languages_and_every_text(data, capsys):
    cases = [data, calm(copy.deepcopy(data))]
    hot = calm(copy.deepcopy(data))
    hot["samples"].update(temperature=[97.0] * 30, limit=[80.0] * 30, cpu=[55.0] * 30, speed=[50.0] * 30)
    cases.append(hot)
    for lang in texts.LANGUAGES:
        for case in cases:
            told = slow.tell(copy.deepcopy(case), lang)
            json.dumps(told)
            slow.show(told, lang, True)
    assert "OneDrive" in capsys.readouterr().out
    en, es = (json.loads((ROOT / "pcscopio" / "data" / "texts" / lang / "slow.json").read_text("utf-8"))
              for lang in ("en", "es"))
    assert en.keys() == es.keys()
    for key in en:
        assert set(re.findall(r"\{(\w+)\}", en[key])) == set(re.findall(r"\{(\w+)\}", es[key])), key
        assert "—" not in en[key] + es[key]


def test_the_page_only_asks_for_texts_that_exist():
    page = (ROOT / "pcscopio" / "web" / "slow.js").read_text("utf-8")
    en = texts.texts("en")
    for key in re.findall(r't\("(slow\.[\w.]*\w)"', page):
        assert key in en, key
    for view in ("memory", "disk", "startup", "network"):  # the buttons that take to another screen
        assert "slow.go." + view in en


def test_a_real_watch():
    data = slow.look(seconds=2, every=1)
    assert data.keys() == sample.look().keys()
    assert data["samples"].keys() == sample.look()["samples"].keys()
    assert data["seconds"] in (2, 3) and len(data["samples"]["cpu"]) == 2
    assert all(len(g["cpu"]) == len(g["io"]) == 2 for g in data["groups"])
    for lang in texts.LANGUAGES:
        json.dumps(slow.tell(data, lang))


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_windows_lists_every_process_in_one_go():
    found = slow._windows_processes()
    mine = [v for (pid, name), v in found.items() if pid == os.getpid()]
    assert len(found) > 20 and len(mine) == 1
    parent, cpu, io, memory = mine[0]
    assert parent == os.getppid() and cpu > 0 and io >= 0
    assert abs(memory - windows.private_memory()[os.getpid()]) < 64 * MB


def test_ctrl_c_keeps_what_was_seen(monkeypatch):
    real, calls = slow.time.sleep, []

    def sleep(seconds):
        calls.append(seconds)
        if len(calls) == 4:
            raise KeyboardInterrupt
        real(min(seconds, .2))

    monkeypatch.setattr(slow.time, "sleep", sleep)
    data = slow.look(seconds=30, every=.2)
    assert data["stopped"] and len(data["samples"]["cpu"]) == 3
    assert slow.tell(data, "en")["summary"].startswith("You stopped me")
    calls.clear()
    calls.extend([0, 0])
    with pytest.raises(KeyboardInterrupt):  # with almost nothing seen, there is nothing to tell
        slow.look(seconds=30, every=.2)
