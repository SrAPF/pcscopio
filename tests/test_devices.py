"""Tests of "Who is on my Wi-Fi?"."""
import socket
import struct

from pcscopio import devices, texts
from tools.sample import devices as sample


def test_private_addresses_and_makers():
    makers = devices._makers()
    assert len(makers) > 30000
    assert devices.maker("B8:27:EB:00:11:22", makers) == "Raspberry Pi Foundation"
    assert devices.random_mac("DA:80:83:06:C5:37") and devices.maker("DA:80:83:06:C5:37", makers) is None
    assert not devices.random_mac("D8:80:83:06:E5:17")


def test_reads_a_netbios_answer():
    names = b"WORKGROUP".ljust(15) + b"\x00" + b"\x84\x00" + b"KITCHEN-PC".ljust(15) + b"\x00" + b"\x04\x00"
    answer = (b"\x00\x00\x84\x00\x00\x00\x00\x01\x00\x00\x00\x00" + b"\x20" + b"CK" + b"A" * 30 + b"\x00"
              + struct.pack(">HHIH", 0x21, 1, 0, len(names) + 7) + b"\x02" + names + bytes(6))
    assert devices.netbios_name(answer) == "KITCHEN-PC"
    assert devices.netbios_name(b"rubbish") is None


def test_reads_a_reverse_dns_answer():
    question = devices._ptr_question("192.168.1.40")
    answer = bytearray(question)
    answer[2:4], answer[6:8] = b"\x84\x00", b"\x00\x01"
    target = b"\x0braspberrypi\x03lan\x00"
    answer += b"\xc0\x0c" + struct.pack(">HHIH", 12, 1, 60, len(target)) + target
    ip, name = devices.ptr_answer(bytes(answer))
    assert ip == "192.168.1.40" and devices.clean_name(name, ip) == "raspberrypi"
    assert devices.clean_name("192-168-1-40.home", "192.168.1.40") is None


def test_refuses_big_or_public_networks(monkeypatch):
    sent = []
    monkeypatch.setattr(devices, "_knock", lambda hosts: sent.append(hosts) or {})
    for prefix, ip, reason in ((16, "10.0.0.5", "too_big"), (24, "81.20.3.4", "not_private"),
                               (10, "100.64.1.2", "not_private")):
        monkeypatch.setattr(devices._homenet, "active", lambda: {"name": "x", "ip": ip, "prefix": prefix, "mac": "",
                                                                  "gateway": ip, "wifi": True, "guid": ""})
        assert devices.look()["refused"] == reason
    assert not sent


def test_only_knocks_inside_its_own_network(monkeypatch):
    sent = []
    monkeypatch.setattr(devices, "_knock", lambda hosts: sent.extend(hosts) or {})
    monkeypatch.setattr(devices, "_neighbours", lambda: [("192.168.1.9", "B8:27:EB:00:11:22"),
                                                         ("10.0.0.1", "B8:27:EB:00:11:23")])
    monkeypatch.setattr(devices, "_ask_names", lambda found, router: {})
    monkeypatch.setattr(devices._homenet, "active", lambda: {"name": "x", "ip": "192.168.1.23", "prefix": 24,
                                                              "mac": "D8:80:83:06:E5:17", "gateway": "192.168.1.1",
                                                              "wifi": True, "guid": ""})
    data = devices.look()
    assert len(sent) == 253 and "192.168.1.23" not in sent and all(h.startswith("192.168.1.") for h in sent)
    assert [d["ip"] for d in data["devices"]] == ["192.168.1.9", "192.168.1.23"]
    assert data["devices"][1]["self"] and data["devices"][1]["name"] == socket.gethostname()


def test_the_sample_in_words():
    told = devices.tell(sample.look(), "es")
    assert told["devices"][0]["title"] == "Tu router" and "7" in told["headline"]
    assert sum(c["unknown"] for c in told["devices"]) == 1
    assert any("privada" in n for n in told["notes"])


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("devices.")}
    assert en == {k for k in texts.texts("es") if k.startswith("devices.")}
