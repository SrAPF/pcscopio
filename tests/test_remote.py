"""Tests of "Who can get in?" and of the firewall reading it shares with "Who is using this port?"."""
import pytest

from pcscopio import _listening as listening
from pcscopio import remote, texts
from tools.sample import remote as sample

APP = "C:\\Tools\\app.exe"
PROG = {"pid": 900, "name": "app.exe", "path": APP, "services": []}


def wall(*rules, active=("private",), on=True):
    profile = {"on": on, "shut": False, "default_allow": False}
    return {"rules": [listening.parse_rule(r) for r in rules], "running": True, "active": list(active),
            "profiles": {k: dict(profile) for k in listening.PROFILES}}


@pytest.mark.parametrize("rules, expected", [
    ((), "blocked"),
    ((f"v2.33|Action=Allow|Active=TRUE|Dir=In|App={APP}|",), "allowed"),
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort=8085|RA4=LocalSubnet|RA6=LocalSubnet|",), "home"),
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=17|LPort=8085|",), "blocked"),       # UDP only
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|Profile=Public|LPort=8085|",), "blocked"),  # other networks
    ((f"v2.33|Action=Allow|Active=TRUE|Dir=In|App={APP}|", f"v2.33|Action=Block|Active=TRUE|Dir=In|App={APP}|"),
     "blocked"),
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|PFN=Some.App_8wekyb3d8bbwe|",), "blocked"),   # a Store app's own rule
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|LA4=100.86.1.2|Name=VPN-In|",), "limited"),
    (("v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort=8000-8100|",), "allowed"),
])
def test_windows_firewall_rules(rules, expected):
    assert listening.windows_verdict(wall(*rules), "tcp", 8085, PROG) == expected


@pytest.mark.skipif(not listening.WINDOWS, reason="Windows paths and services")
def test_firewall_off_and_services():
    assert listening.windows_verdict(wall(on=False), "tcp", 8085, PROG) == "off"
    rule = ("v2.33|Action=Allow|Active=TRUE|Dir=In|Protocol=6|LPort=135|"
            "App=%SystemRoot%\\system32\\svchost.exe|Svc=rpcss|")
    host = {"pid": 1, "name": "svchost.exe", "path": "C:\\Windows\\system32\\svchost.exe",
            "services": [["RpcSs", "Remote Procedure Call"]]}
    other = dict(host, services=[["Dnscache", "DNS Client"]])
    assert listening.windows_verdict(wall(rule), "tcp", 135, host) == "allowed"
    assert listening.windows_verdict(wall(rule), "tcp", 135, other) == "blocked"


def test_reach():
    assert [listening.reach(ip) for ip in ("127.0.0.1", "::1", "0.0.0.0", "::", "192.168.1.5", "100.86.1.2",
                                           "fe80::1%12", "8.8.8.8")] == \
        ["self", "self", "anywhere", "anywhere", "network", "vpn", "network", "anywhere"]


def test_linux_ufw(tmp_path):
    (tmp_path / "etc/ufw").mkdir(parents=True)
    (tmp_path / "etc/ufw/ufw.conf").write_text("ENABLED=yes\n")
    (tmp_path / "etc/ufw/user.rules").write_text(
        "### tuple ### allow tcp 22 0.0.0.0/0 any 0.0.0.0/0 OpenSSH - in\n"
        "### tuple ### allow any 80,443 0.0.0.0/0 any 0.0.0.0/0 in\n"
        "### tuple ### allow tcp 5432 0.0.0.0/0 any 10.0.0.0/8 in\n")
    found = listening.linux_firewall(tmp_path)
    assert found["kind"] == "ufw" and found["on"] and found["allowed"] == ["22/tcp", "443", "80"]
    assert [listening.linux_verdict(found, "tcp", p) for p in (22, 443, 5432)] == ["allowed", "allowed", "blocked"]


def test_scam_tool_comes_first():
    told = remote.tell(sample.look(), "en")
    assert told["headline"] == "AnyDesk is waiting for connections" and told["level"] == "critical"
    assert told["access"][0]["id"] == "anydesk" and told["access"][0]["key"] == "remote-control"
    assert [p["name"] for p in told["programs"]] == ["Photo Sync"]  # the only one the firewall lets in
    assert told["local"] and told["stopped"]


def test_nobody_gets_in():
    data = sample.look()
    data["tools"] = []
    data["listeners"] = [i for i in data["listeners"] if i["firewall"] in ("blocked", None)]
    told = remote.tell(data, "es")
    assert told["level"] == "ok" and told["headline"].startswith("Nadie de fuera")


def test_hidden_programs_are_said_honestly():
    data = sample.look()
    data.update(tools=[], windows=False, firewall={"kind": None, "read": True, "on": None, "rules": False})
    data["listeners"] = [{"program": None, "protocol": "tcp", "port": 22, "reach": "anywhere",
                          "addresses": ["0.0.0.0"], "firewall": None}]
    told = remote.tell(data, "en")
    assert told["programs"][0]["name"] == "A program I can't see" and told["level"] == "unknown"
    assert any("sudo" in n for n in told["notes"])


def test_both_languages_have_the_same_keys():
    for screen in ("remote.", "ports."):
        en = {k for k in texts.texts("en") if k.startswith(screen)}
        es = {k for k in texts.texts("es") if k.startswith(screen)}
        assert en == es


def test_the_sample_has_the_same_shape():
    real, data = remote.look(), sample.look()
    assert set(real) == set(data)
    assert set(real["desktop"] or data["desktop"]) == set(data["desktop"])
    for item in real["listeners"][:5]:
        assert set(item) == set(data["listeners"][0])
        if item["program"]:
            assert set(item["program"]) == set(data["listeners"][0]["program"])
