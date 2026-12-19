"""Tests of "Drivers"."""
import datetime
import json

import pytest

from pcscopio import drivers, texts
from tools.sample import drivers as sample

TODAY = datetime.date(2026, 12, 19)


def _titles(told):
    return [f["title"] for f in told["findings"]]


def test_finds_basic_graphics_old_and_unsigned_drivers():
    told = drivers.tell(sample.look(), "en", TODAY)
    titles = _titles(told)
    assert "Microsoft Basic Display Adapter: no proper graphics driver" in titles
    assert "Realtek PCIe GbE Family Controller: its driver is 7 years old" in titles
    assert "Intel(R) Power Engine Plug-in: its driver is 8 years old" in titles
    assert "PrivateLink Virtual Adapter: its driver isn't signed" in titles
    assert len(titles) == 4 and told["level"] == "warning"
    assert told["findings"][0]["link"] == "graphics"


def test_never_counts_windows_own_drivers_as_old():
    data = {"system": "windows", "kernel": None, "drivers": [
        {"id": "PCI\\VEN_1022&DEV_7901\\4", "name": "Standard SATA AHCI Controller", "cls": "HDC",
         "version": "10.0.26100.1", "date": "2006-06-21", "provider": "Microsoft", "signed": True,
         "inf": "mshdc.inf", "module": "", "taint": ""},
        {"id": "ROOT\\BASICDISPLAY\\0000", "name": "Microsoft Basic Display Driver", "cls": "SYSTEM",
         "version": "10.0.26100.1", "date": "2006-06-21", "provider": "Microsoft", "signed": True,
         "inf": "basicdisplay.inf", "module": "", "taint": ""},
        {"id": "ROOT\\VPN\\0000", "name": "Old VPN adapter", "cls": "NET", "version": "1.0", "date": "2012-01-01",
         "provider": "Someone", "signed": True, "inf": "oem3.inf", "module": "", "taint": ""}]}
    told = drivers.tell(data, "es", TODAY)
    assert told["findings"] == [] and told["level"] == "ok"
    assert [x["name"] for g in told["groups"] for x in g["items"]] == ["Standard SATA AHCI Controller"]
    assert told["groups"][0]["name"] == "Controladoras de discos"


def test_says_when_it_could_not_read():
    told = drivers.tell({"system": "windows", "drivers": None, "kernel": None}, "en", TODAY)
    assert told["level"] == "unknown" and told["headline"] == "I couldn't read the list of drivers"


def test_reads_linux(tmp_path):
    pci, modules = tmp_path / "pci", tmp_path / "module"
    (modules / "nvidia").mkdir(parents=True)
    (modules / "nvidia" / "taint").write_text("POE\n")
    (tmp_path / "drivers" / "nvidia").mkdir(parents=True)
    try:
        (tmp_path / "drivers" / "nvidia" / "module").symlink_to(modules / "nvidia")
    except OSError:
        pytest.skip("this system doesn't let me make links")
    for name, kind, driver in (("bridge", "0x060400", None), ("gpu", "0x030000", "nvidia"),
                               ("wifi", "0x028000", None)):
        folder = pci / name
        folder.mkdir(parents=True)
        (folder / "class").write_text(kind + "\n")
        (folder / "vendor").write_text("0x10de\n")
        (folder / "device").write_text("0x1c8d\n")
        if driver:
            (folder / "driver").symlink_to(tmp_path / "drivers" / driver)
    version = tmp_path / "version"
    version.write_text("Linux version 6.1.0-9-amd64 (gcc 12.2.0) #1 SMP PREEMPT_DYNAMIC Debian 6.1.27-1 "
                       "(2023-05-08) Mon Aug  7 09:12:44 UTC 2023\n")
    data = drivers._linux(str(pci), str(tmp_path / "usb"), str(modules), str(version))
    found = {d["id"]: d for d in data["drivers"]}
    assert set(found) == {"gpu", "wifi"}
    assert found["gpu"]["module"] == "nvidia" and found["gpu"]["taint"] == "POE"
    assert data["kernel"]["built"] == "2023-08-07"
    told = drivers.tell(data, "en", TODAY)
    titles = _titles(told)
    assert "nvidia is a closed driver from outside the kernel" in titles
    assert any(x.endswith("has no driver") for x in titles)
    assert "The kernel was built 40 months ago" in titles
    assert told["kernel"] == f"Kernel {data['kernel']['release']}, built on 7 Aug 2023."


def test_kernel_date_it_cannot_read(tmp_path):
    version = tmp_path / "version"
    version.write_text("Linux version 6.8.0 (builder) #1 SMP something else\n")
    assert drivers._kernel(str(version))["built"] == ""
    assert drivers._kernel(str(tmp_path / "missing"))["built"] == ""


def test_every_class_has_a_plain_name():
    for lang in texts.LANGUAGES:
        for cls in drivers.IMPORTANT + ("WHATEVER", ""):
            assert drivers._plain_class(cls, lang)


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), drivers.look()
    assert set(data) == set(real)
    for d in data["drivers"] + (real["drivers"] or []):
        assert set(d) == set(sample.look()["drivers"][0])
    json.dumps(drivers.tell(data, "es"))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("drivers.")}
    assert en == {k for k in texts.texts("es") if k.startswith("drivers.")}


def test_reads_this_computer_without_failing(capsys):
    data = drivers.look()
    for lang in texts.LANGUAGES:
        drivers.show(drivers.tell(data, lang), lang, True)
    assert capsys.readouterr().out
