"""Texts in English and Spanish, numbers and country names."""
import functools
import json
import pathlib

DATA = pathlib.Path(__file__).parent / "data"
LANGUAGES = ("en", "es")  # the first one is the default


@functools.lru_cache(None)
def texts(lang):
    result = {}
    for file in sorted((DATA / "texts" / lang).glob("*.json")):  # one per screen
        result.update(json.loads(file.read_text("utf-8")))
    return result


@functools.lru_cache(None)
def _countries():
    return json.loads((DATA / "countries.json").read_text("utf-8"))


def t(lang, key, **values):
    return texts(lang)[key].format(**values)


def country(code, lang):
    return _countries()[code][lang] if code in _countries() else code


def number(value, lang, decimals=0):
    text = f"{value:,.{decimals}f}"
    if lang == "es":
        text = text.replace(",", " ").replace(".", ",")
    return text


def percent(value, lang, decimals=0):
    return number(value, lang, decimals) + (" %" if lang == "es" else "%")


def size(count, lang):
    """1536 MB -> '1.5 GB'. Counts in steps of 1024, like Windows does."""
    value = float(count)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            break
        value /= 1024
    return f"{number(value, lang, 1 if unit in ('GB', 'TB') and value < 100 else 0)} {unit}"


def duration(seconds, lang):
    minutes = int(seconds // 60)
    if minutes < 60:
        key, n = "time.minute", max(minutes, 1)
    elif minutes < 48 * 60:
        key, n = "time.hour", minutes // 60
    else:
        key, n = "time.day", minutes // 1440
    return t(lang, key if n == 1 else key + "s", n=n)
