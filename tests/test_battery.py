"""Tests of "Battery" and of the device batteries it shares with "Bluetooth"."""
import json
import sys

from pcscopio import _batteries, battery, texts
from tools.sample import battery as sample


def test_says_how_long_it_lasts_and_what_drains_it():
    told = battery.tell(sample.look(), "en")
    assert told["headline"] == "About 3 h 20 min of battery left (64%)"
    assert told["wear"]["text"] == "The battery holds 82% of what it held when new."
    facts = dict(told["facts"])
    assert facts["Using now"] == "8.6 W" and facts["At this drain it would last"] == "3 h 25 min"
    titles = [c["title"] for c in told["checks"]]
    assert titles[:2] == ["Firefox", "Spotify"] and any("dedicated graphics card is on" in x for x in titles)
    assert told["devices"][0]["low"] and told["level"] == "warning"  # the mouse is at 15%


def test_never_invents_a_drain_the_battery_does_not_tell():
    data = sample.look()
    data["battery"].update(rate=None, now=None, left=None)
    told = battery.tell(data, "es")
    assert told["headline"] == "Funcionando con batería: 64 %"
    assert not any(label == "Gasta ahora" for label, _ in told["facts"])
    assert texts.t("es", "battery.no_rate") in told["notes"]


def test_plugged_in_without_charging_is_explained():
    data = sample.look()
    data["battery"].update(plugged=True, charging=False, percent=80, left=None, rate=0)
    told = battery.tell(data, "en")
    assert told["headline"] == "Plugged in at 80%, but not charging right now"
    assert texts.t("en", "battery.held") in told["notes"]


def test_a_desktop_says_so_and_still_shows_devices():
    data = sample.look()
    data.update(battery=None, brightness=None, dedicated=None)
    for lang in texts.LANGUAGES:
        told = battery.tell(data, lang)
        assert told["headline"] == texts.t(lang, "battery.headline_none")
        assert not told["checks"] and len(told["devices"]) == 2 and told["wear"] is None


def test_reads_linux(tmp_path):
    bat = tmp_path / "BAT0"
    bat.mkdir()
    for name, value in {"status": "Discharging", "energy_full_design": "50000000", "energy_full": "41000000",
                        "energy_now": "20500000", "power_now": "10250000", "cycle_count": "300"}.items():
        (bat / name).write_text(value + "\n")
    # Bluetooth ones carry their address; Windows can't name a folder with ":", so there it is another real name.
    key = "wacom_battery_0" if sys.platform == "win32" else "aa:bb:cc:dd:ee:ff"
    mouse = tmp_path / ("wacom_battery_0" if sys.platform == "win32" else "hid-aa:bb:cc:dd:ee:ff-battery")
    mouse.mkdir()
    for name, value in {"scope": "Device", "capacity": "18", "model_name": "Mouse"}.items():
        (mouse / name).write_text(value + "\n")
    found = battery._linux_battery(str(tmp_path))
    assert (found["design"], found["full"], found["now"], found["rate"], found["cycles"], found["charging"]) == (
        50000, 41000, 20500, -10250, 300, False)
    objects = {"/org/bluez/hci0/dev_1": {
        "org.bluez.Device1": {"Address": "11:22:33:44:55:66", "Alias": "Buds", "Connected": True,
                              "Icon": "audio-headset"}, "org.bluez.Battery1": {"Percentage": 55}}}
    devices = _batteries.linux(str(tmp_path), objects)
    assert {d["id"]: (d["name"], d["level"], d["kind"]) for d in devices.values()} == {
        key: ("Mouse", 18, "other"), "11:22:33:44:55:66": ("Buds", 55, "headphones")}


def test_reads_a_battery_counted_in_charge(tmp_path):
    bat = tmp_path / "BAT1"
    bat.mkdir()
    for name, value in {"status": "Charging", "charge_full_design": "4000000", "charge_full": "3000000",
                        "charge_now": "1500000", "current_now": "1000000", "voltage_min_design": "11000000",
                        "voltage_now": "12000000"}.items():
        (bat / name).write_text(value + "\n")
    found = battery._linux_battery(str(tmp_path))
    assert (found["design"], found["full"], found["now"], found["rate"], found["charging"]) == (
        44000, 33000, 16500, 12000, True)


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), battery.look()
    assert set(data) == set(real) and set(data["mode"]) == set(real["mode"])
    if real["battery"]:
        assert set(real["battery"]) == set(data["battery"])
    for d in data["devices"] + real["devices"]:
        assert set(d) == set(_batteries._device())
    for lang in texts.LANGUAGES:
        json.dumps(battery.tell(data, lang))
        json.dumps(battery.tell(real, lang))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("battery.")}
    assert en == {k for k in texts.texts("es") if k.startswith("battery.")}


def test_reads_this_computer_without_failing(capsys):
    data = battery.look()
    if data["battery"] and data["battery"]["full"] and data["battery"]["design"]:
        assert data["battery"]["full"] <= data["battery"]["design"] * 1.2
    for lang in texts.LANGUAGES:
        battery.show(battery.tell(data, lang), lang, True)
    assert capsys.readouterr().out
