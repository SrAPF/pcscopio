"""Tests of "Which Wi-Fi networks does this computer remember?"."""
from pcscopio import remembered, texts
from tools.sample import remembered as sample

PROFILE = """<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
  <name>{name}</name>
  <SSIDConfig><SSID><hex>{hex}</hex><name>{ssid}</name></SSID><nonBroadcast>{hidden}</nonBroadcast></SSIDConfig>
  <connectionType>ESS</connectionType><connectionMode>{mode}</connectionMode>
  <MSM><security>
    <authEncryption><authentication>{auth}</authentication><encryption>{cipher}</encryption>
      <useOneX>{onex}</useOneX></authEncryption>
    <sharedKey><keyType>passPhrase</keyType><protected>false</protected><keyMaterial>secret123</keyMaterial></sharedKey>
  </security></MSM>
</WLANProfile>"""


def windows_profile(name="Home", ssid="Home", auth="WPA2PSK", cipher="AES", mode="auto", onex="false",
                    hidden="false"):
    return PROFILE.format(name=name, ssid=ssid, hex=ssid.encode().hex(), auth=auth, cipher=cipher, mode=mode,
                          onex=onex, hidden=hidden)


def test_reads_a_windows_profile_without_its_key():
    n = remembered.profile(windows_profile(), "Home")
    assert (n["security"], n["auto"], n["hidden"], n["old_cipher"]) == ("wpa2", True, False, False)
    assert "secret123" not in repr(n)


def test_knows_each_kind_of_windows_protection():
    def kind(**more):
        return remembered.profile(windows_profile(**more), "x")["security"]
    assert kind(auth="open", cipher="none") == "open"
    assert kind(auth="open", cipher="WEP") == "wep" and kind(auth="shared", cipher="WEP") == "wep"
    assert kind(auth="WPAPSK", cipher="TKIP") == "wpa" and kind(auth="WPA3SAE") == "wpa3"
    assert kind(auth="WPA2", onex="true") == "enterprise" and kind(auth="OWE") == "owe"
    assert kind(auth="something new") == "unknown"
    n = remembered.profile(windows_profile(name="Cafe", ssid="Café", auth="WPA2PSK", cipher="TKIP", mode="manual",
                                           hidden="true"), "Cafe")
    assert (n["ssid"], n["auto"], n["hidden"], n["old_cipher"]) == ("Café", False, True, True)
    assert remembered.profile("not xml", "Broken")["security"] == "unknown"


def test_reads_networkmanager_settings():
    n = remembered.nm_network("Home", "yes", ["Home", "no", "wpa-psk", "rsn", "ccmp", ""])
    assert (n["security"], n["auto"], n["old_cipher"]) == ("wpa2", True, False)
    assert remembered.nm_network("Bar", "yes", ["Bar", "no", "", "", ""])["security"] == "open"
    old = remembered.nm_network("Old", "no", ["Old", "yes", "wpa-psk", "wpa", "tkip"])
    assert (old["security"], old["old_cipher"], old["hidden"], old["auto"]) == ("wpa", True, True, False)
    assert remembered.nm_network("W", "yes", ["W", "no", "none"])["security"] == "wep"


def test_linux_lists_only_wifi_connections(monkeypatch):
    calls = []

    def run(arguments):
        calls.append(arguments)
        if arguments[-1] == "show":
            return ("Home:1111:802-11-wireless:yes\nWired connection 1:2222:802-3-ethernet:yes\n"
                    "Bar\\:Cafe:3333:802-11-wireless:no\n")
        return {"1111": "Home\nno\nsae\nrsn\nccmp\n", "3333": "Bar:Cafe\nno\n\n\n\n"}[arguments[-1]]
    monkeypatch.setattr(remembered, "_run", run)
    monkeypatch.setattr(remembered.shutil, "which", lambda name: "/usr/bin/nmcli")
    data = {"system": "linux", "radio": False, "readable": False, "networks": []}
    remembered._linux(data)
    assert [(n["name"], n["security"], n["auto"]) for n in data["networks"]] == [
        ("Home", "wpa3", True), ("Bar:Cafe", "open", False)]
    assert data["readable"] and not any("--show-secrets" in c or "-s" in c for c in calls)


def test_the_sample_in_words():
    told = remembered.tell(sample.look(), "en")
    assert told["headline"] == "2 of the 10 saved networks are open, and this computer joins them by itself"
    ids = [s["id"] for s in told["sections"]]
    assert ids == ["risky", "old", "open", "fine"]
    old = told["sections"][1]["networks"]
    assert [n["name"] for n in old] == ["alex's phone", "Grandma"] and "TKIP" in old[0]["security"]
    home = next(n for n in told["sections"][-1]["networks"] if n["name"] == "alex-home")
    assert home["tags"] == "joins by itself, connected now"
    assert any("hidden network" in n for n in told["notes"])


def test_says_honestly_what_it_could_not_see():
    nothing = {"system": "linux", "radio": True, "readable": False, "networks": []}
    told = remembered.tell(nothing, "es")
    assert told["headline"].startswith("No puedo ver") and any("nmcli" in n for n in told["notes"])
    assert remembered.tell(dict(nothing, radio=False), "en")["headline"] == "This computer has no Wi-Fi"
    calm = dict(nothing, readable=True, networks=[remembered.saved("Home", security="wpa2", auto=True)])
    assert "safe" not in remembered.tell(calm, "en")["headline"].lower()


def test_reads_this_computer():
    data = remembered.look()
    assert set(data) == set(sample.look())
    for n in data["networks"]:
        assert set(n) == set(sample.look()["networks"][0])
        assert n["security"] in set(remembered.AUTH.values()) | {"unknown"}


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("remembered.")}
    assert en == {k for k in texts.texts("es") if k.startswith("remembered.")}
