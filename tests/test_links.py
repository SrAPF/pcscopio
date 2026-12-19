"""Tests of "Full speed?"."""

from pcscopio import links, texts
from tools.sample import links as sample


def test_top_speed_only_when_sure():
    assert links.most_speed(["0", "1", "2", "3", "4", "6"], "Some adapter") == 1000
    assert links.most_speed(["0", "1", "2", "3", "4"], "Realtek PCIe GbE Family Controller") == 100
    assert links.most_speed(["0", "4", "9"], "Some adapter") is None  # a value makers use differently
    assert links.most_speed(None, "Realtek PCIe GbE Family Controller") == 1000
    assert links.most_speed(None, "Intel(R) Ethernet Controller I225-V 2.5G") == 2500
    assert links.most_speed(None, "Intel(R) Ethernet Connection I219-V") is None
    assert links.most_speed(None, "Realtek PCIe FE Family Controller") is None
    assert links.ethtool_top(0b101111) == 1000 and links.ethtool_top(0b1111) == 100 and links.ethtool_top(0) is None


def test_speeds_in_words():
    assert links.rate(100, "en") == "100 Mb/s" and links.rate(2500, "es") == "2,5 Gb/s"
    assert links.rate(1000, "en") == "1 Gb/s"
    assert links.capable(0b10) == "super" and links.capable(0b1010) == "super_plus"
    assert links.capable(0) == "high_or_less"
    assert links.capable(None) is None
    assert links.linux_speed("480") == "high" and links.linux_speed("10000") == "super_plus"
    assert links.linux_speed("") is None


def test_the_sample_in_words():
    told = links.tell(sample.look(), "en")
    assert told["level"] == "warning" and told["headline"].startswith("2 ")
    assert [f["id"] for f in told["findings"]] == ["ethernet", "usb2"]
    assert "Expansion Desk" in told["findings"][1]["title"]
    assert any("1 USB device" in line for line in told["fine"]) and any("5 GHz" in line for line in told["fine"])


def test_the_other_end_and_the_band():
    data = dict(sample.look(), usb=[])
    data["network"] = [links.adapter("eth0", "ethernet", True, speed=100, most=1000, full_duplex=False, partner=100),
                       links.adapter("wlan0", "wifi", True, band="2.4", rate=72, five=True),
                       links.adapter("eth1", "ethernet", True, speed=1000)]
    told = links.tell(data, "es")
    assert [f["id"] for f in told["findings"]] == ["half", "other_end", "band"]
    assert "2,4" in told["findings"][2]["title"] and told["unknown"] and not told["fine"]


def test_never_says_full_speed_without_checking():
    told = links.tell({"system": "windows", "network": [], "usb": [], "usb_read": False, "disks": [],
                       "disks_read": False}, "en")
    assert told["level"] == "unknown" and "no link" in told["headline"]


def test_linux_disks_from_made_up_files(tmp_path, monkeypatch):
    nvme = tmp_path / "nvme0"
    (nvme / "device").mkdir(parents=True)
    for name, value in (("model", "Fast SSD"), ("device/current_link_speed", "8.0 GT/s PCIe"),
                        ("device/max_link_speed", "16.0 GT/s PCIe"), ("device/current_link_width", "2"),
                        ("device/max_link_width", "4")):
        (nvme / name).write_text(value + "\n")
    monkeypatch.setattr(links, "WINDOWS", False)
    real = links.glob.glob
    monkeypatch.setattr(links.glob, "glob", lambda p: [str(nvme)] if "nvme" in p else [] if "sd" in p else real(p))
    data = {"disks": [], "disks_read": False}
    links._disks(data)
    assert data["disks"][0]["lanes"] == 2 and data["disks"][0]["most"] == 16.0
    told = links.tell({"system": "linux", "network": [], "usb": [], "usb_read": True, **data}, "en")
    assert told["findings"][0]["id"] == "nvme" and "generation 3 with 2 lanes" in told["findings"][0]["now"]


def test_linux_usb_from_made_up_files(tmp_path):
    for name, speed, version, cls in (("1-1", "480", " 3.20", "00"), ("2-1", "5000", " 3.20", "00"),
                                      ("1-2", "480", " 2.00", "09")):
        folder = tmp_path / name
        folder.mkdir()
        for file, value in (("speed", speed), ("version", version), ("bDeviceClass", cls), ("product", name),
                            ("idVendor", "abcd"), ("idProduct", "0001"), ("removable", "removable")):
            (folder / file).write_text(value + "\n")
    found = links._linux_usb(str(tmp_path))
    assert [(d["name"], d["speed"], d["capable"]) for d in found] == [("1-1", "high", "super"),
                                                                       ("2-1", "super", "super")]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("links.")}
    assert en == {k for k in texts.texts("es") if k.startswith("links.")}
