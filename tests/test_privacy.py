"""Tests of "Camera and microphone"."""
import os
import sys
import time

import pytest

from pcscopio import privacy, texts
from tools.sample import privacy as sample


def capability(cid, *apps, **switches):
    s = {"device": "allow", "apps": "allow", "desktop": "allow", "policy": None}
    s.update(switches)
    return {"id": cid, "switches": s, "apps": list(apps)}


def app(kind="desktop", path="C:\\Program Files\\Some\\some.exe", ago=3600, now=False, permission=None, key=None):
    start = int(time.time()) - ago
    return {"id": key or path, "kind": kind, "path": path if kind != "store" else "", "name": "", "description": "",
            "company": "", "permission": permission, "start": start, "stop": None if now else start + 60, "now": now}


def data(*capabilities):
    rest = [capability(c) for c in privacy.CAPABILITIES if c not in [x["id"] for x in capabilities]]
    return {"system": "windows", "capabilities": list(capabilities) + rest}


def test_says_who_is_using_the_microphone_now():
    told = privacy.tell(data(capability("microphone", app(path="C:\\x\\Discord.exe", now=True))), "en")
    assert told["headline"] == "Discord is using the microphone right now"
    first = told["sections"][0]["apps"][0]
    assert first["now"] and first["when"] == "Right now"


def test_nothing_in_use_tells_the_last_one():
    told = privacy.tell(data(capability("webcam", app(path="C:\\x\\obs64.exe", ago=3 * 86400 + 3600))), "es")
    assert told["headline"].startswith("Ahora mismo nada")
    assert "hace 3 días" in told["summary"]


def test_switches_and_rules():
    told = privacy.tell(data(capability("webcam", device="deny"), capability("microphone", desktop="deny", policy=2)),
                        "en")
    webcam, microphone = told["sections"][0], told["sections"][1]
    assert webcam["switches"][0]["level"] == "critical"
    assert [s["level"] for s in microphone["switches"]] == ["critical", "warning"]


def test_store_apps_without_permission_or_use_are_left_out():
    quiet = {"id": "A.B_x", "kind": "store", "path": "", "name": "", "description": "", "company": "",
             "permission": None, "start": None, "stop": None, "now": False}
    told = privacy.tell(data(capability("location", quiet, app("store", key="Contoso.WeatherApp_x", ago=60,
                                                               permission="allow"))), "en")
    apps = told["sections"][0]["apps"]
    assert [a["name"] for a in apps] == ["Weather App"]


def test_in_use_only_counts_if_the_program_is_open():
    running = {os.path.normcase("C:\\Apps\\zoom.exe"),
               "c:\\program files\\windowsapps\\contoso.app_1.0_x64__abc\\a.exe"}
    assert privacy._still_open({"kind": "desktop", "path": "C:\\Apps\\Zoom.exe", "id": ""}, running) == (
        os.path.normcase("C:\\Apps\\Zoom.exe") in running)
    assert privacy._still_open({"kind": "store", "path": "", "id": "Contoso.App_abc"}, running)
    assert not privacy._still_open({"kind": "store", "path": "", "id": "Other.App_abc"}, running)


def test_windows_time():
    assert privacy._time(116444736000000000 + 10**7 * 100) == 100
    assert privacy._time(0) is None


@pytest.mark.skipif(sys.platform == "win32", reason="Linux folders")
def test_linux_sees_who_holds_the_camera(tmp_path):
    process = tmp_path / "123"
    (process / "fd").mkdir(parents=True)
    (process / "comm").write_text("cheese\n")
    os.symlink("/dev/video0", process / "fd" / "5")
    found = privacy._linux(str(tmp_path))
    assert [a["name"] for a in found[0]["apps"]] == ["cheese"]
    told = privacy.tell({"system": "linux", "capabilities": found}, "en")
    assert "camera" in told["headline"] and len(told["notes"]) == 2


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("privacy.")}
    assert en == {k for k in texts.texts("es") if k.startswith("privacy.")}


def test_looks_at_this_computer_and_the_sample_has_its_shape():
    real, made = privacy.look(), sample.look()
    assert set(real) == set(made)
    assert [c["id"] for c in real["capabilities"]] == [c["id"] for c in made["capabilities"]]
    for c in real["capabilities"]:
        for a in c["apps"]:
            assert set(a) == set(made["capabilities"][0]["apps"][0])
    assert privacy.tell(made, "es")["headline"].startswith("Discord")
