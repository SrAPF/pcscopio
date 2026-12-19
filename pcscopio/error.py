"""Explains an error message or code that someone pastes. It only reads the text and works offline: the
explanations come from the lists in data/errors, and on Windows also from the official text Windows keeps for its
own codes.

Many Windows codes carry their meaning inside them: 0x80070005 is "a Windows error (8), from the general list (007),
number 5". So a code that is not in the list can still be partly explained, and Windows error 5 explains it.
"""
import ctypes
import functools
import json
import re
import sys

from .console import bold, paragraph
from .texts import DATA, t

MAX_TEXT = 20000
MAX_FINDINGS = 20
FOLDER = DATA / "errors"

# ---------- the lists ----------


def _clean(text):
    """The paste and the lists are compared in the same shape: one space between words, small letters, plain quotes."""
    text = re.sub(r"\s+", " ", re.sub("[\u00ad\u200b-\u200f\u2060\ufeff]", "", text))
    text = text.translate(str.maketrans("‘’“”«»", "''\"\"\"\""))
    low = text.lower()
    # A few letters grow when made small (İ); the positions must still point to the same place in the paste.
    return text, low if len(low) == len(text) else "".join(c.lower() if len(c.lower()) == 1 else c for c in text)


def _key(code):
    """'0x80070005' and 'win32:5' as they are written in the lists, in one shape."""
    code = code.strip().lower()
    return f"0x{int(code, 16):08x}" if code.startswith("0x") else code


@functools.lru_cache(None)
def _catalog():
    """Every entry by id, and three ways to find them: by code, by name and by phrase."""
    entries, codes, names, phrases = {}, {}, {}, []
    for file in sorted(FOLDER.glob("*.json")):
        if file.stem == "parts":
            continue
        for entry in json.loads(file.read_text("utf-8")):
            entries[entry["id"]] = dict(entry, file=file.stem)
            for code in entry.get("codes", ()):
                codes[_key(code)] = entry["id"]
            for name in entry.get("names", ()):
                names[name.lower()] = entry["id"]
                if name.count("_") >= 2:  # people often write "critical process died"
                    phrases.append((name.replace("_", " ").lower(), entry["id"]))
            phrases += [(_clean(p)[1], entry["id"]) for p in entry.get("phrases", ())]
    return entries, codes, names, phrases


@functools.lru_cache(None)
def _parts():
    """Facilities of Windows codes, errno numbers and signals."""
    return json.loads((FOLDER / "parts.json").read_text("utf-8"))


# ---------- Windows' own words ----------

@functools.lru_cache(None)
def _format_message():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)  # a copy of its own: its argtypes don't touch others
    function = kernel.FormatMessageW
    function.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_wchar_p,
                         ctypes.c_uint32, ctypes.c_void_p]
    function.restype = ctypes.c_uint32
    kernel.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
    kernel.GetModuleHandleW.restype = ctypes.c_void_p
    return function, kernel.GetModuleHandleW("ntdll.dll")


@functools.lru_cache(512)
def windows_says(value):
    """{"en": ..., "local": ...}: what Windows itself calls this code, in English and in the system's language."""
    if sys.platform != "win32":
        return {}
    try:
        function, ntdll = _format_message()
    except (OSError, AttributeError):
        return {}
    status = value >> 30 == 3 and ntdll  # 0xC0000005 and the like live in ntdll
    # FROM_HMODULE or FROM_SYSTEM, IGNORE_INSERTS, and everything on one line
    flags = (0x800 if status else 0x1000) | 0x200 | 0xFF
    buffer = ctypes.create_unicode_buffer(1024)

    def read(language):
        n = function(flags, status or None, value, language, buffer, len(buffer), None)
        text = buffer.value[:n] if n else ""
        text = re.sub(r"%(?:\d+|[-#0-9.]*[hlI]*[a-zA-Z])", "…", re.sub(r"^\{[^}]{0,80}\}\s*", "", text))
        return " ".join(text.split())[:400]

    english, local = read(0x0409), read(0)
    return {"en": english or local, "local": local if local != english else ""}


# ---------- reading the paste ----------

# The text is already in small letters with single spaces.
HEX = re.compile(r"(?<!\w)0x([0-9a-f]{1,8})(?!\w)")
BARE_HEX = re.compile(r"(?<![\w-])([89a-f][0-9a-f]{7})(?![\w-])")  # 80070005, C0000005
NEGATIVE = re.compile(r"(?<![\w.])-(\d{9,10})(?![\w.])")  # -2147024891 is 0x80070005 written as a signed number
BIG = re.compile(r"(?<![\w.,-])(\d{10})(?![\w.,])")  # 2147942405, the same without the sign
WIN32 = re.compile(r"(?:\[winerror|win32 error(?: code)?|system error(?: code)?|windows error(?: code)?|"
                   r"error del sistema|error de sistema|error de windows) ?[:#=]? ?(\d{1,5})\b")
ERRNO = re.compile(r"\[errno (-?\d{1,5})\]|\berrno ?[=:] ?(-?\d{1,5})\b")
EXIT = re.compile(r"(?:exit(?:ed)? (?:with )?(?:code|status|value)|exit code|exit status|"
                  r"returned (?:non-zero |a non-zero )?exit (?:status|code)|"
                  r"código de salida|codigo de salida|code=exited, status=|\*\*\* \[[^\]\n]{0,200}\] error) ?[:=]? ?"
                  r"(-?\d{1,10})\b")
HTTP = re.compile(r"\bhttp(?:/\d(?:\.\d)?)? ?(?:error |status |status code |code )?[:#]? ?([1-5]\d\d)\b|"
                  r"\b(?:status[ _]?code|response code|código de estado|codigo de estado) ?[:=]? ?([1-5]\d\d)\b|"
                  r"\b([1-5]\d\d) (?:not found|forbidden|unauthorized|bad request|internal server error|"
                  r"service (?:temporarily )?unavailable|bad gateway|gateway time-?out|too many requests|"
                  r"method not allowed|request time-?out|gone|payload too large|request entity too large|"
                  r"web server is down|connection timed out|origin is unreachable|ssl handshake failed|"
                  r"invalid ssl certificate|unavailable for legal reasons|not implemented)\b")
GENERIC = re.compile(r"\b(?:error|err|code|código|codigo|fehler|erreur|errore)(?: code| de error| number| número|"
                     r" numero| no\.?| nº| n°)? ?[:#=]? ?(\d{1,5})\b(?![.,]\d)")
LONE = re.compile(r"#?(\d{1,5})")
WORD = re.compile(r"(?<![a-z0-9_])[a-z][a-z0-9_]{2,79}(?![a-z0-9_])")


def _windows_code(value, weak=False, short=False):
    """(entry id, kind) for a 32-bit Windows code. Weak ones only count when they are in the lists."""
    _, codes, _, _ = _catalog()
    found = None if short else codes.get(f"0x{value:08x}")
    if not found and value >> 16 == 0x8007:
        found = codes.get(f"win32:{value & 0xFFFF}")  # a Windows error wrapped in a longer code
    elif not found and value >> 16 == 0x8019:
        found = codes.get(f"http:{value & 0xFFFF}")  # a web answer wrapped in a longer code
    elif not found and value < 0x10000:
        found = codes.get(f"win32:{value}")
    if weak and not found:
        return None
    return found, "hex"


def _number(n, kind):
    """(entry id, kind) for a plain number. With nothing that says which list it is from, the most usual one."""
    _, codes, _, _ = _catalog()
    if kind != "number":
        return codes.get(f"{kind}:{n}"), kind
    if 400 <= n <= 599 and f"http:{n}" in codes:
        return codes[f"http:{n}"], "http"
    if f"win32:{n}" in codes:
        return codes[f"win32:{n}"], "win32"
    if 100 <= n <= 599 and f"http:{n}" in codes:
        return codes[f"http:{n}"], "http"
    return None, "number"


def _errno(n):
    name = _parts()["errno"].get(str(n)) or _parts()["errno"].get(str(abs(n)))
    return (_catalog()[2].get(name.lower()) if name else None), name


def _candidates(low):
    """Everything that looks like an error: (start, end, finding)."""
    _, _, names, phrases = _catalog()

    def add(m, entry, kind, value=None, **more):
        found.append((m.start(), m.end(), dict(entry=entry, kind=kind, value=value, **more)))

    found = []
    for m in HEX.finditer(low):
        digits = m[1]
        value = int(digits, 16)
        short = len(digits) < 8 and value < 0x10000  # 0x7e: maybe a Windows error number; 0x0000007E: a stop code
        result = _windows_code(value, weak=short, short=short)
        if result:
            add(m, *result, value)
    for regex, weak in ((BARE_HEX, True), (NEGATIVE, False), (BIG, True)):
        for m in regex.finditer(low):
            value = int(m[1], 16) if regex is BARE_HEX else int(m[1])
            if regex is NEGATIVE:
                if not 0x20000000 <= value <= 0x80000000:  # from 0xE0000000 to 0x80000000
                    continue
                value = -value & 0xFFFFFFFF
            elif regex is BIG and not 0x80000000 <= value <= 0xFFFFFFFF:
                continue
            result = _windows_code(value, weak)
            if result:
                add(m, *result, value)
    for m in EXIT.finditer(low):
        n = int(m[1])
        if n < 0 or n > 255:  # Windows puts its long codes in the exit code: -1073741819 is 0xC0000005
            if -0x80000000 <= n <= 0xFFFFFFFF:
                add(m, *_windows_code(n & 0xFFFFFFFF), n & 0xFFFFFFFF)
        else:
            add(m, *_number(n, "exit"), n)
    for m in ERRNO.finditer(low):
        n = int(m[1] or m[2])
        entry, name = _errno(n)
        add(m, entry, "errno", n, name=name or "")
    for regex, kind in ((WIN32, "win32"), (HTTP, "http"), (GENERIC, "number")):
        for m in regex.finditer(low):
            n = int(next(g for g in m.groups() if g))
            add(m, *_number(n, kind), n)
    lone = LONE.fullmatch(low.strip())
    if lone:
        start = low.index(lone[1])
        found.append((start, start + len(lone[1]), dict(zip(("entry", "kind"), _number(int(lone[1]), "number")),
                                                         value=int(lone[1]))))
    for m in WORD.finditer(low):
        if m[0] in names:
            add(m, names[m[0]], "text")
    for phrase, entry in phrases:
        start, tries = low.find(phrase), 0
        while start >= 0 and tries < 50:
            tries += 1
            end = start + len(phrase)
            # Whole words only: "killed" is not in "skilled"
            if not (phrase[0].isalnum() and start and low[start - 1].isalnum()
                    or phrase[-1].isalnum() and end < len(low) and low[end].isalnum()):
                found.append((start, end, dict(entry=entry, kind="text", value=None)))
                break
            start = low.find(phrase, start + 1)
    return found


def look(text):
    """Each error found in the text, in the order it appears. Nothing is run or sent."""
    whole = text or ""
    text, low = _clean(whole[:MAX_TEXT])
    if not low.strip():
        return {"empty": True}
    candidates = _candidates(low)
    # The longest match wins where two overlap: "Permission denied (publickey)" over "Permission denied".
    candidates.sort(key=lambda c: (c[0] - c[1], c[0]))
    used, chosen = bytearray(len(low)), []
    for start, end, finding in candidates:
        if any(used[start:end]):
            continue
        used[start:end] = b"\1" * (end - start)
        chosen.append((start, end, finding))
    chosen.sort(key=lambda c: c[0])
    groups = {}  # the same error found twice is told once, by its code if it was also written as one
    for start, end, finding in chosen:
        name = finding["entry"] or (finding["kind"], finding["value"])
        finding["found"] = text[start:end] if end - start <= 120 else text[start:start + 119] + "…"
        groups.setdefault(name, []).append(finding)
    findings = []
    for group in groups.values():
        finding = next((f for f in group if f["kind"] != "text"), group[0])
        if finding["kind"] in ("hex", "win32") or finding["kind"] == "number" and finding["value"] < 0x10000:
            finding["windows"] = windows_says(finding["value"])
        findings.append(finding)
    return {"empty": False, "cut": len(whole) > MAX_TEXT, "linux": sys.platform != "win32",
            "findings": findings[:MAX_FINDINGS], "more": max(len(findings) - MAX_FINDINGS, 0)}


# ---------- in words ----------

def _code(finding):
    """The code in the shape people search for."""
    kind, value = finding["kind"], finding["value"]
    if kind == "hex":
        return f"0x{value:08X}"
    if kind == "errno" and finding.get("name"):
        return f"errno {value} ({finding['name']})"
    return {"win32": "{}", "http": "HTTP {}", "exit": "exit {}", "errno": "errno {}", "number": "{}"}.get(
        kind, "").format(value)


def _parts_of(finding, lang):
    """What the pieces of the code tell, even when the code itself is not in the lists."""
    kind, value, told = finding["kind"], finding["value"], []
    if kind == "hex":
        code = f"0x{value:08X}"
        if code.lower() not in finding["found"].lower():
            told.append(t(lang, "error.part.same", code=code))
        facility, number = value >> 16 & 0x7FF, value & 0xFFFF
        if value >> 30 == 3:
            told.append(t(lang, "error.part.status"))
        elif value >> 31 and facility == 7:
            told.append(t(lang, "error.part.win32", n=number))
        elif value >> 31 and facility == 25:
            told.append(t(lang, "error.part.http", n=number))
        elif value >> 31:
            where = _parts()["facilities"].get(str(facility))
            told.append(t(lang, "error.part.hresult", facility=f"{facility:X}", number=f"{number:X}",
                          where=where[lang] if where else t(lang, "error.part.nowhere")))
        elif value < 0x10000 and not finding["entry"]:
            told.append(t(lang, "error.part.small", n=value))
    elif kind == "exit" and 128 < value <= 192:
        signal = _parts()["signals"].get(str(value - 128))
        if signal:
            told.append(t(lang, "error.part.signal", n=value, number=value - 128, name=signal["name"],
                          what=signal[lang]))
    elif kind == "errno" and finding.get("name"):
        told.append(t(lang, "error.part.errno", n=value, name=finding["name"]))
    elif kind == "win32" and not finding["entry"]:
        told.append(t(lang, "error.part.list", n=value))
    elif kind == "number":
        told.append(t(lang, "error.part.number"))
    return told


def _tell_finding(finding, lang, linux):
    entries = _catalog()[0]
    entry = entries.get(finding["entry"])
    said = finding.get("windows") or {}
    official = said.get("local") or said.get("en") if lang != "en" else said.get("en") or said.get("local")
    if official and finding["kind"] == "number":
        official = t(lang, "error.windows.maybe", text=official)
    elif official:
        official = t(lang, "error.windows.says", text=official)
    told = {"found": finding["found"], "code": _code(finding), "known": bool(entry), "official": official or "",
            "parts": _parts_of(finding, lang)}
    if entry:
        told.update(origin=t(lang, "error.from." + entry["file"]), title=entry["title"][lang],
                    what=entry["what"][lang], steps=list(entry["steps"][lang]))
    else:
        told.update(origin=t(lang, "error.from.unknown"), title=t(lang, "error.unknown"),
                    what=t(lang, "error.unknown.what"),
                    steps=[t(lang, "error.unknown.search"), t(lang, "error.unknown.when")])
    if linux and finding["kind"] in ("hex", "win32"):
        told["parts"].append(t(lang, "error.part.linux"))
    return told


def tell(data, lang):
    if data["empty"]:
        return {"empty": True, "intro": t(lang, "error.intro")}
    findings = [_tell_finding(f, lang, data["linux"]) for f in data["findings"]]
    count = len(findings) + data["more"]
    if not findings:
        headline = t(lang, "error.none")
    elif count == 1:
        headline = t(lang, "error.found.one") if findings[0]["known"] else t(lang, "error.found.unknown")
    else:
        headline = t(lang, "error.found.many", n=count)
    return {"empty": False, "headline": headline, "findings": findings,
            "tips": [t(lang, "error.tip." + k) for k in ("whole", "code", "screen")] if not findings else [],
            "more": t(lang, "error.more", n=data["more"]) if data["more"] else "",
            "cut": t(lang, "error.cut") if data["cut"] else "",
            "notice": t(lang, "error.notice")}


# ---------- console ----------

def ask(lang):
    if sys.stdin is None:
        return ""
    if not sys.stdin.isatty():
        return sys.stdin.read(MAX_TEXT)
    paragraph(t(lang, "error.paste"))
    lines = []
    try:
        while True:
            line = input("> " if not lines else "  ")
            if not line.strip() and lines:
                break
            lines.append(line)
    except EOFError:
        pass
    print()
    return "\n".join(lines)


def show(told, lang, everything=False):
    if told["empty"]:
        told = tell(look(ask(lang)), lang)
        if told["empty"]:
            return paragraph(told["intro"])
    print(bold(told["headline"]))
    for tip in told["tips"]:
        paragraph("- " + tip, 2)
    for f in told["findings"]:
        print("\n" + bold(f["code"] or f["found"]) + "  " + f["origin"])
        paragraph(f["title"], 2)
        for line in ([f["official"]] if f["official"] else []) + [f["what"]] + f["parts"]:
            paragraph(line, 4)
        print()
        paragraph(t(lang, "error.steps"), 4)
        for n, step in enumerate(f["steps"], 1):
            paragraph(f"{n}. {step}", 6)
    for line in (told["more"], told["cut"], told["notice"]):
        if line:
            print()
            paragraph(line)
