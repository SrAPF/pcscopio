"""Tests of "Why is there no sound?"."""
import copy
import json

import pytest

from pcscopio import _audio, sound, texts
from pcscopio.monitor import WINDOWS
from tools.sample import sound as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return sound.tell(data, lang)


def speakers(data):
    return next(d for d in data["devices"] if d["id"] == data["defaults"]["output_main"])


def test_the_sample_says_a_program_is_muted():
    result = told()
    assert result["level"] == "warning" and result["headline"] == "Discord is muted in the volume mixer"
    assert [p["state"] for p in result["programs"]] == ["muted", "playing"]  # Firefox has nothing open
    assert result["outputs"][0]["default"] and not result["outputs"][1]["default"]


@pytest.mark.parametrize("change, headline", [
    (lambda d: speakers(d).update(muted=True), "The sound is muted"),
    (lambda d: speakers(d).update(volume=0), "The volume is at zero"),
    (lambda d: speakers(d).update(volume=4), "The volume is very low, at 4%"),
    (lambda d: d["defaults"].update(output_main=None), "There is nowhere to send the sound"),
    (lambda d: d.update(service="stopped"), "The sound service of Windows is stopped"),
    (lambda d: speakers(d).update(kind="screen"), "Sound goes to your screen: Speakers (Realtek(R) Audio)"),
])
def test_finds_why_there_is_no_sound(change, headline):
    result = told(change)
    assert result["headline"] == headline and result["level"] in ("critical", "warning")


def test_all_good_and_the_microphone_does_not_take_the_headline():
    def fine(data):
        data["programs"] = [p for p in data["programs"] if not p["muted"]]
        data["devices"][0]["volume"] = 0
    result = told(fine)
    assert result["headline"] == "Sound should be coming out of Speakers (Realtek(R) Audio)"
    assert any(c["title"] == "Your microphone is at zero" for c in result["checks"])


def test_a_program_using_another_output_is_noticed():
    def elsewhere(data):
        data["programs"][0]["device"] = data["devices"][3]["id"]
    assert any("Spotify sends its sound somewhere else" in c["title"] for c in told(elsewhere)["checks"])


def test_reads_pactl_json():
    sink = {"index": 3, "name": "bluez_output.AA_BB.1", "description": "Headphones", "mute": False,
            "volume": {"front-left": {"value_percent": "40%"}, "front-right": {"value_percent": "45%"}},
            "active_port": "headset-output", "ports": [{"name": "headset-output", "availability": "available"}]}
    device = sound._linux_device(sink, "output")
    assert device["kind"] == "bluetooth" and device["volume"] == 45 and device["state"] == "active"
    sink.update(name="alsa_output.pci.analog-stereo", active_port="analog-output-headphones",
                ports=[{"name": "analog-output-headphones", "availability": "not available"}])
    device = sound._linux_device(sink, "output")
    assert device["kind"] == "headphones" and device["state"] == "unplugged"


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("sound.")}
    assert en == {k for k in texts.texts("es") if k.startswith("sound.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = sound.look(), sample.look()
    assert set(real) - {"tool"} == set(made_up)
    for d in real["devices"] + made_up["devices"]:
        assert set(d) == set(made_up["devices"][0])
    for p in real["programs"] + made_up["programs"]:
        assert set(p) == set(made_up["programs"][0])
    for lang in texts.LANGUAGES:
        json.dumps(sound.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = sound.look()
    for lang in texts.LANGUAGES:
        sound.show(sound.tell(data, lang), lang, True)
    assert capsys.readouterr().out


@pytest.mark.skipif(not WINDOWS, reason="the sound service of Windows")
def test_asks_windows_many_times_without_leaking():
    for _ in range(50):
        data = _audio.look()
    assert data["read"] and data["devices"]
