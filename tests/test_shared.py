"""Tests of "Shared folders"."""
import struct

import pytest

from pcscopio import _security as sec, shared, texts
from pcscopio.monitor import WINDOWS
from tools.sample import shared as sample


def sid(text):
    parts = [int(p) for p in text.split("-")[1:]]
    return bytes([parts[0], len(parts) - 2]) + parts[1].to_bytes(6, "big") + struct.pack(f"<{len(parts) - 2}I",
                                                                                     *parts[2:])


def descriptor(*aces):
    body = b"".join(struct.pack("<BBHI", kind, 3, 8 + len(sid(s)), mask) + sid(s) for kind, s, mask in aces)
    acl = struct.pack("<BBHHH", 2, 0, 8 + len(body), len(aces), 0) + body
    return struct.pack("<BBHIIII", 1, 0, 0x8004, 0, 0, 0, 20) + acl


def test_reads_share_permissions():
    found = sec.allowed(descriptor((0, "S-1-5-32-544", sec.FULL), (0, "S-1-1-0", sec.READ), (1, "S-1-5-7", sec.FULL)))
    assert found == [("S-1-5-32-544", sec.FULL), ("S-1-1-0", sec.READ)]  # the denial is left out
    assert [sec.access(m) for _, m in found] == ["full", "read"]
    assert sec.access(sec.CHANGE) == "change" and sec.allowed(b"\x01") is None


def test_reads_firewall_switches():
    rules = ["v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Public|LPort=445|EmbedCtxt=" + shared.SHARING + "|",
             "v2.33|Action=Allow|Active=FALSE|Dir=In|Profile=Private|LPort=445|EmbedCtxt=" + shared.SHARING + "|",
             "v2.33|Action=Allow|Active=TRUE|Dir=In|Profile=Private|LPort=139|EmbedCtxt=" + shared.SHARING + "|",
             "v2.33|Action=Allow|Active=TRUE|Dir=In|LPort=5355|EmbedCtxt=" + shared.DISCOVERY + "|", 7]
    assert shared._profiles(rules, shared.SHARING, "445") == ["public"]
    assert shared._profiles(rules, shared.DISCOVERY) == ["domain", "private", "public"]


@pytest.mark.parametrize("who, guest, level", [
    ([{"who": "everyone", "name": None, "access": "change"}], False, "warning"),
    ([{"who": "everyone", "name": None, "access": "read"}], False, "ok"),
    ([{"who": "everyone", "name": None, "access": "full"}], True, "critical"),
    ([{"who": "everyone", "name": None, "access": "read"}], True, "warning"),
    ([{"who": "account", "name": "ana", "access": "full"}], True, "ok"),
    (None, False, "unknown"),
])
def test_judges_windows_shares(who, guest, level):
    data = sample.look()
    data["guest"] = guest
    data["shares"] = [shared._share(name="X", path="D:\\X", kind="folder", who=who)]
    told = shared.tell(data, "en")
    assert told["cards"][0]["level"] == level
    assert (told["headline"] == told["cards"][0]["title"]) == (level in ("warning", "critical"))


def test_sharing_on_public_networks_is_a_warning():
    data = sample.look()
    data["sharing"] = ["public"]
    told = shared.tell(data, "es")
    assert told["rows"][0]["level"] == "warning" and "tip" in told["rows"][0]


def test_reads_samba_and_nfs(tmp_path, monkeypatch):
    conf = ("[global]\n workgroup = HOME\n[homes]\n read only = no\n[media]\n path = /srv/media\n guest ok = yes\n"
            "; a comment\n[private]\n path = /srv/p\n valid users = ana, @staff\n writable = yes\n"
            "[off]\n path = /srv/off\n available = no\n")
    shares = shared._samba(conf)
    assert [s["name"] for s in shares] == ["homes", "media", "private"]
    homes, media, private = shares
    assert homes["kind"] == "homes" and homes["writable"]
    assert media["guest"] and not media["writable"]
    assert [w["name"] for w in private["who"]] == ["ana", "@staff"] and private["writable"]
    (tmp_path / "pics").write_text("path=/home/ana/Pics\ncomment=\nusershare_acl=S-1-1-0:F,\nguest_ok=y\nsharename=Pics\n")
    monkeypatch.setattr(shared.sec, "read", lambda p: open(p).read() if p.startswith(str(tmp_path)) else {
        "/etc/exports": "/srv/nfs 192.168.1.0/24(rw,sync) *(ro)\n# old\n"}.get(p))
    pics = shared._usershares(str(tmp_path))[0]
    assert pics["name"] == "Pics" and pics["guest"] and pics["who"][0] == {"who": "everyone", "name": None,
                                                                         "access": "change"}
    nfs = shared._nfs()[0]
    assert nfs["writable"] and [w["who"] for w in nfs["who"]] == ["hosts", "everyone"]
    data = {"system": "linux", "shares": shares + [pics, nfs], "hidden": [], "server": None, "samba": True,
            "nfs": True, "samba_readable": True}
    told = shared.tell(data, "en")
    levels = {c["name"]: c["level"] for c in told["cards"]}
    assert levels == {"homes": "ok", "media": "warning", "private": "ok", "Pics": "critical", "/srv/nfs": "warning"}
    assert told["headline"].startswith("Anyone on your network can change")


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("shared.")}
    es = {k for k in texts.texts("es") if k.startswith("shared.")}
    assert en == es


def test_the_sample_has_the_same_shape_and_the_real_one_is_told():
    real = shared.look()
    if WINDOWS:
        assert set(real) == set(sample.look())
    for lang in ("en", "es"):
        assert shared.tell(real, lang)["headline"]
