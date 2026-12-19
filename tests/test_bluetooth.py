"""Tests of "Bluetooth"."""
import json
import time

import pytest

from pcscopio import bluetooth, texts
from tools.sample import bluetooth as sample


@pytest.mark.parametrize("categories, saved, expected", [
    (["Communication.Headset.Bluetooth", "Audio"], {}, "headphones"),
    (["Input.Mouse", "Input.Keyboard"], {}, "mouse"),
    ([], {"COD": 0x240404}, "headphones"),
    ([], {"COD": 0x508}, "gamepad"),
    ([], {"COD": 0x5A020C}, "phone"),
    ([], {"LEAppearance": 962}, "mouse"),
    ([], {"LEAppearance": 961}, "keyboard"),
    ([], {"LEAppearance": 0x0941}, "headphones"),
    (["Unknown"], {}, "other"),
])
def test_knows_what_each_device_is(categories, saved, expected):
    assert bluetooth._kind(categories, saved) == expected


def test_says_which_ones_are_not_used_in_months():
    told = bluetooth.tell(sample.look(), "en")
    assert told["headline"] == "WH-1000XM4 is connected by Bluetooth"
    assert [d["old"] for d in told["devices"]] == [False, False, True, True]
    assert told["devices"][0]["connected"] and any("Remove device" in n for n in told["notes"])


def test_never_calls_old_what_it_never_saw():
    data = {"system": "linux", "radio": "on", "adapter": "hci0", "read": True,
            "devices": [bluetooth._device(id="aa:bb", name="Speaker", kind="speaker", connected=False)]}
    told = bluetooth.tell(data, "es")
    assert not told["devices"][0]["old"] and told["headline"].startswith("Ahora no")


def test_shows_the_battery_of_devices_that_tell_it():
    told = bluetooth.tell(sample.look(), "en")
    assert told["devices"][0]["battery_text"] == "Battery: 64%" and not told["devices"][0]["battery_low"]
    assert [d["battery"] for d in told["devices"][1:]] == [None, None, None]
    data = {"system": "windows", "radio": "on", "adapter": "", "read": True,
            "devices": [bluetooth._device(id="aa", name="Mouse", kind="mouse", connected=True, battery=12)]}
    told = bluetooth.tell(data, "es")
    assert told["devices"][0]["battery_low"] and "12 %" in told["devices"][0]["battery_text"]
    assert texts.t("es", "bluetooth.battery_note") in told["notes"]


@pytest.mark.parametrize("radio", ["none", "off", "problem"])
def test_says_when_bluetooth_is_not_working(radio):
    data = {"system": "windows", "radio": radio, "adapter": "", "read": True, "devices": []}
    for lang in texts.LANGUAGES:
        assert bluetooth.tell(data, lang)["headline"] == texts.t(lang, "bluetooth.headline_" + radio)


def test_reads_linux(tmp_path, monkeypatch):
    (tmp_path / "bluetooth" / "hci0").mkdir(parents=True)
    rfkill = tmp_path / "rfkill" / "rfkill0"
    rfkill.mkdir(parents=True)
    for name, value in {"type": "bluetooth", "soft": "1", "hard": "0"}.items():
        (rfkill / name).write_text(value + "\n")
    monkeypatch.setattr(bluetooth, "_bluez", lambda: {
        "/org/bluez/hci0/dev_1": {"org.bluez.Device1": {"Address": "AA:BB:CC:DD:EE:FF", "Alias": "Buds", "Paired": True,
                                                        "Connected": False, "Icon": "audio-headset"}},
        "/org/bluez/hci0/dev_3": {"org.bluez.Device1": {"Address": "AA:BB:CC:00:11:22", "Alias": "Pad", "Paired": True,
                                                        "Connected": True, "Icon": "input-gaming"},
                                  "org.bluez.Battery1": {"Percentage": 40}},
        "/org/bluez/hci0/dev_2": {"org.bluez.Device1": {"Address": "11:22:33:44:55:66", "Paired": False}}})
    data = bluetooth._linux(str(tmp_path))
    assert data["radio"] == "off" and [d["name"] for d in data["devices"]] == ["Buds", "Pad"]
    assert data["devices"][0]["kind"] == "headphones" and [d["battery"] for d in data["devices"]] == [None, 40]


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), bluetooth.look()
    assert set(data) == set(real)
    for d in data["devices"] + real["devices"]:
        assert set(d) == set(bluetooth._device())
    for lang in texts.LANGUAGES:
        json.dumps(bluetooth.tell(data, lang))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("bluetooth.")}
    assert en == {k for k in texts.texts("es") if k.startswith("bluetooth.")}


def test_reads_this_computer_without_failing(capsys):
    data = bluetooth.look()
    assert all(d["last"] is None or d["last"] <= time.time() + 60 for d in data["devices"])
    for lang in texts.LANGUAGES:
        bluetooth.show(bluetooth.tell(data, lang), lang, True)
    assert capsys.readouterr().out
