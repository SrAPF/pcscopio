"""Two made-up weeks of use for the screenshots, with the shape of pcscopio.usage.look()."""
import time

from pcscopio.usage import DAYS, intervals


def look():
    now = time.time()
    today = time.localtime(now)
    moves, unexpected = [], []
    for back in range(DAYS + 1, -1, -1):
        def at(hour, minute=0):
            return time.mktime((today.tm_year, today.tm_mon, today.tm_mday - back, hour, minute, 0, 0, 0, -1))
        weekend = time.localtime(at(12)).tm_wday >= 5
        start, lunch, back_at, end = (10, 14, 16, 23) if weekend else (8, 13, 15, 22)
        moves += [(at(start, 40), "off", "on"), (at(lunch, 20), "on", "asleep"), (at(back_at, 5), "asleep", "on")]
        if back == 3:
            moves.append((at(21, 12), "on", "off"))  # the battery ran out
            unexpected.append(at(21, 12))
        else:
            moves.append((at(end, 30), "on", "off"))
    since = now - DAYS * 86400
    return {"system": "windows", "now": now, "since": since, "readable": True,
            "intervals": intervals(moves, since, now), "covers": since - 86400, "unexpected": unexpected,
            "full_start": now - 9 * 86400}
