"""Tests of "Has my network or browser been changed?"."""
import struct

from pcscopio import hijack, texts
from tools.sample import hijack as sample

HOSTS = """# comment
127.0.0.1 localhost
::1 localhost ip6-localhost
127.0.1.1 desktop-alex
192.168.1.20 nas.home
0.0.0.0 ads.example.net # ad
0.0.0.0 www.malwarebytes.com
203.0.113.9 www.paypal.com
"""


def levels(found):
    return [f["level"] for f in found]


def test_reads_and_judges_the_hosts_file():
    hosts = {"path": "/etc/hosts", "read": True, "entries": hijack.read_hosts(HOSTS)}
    found = hijack.judge_hosts(hosts, "desktop-alex", "linux", "en")
    assert levels(found) == ["critical", "critical", "ok", "ok"]
    assert "paypal" in found[0]["detail"] and "malwarebytes" in found[1]["detail"]
    assert "sudo nano /etc/hosts" in found[0]["how"]
    clean = {"path": "x", "read": True, "entries": hijack.read_hosts("127.0.0.1 localhost\n")}
    assert levels(hijack.judge_hosts(clean, "pc", "windows", "es")) == ["ok"]


def test_a_long_blocklist_is_told_as_one():
    text = "".join(f"0.0.0.0 ads{i}.example.net\n" for i in range(30))
    found = hijack.judge_hosts({"path": "x", "read": True, "entries": hijack.read_hosts(text)}, "pc", "windows", "en")
    assert levels(found) == ["ok"] and "30" in found[0]["title"]


def test_reads_winhttp_proxy():
    server, bypass = b"10.0.0.5:3128", b"<local>"
    raw = struct.pack("<III", 0x28, 0, 3) + struct.pack("<I", len(server)) + server + struct.pack(
        "<I", len(bypass)) + bypass
    assert hijack.read_winhttp(raw) == ("10.0.0.5:3128", "<local>")
    assert hijack.read_winhttp(struct.pack("<IIII", 0x28, 0, 1, 0) + struct.pack("<I", 0)) is None


def test_judges_proxies():
    assert levels(hijack.judge_proxy([], "windows", "en")) == ["ok"]
    found = hijack.judge_proxy([{"scope": "user", "server": "127.0.0.1:8888", "pac": "", "bypass": "",
                                 "program": "Fiddler"}], "windows", "en")
    assert levels(found) == ["warning"] and "Fiddler" in found[0]["title"]


def test_judges_dns_servers():
    found = hijack.judge_dns([{"adapter": "Wi-Fi", "servers": ["1.1.1.1", "192.168.1.1", "80.80.80.80"],
                               "manual": True}], "windows", "en")
    assert levels(found) == ["ok", "ok", "warning"] and "Cloudflare" in found[0]["title"]
    assert levels(hijack.judge_dns([{"adapter": "", "servers": ["80.80.80.80"], "manual": None}], "linux", "en")) == [
        "unknown"]


def browser(**known):
    b = {"browser": "chrome", "name": "Google Chrome", "profile": "", "search": None, "homepage": "", "startup": [],
         "extensions": []}
    b.update(known)
    return b


def test_judges_browsers():
    google = {"name": "Google", "url": "{google:baseURL}search?q={searchTerms}"}
    assert levels(hijack.judge_browser(browser(search=google), "en")) == ["ok"]
    odd = hijack.judge_browser(browser(search={"name": "Quick", "url": "https://find.example/?q={searchTerms}"},
                                       startup=["https://find.example"]), "en")
    assert levels(odd) == ["warning", "unknown"]
    partner = {"name": "Yahoo", "url": "https://search.yahoo.com/yhs/search?hspart=abc&p={searchTerms}"}
    assert levels(hijack.judge_browser(browser(search=partner), "en")) == ["warning"]
    changed = hijack.judge_browser(browser(extensions=[{"name": {"en": "Tab", "es": "Tab"}, "overrides": ["newtab"]}]),
                                   "es")
    assert changed[1]["link"] == "extensions" and "pestaña nueva" in changed[1]["detail"]


def test_headline_and_policies():
    told = hijack.tell(sample.look(), "en")
    ids = [g["id"] for g in told["groups"]]
    assert ids[:4] == ["hosts", "proxy", "dns", "policies"] and told["level"] == "critical"
    assert "worth a look" in told["headline"]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("hijack.")}
    assert en == {k for k in texts.texts("es") if k.startswith("hijack.")}


def test_looks_at_this_computer_and_the_sample_has_its_shape():
    real, made = hijack.look(), sample.look()
    assert set(real) == set(made) and set(real["hosts"]) == set(made["hosts"])
    for b in real["browsers"]:
        assert set(b) == set(made["browsers"][0])
    hijack.tell(real, "es")
