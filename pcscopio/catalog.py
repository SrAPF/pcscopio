"""The catalogue: what each program is. Plain text files in data/programs."""
import fnmatch
import functools
import json
import os

from .texts import DATA


class Catalog:
    def __init__(self, folder=DATA / "programs"):
        self.entries = {}
        self._exact = {}
        self._patterns = []
        for file in sorted(folder.glob("*.json")):
            for entry in json.loads(file.read_text("utf-8")):
                self.entries[entry["id"]] = entry
                for executable in entry["executables"]:
                    name = executable.lower()
                    if "*" in name:
                        self._patterns.append((name, entry))
                    else:
                        self._exact[name] = entry

    def find(self, executable):
        """The entry for a program, or None if we don't know it."""
        name = executable.lower()
        if name in self._exact:
            return self._exact[name]
        for pattern, entry in self._patterns:
            if fnmatch.fnmatchcase(name, pattern):
                return entry
        return None


@functools.lru_cache(None)
def catalog():
    return Catalog()


def misplaced(entry, paths):
    """Paths that are not where that program should be.

    A virus can call itself svchost.exe, but it can't get into the Windows folder
    without administrator permission.
    """
    if not entry or not entry.get("folder"):
        return []
    folder = os.path.expandvars(entry["folder"])
    if "%" in folder:
        return []
    base = os.path.normcase(folder).rstrip("\\/") + os.sep
    return [p for p in paths if not os.path.normcase(p).startswith(base)]
