"""Tests of "Why doesn't the camera work?"."""
import copy
import json
import os

import pytest

from pcscopio import _devices, camera, texts
from tools.sample import camera as sample


def told(change=None, lang="en"):
    data = copy.deepcopy(sample.look())
    if change:
        change(data)
    return camera.tell(data, lang)


def free(data):
    data["apps"][0]["now"] = False
    data["apps"][0]["stop"] = data["apps"][0]["start"] + 60


def test_the_sample_names_the_program_holding_the_camera():
    result = told()
    assert result["headline"] == "Using the camera right now: Discord" and result["level"] == "warning"
    assert result["apps"][0] == {"name": "Discord", "when": "Right now", "now": True}
    assert [c["name"] for c in result["cameras"]] == ["Integrated Webcam"]  # the unplugged one isn't listed


@pytest.mark.parametrize("change, headline", [
    (lambda d: d["cameras"][0].update(problem=22), "Integrated Webcam is switched off"),
    (lambda d: d["cameras"][0].update(problem=28), "Integrated Webcam: It has no driver"),
    (lambda d: d["cameras"][0].update(present=False), "The camera isn't connected now"),
    (lambda d: d.update(cameras=[]), "I can't find any camera"),
    (lambda d: d.update(frameserver=4), "A service that cameras need is disabled"),
    (lambda d: d["switches"].update(apps="deny"), "Apps aren't allowed to use the camera"),
    (lambda d: d["switches"].update(desktop="deny"), "Desktop programs aren't allowed to use the camera"),
    (lambda d: d["switches"].update(device="deny"), "Camera access is off for the whole computer"),
    (lambda d: d["switches"].update(policy=2), "Your organization blocks the camera"),
])
def test_finds_why_the_camera_does_not_work(change, headline):
    def both(data):
        free(data)
        change(data)
    result = told(both)
    assert result["headline"] == headline and result["level"] == "critical"


def test_problem_codes_come_from_the_problems_screen():
    from pcscopio import problems
    result = told(lambda d: d["cameras"][0].update(problem=28))
    assert problems.codes()["28"]["en"][1] in [c["detail"] for c in result["checks"]]


def test_a_free_camera_is_never_called_fine_and_the_cover_is_always_mentioned():
    def only_allowed(data):
        free(data)
        data["apps"] = [a for a in data["apps"] if a["permission"] != "deny"]
    result = told(only_allowed)
    assert result["headline"] == "I see nothing stopping Integrated Webcam"
    assert any(c["level"] == "unknown" and "cover" in c["title"] for c in result["checks"])
    assert "safe" not in json.dumps(result).lower() and "fine" not in json.dumps(result).lower()


def test_apps_denied_one_by_one_are_named():
    result = told(free)
    assert result["headline"] == "If the camera fails in WhatsApp: they aren't allowed to use it"


def test_only_a_virtual_camera():
    def virtual(data):
        free(data)
        data["cameras"] = [sample._camera("ROOT\\IMAGE\\0000", "OBS Virtual Camera", virtual=True, driver="")]
    checks = [c["title"] for c in told(virtual)["checks"]]
    assert checks[:2] == ["I can't find any camera", "The only camera here is made by a program"]


def linux_data(**changes):
    data = {"system": "linux", "cameras": [camera._camera("video0", "HD Webcam", driver="uvcvideo", readable=True,
                                                         nodes=["/dev/video0", "/dev/video1"])],
            "unbound": [], "frameserver": None, "switches": None, "apps": [], "group": None}
    data.update(changes)
    return data


def test_linux_checks():
    result = camera.tell(linux_data(), "en")
    assert result["headline"] == "I see nothing stopping HD Webcam"
    assert any(c["title"] == "I only see your own programs" for c in result["checks"])
    closed = linux_data(group={"exists": True, "member": False, "listed": True})
    closed["cameras"][0]["readable"] = False
    assert camera.tell(closed, "en")["headline"] == "You aren't allowed to open HD Webcam until you sign in again"
    loose = camera.tell(linux_data(cameras=[], unbound=["USB Camera"]), "en")
    assert loose["headline"] == "The camera has no driver"
    held = linux_data(apps=[{"id": "/usr/bin/cheese", "kind": "desktop", "path": "/usr/bin/cheese", "name": "cheese",
                             "description": "", "company": "", "permission": None, "start": None, "stop": None,
                             "now": True}])
    assert camera.tell(held, "en")["headline"].startswith("Using the camera right now: ")


def test_reads_linux_files(tmp_path):
    for n in (0, 1):
        folder = tmp_path / "v4l" / f"video{n}"
        folder.mkdir(parents=True)
        (folder / "name").write_text("HD Webcam\n")
    usb = [{"id": "1-2", "vid": "0c45", "pid": "6366", "maker": "", "product": "", "class": "ef",
            "removable": "fixed",
            "parts": [{"class": "0e", "sub": "01", "protocol": "00", "name": "", "driver": None}]}]
    found = camera._linux_cameras(str(tmp_path / "v4l"), str(tmp_path))
    assert len(found) == 2 and found[0]["name"] == "HD Webcam" and found[0]["readable"] is False
    assert camera._unbound(usb) == [_devices.vendor("0c45") or "USB 0c45:6366"]  # named by its maker if known


@pytest.mark.skipif(os.name != "nt", reason="Windows' device list")
def test_scanners_are_not_cameras():
    base = {"told": "", "present": True, "problem": None, "hardware": []}
    devices = [dict(base, id="USB\\A", name="HP Scanner", cls="Image", service="usbscan"),
               dict(base, id="USB\\B", name="USB Video Device", cls="Image", service="usbvideo"),
               dict(base, id="SWD\\C", name="Windows Virtual Camera", cls="Camera", service=None)]
    found = camera._windows_cameras(devices)
    assert [(c["name"], c["virtual"]) for c in found] == [("USB Video Device", False), ("Windows Virtual Camera", True)]


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("camera.")}
    assert en == {k for k in texts.texts("es") if k.startswith("camera.")}


def test_the_sample_has_the_shape_of_the_real_thing():
    real, made_up = camera.look(), sample.look()
    assert set(real) == set(made_up)
    for c in real["cameras"] + made_up["cameras"]:
        assert set(c) == set(made_up["cameras"][0])
    for a in real["apps"] + made_up["apps"]:
        assert set(a) == set(made_up["apps"][0])
    for lang in texts.LANGUAGES:
        json.dumps(camera.tell(made_up, lang))


def test_reads_this_computer_without_failing(capsys):
    data = camera.look()
    for lang in texts.LANGUAGES:
        camera.show(camera.tell(data, lang), lang, True)
    assert capsys.readouterr().out
