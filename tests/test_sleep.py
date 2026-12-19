"""Tests of "Why won't it sleep?"."""
import copy
import json

import pytest

from pcscopio import sleep, texts
from tools.sample import sleep as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return sleep.tell(data, lang)


def titles(result):
    return [c["title"] for c in result["checks"]]


def test_the_sample_explains_why():
    result = told()
    assert result["headline"] == "It never sleeps while plugged in"
    assert "PowerToys Awake is running" in titles(result)
    awake = next(c for c in result["checks"] if c["title"].startswith("Something is asking"))
    assert "Spotify" in awake["detail"]
    assert "It last woke from sleep 3 hours ago, because of: Intel(R) Ethernet Connection I219-V" in titles(result)
    assert ["Sleep, plugged in", "Never"] in result["facts"]


def test_all_fine():
    def fine(data):
        data.update(keepers=[], playing=[], awake={"system": False, "display": False, "away": False})
        data["plan"].update(sleep=[1800, 900], wake_timers=[0, 0])
    result = told(fine)
    assert result["level"] == "ok" and result["headline"] == "It should go to sleep after 30 minutes without use"
    assert "Nothing is asking it to stay awake right now" in titles(result)


@pytest.mark.parametrize("change, title", [
    (lambda d: d.update(can_sleep=False), "This computer can't sleep"),
    (lambda d: d["plan"].update(sleep=[0, 0]), "It is set to never sleep"),
    (lambda d: d.update(battery=False) or d["plan"].update(sleep=[0, 900]), "It is set to never sleep"),
    (lambda d: d["awake"].update(display=True), "Something is keeping the screen on"),
])
def test_finds_what_keeps_it_awake(change, title):
    assert title in titles(told(change))


def test_without_a_cause_it_says_so_honestly():
    result = told(lambda d: d.update(playing=[]))
    awake = next(c for c in result["checks"] if c["title"].startswith("Something is asking"))
    assert "download" in awake["detail"]
    assert any("powercfg /requests" in n for n in result["notes"])


def test_linux_inhibitors():
    def linux(data):
        data.update(system="linux", awake=None, plan=None, wake_devices=None, last=None, keepers=[], inhibitors=[
            {"what": "sleep:idle", "who": "Videos", "why": "Playing a film", "mode": "block", "pid": 30},
            {"what": "sleep", "who": "NetworkManager", "why": "", "mode": "delay", "pid": 2}])
    result = told(linux)
    assert result["headline"] == "Videos is stopping it from sleeping"
    assert len(result["checks"]) == 1


def test_never_counts_a_none_word_as_a_device(monkeypatch):
    answers = {"wake_armed": ["NINGUNO"], "all_devices": ["HID Keyboard Device", "Mouse"]}
    monkeypatch.setattr(sleep, "_powercfg", answers.get)
    assert sleep._wake_devices() == []


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("sleep.")}
    assert en == {k for k in texts.texts("es") if k.startswith("sleep.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = sleep.look(), sample.look()
    assert set(real) == set(made_up)
    if real["plan"]:
        assert set(real["plan"]) == set(made_up["plan"])
    for lang in texts.LANGUAGES:
        json.dumps(sleep.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = sleep.look()
    for lang in texts.LANGUAGES:
        sleep.show(sleep.tell(data, lang), lang, True)
    assert capsys.readouterr().out
