"""Tests of "Odd certificates"."""
import base64
import sys

import pytest

from pcscopio import certificates, texts
from tools.sample import certificates as sample


def tlv(tag, *parts):
    body = b"".join(parts)
    size = len(body)
    length = bytes([size]) if size < 128 else bytes([0x82]) + size.to_bytes(2, "big")
    return bytes([tag]) + length + body


def name(common, organisation=""):
    rdn = [tlv(0x31, tlv(0x30, tlv(0x06, b"\x55\x04\x03"), tlv(0x0C, common.encode())))]
    if organisation:
        rdn.append(tlv(0x31, tlv(0x30, tlv(0x06, b"\x55\x04\x0a"), tlv(0x13, organisation.encode()))))
    return tlv(0x30, *rdn)


def der(common, organisation="", issuer=None):
    tbs = tlv(0x30, tlv(0xA0, tlv(0x02, b"\x02")), tlv(0x02, b"\x01"), tlv(0x30, tlv(0x06, b"\x2a\x03")),
              issuer or name(common, organisation),
              tlv(0x30, tlv(0x17, b"250101000000Z"), tlv(0x18, b"20350101000000Z")),
              name(common, organisation), tlv(0x30))
    return tlv(0x30, tbs, tlv(0x30, tlv(0x06, b"\x2a\x03")), tlv(0x03, b"\x00"))


def test_reads_a_certificate():
    about = certificates.read(der("Kaspersky Anti-Virus Personal Root", "AO Kaspersky Lab"))
    assert about == {"name": "Kaspersky Anti-Virus Personal Root", "organisation": "AO Kaspersky Lab",
                     "issuer": "Kaspersky Anti-Virus Personal Root", "not_before": "2025-01-01",
                     "not_after": "2035-01-01", "self_signed": True}
    assert certificates.read(b"\x30\x00")["name"] == ""


@pytest.mark.parametrize("common, organisation, expected", [
    ("Avast Web/Mail Shield Root", "", "antivirus"), ("ESET SSL Filter CA", "ESET, spol. s r. o.", "antivirus"),
    ("DO_NOT_TRUST_FiddlerRoot", "DO_NOT_TRUST", "inspector"), ("mkcert alex@laptop", "mkcert development CA",
                                                                 "developer"),
    ("Zscaler Root CA", "Zscaler Inc.", "company"), ("Superfish, Inc.", "", "dangerous"),
    ("DESKTOP-ALEX", "", "this_computer"), ("Some Root", "Nobody", "unknown"),
])
def test_recognises_kinds(common, organisation, expected):
    c = certificates._certificate(der(common, organisation), "machine")
    assert certificates.kind(c, "desktop-alex") == expected


def data(*certs):
    return {"system": "windows", "computer": "desktop-alex", "certificates": list(certs), "microsoft": 1,
            "microsoft_date": "2026-11-07", "bundle": ""}


def test_listed_ones_are_not_shown_and_unknown_with_key_is_grave():
    listed = certificates._certificate(der("Listed Root"), "machine", listed=True)
    odd = certificates._certificate(der("Odd Root", "Odd Ltd"), "user", has_key=True)
    told = certificates.tell(data(listed, odd), "en")
    assert [c["name"] for c in told["certificates"]] == ["Odd Root"]
    assert told["certificates"][0]["level"] == "critical" and "certmgr.msc" in told["certificates"][0]["how"]
    assert told["headline"] == "1 root certificate is worth a look"
    assert certificates.tell(data(listed), "es")["headline"].startswith("Todos")


def test_mozilla_list_is_bundled():
    roots, date = certificates.known()
    assert len(roots) > 80 and len(date) == 10


def test_linux_finds_local_additions(tmp_path):
    anchors, bundle = tmp_path / "anchors", tmp_path / "bundle.crt"
    anchors.mkdir()
    pem = b"-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(der("Home Lab CA")) + b"-----END CERTIFICATE-----\n"
    (anchors / "lab.crt").write_bytes(pem)
    bundle.write_bytes(pem + pem.replace(b"x", b"x"))
    found = certificates._linux((str(anchors),), (str(bundle),))
    assert [(c["name"], c["where"]) for c in found["certificates"]] == [("Home Lab CA", "added")]
    told = certificates.tell(found, "en")
    assert str(anchors / "lab.crt") in told["certificates"][0]["how"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows stores")
def test_reads_windows_stores():
    found = certificates.look()
    assert found["certificates"] and found["microsoft"] > 100
    assert all(len(c["sha1"]) == 40 for c in found["certificates"])


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("certificates.")}
    assert en == {k for k in texts.texts("es") if k.startswith("certificates.")}


def test_the_sample_has_the_same_shape():
    real, made = certificates.look(), sample.look()
    assert set(real) == set(made)
    shape = set(made["certificates"][0])
    assert all(set(c) == shape for c in real["certificates"])
    assert certificates.tell(made, "en")["certificates"][0]["name"] == "Secure Browsing Root CA"
