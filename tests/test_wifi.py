"""Tests of "How good is your Wi-Fi?"."""
import pytest

from pcscopio import texts, wifi
from tools.sample import wifi as sample


def placed(**known):
    n = wifi.network(**known)
    n.update(wifi._place(n))
    return n


@pytest.mark.parametrize("frequency, band, channel", [(2412, "2.4", 1), (2484, "2.4", 14), (5180, "5", 36),
                                                       (5955, "6", 1)])
def test_band_and_channel(frequency, band, channel):
    n = placed(frequency=frequency)
    assert (n["band"], n["channel"]) == (band, channel)


def test_channels_1_6_11_dont_overlap_but_neighbours_do():
    one, five, six = placed(frequency=2412), placed(frequency=2432), placed(frequency=2437)
    assert not wifi.overlaps(one, six) and wifi.overlaps(one, five) and wifi.overlaps(five, six)
    wide = placed(frequency=5180, width=80, center=5210)
    assert wifi.overlaps(wide, placed(frequency=5240)) and not wifi.overlaps(wide, placed(frequency=5260))


def test_reads_the_channel_width_from_the_beacon():
    ht = bytes([61, 22, 1, 0x05]) + bytes(20)
    vht = bytes([192, 5, 1, 42, 0, 0, 0])
    assert wifi._width(ht)["width"] == 40 and wifi._width(ht)["offset"] == 1
    assert wifi._width(vht) == {"width": 80, "offset": 0, "center": 5210}


def test_the_sample_suggests_a_quieter_channel_and_5_ghz():
    told = wifi.tell(sample.look(), "en")
    ids = [a["id"] for a in told["advice"]]
    assert ids[0] == "move" and "five" in ids and told["level"] == "warning"
    assert "channel 11" in told["advice"][0]["detail"] or "channel 1 " in told["advice"][0]["detail"]
    assert any(n["shares"] for n in told["networks"]) and any(n["mine"] for n in told["networks"])


@pytest.mark.parametrize("security, level", [("wep", "critical"), ("open", "warning"), ("wpa3", "ok")])
def test_judges_the_protection(security, level):
    data = sample.look()
    data["networks"] = []
    data["connection"].update(security=security, signal=-50)
    assert wifi.tell(data, "es")["level"] == level


def test_cable_and_location_are_explained():
    data = dict(sample.look(), connection=None, networks=[], cable=True, denied=True)
    told = wifi.tell(data, "en")
    assert "cable" in told["headline"] and any("Location" in n for n in told["notes"])


def test_linux_nmcli_security():
    assert wifi._linux_security("WPA1 WPA2") == "wpa2" and wifi._linux_security("") == "open"


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("wifi.")}
    assert en == {k for k in texts.texts("es") if k.startswith("wifi.")}


def test_the_sample_has_the_shape_of_the_real_one():
    real = wifi.look()
    assert set(sample.look()) == set(real)
    wifi.tell(real, "en")
