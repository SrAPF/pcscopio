"""When was it used? When the computer was switched on, off, asleep and woken in the last two weeks, from the
system's own log. It only reads."""
import sys
import time

from . import _eventlog
from .console import bold, paragraph
from .texts import t

WINDOWS = sys.platform == "win32"
DAYS = 14
STATES = ("on", "asleep", "off", "unknown")
SLEEP_START, SLEEP_STOP = "6bbd95ee977941e497c48be27c254128", "8811e6df2a8e40f58a94cea26f8ebf14"  # systemd's ids

POWER = ("(Provider[@Name='Microsoft-Windows-Kernel-General'] and (EventID=12 or EventID=13))"
         " or (Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=41 or EventID=42 or EventID=506"
         " or EventID=507)) or (Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1)")


def look():
    now = time.time()
    since = now - DAYS * 86400
    read = _windows if WINDOWS else _linux
    transitions, unexpected, covers, readable, extra = read(since)
    return {"system": "windows" if WINDOWS else "linux", "now": now, "since": since, "readable": readable,
            "intervals": intervals(transitions, max(since, covers or since), now) if readable else [],
            "covers": covers, "unexpected": sorted(u for u in unexpected if u >= since), **extra}


def intervals(transitions, start, now):
    """[(time, state before, state after)] -> [[start, end, state]] from `start` until now, without gaps."""
    moves = sorted(m for m in transitions if m[0] is not None and m[0] <= now)
    state = next((m[1] for m in moves if m[0] >= start), moves[-1][2] if moves else "on")
    for moment, _, after in moves:
        if moment < start:
            state = after
    found, cursor = [], start
    for moment, _, after in moves:
        if moment >= start:
            if moment > cursor:
                found.append([cursor, moment, state])
            state, cursor = after, max(cursor, moment)
    if now > cursor:
        found.append([cursor, now, state if state == "on" else "unknown"])  # it is on now: something was missed
    merged = []
    for piece in found:
        if merged and merged[-1][2] == piece[2] and merged[-1][1] >= piece[0]:
            merged[-1][1] = piece[1]
        else:
            merged.append(piece)
    return merged


# ---------- Windows ----------

def _windows(since):
    events = sorted(_eventlog.windows_events("System", POWER, DAYS + 1), key=lambda e: e["time"] or 0)
    covers = _eventlog.oldest("System")
    if not events and covers is None:
        return [], [], None, False, {"full_start": None}
    moves, unexpected, full_start = [], [], None
    sleeps = [e for e in events if e["provider"].endswith("Kernel-Power") and e["id"] == 42]
    starts = []
    for e in events:
        key = (e["provider"].rpartition("-")[2], e["id"])
        if key == ("General", 12):
            moment = _eventlog.to_seconds(e["data"].get("StartTime", "")) or e["time"]
            moves.append((moment, "off", "on"))
            starts.append(moment)
            full_start = moment
        elif key == ("General", 13):
            moves.append((_eventlog.to_seconds(e["data"].get("StopTime", "")) or e["time"], "on", "off"))
        elif key == ("Power", 41):
            # Logged when it starts again: it stopped after the last thing written before that start.
            start = max((s for s in starts if s <= e["time"] + 1), default=e["time"])
            stopped = _eventlog.last_before("System", start)
            if stopped:
                moves.append((stopped, "on", "off"))
                unexpected.append(stopped)
        elif key == ("Troubleshooter", 1):
            asleep = _eventlog.to_seconds(e["data"].get("SleepTime", ""))
            woke = _eventlog.to_seconds(e["data"].get("WakeTime", "")) or e["time"]
            if asleep:
                # "Shut down" with fast startup is really a deep sleep; event 42 tells which one it was.
                before = [s for s in sleeps if abs((s["time"] or 0) - asleep) < 180]
                kind = "off" if before and before[-1]["data"].get("TargetState") == "6" else "asleep"
                moves += [(asleep, "on", kind), (woke, kind, "on")]
        elif key == ("Power", 506):
            moves.append((e["time"], "on", "asleep"))
        elif key == ("Power", 507):
            moves.append((e["time"], "asleep", "on"))
    return moves, unexpected, covers, True, {"full_start": full_start}


# ---------- Linux ----------

def _linux(since):
    every = _eventlog.linux_boots()
    if every is None:
        return [], [], None, False, {"full_start": None, "sleep_hidden": False}
    boots = [b for b in every if (b[1] or time.time()) >= since - 86400]
    moves, unexpected = [], []
    for i, (start, end, clean) in enumerate(boots):
        moves.append((start, "off", "on"))
        if end:
            moves.append((end, "on", "off"))
        elif clean is False:
            moves.append((start + 1, "on", "unknown"))  # it stopped at some moment that nobody wrote down
            unexpected.append(boots[i + 1][0] if i + 1 < len(boots) else start)
    entries, complete = _eventlog.journal([f"MESSAGE_ID={SLEEP_START}", "+", f"MESSAGE_ID={SLEEP_STOP}"], DAYS + 1)
    for entry in reversed(entries or []):
        moment = _eventlog.journal_time(entry)
        if entry.get("MESSAGE_ID") == SLEEP_START:
            moves.append((moment, "on", "asleep"))
        elif entry.get("MESSAGE_ID") == SLEEP_STOP:
            moves.append((moment, "asleep", "on"))
    covers = every[0][0] if every else None  # older records may have been rotated away
    return moves, unexpected, covers, True, {"full_start": None, "sleep_hidden": not complete}


# ---------- in words ----------

def tell(data, lang, days=DAYS):
    now = data["now"]
    if not data["readable"]:
        return {"headline": t(lang, "usage.unreadable"), "days": [], "facts": [], "unexpected": [],
                "notes": [t(lang, "usage.unreadable." + data["system"])], "level": "unknown"}
    rows = []
    today = time.localtime(now)
    midnight = time.mktime((today.tm_year, today.tm_mon, today.tm_mday, 0, 0, 0, 0, 0, -1))
    for back in range(days):
        start = time.mktime((today.tm_year, today.tm_mon, today.tm_mday - back, 0, 0, 0, 0, 0, -1))
        end = midnight + 86400 if back == 0 else time.mktime(
            (today.tm_year, today.tm_mon, today.tm_mday - back + 1, 0, 0, 0, 0, 0, -1))
        length = end - start  # 23 or 25 hours when the clocks change
        pieces = []
        for a, b, state in data["intervals"]:
            a, b = max(a, start), min(b, end, now)
            if b > a:
                pieces.append([round((a - start) / length * 1440), round((b - start) / length * 1440), state])
        if data["covers"] and data["covers"] > start:
            first = round(max(min(data["covers"], end) - start, 0) / length * 1440)
            if first:
                pieces.insert(0, [0, first, "unknown"])
        on = sum(b - a for a, b, s in pieces if s == "on")
        local = time.localtime(start)
        rows.append({"date": time.strftime("%Y-%m-%d", local),
                     "label": t(lang, "usage.day", weekday=t(lang, f"usage.weekday.{local.tm_wday}"),
                                day=local.tm_mday),
                     "pieces": [p for p in pieces if p[1] > p[0]], "on": on, "on_text": _hours(on, lang),
                     "today": back == 0})
    week = rows[:7]
    on_week = sum(r["on"] for r in week)
    starts = sum(1 for a, _, s in data["intervals"] if s == "on" and now - 7 * 86400 <= a)
    recent = [u for u in data["unexpected"] if u >= now - 7 * 86400]
    facts = [[t(lang, "usage.fact.on_week"), _hours(on_week, lang)],
             [t(lang, "usage.fact.per_day"), _hours(on_week / 7, lang)],
             [t(lang, "usage.fact.starts"), str(starts)]]
    week_start = now - 7 * 86400  # the same 7 days as the other facts
    longest = max((min(b, now) - max(a, week_start) for a, b, s in data["intervals"] if s == "on" and b > week_start),
                  default=0)
    if longest:
        facts.append([t(lang, "usage.fact.longest"), _hours(longest / 60, lang)])
    if recent:
        headline, level = t(lang, "usage.headline_unexpected" + (".one" if len(recent) == 1 else ""), n=len(recent)), "warning"
    else:
        headline, level = t(lang, "usage.headline", hours=_hours(on_week, lang)), "ok"
    notes = []
    if data["system"] == "windows":
        if data.get("full_start"):
            facts.append([t(lang, "usage.fact.full_start"), _moment(data["full_start"], lang)])
        if not data.get("full_start") or now - data["full_start"] > 7 * 86400:
            notes.append(t(lang, "usage.restart", days=int((now - (data.get("full_start") or data["since"])) // 86400)))
        notes.append(t(lang, "usage.fast_startup"))
    elif data.get("sleep_hidden"):
        notes.append(t(lang, "usage.linux_sleep"))
    if data["covers"] and data["covers"] > data["since"] + 3600:
        notes.append(t(lang, "usage.short_log", date=_moment(data["covers"], lang)))
    unexpected = [{"when": _moment(u, lang)} for u in reversed(data["unexpected"])]
    return {"headline": headline, "level": level, "days": rows, "facts": facts, "unexpected": unexpected,
            "unexpected_detail": t(lang, "usage.unexpected.detail") if unexpected else "", "notes": notes}


def _hours(minutes, lang):
    hours, rest = divmod(round(minutes), 60)
    if not hours:
        return t(lang, "usage.minutes", m=rest)
    return t(lang, "usage.hours", h=hours, m=f"{rest:02d}")


def _moment(seconds, lang):
    local = time.localtime(seconds)
    return t(lang, "usage.moment", weekday=t(lang, f"usage.weekday.{local.tm_wday}"), day=local.tm_mday,
             month=t(lang, f"usage.month.{local.tm_mon}"), time=time.strftime("%H:%M", local))


# ---------- console ----------

MARKS = {"on": "#", "asleep": "z", "off": ".", "unknown": "?"}


def show(told, lang, everything):
    print(bold(told["headline"]))
    for row in told["days"][:DAYS if everything else 7]:
        line = [" "] * 48
        for a, b, state in row["pieces"]:
            for i in range(a // 30, min((b + 29) // 30, 48)):
                line[i] = MARKS[state]
        print(f"  {row['label']:>8}  {''.join(line)}  {row['on_text']}")
    if told["days"]:
        print("  " + " " * 10 + "0h          6h          12h         18h         24h")
        print("  " + t(lang, "usage.cli.legend"))
    print()
    for label, value in told["facts"]:
        print(f"{label}: {value}")
    if told["unexpected"]:
        print("\n" + bold(t(lang, "usage.unexpected")))
        for u in told["unexpected"]:
            print("  " + u["when"])
        paragraph(told["unexpected_detail"], 2)
    for note in told["notes"]:
        print()
        paragraph(note)
