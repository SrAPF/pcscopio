"""Tests of "The event log explained"."""
import json
import time

from pcscopio import _eventlog, events, texts
from tools.sample import events as sample


def raw(provider, number, moment, *values, **data):
    return {"provider": provider, "id": number, "level": 2, "time": moment, "data": data, "values": list(values)}


def test_groups_explains_and_counts_unknown_ones(monkeypatch):
    now = time.time()
    log = {"System": [raw("Microsoft-Windows-Kernel-Power", 41, now - 100, BugcheckCode="159"),
                      raw("Microsoft-Windows-Kernel-Power", 41, now - 90000, BugcheckCode="0"),
                      raw("EventLog", 6008, now - 89990),
                      raw("Some-Driver", 77, now - 50), raw("Some-Driver", 77, now - 40)],
           "Application": [raw("Application Error", 1000, now - 3000, AppName="Spotify.exe"),
                           raw("Application Error", 1000, now - 2990, AppName="Spotify.exe"),
                           raw("Application Error", 1000, now - 9000, AppName="9NBLGGH4NNS1-Maker.SomeApp")]}
    monkeypatch.setattr(events, "WINDOWS", True)
    monkeypatch.setattr(_eventlog, "windows_events", lambda channel, *_: log[channel])
    told = events.tell(events.look(), "en")
    cards = {c["id"]: c for c in told["cards"]}
    assert cards["bluescreen"]["subjects"] == [{"name": "0x9F", "count": 1}]
    assert cards["shutdown"]["count"] == 1  # 41 and 6008 seconds apart are one single time
    assert cards["crash"]["count"] == 2 and {s["name"] for s in cards["crash"]["subjects"]} >= {"SomeApp"}
    assert told["cards"][0]["id"] == "bluescreen" and told["level"] == "critical"
    assert told["unknown"]["count"] == 2 and told["unknown"]["sources"] == [{"name": "Some-Driver 77", "count": 2}]
    assert any("Security" in n for n in told["notes"])


def test_reads_the_linux_journal(monkeypatch):
    now = int(time.time() * 1e6)
    entries = [
        {"__REALTIME_TIMESTAMP": str(now), "MESSAGE_ID": "fc2e22bc6ee647b6b90729ab34a250b1", "COREDUMP_COMM": "gedit",
         "MESSAGE": "Process 1 (gedit) dumped core.", "SYSLOG_IDENTIFIER": "systemd-coredump"},
        {"__REALTIME_TIMESTAMP": str(now), "MESSAGE": "Out of memory: Killed process 4321 (firefox) total-vm:1kB",
         "SYSLOG_IDENTIFIER": "kernel"},
        {"__REALTIME_TIMESTAMP": str(now), "MESSAGE": [73, 47, 79, 32, 101, 114, 114, 111, 114, 44, 32, 100, 101, 118, 32,
                                                     115, 100, 97], "SYSLOG_IDENTIFIER": "kernel"},
        {"__REALTIME_TIMESTAMP": str(now), "MESSAGE": "something odd", "SYSLOG_IDENTIFIER": "odd"},
    ]
    monkeypatch.setattr(events, "WINDOWS", False)
    monkeypatch.setattr(_eventlog, "journal", lambda *_: (entries, False))
    told = events.tell(events.look(), "en")
    cards = {c["id"]: c for c in told["cards"]}
    assert cards["crash"]["subjects"][0]["name"] == "gedit"
    assert cards["memory"]["subjects"][0]["name"] == "firefox"
    assert cards["disk"]["subjects"][0]["name"] == "sda"
    assert told["unknown"]["count"] == 1 and any("adm" in n for n in told["notes"])


def test_every_known_event_has_a_group_with_texts():
    windows, linux = events.known()
    for entry in list(windows.values()) + linux:
        assert entry["group"] in events.GROUPS and set(entry["what"]) == set(texts.LANGUAGES)
    assert len(windows) >= 40
    for lang in texts.LANGUAGES:
        for group in events.GROUPS:
            texts.t(lang, f"events.group.{group}.todo")


def test_the_sample_tells_something():
    for lang in texts.LANGUAGES:
        told = events.tell(sample.look(), lang)
        assert told["level"] == "critical" and told["unknown"]["count"] == 2
        json.dumps(told)


def test_both_languages_have_the_same_keys():
    assert {k for k in texts.texts("en") if k.startswith("events.")} == \
        {k for k in texts.texts("es") if k.startswith("events.")}


def test_reads_this_computer_and_the_sample_has_its_shape(capsys):
    real = events.look()
    fake = sample.look()
    assert set(real) == set(fake)
    for e in real["events"][:50] + fake["events"]:
        assert set(e) == {"source", "id", "time", "group", "subject", "what"}
    for lang in texts.LANGUAGES:
        events.show(events.tell(real, lang), lang, True)
    assert capsys.readouterr().out
