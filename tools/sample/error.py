"""Made-up data for the screenshots. Nothing here comes from a real computer: the screen only reads what is pasted, so
the real look() is used, with the official Windows text fixed so that it is the same on every system."""
from pcscopio.error import look as explain  # kept apart: the screenshots put look() below in its place

TEXT = "Windows Update: There were some problems installing updates. Error 0x80070643\n" \
       "PermissionError: [Errno 13] Permission denied: '/home/alex/notes.txt'"
WINDOWS = {0x80070643: {"en": "Fatal error during installation.", "local": ""}}


def look(text=TEXT):
    data = explain(text)
    data["linux"] = False
    for finding in data.get("findings", []):
        if "windows" in finding:
            finding["windows"] = WINDOWS.get(finding["value"], {})
    return data
