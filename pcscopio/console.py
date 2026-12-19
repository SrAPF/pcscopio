"""Helpers to print in the console."""
import json
import os
import sys
import textwrap

MARKS = {"ok": ("32", "OK"), "warning": ("33", "! "), "critical": ("31", "!!")}


def color(text, code):
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return text
    if sys.platform == "win32":
        os.system("")  # turns colours on in the classic Windows console
    return f"\033[{code}m{text}\033[0m"


def bold(text):
    return color(text, "1")


def mark(level):
    """OK, ! or !!, in its colour."""
    return color(MARKS[level][1], MARKS[level][0])


def _width():
    """The console's width, at most 90. Windows' NUL device says it is a console but has no width."""
    try:
        return min(os.get_terminal_size().columns, 90) if sys.stdout.isatty() else 90
    except OSError:
        return 90


def paragraph(text, margin=0):
    width = _width()
    print(textwrap.fill(text, width, initial_indent=" " * margin, subsequent_indent=" " * margin))


def print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))
