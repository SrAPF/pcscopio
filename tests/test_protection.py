"""Tests of "Are you protected?"."""
import copy

import pytest

from pcscopio import protection, texts
from pcscopio.monitor import WINDOWS
from tools.sample import protection as sample


def windows(**changes):
    data = copy.deepcopy(sample.look())
    for key, value in changes.items():
        data[key] = value
    return data


def row(data, id, lang="en"):
    return next(r for r in protection.tell(data, lang)["rows"] if r["id"] == id)


@pytest.mark.parametrize("state, current, expected", [
    (0x061100, True, "on"), (0x061000, True, "on"), (0x060000, True, "off"), (0x060100, True, "off"), (0x061110, False, "on"),
    (None, None, None)])
def test_decodes_security_center(state, current, expected):
    on = protection._product_on(state)
    assert on == {"on": True, "off": False, None: None}[expected]
    assert protection._product_current(state) == current


@pytest.mark.parametrize("changes, id, level", [
    ({}, "antivirus", "ok"),
    ({"antivirus": [{"name": "Microsoft Defender Antivirus", "on": False, "current": True}]}, "antivirus", "critical"),
    ({"antivirus": [], "defender": None}, "antivirus", "critical"),
    ({"antivirus": None, "defender": None}, "antivirus", "unknown"),
    ({"defender": {"realtime": True, "running": True, "age": 12, "mode": "Normal"}}, "antivirus", "warning"),
    ({"defender": {"realtime": False, "running": True, "age": 0, "mode": "Normal"}}, "antivirus", "critical"),
    ({"firewall": {"profiles": {"domain": True, "private": True, "public": False}, "others": [], "networks": ["private"]}},
     "firewall", "critical"),
    ({"firewall": {"profiles": {"domain": False, "private": True, "public": True}, "others": [], "networks": ["private"]}},
     "firewall", "warning"),
    ({"firewall": {"profiles": {"domain": False, "private": False, "public": False}, "others": ["Some Suite"],
                   "networks": []}}, "firewall", "ok"),
    ({"firewall": {"profiles": {"domain": None, "private": None, "public": None}, "others": [], "networks": []}},
     "firewall", "unknown"),
    ({"updates": {"days": 3, "off": False, "restart": False, "paused": None}}, "updates", "ok"),
    ({"updates": {"days": 60, "off": False, "restart": False, "paused": None}}, "updates", "warning"),
    ({"updates": {"days": 200, "off": False, "restart": False, "paused": None}}, "updates", "critical"),
    ({"updates": {"days": 3, "off": True, "restart": False, "paused": None}}, "updates", "critical"),
    ({"updates": {"days": 3, "off": False, "restart": False, "paused": "2030-01-01"}}, "updates", "warning"),
    ({"updates": {"days": None, "off": False, "restart": False, "paused": None}}, "updates", "unknown"),
    ({"encryption": 2}, "encryption", "warning"),
    ({"encryption": 5}, "encryption", "warning"),
    ({"encryption": None}, "encryption", "unknown"),
    ({"uac": {"lua": 0, "consent": 5, "secure": 1}}, "uac", "critical"),
    ({"uac": {"lua": 1, "consent": 0, "secure": 0}}, "uac", "warning"),
    ({"uac": {"lua": 1, "consent": 2, "secure": 1}}, "uac", "ok"),
    ({"smb1": {"client": False, "server": False}}, "smb1", "ok"),
    ({"smartscreen": "off"}, "smartscreen", "warning"),
])
def test_judges_windows(changes, id, level):
    assert row(windows(**changes), id)["level"] == level


def test_a_missing_backup_is_a_warning_never_a_certainty():
    data = windows(backups={"onedrive": [], "file_history": False, "windows7": False, "timeshift": False,
                            "deja_dup": False, "programs": [], "sync": []})
    told = row(data, "backups")
    assert told["level"] == "warning" and "may still have one" in told["detail"]
    data["backups"]["sync"] = ["Dropbox"]
    assert row(data, "backups")["level"] == "unknown"


def test_several_backups_are_all_mentioned():
    data = windows()
    data["backups"]["file_history"] = True
    data["backups"]["programs"] = ["Backblaze"]
    told = row(data, "backups", "es")
    assert told["level"] == "ok" and "Backblaze" in told["detail"] and "documentos e imágenes" in told["title"]


def test_the_worst_comes_first_and_is_the_headline():
    told = protection.tell(windows(uac={"lua": 0, "consent": 5, "secure": 1}), "en")
    assert told["rows"][0]["id"] == "uac" and told["headline"] == told["rows"][0]["title"]
    calm = windows(updates={"days": 3, "off": False, "restart": False, "paused": None},
                   smb1={"client": False, "server": False})
    assert protection.tell(calm, "en")["headline"] == texts.t("en", "protection.headline_ok")


@pytest.mark.parametrize("changes, id, level", [
    ({}, "firewall", "warning"),
    ({"firewall": {"tool": None, "on": None}}, "firewall", "warning"),
    ({"firewall": {"tool": "nftables", "on": None}}, "firewall", "unknown"),
    ({"firewall": {"tool": "firewalld", "on": True}}, "firewall", "ok"),
    ({}, "updates", "ok"),
    ({"updates": {"auto": False, "days": 2, "pending": 9, "security": 3, "restart": False}}, "updates", "warning"),
    ({"updates": {"auto": None, "days": None, "pending": None, "security": None, "restart": False}}, "updates",
     "unknown"),
    ({"encryption": "none"}, "encryption", "warning"),
    ({"encryption": None}, "encryption", "unknown"),
    ({"sudo": {"member": True, "password": False, "root": False}}, "sudo", "warning"),
    ({"sudo": {"member": False, "password": None, "root": False}}, "sudo", "ok"),
    ({"sudo": {"member": True, "password": None, "root": True}}, "sudo", "unknown"),
])
def test_judges_linux(changes, id, level):
    data = copy.deepcopy(sample.look_linux())
    data.update(changes)
    for lang in ("en", "es"):
        assert row(data, id, lang)["level"] == level


def test_follows_encrypted_volumes(tmp_path):
    for name, uuid, slaves in (("dm-1", "LVM-abc", ["dm-0"]), ("dm-0", "CRYPT-LUKS2-abc", ["nvme0n1p3"])):
        (tmp_path / name / "dm").mkdir(parents=True)
        (tmp_path / name / "dm" / "uuid").write_text(uuid)
        (tmp_path / name / "slaves").mkdir()
        for s in slaves:
            (tmp_path / name / "slaves" / s).mkdir()
    assert protection._crypted("dm-1", str(tmp_path)) and not protection._crypted("dm-0x", str(tmp_path))


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("protection.")}
    es = {k for k in texts.texts("es") if k.startswith("protection.")}
    assert en == es


def test_the_sample_has_the_same_shape():
    real = protection.look()
    data = sample.look() if WINDOWS else sample.look_linux()
    assert set(data) == set(real)
    assert set(data["backups"]) == set(real["backups"])
    for lang in ("en", "es"):
        assert protection.tell(real, lang)["rows"]
