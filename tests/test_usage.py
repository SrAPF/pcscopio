"""Tests of "When was it used?" and of the shared reading of the event log."""
import json
import sqlite3
import time

from pcscopio import _eventlog, texts, usage
from tools.sample import usage as sample

XML = """<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>
<Provider Name='Microsoft-Windows-Power-Troubleshooter'/><EventID>1</EventID><Level>4</Level>
<TimeCreated SystemTime='2026-12-15T13:22:09.5000000Z'/></System><EventData>
<Data Name='SleepTime'>2026-12-14T21:09:02.6889079Z</Data><Data Name='WakeTime'>2026-12-15T13:22:08.4662347Z</Data>
</EventData></Event>"""


def test_parses_an_event_without_its_translated_text():
    e = _eventlog.parse(XML)
    assert (e["provider"], e["id"], e["level"]) == ("Microsoft-Windows-Power-Troubleshooter", 1, 4)
    assert e["time"] == _eventlog.to_seconds("2026-12-15T13:22:09.5Z")
    assert e["values"][0].startswith("2026-12-14T21:09") and set(e["data"]) == {"SleepTime", "WakeTime"}
    assert _eventlog.parse("<broken") is None


def test_turns_changes_into_pieces_without_gaps():
    pieces = usage.intervals([(10, "off", "on"), (20, "on", "asleep"), (30, "asleep", "on")], 0, 40)
    assert pieces == [[0, 10, "off"], [10, 20, "on"], [20, 30, "asleep"], [30, 40, "on"]]
    assert usage.intervals([], 0, 40) == [[0, 40, "on"]]
    assert usage.intervals([(5, "on", "off")], 0, 40)[-1] == [5, 40, "unknown"]  # on now, so a start was missed


def event(provider, number, moment, **data):
    return {"provider": provider, "id": number, "level": 4, "time": moment, "data": data, "values": list(data.values())}


def stamp(moment):
    return time.strftime("%Y-%m-%dT%H:%M:%S.0000000Z", time.gmtime(moment))


def test_fast_startup_counts_as_off_and_sleep_as_asleep(monkeypatch):
    now = time.time()
    a, b, c, d = now - 50000, now - 40000, now - 30000, now - 20000
    events = [
        event("Microsoft-Windows-Kernel-Power", 42, a, TargetState="6"),
        event("Microsoft-Windows-Power-Troubleshooter", 1, b, SleepTime=stamp(a), WakeTime=stamp(b)),
        event("Microsoft-Windows-Kernel-Power", 42, c, TargetState="4"),
        event("Microsoft-Windows-Power-Troubleshooter", 1, d, SleepTime=stamp(c), WakeTime=stamp(d)),
        event("Microsoft-Windows-Kernel-General", 12, now - 5000, StartTime=stamp(now - 5000)),
        event("Microsoft-Windows-Kernel-Power", 41, now - 4990),
    ]
    monkeypatch.setattr(usage, "WINDOWS", True)
    monkeypatch.setattr(_eventlog, "windows_events", lambda *_: events)
    monkeypatch.setattr(_eventlog, "oldest", lambda _: now - 30 * 86400)
    monkeypatch.setattr(_eventlog, "last_before", lambda _, moment: now - 6000)
    data = usage.look()
    states = [s for _, _, s in data["intervals"]]
    assert states == ["on", "off", "on", "asleep", "on", "off", "on"]
    assert len(data["unexpected"]) == 1 and abs(data["unexpected"][0] - (now - 6000)) < 1
    told = usage.tell(data, "en")
    assert told["level"] == "warning" and "once" in told["headline"]


def test_reads_wtmp_and_wtmpdb(tmp_path):
    def record(kind, user, seconds):
        return _eventlog.WTMP.pack(kind, 0, 0, b"~", b"~~", user, b"", 0, 0, 0, seconds, 0, b"", b"")
    wtmp = tmp_path / "wtmp"
    now = int(time.time())
    wtmp.write_bytes(record(2, b"reboot", now - 9000) + record(1, b"shutdown", now - 8000)
                     + record(2, b"reboot", now - 7000) + record(7, b"alex", now - 6900) + record(2, b"reboot", now - 100))
    boots = _eventlog.linux_boots(str(wtmp), str(tmp_path / "none.db"))
    assert boots == [(now - 9000, now - 8000, True), (now - 7000, None, False), (now - 100, None, None)]
    database = tmp_path / "wtmp.db"
    with sqlite3.connect(database) as db:
        db.execute("CREATE TABLE wtmp(ID INTEGER PRIMARY KEY, Type INTEGER, User TEXT, Login INTEGER, Logout INTEGER)")
        db.executemany("INSERT INTO wtmp(Type, User, Login, Logout) VALUES (?, ?, ?, ?)",
                       [(2, "reboot", (now - 9000) * 10**6, (now - 8000) * 10**6), (2, "reboot", (now - 100) * 10**6, None)])
    db.close()
    assert [b[2] for b in _eventlog.linux_boots(str(wtmp), str(database))] == [True, None]
    assert _eventlog.linux_boots(str(tmp_path / "missing"), str(tmp_path / "none.db")) is None


def test_the_sample_draws_two_weeks():
    for lang in texts.LANGUAGES:
        told = usage.tell(sample.look(), lang)
        assert len(told["days"]) == 14 and len(told["unexpected"]) == 1 and told["level"] == "warning"
        assert all(0 <= a < b <= 1440 for row in told["days"] for a, b, _ in row["pieces"])
        assert any("Restart" in n or "Reiniciar" in n for n in told["notes"])
        json.dumps(told)


def test_says_so_when_it_can_not_read():
    told = usage.tell({"system": "linux", "readable": False, "now": time.time()}, "es")
    assert told["days"] == [] and told["notes"]


def test_both_languages_have_the_same_keys():
    assert {k for k in texts.texts("en") if k.startswith("usage.")} == \
        {k for k in texts.texts("es") if k.startswith("usage.")}


def test_reads_this_computer_and_the_sample_has_its_shape(capsys):
    real = usage.look()
    assert set(real) == set(sample.look()) | ({"sleep_hidden"} if real["system"] == "linux" else set())
    for lang in texts.LANGUAGES:
        usage.show(usage.tell(real, lang), lang, True)
    assert capsys.readouterr().out
