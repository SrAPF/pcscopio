"""Tests of "Devices with problems"."""
import json

from pcscopio import problems, texts
from tools.sample import problems as sample


def test_every_code_is_explained_in_both_languages():
    for code, text in problems.codes().items():
        assert code.isdigit() and all(len(text[lang]) == 2 and all(text[lang]) for lang in texts.LANGUAGES)


def test_puts_broken_devices_first_and_switched_off_apart():
    told = problems.tell(sample.look(), "en")
    assert told["headline"] == "2 devices have a problem"
    assert [d["level"] for d in told["devices"]] == ["critical", "critical", "unknown"]
    assert told["devices"][2]["title"] == "It is switched off"


def test_explains_codes_it_does_not_know():
    data = {"system": "windows", "firmware": [], "log": None, "devices": [
        {"id": "ROOT\\X\\0", "name": "", "code": 99, "cls": "", "hardware": "ROOT\\X", "bus": ""}]}
    told = problems.tell(data, "es")
    d = told["devices"][0]
    assert d["name"] == "Un aparato sin nombre" and "99" in d["technical"][-1][1] and "programa" in d["advice"]


def test_nothing_wrong():
    for system in ("windows", "linux"):
        told = problems.tell({"system": system, "devices": [], "firmware": [], "log": "read"}, "en")
        assert told["level"] == "ok" and told["headline"]


def test_reads_linux(tmp_path):
    pci = tmp_path / "pci"
    for name, kind, driver in (("bridge", "0x060000", False), ("wifi", "0x028000", False),
                               ("screen", "0x030000", True)):
        folder = pci / name
        folder.mkdir(parents=True)
        (folder / "class").write_text(kind + "\n")
        (folder / "vendor").write_text("0x14c3\n")
        (folder / "device").write_text("0x7961\n")
        if driver:
            (folder / "driver").mkdir()
    log = tmp_path / "kmsg"
    log.write_text("3,1,2,-;iwlwifi: Direct firmware load for iwlwifi-1.ucode failed with error -2\n")
    data = problems._linux(str(pci), str(tmp_path / "usb"), str(log))
    assert [d["id"] for d in data["devices"]] == ["wifi"]
    assert data["firmware"] and data["log"] == "read"
    assert problems._linux(str(pci), str(tmp_path / "usb"), str(tmp_path / "none"))["log"] == "missing"


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), problems.look()
    assert set(data) == set(real)
    for d in data["devices"] + real["devices"]:
        assert set(d) == set(sample.look()["devices"][0])
    json.dumps(problems.tell(data, "es"))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("problems.")}
    assert en == {k for k in texts.texts("es") if k.startswith("problems.")}


def test_reads_this_computer_without_failing(capsys):
    data = problems.look()
    for lang in texts.LANGUAGES:
        problems.show(problems.tell(data, lang), lang, True)
    assert capsys.readouterr().out
