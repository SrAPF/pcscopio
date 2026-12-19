"""Tests of "Why does it type the wrong characters?"."""
import copy
import json
import os

import pytest

from pcscopio import keyboard, texts
from tools.sample import keyboard as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return keyboard.tell(data, lang)


def test_the_sample_finds_the_second_layout_in_use():
    result = told()
    assert result["headline"] == "You have 2 keyboard layouts, and now you are typing with US"
    assert result["level"] == "warning" and [x["now"] for x in result["layouts"]] == [False, True]
    assert "Left Alt+Shift" in result["checks"][0]["detail"]
    assert result["shortcuts"][:2] == ["Windows+Space: always works, and shows the list to choose from",
                                       "Left Alt+Shift: switches to the next language"]


@pytest.mark.parametrize("change, headline, level", [
    (lambda d: d.update(filter=True), "Filter Keys is on", "critical"),
    (lambda d: d.update(caps=True, layouts=d["layouts"][:1]), "Caps Lock is on", "warning"),
    (lambda d: d.update(sticky=True, layouts=d["layouts"][:1]), "Sticky Keys is on", "warning"),
    (lambda d: d.update(layouts=d["layouts"][:1], current="040a0c0a"), "Your keyboard is set up as Spanish", "unknown"),
    (lambda d: d.update(layouts=[]), "I can't tell why the keyboard types the wrong characters", "unknown"),
])
def test_finds_the_most_likely_cause(change, headline, level):
    result = told(change)
    assert result["headline"] == headline and result["level"] == level


def test_shortcuts_follow_the_registry():
    result = told(lambda d: d["switch"].update(language="2"))
    assert "Ctrl+Shift: switches to the next language" in result["shortcuts"]
    assert told(lambda d: d["switch"].update(language="3"))["shortcuts"] == [
        "Windows+Space: always works, and shows the list to choose from"]
    two_of_one = told(lambda d: d["layouts"][1].update(language=d["layouts"][0]["language"]))
    assert "Ctrl+Shift: switches to the next layout of the same language" in two_of_one["shortcuts"]


def test_the_same_layout_in_two_languages_is_told_apart():
    result = told(lambda d: d["layouts"][0].update(name="US"))
    assert "US (Spanish (Spain, International Sort)), US (English (United States))" in result["checks"][0]["detail"]


@pytest.mark.skipif(os.name != "nt", reason="Windows' layout handles")
def test_layout_handles_to_registry_names():
    assert keyboard._klid(0x040A0C0A) == "0000040a"
    assert keyboard._klid(0x04090409) == "00000409"
    assert keyboard._klid(0xE0010411) == "e0010411"
    assert keyboard._klid(0xF0020409).startswith("0")  # US International: found by its Layout Id


def test_reads_the_linux_system_files(tmp_path):
    (tmp_path / "default").mkdir()
    (tmp_path / "default" / "keyboard").write_text('XKBMODEL="pc105"\nXKBLAYOUT="es,us"\nXKBVARIANT=",intl"\n'
                                                   'XKBOPTIONS="grp:alt_shift_toggle,terminate:ctrl_alt_bksp"\n')
    found = keyboard._system(str(tmp_path))
    assert [x["id"] for x in found["layouts"]] == ["es", "us(intl)"]
    assert found["options"] == ["grp:alt_shift_toggle", "terminate:ctrl_alt_bksp"]
    data = dict(keyboard._empty(), system="linux", **found)
    result = keyboard.tell(data, "en")
    assert result["shortcuts"] == ["Alt+Shift: switches to the next layout"]
    assert result["headline"].startswith("You have 2 keyboard layouts")


def test_reads_xorg_and_kde_files(tmp_path):
    (tmp_path / "X11" / "xorg.conf.d").mkdir(parents=True)
    (tmp_path / "X11" / "xorg.conf.d" / "00-keyboard.conf").write_text(
        'Section "InputClass"\n  Option "XkbLayout" "de"\n  Option "XkbOptions" "grp:win_space_toggle"\nEndSection\n')
    assert keyboard._system(str(tmp_path))["layouts"][0]["code"] == "de"
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "kxkbrc").write_text("[Layout]\nLayoutList=fr,gb\nOptions=grp:caps_toggle\nUse=true\n")
    (tmp_path / ".config" / "kaccessrc").write_text("[Keyboard]\nStickyKeys=true\n")
    kde = keyboard._kde(str(tmp_path))
    assert [x["code"] for x in kde["layouts"]] == ["fr", "gb"] and kde["sticky"] is True and kde["filter"] is False


def test_reads_the_lock_lights(tmp_path):
    for name, value in (("input3-capslock", "1"), ("input3-numlock", "0"), ("input9-capslock", "0")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "brightness").write_text(value + "\n")
    assert keyboard._led(str(tmp_path), "capslock") is True
    assert keyboard._led(str(tmp_path), "numlock") is False
    assert keyboard._led(str(tmp_path / "none"), "numlock") is None


def test_gnome_settings(monkeypatch):
    answers = {"org.gnome.desktop.input-sources": "org.gnome.desktop.input-sources sources [('xkb', 'es'), "
               "('xkb', 'us+intl')]\norg.gnome.desktop.input-sources mru-sources [('xkb', 'us+intl')]\n"
               "org.gnome.desktop.input-sources xkb-options ['grp:alt_shift_toggle']\n",
               "org.gnome.desktop.a11y.keyboard": "org.gnome.desktop.a11y.keyboard stickykeys-enable false\n"
               "org.gnome.desktop.a11y.keyboard slowkeys-enable true\n"
               "org.gnome.desktop.a11y.keyboard bouncekeys-enable false\n"}
    monkeypatch.setattr(keyboard.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(keyboard, "_run", lambda command: answers[command[-1]])
    found = keyboard._gnome()
    assert found["current"] == "us+intl" and found["filter"] is True and found["sticky"] is False
    data = dict(keyboard._empty(), system="linux", **found)
    result = keyboard.tell(data, "en")
    assert result["headline"] == "Slow keys or bounce keys is on"
    assert result["shortcuts"][0].startswith("Super+Space")


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("keyboard.")}
    assert en == {k for k in texts.texts("es") if k.startswith("keyboard.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = keyboard.look(), sample.look()
    assert set(real) == set(made_up)
    for x in real["layouts"] + made_up["layouts"]:
        assert set(x) == set(made_up["layouts"][0])
    for lang in texts.LANGUAGES:
        json.dumps(keyboard.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = keyboard.look()
    for lang in texts.LANGUAGES:
        keyboard.show(keyboard.tell(data, lang), lang, True)
    assert capsys.readouterr().out
