"""Tests of "Graphics"."""
import json

import pytest

from pcscopio import graphics, texts
from tools.sample import graphics as sample


def test_says_which_program_uses_the_dedicated_card():
    told = graphics.tell(sample.look(), "en")
    assert told["headline"] == "Steam is using the dedicated graphics card right now"
    dedicated, built_in = told["cards"]
    assert [p["busy"] for p in dedicated["programs"]] == [True, False]  # Discord has it open, hardly using it
    assert len(built_in["programs"]) == 3  # nearly every window has the built-in one open: only the busy ones
    assert any("Settings, System, Display, Graphics" in n for n in told["notes"])
    assert [c["preference"] for c in told["choices"]] == ["fast", "saving"]


def test_a_computer_with_one_card_gets_a_short_page():
    data = {"system": "windows", "measured": True, "tools": [], "choices": [],
            "cards": [graphics._card(id="x", name="Radeon RX 7600", vendor="AMD", programs=[])]}
    for lang in texts.LANGUAGES:
        told = graphics.tell(data, lang)
        assert told["headline"] == texts.t(lang, "graphics.headline_one", name="Radeon RX 7600")
        assert told["notes"] == [texts.t(lang, "graphics.one_card")]


def test_never_guesses_what_it_could_not_measure():
    data = sample.look()
    data["measured"] = False
    for card in data["cards"]:
        card["programs"] = None
    told = graphics.tell(data, "es")
    assert told["headline"] == texts.t("es", "graphics.headline_two")
    assert texts.t("es", "graphics.not_measured") in told["notes"]


def test_reads_the_choices_windows_keeps(monkeypatch):
    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    values = [("DirectXUserGlobalSettings", "SwapEffectUpgradeEnable=1;"),
              ("C:\\Games\\game.exe", "GpuPreference=2;"), ("C:\\Tools\\old.exe", "AppStatus=4096;"),
              ("C:\\Tools\\odd.exe", "GpuPreference=7;")]
    fake = type("winreg", (), {"HKEY_CURRENT_USER": 1, "OpenKey": staticmethod(lambda *_: Key()),
                               "QueryInfoKey": staticmethod(lambda _: (0, len(values), 0)),
                               "EnumValue": staticmethod(lambda _, i: values[i] + (1,))})
    monkeypatch.setattr(graphics, "winreg", fake, raising=False)
    found = {c["executables"][0]: c["preference"] for c in graphics._choices()}
    assert found == {"game.exe": 2, "old.exe": 0, "odd.exe": None}


def test_reads_linux(tmp_path, monkeypatch):
    monkeypatch.setattr(graphics._devices, "linux_names", lambda kind: {"8086": "Intel Corporation"})
    for card, vendor, boot, driver, status in (("card0", "0x8086", "1", "i915", "active"),
                                              ("card1", "0x10de", "0", "nvidia", "suspended")):
        device = tmp_path / card / "device"
        (device / "power").mkdir(parents=True)
        (device / "vendor").write_text(vendor + "\n")
        (device / "device").write_text("0x1234\n")
        (device / "boot_vga").write_text(boot + "\n")
        (device / "power" / "runtime_status").write_text(status + "\n")
        (tmp_path / driver).mkdir()
        try:
            (device / "driver").symlink_to(tmp_path / driver)
        except OSError:
            pytest.skip("this system doesn't let me make links")
    (tmp_path / "card0-eDP-1").mkdir()
    cards = graphics._linux_cards(str(tmp_path))
    assert [(c["vendor"], c["role"], c["module"], c["awake"]) for c in cards] == [
        ("Intel", "integrated", "i915", True), ("NVIDIA", "dedicated", "nvidia", False)]
    data = {"system": "linux", "measured": False, "tools": [], "choices": [], "cards": cards}
    told = graphics.tell(data, "en")
    assert told["two"] and told["cards"][1]["state"] == texts.t("en", "graphics.asleep")
    assert any("DRI_PRIME=1" in n for n in told["notes"]) and any("vgaswitcheroo" in n for n in told["notes"])


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), graphics.look()
    assert set(data) == set(real)
    for card in data["cards"] + real["cards"]:
        assert set(card) == set(graphics._card())
    for choice in data["choices"] + real["choices"]:
        assert set(choice) == {"entry", "description", "executables", "path", "preference"}
    for lang in texts.LANGUAGES:
        json.dumps(graphics.tell(data, lang))
        json.dumps(graphics.tell(real, lang))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("graphics.")}
    assert en == {k for k in texts.texts("es") if k.startswith("graphics.")}


def test_reads_this_computer_without_failing(capsys):
    data = graphics.look()
    for lang in texts.LANGUAGES:
        graphics.show(graphics.tell(data, lang), lang, True)
    assert capsys.readouterr().out
