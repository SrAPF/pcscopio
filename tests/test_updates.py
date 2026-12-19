"""Tests of "What did each update bring?"."""
import json
import re
import time

import pytest

from pcscopio import texts, updates
from pcscopio.monitor import WINDOWS
from tools.sample import updates as sample

NOW = 1797400000
DAY = 86400


def entry(title, days=1, result=2, code=0, products=(), kb=None):
    if kb is None:
        found = re.search(r"KB(\d+)", title)
        kb = found.group(1) if found else ""
    return {"title": title, "kb": kb, "on": NOW - days * DAY, "result": result, "code": code,
            "products": list(products)}


def data(history=(), installed=(), restart=False, paused=""):
    return {"system": "windows", "build": 22631, "revision": 4602, "version": "23H2", "restart": restart,
            "paused": paused, "history_read": True, "history": list(history), "installed": list(installed)}


@pytest.mark.parametrize("title, products, expected", [
    ("2026-12 Actualización de seguridad (KB5143579) (26300.10251)", [], "windows"),
    ("2026-12 Cumulative Update for Windows 11 Version 23H2 (KB5071234) (22631.4602)", [], "windows"),
    ("Windows 11, version 24H2", ["Windows 11"], "feature"),
    ("2026-11 .NET 8.0.34 Security Update for x64 Client (KB5135243)", [], "dotnet"),
    ("Actualización de inteligencia de seguridad - KB2267602 (versión 1.467.70.0)", [], "definitions"),
    ("Update for antimalware platform - KB4052623 (Version 4.18.26110.10)", [], "security_app"),
    ("Herramienta de eliminación de software malintencionado de Windows x64, v5.148 (KB890830)", [], "msrt"),
    ("9NBLGGH4LS1F-Microsoft.StorePurchaseApp", [], "store"),
    ("Lenovo System Driver Update (26.10.0.6)", [], "driver"),
    ("Realtek - Net - 11.19.602.2025", [], "driver"),
    ("Update for Microsoft Office 2010 (KB2589339) 64-Bit Edition", ["Office 2010"], "office"),
    ("Something new (KB5000001)", [], "other_kb"),
    ("Something new", [], "other"),
])
def test_kind(title, products, expected):
    assert updates.kind(entry(title, products=products)) == expected


def test_groups_and_last_update():
    told = updates.tell(data([entry("2026-12 Update (KB5100001) (22631.4602)", days=5),
                              entry("x - KB2267602 (1.2.3.4)", days=0), entry("x - KB2267602 (1.2.3.3)", days=1)],
                             installed=[{"kb": "5100001", "description": "Security Update", "on": NOW - 5 * DAY},
                                        {"kb": "5000002", "description": "Security Update", "on": NOW - 9 * DAY}]),
                        "en", now=NOW)
    kinds = [g["kind"] for g in told["groups"]]
    assert kinds == ["windows", "security", "definitions"]
    assert told["groups"][0]["items"][0]["link"] == "https://support.microsoft.com/help/5100001"
    assert told["groups"][-1]["items"][0]["link"] == "" and told["groups"][-1]["count"] == 2
    assert told["level"] == "ok" and "5 days" in told["headline"]


@pytest.mark.parametrize("days, level", [(10, "ok"), (50, "warning"), (120, "critical")])
def test_judges_how_old_the_last_update_is(days, level):
    assert updates.tell(data([entry("u (KB5100001) (22631.4602)", days=days)]), "en", now=NOW)["level"] == level


def test_nothing_read_is_unknown():
    told = updates.tell(data(), "es", now=NOW)
    assert told["level"] == "unknown" and told["groups"] == []


def test_failures_fixed_later_are_not_shown():
    history = [entry("u (KB5100001) (22631.4602)", days=5, result=4, code=0x80240034),
               entry("u (KB5100001) (22631.4602)", days=4),
               entry("v (KB5100002) (22631.4603)", days=2, result=4, code=0x80070070),
               entry("9NBLGGH4LS1F-Microsoft.StorePurchaseApp", days=2, result=4, code=0x80240034),
               entry("w (KB5100003) (22631.4500)", days=200, result=4, code=0x80240034)]
    told = updates.tell(data(history), "en", now=NOW)
    failed = next(r for r in told["rows"] if r["items"])
    assert [i["kb"] for i in failed["items"]] == ["KB5100002"]
    assert failed["items"][0]["code"] == "0x80070070" and failed["items"][0]["why"]


def test_restart_and_pause():
    told = updates.tell(data([entry("u (KB5100001) (22631.4602)")], restart=True, paused="2099-01-01"), "en", now=NOW)
    assert told["level"] == "warning" and len(told["rows"]) == 3
    told = updates.tell(data([entry("u (KB5100001) (22631.4602)")], paused="2000-01-01"), "en", now=NOW)
    assert len(told["rows"]) == 1


APT = """Start-Date: 2026-12-10  09:12:33
Commandline: apt-get upgrade
Upgrade: libssl3:amd64 (3.0.2-0ubuntu1.15, 3.0.2-0ubuntu1.18), openssl:amd64 (3.0.2-0ubuntu1.15, 3.0.2-0ubuntu1.18)
End-Date: 2026-12-10  09:12:40

Start-Date: 2026-12-12  10:00:00
Commandline: apt-get install htop
Install: htop:amd64 (3.0.5-7build2)
End-Date: 2026-12-12  10:00:02

Start-Date: 2026-12-13  10:00:00
Commandline: apt-get remove htop
Remove: htop:amd64 (3.0.5-7build2)
End-Date: 2026-12-13  10:00:02
"""

PACMAN = """[2026-12-10T09:12:33+0100] [PACMAN] Running 'pacman -Syu'
[2026-12-10T09:12:40+0100] [ALPM] transaction started
[2026-12-10T09:12:41+0100] [ALPM] upgraded linux (6.6.1-1 -> 6.6.2-1)
[2026-12-10T09:12:41+0100] [ALPM] upgraded bash (5.2.1-1 -> 5.2.2-1)
[2026-12-10T09:12:45+0100] [ALPM] transaction completed
[2026-12-11T09:00:00+0100] [ALPM] transaction started
[2026-12-11T09:00:01+0100] [ALPM] removed htop (3.2-1)
[2026-12-11T09:00:02+0100] [ALPM] transaction completed
"""


def test_reads_apt_and_pacman_logs():
    assert [r["count"] for r in updates.parse_apt(APT)] == [2, 1]
    assert [r["count"] for r in updates.parse_pacman(PACMAN)] == [2]


def test_linux_in_words():
    now = time.time()
    found = {"system": "linux", "tool": "apt", "runs": [{"on": now - 3 * DAY, "count": 12}],
             "pending": {"total": 4, "security": 1, "days": 2, "tool": "apt"},
             "reboot": {"level": "warning", "packages": ["linux-image-6.8.0-50-generic"]}}
    told = updates.tell(found, "es")
    assert told["level"] == "critical" and len(told["rows"]) == 3 and told["groups"][0]["count"] == 1
    found.update(runs=[], pending={"total": None, "security": None, "days": None, "tool": ""},
                 reboot={"level": "ok", "packages": []})
    told = updates.tell(found, "en")
    assert told["level"] == "unknown" and told["groups"] == []
    assert updates.tell(dict(found, system="other"), "en")["rows"] == []


def test_linux_reads_files(tmp_path, monkeypatch):
    (tmp_path / "var/log/apt").mkdir(parents=True)
    (tmp_path / "var/log/apt/history.log").write_text(APT)
    assert len(updates._apt_runs(tmp_path)) == 2


def test_sample_has_the_shape_of_look():
    told = updates.tell(sample.look(), "en")
    json.dumps(told)
    assert told["level"] == "warning" and any(r["items"] for r in told["rows"])
    if WINDOWS:
        real = updates.look()
        assert set(sample.look()) == set(real)
        assert set(sample.look()["history"][0]) == set(real["history"][0]) if real["history"] else True


def test_texts_match():
    en = {k for k in texts.texts("en") if k.startswith("updates.")}
    es = {k for k in texts.texts("es") if k.startswith("updates.")}
    assert en == es and len(en) > 50
