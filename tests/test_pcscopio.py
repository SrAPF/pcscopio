"""Tests. Run them with:  python -m pytest"""
import http.client
import json
import os
import pathlib
import re
import subprocess
import sys
import threading
import time
import urllib.parse

import psutil
import pytest

from pcscopio import catalog, disk, doctor, explain, networks, server, texts, windows
from pcscopio.monitor import WINDOWS, Monitor

CLOSE = {"safe", "save", "feature", "returns", "no"}
KINDS = {"keep", "app", "depends", "yours", "clean"}
SOURCE = pathlib.Path(texts.__file__).parent


@pytest.fixture(scope="module")
def monitor():
    return Monitor()


# ---------- texts ----------

def test_both_languages_say_the_same():
    en, es = texts.texts("en"), texts.texts("es")
    assert en.keys() == es.keys()
    for key in en:
        assert set(re.findall(r"{\w+}", en[key])) == set(re.findall(r"{\w+}", es[key])), key


def test_every_text_the_page_asks_for_exists():
    page = (SOURCE / "web" / "app.js").read_text("utf-8") + (SOURCE / "web" / "index.html").read_text("utf-8")
    for key in re.findall(r'"((?:ui|step)\.[\w.]*\w)"', page):
        assert key in texts.texts("en"), key


def test_every_screen_is_complete():
    from pcscopio.screens import GROUPS, MODULES, SCREENS
    menu = [name for names in GROUPS.values() for name in names]
    assert len(menu) == len(set(menu))
    assert set(SCREENS) <= set(menu)
    words = texts.texts("en")
    for name in menu:
        assert f"ui.tab.{name}" in words, name
        for lang in texts.LANGUAGES:  # the sentence the page's search looks in
            assert texts.texts(lang).get(f"ui.about.{name}"), (name, lang)
    for group in GROUPS:
        assert f"ui.group.{group}" in words, group
    for name in SCREENS:
        module = SOURCE / (MODULES.get(name, name) + ".py")
        assert module.exists() and (SOURCE / "web" / f"{name}.js").exists(), name
        assert f"function {name}View" in (SOURCE / "web" / f"{name}.js").read_text("utf-8"), name
        for lang in texts.LANGUAGES:
            assert (SOURCE / "data" / "texts" / lang / f"{name}.json").exists(), (name, lang)
        assert not (SOURCE / "web" / f"{name}.css.part").exists(), name  # merged into style.css


def test_console_without_a_width(monkeypatch, capsys):
    from pcscopio import console

    def no_width(*_):
        raise OSError(6, "The handle is invalid")  # Windows' NUL device: "a console", but without a size
    monkeypatch.setattr(console.os, "get_terminal_size", no_width)
    monkeypatch.setattr(console.sys.stdout, "isatty", lambda: True)
    console.paragraph("word " * 40)
    assert max(len(line) for line in capsys.readouterr().out.splitlines()) <= 90


def test_every_data_file_is_installed():
    """pip only copies the files that pyproject.toml lists; a new folder of data must be added there."""
    import fnmatch
    text = (SOURCE.parent / "pyproject.toml").read_text("utf-8")
    patterns = re.findall(r'"([^"]+)"', re.search(r"^pcscopio = \[(.*)\]$", text, re.M).group(1))
    for path in list((SOURCE / "data").rglob("*")) + list((SOURCE / "web").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            name = path.relative_to(SOURCE).as_posix()
            assert any(fnmatch.fnmatch(name, p) and name.count("/") == p.count("/") for p in patterns), name


def test_numbers_and_times():
    assert texts.size(1.5 * 2**30, "en") == "1.5 GB"
    assert texts.size(1.5 * 2**30, "es") == "1,5 GB"
    assert texts.size(300 * 2**20, "en") == "300 MB"
    assert texts.size(1023 * 2**20, "en") == "1.0 GB"
    assert texts.duration(30, "en") == "1 minute"
    assert texts.duration(3 * 86400, "es") == "3 días"
    assert texts.country("ES", "en") == "Spain"
    assert texts.country("ES", "es") == "España"


def test_english_is_the_default():
    def run(*arguments):
        return subprocess.run([sys.executable, "-m", "pcscopio", *arguments], capture_output=True, cwd=SOURCE.parent,
                              env=dict(os.environ, LANG="es_ES.UTF-8", PYTHONIOENCODING="utf-8")).stdout.decode()
    assert "what your computer is doing" in run("--help")
    assert "qué está haciendo tu ordenador" in run("--help", "--lang", "es")


# ---------- catalogue ----------

def _files(folder):
    for file in (texts.DATA / folder).glob("*.json"):
        for entry in json.loads(file.read_text("utf-8")):
            yield f"{file.name}: {entry.get('id')}", entry


def _check_texts(where, entry, required, optional):
    for field in required + [f for f in optional if f in entry]:
        assert entry[field]["en"].strip() and entry[field]["es"].strip(), f"{where}, {field}"


def test_every_program_entry_is_complete():
    seen = set()
    for where, entry in _files("programs"):
        assert entry["id"] not in seen, f"{where} is repeated"
        seen.add(entry["id"])
        assert entry["if_closed"] in CLOSE, where
        assert "category." + entry["category"] in texts.texts("en"), where
        assert entry["executables"], where
        _check_texts(where, entry, ["name", "what"], ["note", "network"])


def test_no_executable_is_in_two_entries():
    owners = {}
    for entry in catalog.catalog().entries.values():
        for name in {e.lower() for e in entry["executables"]}:
            assert name not in owners, f"{name}: {owners.get(name)} and {entry['id']}"
            owners[name] = entry["id"]


def test_finding_programs():
    c = catalog.catalog()
    assert c.find("CHROME.EXE")["id"] == "chrome"
    assert c.find("systemd-resolved")["id"] == "systemd-services"
    assert c.find("python3.12")["id"] == "python"
    assert c.find("something-that-does-not-exist.exe") is None


@pytest.mark.skipif(not WINDOWS, reason="the paths are from Windows")
def test_a_svchost_outside_windows_is_reported():
    entry = catalog.catalog().find("svchost.exe")
    good = [os.path.expandvars(p) for p in (r"%WINDIR%\System32\svchost.exe", r"%WINDIR%\syswow64\SVCHOST.exe")]
    assert not catalog.misplaced(entry, good)
    assert catalog.misplaced(entry, [r"C:\Users\x\svchost.exe"])
    assert catalog.misplaced(entry, [os.path.expandvars(r"%WINDIR%Fake\svchost.exe")])


# ---------- addresses ----------

def test_who_owns_an_address():
    assert networks.place("127.0.0.1")[0] == networks.place("::1")[0] == "self"
    assert networks.place("192.168.1.1")[0] == networks.place("fe80::1%12")[0] == "local"
    assert networks.place("100.100.1.1")[0] == "private"
    assert "Google" in networks.place("8.8.8.8")[1]
    assert networks.place("::ffff:8.8.8.8") == networks.place("8.8.8.8")
    assert "Google" in networks.place("2001:4860:4860::8888")[1]
    assert networks.place("255.255.255.254")[1:] == ("", "")


# ---------- network doctor ----------

@pytest.mark.parametrize("computer,router,exit,dns,web,expected", [
    (1, 1, 1, 1, 1, "all_ok"),
    (1, None, 1, 1, 1, "all_ok"),      # the router doesn't answer pings, but there is internet
    (1, 1, 0, 1, 1, "all_ok"),         # company network: no direct way out, but browsing works
    (0, 0, 0, 0, 0, "computer"),
    (1, None, 0, 0, 0, "router"),
    (1, 1, 0, 0, 0, "provider"),
    (1, 1, 1, 0, 0, "dns"),
    (1, 1, 1, 1, 0, "web"),
])
def test_verdict(computer, router, exit, dns, web, expected):
    values = zip(doctor.STEPS, (computer, router, exit, dns, web))
    assert doctor.verdict({step: {"ok": v} for step, v in values}) == expected


def test_verdict_with_nuances():
    fine = {step: {"ok": True} for step in doctor.STEPS}
    assert doctor.verdict(dict(fine, dns={"ok": False, "another_answers": True})) == "your_dns"
    assert doctor.verdict(dict(fine, web={"ok": False, "reason": "replaced"})) == "portal"


def test_every_doctor_result_has_its_sentence():
    for verdict in ("all_ok", "computer", "router", "provider", "dns", "your_dns", "portal", "web"):
        assert explain.internet_step({"verdict": verdict}, "en")["detail"]
    for step, reasons in {"computer": ["disconnected", "no_address"], "exit": [None], "dns": [None],
                          "router": ["no_router", "vpn", "silent"], "web": ["no_answer", "replaced"]}.items():
        assert explain.internet_step({"step": step, "ok": True, "detail": {}}, "en")["text"]
        for reason in reasons:
            detail = {"reason": reason} if reason else {}
            assert explain.internet_step({"step": step, "ok": False, "detail": detail}, "en")["text"]


# ---------- this computer ----------

@pytest.mark.parametrize("lang", texts.LANGUAGES)
def test_looks_at_this_computer(monitor, lang):
    programs = explain.programs(monitor.programs(), lang)
    assert any(p["id"] == "python" for p in programs)  # these very tests
    assert all(p["name"] and p["what"] and p["memory"] >= 0 for p in programs)
    status = explain.status(monitor.status(), lang)
    assert status["headline"] and len(status["sentences"]) >= 3
    assert explain.connections(monitor.connections(), lang)["headline"]


def _fake_status(memory=40, cpu=5, free=50, days=1):
    group = {"id": "chrome", "entry": catalog.catalog().entries["chrome"], "memory": 2**31, "cpu": float(cpu),
             "description": "", "executables": ["chrome.exe"]}
    return {"memory": {"total": 2**33, "used": 2**33 * memory // 100, "percent": memory}, "cpu": cpu,
            "disks": [{"name": "C:", "total": 100 * 2**30, "free": free * 2**30}],
            "uptime": days * 86400, "battery": None, "groups": {"chrome": group}}


def test_the_worst_goes_first():
    assert explain.status(_fake_status(), "en")["headline"] == "Everything looks fine"
    s = explain.status(_fake_status(memory=80, free=2), "en")
    assert s["level"] == "critical"
    assert s["sentences"][0]["topic"] == "disk" and s["sentences"][0]["tip"]
    assert "Google Chrome" in s["sentences"][1]["tip"]
    assert "2" in s["headline"]


# ---------- disk ----------

def test_every_folder_entry_is_complete():
    entries = json.loads((texts.DATA / "folders.json").read_text("utf-8"))
    assert len({e["id"] for e in entries}) == len(entries)
    for entry in entries:
        assert entry["kind"] in KINDS and "folder." + entry["kind"] in texts.texts("en"), entry["id"]
        assert entry.get("windows") or entry.get("linux"), entry["id"]
        assert "how" in entry or not entry.get("recoverable"), entry["id"]
        _check_texts(entry["id"], entry, ["name", "what"], ["how"])


@pytest.mark.parametrize("system,path,expected", [
    ("windows", "Windows/WinSxS", "winsxs"),
    ("windows", "Users/ana/AppData/Local/Temp", "temp"),
    ("windows", "Users/ana/AppData/Local/Google/Chrome/User Data/Default/Cache", "browser-cache"),
    ("windows", "Users/ana/OneDrive - Work", "onedrive"),
    ("windows", "Games/Steam/steamapps", "games"),
    ("windows", "Projects/Windows", None),
    ("linux", "home/ana/.cache", "linux-cache"),
    ("linux", "srv/app/node_modules", "node-modules"),
    ("linux", "mnt/usr", None),
])
def test_recognises_folders(system, path, expected):
    entry = disk.known_folders(system).folder(path.lower().split("/"))
    assert (entry and entry["id"]) == expected


def _write(path, size, days_old=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))
    when = time.time() - days_old * 86400
    os.utime(path, (when, when))


@pytest.fixture
def small_disk(tmp_path):
    big = 60 * 2**20
    user = tmp_path / "Users" / "ana"
    _write(user / "AppData" / "Local" / "Temp" / "pip" / "cache" / "a.bin", big)
    _write(user / "Downloads" / "old.iso", big, days_old=200)
    _write(user / "Downloads" / "new.zip", 2**20)
    _write(tmp_path / "loose.bin", 2**20)
    scan = disk.Scan(str(tmp_path), disk.known_folders("windows")).start()
    assert scan.wait(30) and scan.state == "done"
    return scan


def _about(value, expected):
    return abs(value - expected) < 2**17  # on Linux the space really used is rounded up to whole blocks


def test_adds_up_a_disk(small_disk):
    assert small_disk.files == 4
    assert _about(small_disk.root.size, 122 * 2**20)
    assert _about(small_disk.root.loose, 2**20)
    assert _about(small_disk.find(["Users", "ana", "Downloads"]).size, 61 * 2**20)
    # What is inside "Temp" counts once, and recent downloads don't count.
    assert set(small_disk.cleanable) == {"temp", "downloads"}
    assert all(_about(size, 60 * 2**20) for _, size in small_disk.cleanable.values())


def test_explains_a_folder(small_disk):
    top = explain.disk(small_disk, [], "en")
    assert [c["name"] for c in top["children"]] == ["Users", "Loose files"]
    assert len(top["cleanable"]["list"]) == 2 and "120 MB" in top["cleanable"]["title"]
    assert "installer" in next(f for f in top["biggest"] if f["name"] == "old.iso")["what"]
    inside = explain.disk(small_disk, ["Users", "ana", "AppData", "Local", "Temp", "pip"], "en")
    assert "Your temporary files" in inside["folder"]["what"]
    assert explain.disk(small_disk, ["does", "not", "exist"], "en")["folder"]["parts"] == []


def test_does_not_follow_links(tmp_path):
    _write(tmp_path / "real" / "a.bin", 2**20)
    link = tmp_path / "link"
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(tmp_path / "real")], check=True, capture_output=True)
    else:
        link.symlink_to(tmp_path / "real")
        os.link(tmp_path / "real" / "a.bin", tmp_path / "same.bin")
    scan = disk.Scan(str(tmp_path)).start()
    assert scan.wait(30) and _about(scan.root.size, 2**20)


def test_can_be_stopped(tmp_path):
    for i in range(300):
        (tmp_path / str(i)).mkdir()
    scan = disk.Scan(str(tmp_path)).start()
    scan.stop()
    assert scan.wait(5) and scan.state in ("stopped", "done")


# ---------- server ----------

@pytest.fixture
def running():
    s = server.Server()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def _ask(s, path, key=None, host=None, method="GET"):
    connection = http.client.HTTPConnection("127.0.0.1", s.port, timeout=30)
    headers = {"Host": host or f"127.0.0.1:{s.port}"}
    if key:
        headers["X-PCscopio"] = key
    connection.request(method, path, headers=headers)
    r = connection.getresponse()
    return r.status, r.read()


def test_nobody_else_can_read_the_data(running):
    assert _ask(running, "/")[0] == 200
    assert _ask(running, "/api/programs")[0] == 403
    assert _ask(running, "/api/programs", "another-key")[0] == 403
    assert _ask(running, "/api/programs", "ñ")[0] == 403
    # A malicious website that points its name to 127.0.0.1 arrives with its own Host.
    assert _ask(running, "/api/programs", running.key, "evil.example")[0] == 403
    assert _ask(running, "/../texts.py")[0] == 404
    assert _ask(running, "/api/quit", running.key)[0] == 404  # quitting needs POST


def test_answers_in_both_languages(running):
    status, body = _ask(running, "/api/texts", running.key)
    assert status == 200 and json.loads(body)["ui.nav.disk"] == "What takes up space?"
    status, body = _ask(running, "/api/texts?lang=es", running.key)
    assert status == 200 and json.loads(body)["ui.nav.disk"] == "¿Qué ocupa tanto?"
    status, body = _ask(running, "/api/status", running.key)
    assert status == 200 and json.loads(body)["programs"]


def test_only_opens_folders_it_has_seen(running, small_disk, monkeypatch):
    opened = []
    monkeypatch.setattr(disk, "open_folder", lambda path: opened.append(path) or True)

    def open_it(*parts):
        query = urllib.parse.urlencode([("p", p) for p in parts])
        return json.loads(_ask(running, "/api/disk/open?" + query, running.key, method="POST")[1])["ok"]

    assert not open_it("Users")  # nothing scanned yet
    running.scan = small_disk
    assert open_it("Users", "ana")
    assert not open_it("..", "..")
    assert not open_it("Users", "ana", "Downloads", "old.iso")
    assert opened == [os.path.join(small_disk.path, "Users", "ana")]
    assert json.loads(_ask(running, "/api/disk/look?disk=nope", running.key, method="POST")[1]) == {"ok": False}


def test_screens_only_open_folders_they_found(running, monkeypatch, tmp_path):
    from pcscopio import duplicates
    opened = []
    monkeypatch.setattr(disk, "open_folder", lambda path: opened.append(path) or True)
    monkeypatch.setattr(duplicates, "_found", {str(tmp_path)})

    def open_it(screen, folder):
        query = urllib.parse.urlencode([("folder", folder)])
        status, body = _ask(running, f"/api/{screen}/open?" + query, running.key, method="POST")
        return status, status == 200 and json.loads(body)["ok"]

    assert open_it("duplicates", str(tmp_path)) == (200, True)
    assert open_it("duplicates", str(tmp_path.parent)) == (200, False)
    assert open_it("memory", str(tmp_path)) == (200, False)  # a screen that opens nothing
    assert open_it("nothing", str(tmp_path))[0] == 404
    assert opened == [str(tmp_path)]


@pytest.mark.skipif(not WINDOWS, reason="only Windows tells private memory this way")
def test_shared_memory_is_not_counted_twice():
    own = windows.private_memory()
    process = psutil.Process()
    assert 0 < own[process.pid] < process.memory_info().rss
    assert sum(own.values()) < psutil.virtual_memory().total
