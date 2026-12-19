"""Tests of "About this computer"."""
import json
import struct

import pytest

from pcscopio import machine, texts
from tools.sample import machine as sample


@pytest.mark.parametrize("name, tier, year, windows11, laptop", [
    ("Intel(R) Core(TM) i7-8550U CPU @ 1.80GHz", 7, 2017, True, "light"),
    ("Intel(R) Core(TM) i5-7300HQ CPU @ 2.50GHz", 5, 2017, False, "powerful"),
    ("Intel(R) Core(TM) i7 CPU 920 @ 2.67GHz", None, None, None, None),
    ("Intel(R) Core(TM) i7-920", 7, 2010, False, None),
    ("11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz", 5, 2020, True, "light"),
    ("13th Gen Intel(R) Core(TM) i9-13900K", 9, 2022, True, "desktop"),
    ("Intel(R) Core(TM) Ultra 7 155H", 7, 2023, True, "powerful"),
    ("Intel(R) Core(TM) 5 120U", 5, 2023, True, "light"),
    ("AMD Ryzen 7 5800H with Radeon Graphics", 7, 2021, True, "powerful"),
    ("AMD Ryzen 5 1600 Six-Core Processor", 5, 2017, False, None),
    ("AMD Ryzen AI 9 HX 370 w/ Radeon 890M", 9, 2024, True, None),
    ("Intel(R) Celeron(R) N4020 CPU @ 1.10GHz", 1, None, True, None),
    ("Intel(R) Celeron(R) CPU N3060 @ 1.60GHz", 1, None, None, None),
    ("Intel(R) Core(TM)2 Duo CPU E8400 @ 3.00GHz", None, None, False, None),
    ("Intel(R) Core(TM) i7-7820HQ CPU @ 2.90GHz", 7, 2017, None, "powerful"),
    ("Intel(R) Xeon(R) W-2245 CPU @ 3.90GHz", 9, None, None, None),
])
def test_reads_the_processor_name(name, tier, year, windows11, laptop):
    found = machine.processor(name)
    assert (found["tier"], found["year"], found["windows11"], found["laptop"]) == (tier, year, windows11, laptop)


def structure(kind, body, *strings):
    formatted = bytes([kind, 4 + len(body)]) + b"\0\0" + body
    return formatted + b"\0".join(s.encode() for s in strings) + b"\0\0" if strings else formatted + b"\0\0"


def module(megabytes, form=13, kind=0x1A, speed=3200):
    body = bytearray(0x22 - 4)
    struct.pack_into("<H", body, 0x0C - 4, megabytes)
    body[0x0E - 4], body[0x12 - 4] = form, kind
    struct.pack_into("<H", body, 0x15 - 4, speed)
    return structure(17, bytes(body))


def test_reads_memory_slots_from_the_firmware_tables():
    system = structure(1, bytes([1, 2, 0]) + bytes(0x1A - 7) + bytes([3]), "LENOVO", "82K2", "IdeaPad 5 14ALC05")
    array = bytearray(0x17 - 4)
    array[5 - 4] = 3
    struct.pack_into("<I", array, 7 - 4, 32 * 2**20)
    struct.pack_into("<H", array, 0x0D - 4, 2)
    tables = machine.smbios(system + structure(16, bytes(array)) + module(8192) + module(0) + structure(127, b""))
    data = machine._base("windows")
    machine.read_smbios(tables, data)
    assert data["model"]["maker"] == "Lenovo" and data["model"]["product"] == "IdeaPad 5 14ALC05"
    assert data["memory"]["slots"] == 2 and data["memory"]["max"] == 32 * 2**30
    assert data["memory"]["modules"][0] == {"size": 8 * 2**30, "type": "DDR4", "speed": 3200, "form": "sodimm"}
    told = machine._tell_memory(dict(data["memory"], used_percent=40), 8 * 2**30, "en")
    assert "a free slot" in told["detail"]


def test_says_when_memory_is_soldered():
    data = machine._base("windows")
    machine.read_smbios(machine.smbios(module(8192, form=0x0B, kind=0x23) + module(8192, form=0x0B, kind=0x23)), data)
    assert "soldered" in machine._tell_memory(dict(data["memory"], used_percent=40), 16 * 2**30, "en")["detail"]


def test_reads_the_screen_description():
    raw = bytearray(128)
    raw[21], raw[22] = 60, 34
    raw[54:72] = b"\0\0\0\xfc\0" + b"DELL U2723Q\n "
    assert machine.edid(bytes(raw)) == {"inches": 27.2, "name": "DELL U2723Q"}
    assert machine.edid(b"short") == {}


@pytest.mark.parametrize("system, today, level", [
    ({"family": 10, "version": "22H2", "build": 19045, "edition": "Professional"}, "2026-12-18", "critical"),
    ({"family": 11, "version": "24H2", "build": 26100, "edition": "Core"}, "2026-12-18", "critical"),
    ({"family": 11, "version": "24H2", "build": 26100, "edition": "Enterprise"}, "2026-12-18", "ok"),
    ({"family": 10, "version": "21H2", "build": 19044, "edition": "EnterpriseS"}, "2026-12-18", "warning"),
    ({"family": 11, "version": "25H2", "build": 26200, "edition": "Professional"}, "2026-12-18", "ok"),
    ({"family": 11, "version": "30H2", "build": 29000, "edition": "Professional"}, "2026-12-18", "unknown"),
    ({"family": 10, "version": "1909", "build": 18363, "edition": "Core"}, "2026-12-18", "critical"),
    ({"family": "linux", "name": "Ubuntu 24.04.1 LTS", "id": "ubuntu", "version": "24.04"}, "2026-12-18", "ok"),
    ({"family": "linux", "name": "Arch Linux", "id": "arch", "version": ""}, "2026-12-18", "unknown"),
])
def test_knows_until_when_the_system_is_supported(system, today, level):
    import datetime
    assert machine._tell_support(system, datetime.date.fromisoformat(today), "en")["level"] == level


def test_the_sample_can_not_move_to_windows_11_because_of_its_processor():
    for lang in texts.LANGUAGES:
        told = machine.tell(sample.look(), lang)
        w = told["windows11"]
        assert w["level"] == "critical"
        assert [c["id"] for c in w["checks"] if c["state"] != "ok"] == ["processor"]
        assert told["support"]["level"] == "critical"
        json.dumps(told)


def test_an_hdd_for_windows_comes_first_among_the_upgrades():
    data = sample.look()
    data["disks"][0]["kind"] = "hdd"
    told = machine.tell(data, "en")
    assert told["upgrades"][0]["id"] == "ssd" and told["verdict_detail"]


def test_a_balanced_computer_needs_nothing():
    data = sample.look()
    data.update(system_disk_free=300 * 2**30, processor=dict(data["processor"], name="AMD Ryzen 7 5800H"))
    assert [u["id"] for u in machine.tell(data, "en")["upgrades"]] == ["none"]


def test_both_languages_have_the_same_keys():
    assert {k for k in texts.texts("en") if k.startswith("machine.")} == \
        {k for k in texts.texts("es") if k.startswith("machine.")}


def test_reads_this_computer_and_the_sample_has_its_shape(capsys):
    real = machine.look()
    fake = sample.look()
    assert set(real) == set(fake)
    for key in ("processor", "memory", "os", "model") if real["system"] == "windows" else ("processor",):
        assert set(fake[key]) <= set(real[key]) | {"name", "id", "kernel", "desktop"}, key
    for lang in texts.LANGUAGES:
        machine.show(machine.tell(real, lang), lang, True)
    assert capsys.readouterr().out
