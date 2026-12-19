"""Tests of "What are all these services, and do I need them?"."""
import pytest

from pcscopio import services, texts
from tools.sample import services as sample

UNITS = """\
cups.service                 loaded    active   running CUPS Scheduler
bluetooth.service            loaded    inactive dead    Bluetooth service
oldtool.service              loaded    failed   failed  Old Tool Agent
getty@tty1.service           loaded    active   running Getty on tty1
apport.service               loaded    active   exited  automatic crash report generation
nothere.service              not-found inactive dead    nothere.service
"""
FILES = """\
cups.service          enabled  enabled
bluetooth.service     disabled enabled
oldtool.service       enabled  enabled
getty@.service        static   -
apport.service        enabled  enabled
mystery.service       enabled  enabled
"""


def test_explanations_are_complete():
    seen = set()
    for entry in services.known():
        assert entry["system"] in ("windows", "linux", "any") and entry["kind"] in ("windows", "system", "program")
        assert entry["verdict"] in ("needed", "optional", "if_used")
        assert ("use" in entry) == (entry["verdict"] == "if_used")
        for field in ("what", "use", "warn", "title"):
            if field in entry:
                assert entry[field]["en"].strip() and entry[field]["es"].strip(), entry["names"]
                assert "—" not in entry[field]["en"] + entry[field]["es"]
        for name in entry["match"]:
            assert (entry["system"], name) not in seen, name
            seen.add((entry["system"], name))
    assert len(services.known()) >= 60


@pytest.mark.parametrize("name, system, expected", [
    ("Spooler", "windows", "Spooler"), ("spooler", "windows", "Spooler"), ("CDPUserSvc_3c5a1", "windows", "CDPSvc"),
    ("GoogleUpdaterService160.0.8193.0", "windows", "gupdate"), ("cups.service", "linux", "cups"),
    ("getty@tty1", "linux", "systemd-logind"), ("systemd-resolved", "linux", "NetworkManager"),
    ("Tailscale", "windows", "tailscaled"), ("cups", "windows", None), ("MadeUpService", "windows", None)])
def test_explain(name, system, expected):
    entry = services.explain(name, system)
    assert (entry["names"][0] if entry else None) == expected


def test_binary_name():
    assert services._binary_name("530070006F006F006C00650072000000") == "Spooler"
    assert services._binary_name("zz") == ""


def test_problems_come_first():
    told = services.tell(sample.look(), "en")
    assert told["level"] == "warning" and told["headline"] == "2 services of your programs have problems"
    assert [f["id"] for f in told["findings"]] == ["missing", "failing", "unknown"]
    assert told["findings"][0]["ids"] == ["PhotoEditorUpdate"]
    assert [g["id"] for g in told["groups"]] == ["unknown", "programs", "system"]
    left = next(i for g in told["groups"] for i in g["items"] if i["name"] == "PhotoEditorUpdate")
    assert left["verdict_text"] == "" and "services.msc" in left["how"] and "sc delete" in left["how"]
    user = next(i for g in told["groups"] for i in g["items"] if i["name"].startswith("CDPUserSvc"))
    assert user["title"] == "Connected Devices Platform User Service" and user["verdict"] == "optional"


def test_unknown_is_never_called_safe():
    for lang in ("en", "es"):
        told = services.tell(sample.look(), lang)
        for item in (i for g in told["groups"] for i in g["items"] if i["group"] == "unknown"):
            assert item["verdict"] in ("unknown", "missing") and item["level"] != "ok"
            assert "safe" not in item["verdict_text"] and "segur" not in item["verdict_text"]


def test_a_quiet_computer():
    data = sample.look()
    data["services"] = [s for s in data["services"] if s["group"] != "unknown" and not s["errors"]]
    told = services.tell(data, "es")
    assert told["level"] == "ok" and told["headline"].startswith("Hay 11 servicios funcionando")
    assert not any(f["level"] == "warning" for f in told["findings"])


def test_a_switched_off_leftover_is_not_a_problem():
    data = sample.look()
    data["services"] = [dict(s, start="disabled") if s["missing"] else s for s in data["services"]
                        if s["name"] != "PrinterToolsMonitor"]
    told = services.tell(data, "en")
    assert told["level"] == "unknown" and told["findings"][0]["level"] == "ok"


def test_linux_units(tmp_path, monkeypatch):
    monkeypatch.setattr(services, "_missing", lambda path: "oldtool" in path)  # the same on Windows and Linux
    system = tmp_path / "usr/lib/systemd/system"
    system.mkdir(parents=True)
    own = tmp_path / "etc/systemd/system"
    own.mkdir(parents=True)
    (system / "cups.service").write_text("[Service]\nExecStart=/usr/sbin/cupsd -l\n")
    (system / "bluetooth.service").write_text("[Service]\nExecStart=/usr/libexec/bluetooth/bluetoothd\n")
    (system / "getty@.service").write_text("[Service]\nExecStart=-/sbin/agetty -o '-p -- \\\\u' %I $TERM\n")
    (system / "apport.service").write_text("[Service]\nExecStart=/usr/share/apport/apport --start\n")
    (own / "oldtool.service").write_text("[Service]\nExecStart=" + str(tmp_path / "opt/oldtool/agent") + "\n")
    (tmp_path / "opt/mystery").mkdir(parents=True)
    (tmp_path / "opt/mystery/run").write_text("")
    (own / "mystery.service").write_text("[Service]\nExecStart=" + str(tmp_path / "opt/mystery/run") + "\n")
    found = {s["name"]: s for s in services.read_units(UNITS, FILES, tmp_path)}
    assert set(found) == {"cups", "bluetooth", "oldtool", "getty@tty1", "apport", "mystery"}
    assert found["cups"]["state"] == "running" and found["cups"]["start"] == "auto"
    assert found["cups"]["group"] == "system" and found["cups"]["program"] == "/usr/sbin/cupsd"
    assert found["getty@tty1"]["program"] == "/sbin/agetty" and found["getty@tty1"]["on_demand"]
    assert found["bluetooth"]["start"] == "manual" and found["apport"]["state"] == "done"
    old = found["oldtool"]
    assert old["state"] == "failed" and old["errors"] == 1 and old["group"] == "unknown"
    assert found["mystery"]["state"] == "stopped" and found["mystery"]["title"] == "mystery"
    assert old["missing"] and not found["mystery"]["missing"]
    told = services.tell({"windows": False, "admin": False, "failed": False, "days": 7,
                          "services": list(found.values())}, "en")
    assert told["headline"].startswith('"Old Tool Agent" has a problem')
    oldtool = next(i for g in told["groups"] for i in g["items"] if i["name"] == "oldtool")
    assert "systemctl status oldtool.service" in oldtool["how"]
    cups = next(i for g in told["groups"] for i in g["items"] if i["name"] == "cups")
    assert "sudo systemctl disable --now cups.service" in cups["how"] and cups["link"] == "printer"


def test_without_systemctl(monkeypatch):
    monkeypatch.setattr(services.shutil, "which", lambda name: None)
    if not services.WINDOWS:
        data = services.look()
        assert data["failed"] and data["services"] == []
        assert services.tell(data, "en")["headline"] == "I couldn't read the list of services"


def test_both_languages_have_the_same_keys():
    en = {k for k in texts.texts("en") if k.startswith("services.")}
    es = {k for k in texts.texts("es") if k.startswith("services.")}
    assert en == es
    for lang in ("en", "es"):
        own = texts.json.loads((texts.DATA / "texts" / lang / "services.json").read_text("utf-8"))
        assert all(k.startswith("services.") for k in own)


@pytest.mark.skipif(not services.WINDOWS, reason="the Service Control Manager is Windows'")
def test_real_windows_services():
    data = services.look()
    assert not data["failed"] and len(data["services"]) > 50
    names = [s["name"].lower() for s in data["services"]]
    assert len(names) == len(set(names)) and "rpcss" in names
    rpc = next(s for s in data["services"] if s["name"].lower() == "rpcss")
    assert rpc["state"] == "running" and rpc["group"] == "system"


def test_the_sample_has_the_same_shape():
    real, data = services.look(), sample.look()
    assert set(real) == set(data)
    for item in real["services"][:20]:
        assert set(item) == set(data["services"][0])
    services.tell(real, "en")
    services.show(services.tell(data, "es"), "es", True)
