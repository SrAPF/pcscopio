"""Tests of "Is this Windows activated?"."""
import json

import pytest

from pcscopio import activation, texts
from pcscopio.monitor import WINDOWS
from tools.sample import activation as sample


def product(**known):
    values = {"app": "windows", "family": "Professional", "status": 1, "channel": "Retail", "partial": "ABCDE",
              "grace": 0, "addon": False}
    values.update(known)
    return values


def data(products=None, kms=(), leftovers=(), domain=False):
    return {"system": "windows", "read": True, "build": 22631, "edition": "Professional", "name": "", "domain": domain,
            "products": [product()] if products is None else products, "kms": list(kms), "leftovers": list(leftovers)}


@pytest.mark.parametrize("host, domain, expected", [
    ("127.0.0.1", "", "local"), ("127.0.0.2", "", "local"), ("localhost", "", "local"), ("::1", "", "local"),
    ("0.0.0.0", "", "local"), ("pc-alex", "", "local"), ("kms8.msguides.com", "", "known"),
    ("8.8.4.4", "", "public"), ("192.168.1.20", "", "private"), ("10.0.0.5", "corp.example", "private"),
    ("kms.corp.example", "corp.example", "domain"), ("kmsserver", "corp.example", "domain"),
    ("kmsserver", "", "private"), ("nas.lan", "", "private"), ("kms.example.org", "", "unknown"),
])
def test_tells_where_the_kms_server_is(host, domain, expected):
    assert activation.where(host, domain, "pc-alex") == expected


@pytest.mark.parametrize("known, expected", [
    ({}, "retail"), ({"partial": "3V66T"}, "digital"), ({"channel": "OEM:DM"}, "oem_firmware"),
    ({"channel": "OEM:NONSLP"}, "oem"), ({"channel": "Volume:GVLK", "grace": 180 * 1440}, "kms"),
    ({"channel": "Volume:GVLK", "grace": 6000000}, "kms38"), ({"channel": "Volume:MAK"}, "mak"),
    ({"channel": "Retail:TB:Sub"}, "timed"), ({"channel": "Something:New"}, "other"),
])
def test_kind_of_license(known, expected):
    assert activation.kind(product(**known)) == expected


@pytest.mark.parametrize("status, level", [(1, "ok"), (5, "critical"), (0, "critical"), (2, "warning"), (9, "unknown")])
def test_judges_the_state(status, level):
    told = activation.tell(data([product(status=status, grace=20 * 1440)]), "en")
    assert told["rows"][0]["level"] == level and told["level"] == level
    if status == 2:
        assert "20" in told["rows"][0]["title"]


def test_an_activator_is_named_in_the_headline():
    told = activation.tell(data(kms=[{"host": "127.0.0.2", "for": "all", "where": "local"}]), "en")
    assert told["level"] == "critical" and "unofficial" in told["headline"]
    assert told["rows"][0]["level"] == "ok" and told["rows"][1]["tip"]


def test_a_company_server_is_fine():
    told = activation.tell(data([product(channel="Volume:GVLK", grace=150 * 1440)], domain=True,
                                kms=[{"host": "kms.corp.example", "for": "found", "where": "domain"}]), "es")
    assert told["level"] == "ok" and all(not r["tip"] for r in told["rows"])


def test_kms38_is_flagged():
    told = activation.tell(data([product(channel="Volume:GVLK", grace=9000000)]), "en")
    assert told["level"] == "critical" and told["rows"][0]["tip"]


def test_a_subscription_does_not_make_it_unknown():
    office = product(app="office", family="Office16O365ProPlusR_Subscription2", channel="Retail:TB:Sub", status=5)
    told = activation.tell(data([product(), office]), "en")
    assert told["level"] == "ok" and told["rows"][1]["level"] == "unknown" and "365" in told["rows"][1]["title"]


def test_never_shows_more_than_five_characters_of_the_key():
    assert activation._product({"partial": "ABCDEFGHIJ"})["partial"] == "FGHIJ"
    assert "OA3x" not in activation.SCRIPT and "BackupProductKey" not in activation.SCRIPT


def test_linux(tmp_path):
    (tmp_path / "etc/pki/consumer").mkdir(parents=True)
    (tmp_path / "etc/os-release").write_text('NAME="Red Hat Enterprise Linux"\nID="rhel"\nPRETTY_NAME="RHEL 9.4"\n')
    found = activation._linux(tmp_path)
    assert found["subscription"] == "rhel" and found["registered"] is False
    (tmp_path / "etc/pki/consumer/cert.pem").write_text("x")
    found = activation._linux(tmp_path)
    assert found["registered"] is True
    found["system"] = "linux"
    told = activation.tell(found, "es")
    assert "RHEL 9.4" in told["rows"][0]["title"] and told["rows"][1]["tip"]
    assert activation.tell(dict(found, system="other"), "en")["rows"] == []


def test_linux_without_os_release(tmp_path):
    found = dict(activation._linux(tmp_path), system="linux")
    assert activation.tell(found, "en")["rows"][0]["title"].startswith("Linux")


def test_leftovers_are_found(tmp_path, monkeypatch):
    monkeypatch.setitem(activation.signs(), "folders", [str(tmp_path)])
    monkeypatch.setitem(activation.signs(), "files", ["%NOT_A_VARIABLE_OF_PCSCOPIO%\\x"])
    monkeypatch.setitem(activation.signs(), "hooked", [])
    found = activation.leftovers(["autopico daily restart", "SomethingElse"])
    assert {"kind": "task", "name": "AutoPico Daily Restart"} in found
    assert {"kind": "folder", "name": str(tmp_path)} in found and len(found) == 2


def test_sample_has_the_shape_of_look():
    told = activation.tell(sample.look(), "en")
    assert told["level"] == "critical" and len(told["rows"]) == 4
    if WINDOWS:
        assert set(sample.look()) == set(activation.look())


@pytest.mark.skipif(not WINDOWS, reason="Windows only")
def test_look_reads_this_windows():
    found = activation.look()
    json.dumps(activation.tell(found, "en"))
    assert found["read"] and all(len(p["partial"]) <= 5 for p in found["products"])


def test_texts_match():
    en = {k for k in texts.texts("en") if k.startswith("activation.")}
    es = {k for k in texts.texts("es") if k.startswith("activation.")}
    assert en == es and len(en) > 50
