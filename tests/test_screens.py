"""Tests of "Screens" (its module is pcscopio.displays: pcscopio.screens is the list of screens)."""
import copy
import json

import pytest

from pcscopio import displays, texts
from pcscopio.monitor import WINDOWS
from tools.sample import screens as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return displays.tell(data, lang)


def test_the_sample_finds_a_blurry_and_slow_monitor():
    result = told()
    assert result["headline"] == "It isn't at its sharpest resolution"
    titles = [f["title"] for f in result["monitors"][1]["findings"]]
    assert titles[:2] == ["It isn't at its sharpest resolution", "It can show 144 Hz, but runs at 60 Hz"]
    assert "It can show HDR, and it is off" in titles
    assert result["monitors"][0]["level"] == "ok" and result["monitors"][0]["name"] == "Built-in screen"


def test_all_at_its_best():
    def best(data):
        data["monitors"][1].update(size=[2560, 1440], refresh=164.96, fastest=165, hdr="on")
    result = told(best)
    assert result["headline"] == "Your screens are set up at their best"
    assert result["monitors"][1]["findings"][0]["title"] == "It is at its sharpest and its fastest"


def test_a_cable_that_holds_the_monitor_back():
    def cable(data):
        data["monitors"][1].update(size=[2560, 1440], fastest=60, fastest_native=60)
    titles = [f["title"] for f in told(cable)["monitors"][1]["findings"]]
    assert "The monitor says it can reach 165 Hz, but it runs at 60 Hz" in titles


def test_59_94_is_60():
    result = told(lambda d: d["monitors"].pop(1) and d["monitors"][0].update(refresh=59.94))
    assert result["level"] == "ok"


def test_reads_an_edid():
    data = bytearray(128)
    data[:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    data[54:72] = bytes([0x02, 0x3a, 0x80, 0x18, 0x71, 0x38, 0x2d, 0x40]) + bytes(10)  # 1920 x 1080
    data[72:90] = bytes([0, 0, 0, 0xFC, 0]) + b"LG ULTRAGEAR\n"
    data[90:108] = bytes([0, 0, 0, 0xFD, 0, 48, 144, 30, 160]) + bytes(9)
    assert displays.edid(bytes(data)) == {"name": "LG ULTRAGEAR", "native": [1920, 1080], "promised": 144}
    assert displays.edid(b"rubbish")["native"] is None


def test_reads_xrandr():
    text = ("Screen 0: minimum 320 x 200, current 4480 x 1440, maximum 16384 x 16384\n"
            "eDP-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 344mm x 194mm\n"
            "   1920x1080     60.02*+  59.93    48.02  \n   1680x1050     59.95  \n"
            "HDMI-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 597mm x 336mm\n"
            "   2560x1440     59.95 +  143.97  \n   1920x1080    60.00*   144.00    50.00  \n   1920x1080i    60.00  \n"
            "DP-1 disconnected (normal left inverted right x axis y axis)\n")
    laptop, monitor = displays.parse_xrandr(text)
    assert laptop["builtin"] and laptop["primary"] and laptop["refresh"] == 60.02 and laptop["native"] == [1920, 1080]
    assert monitor["native"] == [2560, 1440] and monitor["fastest"] == 144 and monitor["refresh"] == 60
    assert set(monitor) == set(displays._monitor())


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("screens.")}
    assert en == {k for k in texts.texts("es") if k.startswith("screens.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = displays.look(), sample.look()
    assert set(real) == set(made_up)
    for m in real["monitors"] + made_up["monitors"]:
        assert set(m) == set(displays._monitor())
    for lang in texts.LANGUAGES:
        json.dumps(displays.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = displays.look()
    for lang in texts.LANGUAGES:
        displays.show(displays.tell(data, lang), lang, True)
    assert capsys.readouterr().out


@pytest.mark.skipif(not WINDOWS, reason="Windows answers through these calls")
def test_sees_the_screen_in_use_on_windows():
    monitors = displays.look()["monitors"]
    assert monitors and all(m["size"] and m["refresh"] for m in monitors)
