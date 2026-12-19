"""Tests of "USB and devices"."""
import json

import pytest

from pcscopio import _devices, texts, usb
from pcscopio._devices import WINDOWS
from tools.sample import usb as sample


def device(id, cls="", parent="", container="", present=True, **known):
    d = {"id": id, "cls": cls, "parent": parent, "container": container, "present": present, "problem": None,
         "service": "", "name": "", "told": "", "desc": "", "hardware": [], "first": None, "arrival": None,
         "removal": None, "status": 0, "maker": "", "category": None}
    d.update(known)
    return d


def group(found, boxes=None):
    by_id, children = _devices.family(found)
    return [usb._group([d], children, boxes or {}, {}) for d in found if usb._is_usb(d)]


def test_tells_devices_from_their_parts():
    found = [device("USB\\VID_0951&PID_1666\\AB12", "USB", "USB\\ROOT_HUB30\\1", "c1", told="DataTraveler 3.0"),
             device("USBSTOR\\Disk&Ven_Kingston\\AB12&0", "DiskDrive", "USB\\VID_0951&PID_1666\\AB12", "c1",
                    name="Kingston DataTraveler 3.0 USB Device"),
             device("USB\\VID_046D&PID_C52B\\1", "USB", "USB\\ROOT_HUB30\\1", "c2"),
             device("HID\\VID_046D&PID_C52B&MI_00\\1", "Keyboard", "USB\\VID_046D&PID_C52B\\1", "c2"),
             device("HID\\VID_046D&PID_C52B&MI_01\\1", "Mouse", "USB\\VID_046D&PID_C52B\\1", "c2"),
             device("USB\\ROOT_HUB30\\1", "USB")]
    stick, receiver = group(found)
    assert stick["kinds"] == ["storage"] and stick["name"] == "Kingston DataTraveler 3.0"
    assert stick["maker"] == "Kingston Technology"
    assert receiver["kinds"] == ["keyboard_mouse"] and receiver["maker"] == "Logitech"


def test_a_phone_without_its_files_is_only_charging():
    found = [device("USB\\VID_2D95&PID_6001\\SERIAL1", "AndroidUsbDeviceClass", container="c3", told="V2529")]
    phone = group(found)[0]
    told = usb._tell(phone, "en", texts.t("en", "usb.months").split())
    assert phone["kinds"] == ["phone"] and not phone["files"] and "only charging" in told["what"]


def test_bluetooth_devices_are_not_plugged_in_by_usb():
    found = [device("USB\\VID_0489&PID_E0CD\\1", "USB", container=_devices.HERE),
             device("USB\\VID_0489&PID_E0CD&MI_00\\2", "Bluetooth", "USB\\VID_0489&PID_E0CD\\1", _devices.HERE),
             device("BTHENUM\\Dev_A4056E7A957A\\3", "Bluetooth", "USB\\VID_0489&PID_E0CD&MI_00\\2", "c4"),
             device("HID\\X\\4", "Mouse", "BTHENUM\\Dev_A4056E7A957A\\3", "c4")]
    adapter = group(found)[0]
    assert adapter["kinds"] == ["bluetooth"] and adapter["inside"]


@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_the_sample_tells_something(lang):
    told = usb.tell(sample.look(), lang)
    assert len(told["now"]) == 3 and len(told["before"]) == 3 and told["notes"]
    json.dumps(told)


def test_the_sample_has_the_shape_of_the_real_thing():
    data, real = sample.look(), usb.look()
    assert set(data) == set(real)
    for x in data["now"] + data["before"] + real["now"] + real["before"] + real["inside"]:
        assert set(x) == set(usb._thing())


def test_both_languages_have_the_same_keys():
    en, es = ({k for k in texts.texts(lang) if k.startswith("usb.")} for lang in ("en", "es"))
    assert en == es
    for kind in usb.KINDS:
        assert texts.t("es", "usb.kind." + kind) and texts.t("en", "usb.also." + kind)


@pytest.mark.skipif(WINDOWS, reason="Windows doesn't allow \":\" in names, as /sys has")
def test_reads_linux_usb(tmp_path):
    stick = tmp_path / "1-2"
    (stick / "1-2:1.0").mkdir(parents=True)
    for name, value in {"idVendor": "0781", "idProduct": "5583", "product": "Ultra Fit", "bDeviceClass": "00",
                        "removable": "removable"}.items():
        (stick / name).write_text(value + "\n")
    (stick / "1-2:1.0" / "bInterfaceClass").write_text("08\n")
    camera = tmp_path / "1-5"
    (camera / "1-5:1.0").mkdir(parents=True)
    for name, value in {"idVendor": "04f2", "product": "Integrated Camera", "removable": "fixed"}.items():
        (camera / name).write_text(value + "\n")
    (camera / "1-5:1.0" / "bInterfaceClass").write_text("0e\n")
    (tmp_path / "usb1").mkdir()
    data = usb._linux(str(tmp_path))
    assert [x["name"] for x in data["now"]] == ["Ultra Fit"] and data["now"][0]["kinds"] == ["storage"]
    assert data["now"][0]["maker"] == "SanDisk" and data["inside"][0]["kinds"] == ["camera"]
    assert not data["history"]


def test_reads_this_computer_without_failing(capsys):
    data = usb.look()
    for lang in texts.LANGUAGES:
        usb.show(usb.tell(data, lang), lang, True)
    assert capsys.readouterr().out
