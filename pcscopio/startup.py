"""What starts on its own: with the computer, when signing in, or on a schedule. It only reads."""
import ctypes
import fnmatch
import functools
import json
import os
import pathlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ElementTree

import psutil

from . import windows
from .catalog import catalog, misplaced
from .console import bold, paragraph
from .texts import DATA, duration, t

WINDOWS = sys.platform == "win32"
if WINDOWS:
    import winreg

CURRENT = "Software\\Microsoft\\Windows\\CurrentVersion\\"
PACKAGES = "Software\\Classes\\Local Settings\\" + CURRENT + "AppModel\\"
# Programs that only run what they are told: what matters is the rest of the command.
RUNNERS = ("cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe", "mshta.exe", "rundll32.exe",
           "regsvr32.exe", "conhost.exe", "python.exe", "pythonw.exe", "py.exe", "node.exe", "java.exe", "javaw.exe",
           "sc.exe", "explorer.exe", "sh", "bash", "dash", "zsh", "env", "sudo", "python", "python3", "perl", "node",
           "java", "snap", "flatpak", "curl", "wget")
# Ways of not letting people read what a command does, or of bringing it from the internet each time.
CONCEALED = re.compile(r"(powershell|pwsh)(\.exe)?\b.*\s[-/](e(c|nc?|ncodedcommand)?\s|w(in\w*)?\s+(hidden|1)\b)"
                       r"|frombase64string|base64\s+(-d|--decode)"
                       r"|\biex\b|invoke-expression|downloadstring|javascript:|vbscript:|\|\s*(ba|z|da)?sh\b"
                       r"|mshta(\.exe)?\W+https?:", re.I)
TEMPORARY = ("/temp/", "/tmp/", "/dev/shm/", "/downloads/", "/descargas/", "/$recycle.bin/", "/users/public/")
EVERY = {60: "minutely", 3600: "hourly", 86400: "daily", 604800: "weekly"}
AT_START = ("boot", "logon")


def look():
    """Everything found, one entry per place where something is told to start."""
    read = _windows if WINDOWS else _linux
    items, system, failed = read()
    return {"items": items, "system": system, "failed": failed, "admin": _is_admin(), "windows": WINDOWS}


def _is_admin():
    return bool(ctypes.windll.shell32.IsUserAnAdmin()) if WINDOWS else os.geteuid() == 0


def _item(kind, name, program, arguments="", when=({"event": "logon"},), on=True, folder=""):
    """`folder` is where to find it afterwards: the folder of a task, or the file that mentions it."""
    description, company = windows.exe_details(program)
    return {"kind": kind, "name": name, "program": program, "arguments": arguments, "when": list(when), "on": on,
            "folder": folder, "description": description, "company": company, "missing": _missing(program)}


def _missing(path):
    """Only when it is certain: a folder we are not allowed into is not a missing file."""
    if not os.path.isabs(path) or not os.path.exists(os.path.splitdrive(path)[0] + os.sep):
        return False  # an unplugged disk is not a missing file either
    try:
        os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except (OSError, ValueError):
        pass
    return False


# ---------- Windows ----------

def _windows():
    items, failed = [], []
    system = {"services": 0, "tasks": 0}
    for source in (_registry, _startup_folders, _store_apps):
        items += source()
    services, system["services"] = _services()
    items += services
    try:
        tasks, system["tasks"] = _tasks()
        items += tasks
    except (OSError, subprocess.SubprocessError):
        failed.append("tasks")
    return items, system, failed


def split_command(line):
    """'"C:\\a b\\c.exe" -x' -> ('C:\\a b\\c.exe', '-x'). Windows also allows spaces without quotes."""
    line = os.path.expandvars(line.strip())
    if line.startswith('"'):
        program, _, arguments = line[1:].partition('"')
        return _full_path(program), arguments.strip()
    words = line.split(" ")
    for i in range(1, len(words) + 1):
        candidate = " ".join(words[:i])
        if os.path.isabs(candidate) and (os.path.isfile(candidate) or os.path.isfile(candidate + ".exe")):
            return _full_path(candidate), " ".join(words[i:]).strip()
    m = re.match(r"(.+?\.(?:exe|com|bat|cmd|vbs|js|ps1|scr|lnk))(?=\s|$)", line, re.I)
    program = m.group(1) if m else words[0]
    return _full_path(program), line[len(program):].strip()


def _full_path(program):
    root = os.environ.get("SystemRoot", "C:\\Windows")
    program = re.sub(r"^\\\?\?\\", "", program)
    program = re.sub(r"^(\\SystemRoot|(?=System32\\))\\?", lambda _: root + "\\", program, flags=re.I)
    if not os.path.isabs(program):
        found = shutil.which(program) or ""
        return found if os.path.isabs(found) else program
    if "~" in program:
        program = os.path.realpath(program)  # C:\PROGRA~1 -> C:\Program Files
    return os.path.normpath(program)


def _values(root, path, view=0):
    """{name: value} of a registry key; empty if it doesn't exist."""
    result = {}
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | view) as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, i)
                result[name] = value
    except OSError:
        pass
    return result


def _subkeys(root, path):
    try:
        with winreg.OpenKey(root, path) as key:
            return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []


def _switched_on(root, where, name):
    """What Task Manager remembers about it. An odd first byte means switched off."""
    state = _values(root, CURRENT + "Explorer\\StartupApproved\\" + where).get(name)
    return not (isinstance(state, bytes) and state and state[0] & 1)


def _registry():
    items = []
    person, everyone = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE
    for root, view, approved in ((person, 0, "Run"), (everyone, winreg.KEY_WOW64_64KEY, "Run"),
                                 (everyone, winreg.KEY_WOW64_32KEY, "Run32")):
        for key, kind in (("Run", "run"), ("RunOnce", "once"), ("Policies\\Explorer\\Run", "policy")):
            for name, command in _values(root, CURRENT + key, view).items():
                if isinstance(command, str) and command.strip():
                    items.append(_item(
                        kind, name, *split_command(command), on=kind != "run" or _switched_on(root, approved, name),
                        when=[{"event": "once" if kind == "once" else "logon"}]))
    return items


def _startup_folders():
    items = []
    for root, variable in ((winreg.HKEY_CURRENT_USER, "APPDATA"), (winreg.HKEY_LOCAL_MACHINE, "PROGRAMDATA")):
        folder = pathlib.Path(os.environ.get(variable, ""), "Microsoft\\Windows\\Start Menu\\Programs\\Startup")
        for file in _files(folder):
            if file.name.lower() == "desktop.ini":
                continue
            program, arguments = str(file), ""
            if file.suffix.lower() == ".lnk":
                try:
                    target, arguments = read_shortcut(file.read_bytes())
                    program = _full_path(os.path.expandvars(target)) if target else program
                except (OSError, struct.error, UnicodeError):
                    pass
            items.append(_item("folder", file.stem, program, arguments, folder=str(folder),
                               on=_switched_on(root, "StartupFolder", file.name)))
    return items


def _files(folder):
    try:
        return sorted(f for f in folder.iterdir() if f.is_file())
    except OSError:
        return []


def read_shortcut(data):
    """(target, arguments) of a .lnk file, following Microsoft's MS-SHLLINK document."""
    flags, at, target, strings = struct.unpack_from("<I", data, 20)[0], 76, "", {}
    if flags & 1:
        at += 2 + struct.unpack_from("<H", data, at)[0]
    if flags & 2:
        size, header, kind = struct.unpack_from("<III", data, at)
        if kind & 1:
            wide = header >= 0x24
            base, suffix = struct.unpack_from("<I", data, at + (28 if wide else 16))[0], \
                struct.unpack_from("<I", data, at + (32 if wide else 24))[0]
            target = "".join(_text_at(data, at + offset, wide) for offset in (base, suffix))
        at += size
    for bit in (4, 8, 16, 32, 64):
        if flags & bit:
            length = struct.unpack_from("<H", data, at)[0] * (2 if flags & 128 else 1)
            strings[bit] = data[at + 2:at + 2 + length].decode("utf-16-le" if flags & 128 else "mbcs", "replace")
            at += 2 + length
    while not target and at + 8 <= len(data):
        size, signature = struct.unpack_from("<II", data, at)
        if size < 8:
            break
        if signature == 0xA0000001:  # a target with variables, such as %windir%
            target = _text_at(data, at + 268, True)
        at += size
    return target, strings.get(32, "")


def _text_at(data, start, wide):
    if not wide:
        return data[start:data.index(b"\0", start)].decode("mbcs", "replace")
    end = start
    while data[end:end + 2] not in (b"\0\0", b""):
        end += 2
    return data[start:end].decode("utf-16-le", "replace")


def _store_apps():
    """Apps from the Microsoft Store keep their own list: {family}\\{task} with a state."""
    installed = {}
    for full in _subkeys(winreg.HKEY_CURRENT_USER, PACKAGES + "Repository\\Packages"):
        parts = full.split("_")  # name_version_architecture_resource_publisher
        installed[f"{parts[0]}_{parts[-1]}"] = full
    items = []
    for family in _subkeys(winreg.HKEY_CURRENT_USER, PACKAGES + "SystemAppData"):
        if family not in installed:
            continue
        for task in _subkeys(winreg.HKEY_CURRENT_USER, f"{PACKAGES}SystemAppData\\{family}"):
            state = _values(winreg.HKEY_CURRENT_USER, f"{PACKAGES}SystemAppData\\{family}\\{task}").get("State")
            if state is None:
                continue
            package = _values(winreg.HKEY_CURRENT_USER, PACKAGES + "Repository\\Packages\\" + installed[family])
            folder = package.get("PackageRootFolder", "")
            name = package.get("DisplayName", "")
            if not name or "ms-resource:" in name:
                name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", family.split("_")[0].split(".")[-1])
            items.append(_item("store", name, _store_program(folder, task), on=state in (2, 4)))
    return items


def _store_program(folder, task):
    """The .exe behind a Store app's startup task. Some have none: then, the app's folder."""
    try:
        for e in ElementTree.parse(os.path.join(folder, "AppxManifest.xml")).iter():
            if any(child.get("TaskId") == task for child in e) and e.get("Executable"):
                return os.path.join(folder, e.get("Executable"))
    except (OSError, ElementTree.ParseError):
        pass
    return folder


def _part_of_windows(path):
    folder = os.path.normcase(path)
    root = os.path.normcase(os.environ.get("SystemRoot", "C:\\Windows")) + "\\"
    if folder.startswith(os.path.normcase(os.path.expandvars("%ProgramData%\\Microsoft\\Windows Defender\\"))):
        return True
    company = windows.exe_details(path)[1]
    return folder.startswith(root) and (not company or company.startswith("Microsoft"))


def _services():
    """Services that start with Windows: the ones that came with it are only counted."""
    items, own = [], 0
    for service in psutil.win_service_iter():
        try:
            if service.start_type() != "automatic":
                continue
            name, title = service.name(), service.display_name()
            program, arguments = split_command(service.binpath())
        except (psutil.Error, OSError):
            continue
        if _name(program) == "svchost.exe":
            # svchost only lends its body: the service itself is a library.
            library = _values(winreg.HKEY_LOCAL_MACHINE,
                              f"SYSTEM\\CurrentControlSet\\Services\\{name}\\Parameters").get("ServiceDll")
            program = _full_path(os.path.expandvars(library)) if isinstance(library, str) else program
        if _part_of_windows(program):
            own += 1
        else:
            items.append(_item("service", title or name, program, arguments, when=[{"event": "boot"}]))
    return items, own


def _tasks():
    """Scheduled tasks. Windows' own ones, almost two hundred, are only counted."""
    tool = os.path.join(os.environ.get("SystemRoot", "C:\\Windows"), "System32", "schtasks.exe")
    # The XML is the same in every language, unlike the rest of what this tool prints.
    done = subprocess.run([tool, "/query", "/xml", "ONE"], capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW)
    output = done.stdout.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", "replace")
    if done.returncode and not output:
        raise OSError("schtasks")
    return read_tasks(output)


def read_tasks(output):
    items, own = [], 0
    for path, xml in re.findall(r"<!-- (\\.*?) -->\s*(<Task .*?</Task>)", output, re.S):
        try:
            task = ElementTree.fromstring(re.sub(r'\sxmlns="[^"]*"', "", xml, count=1))
        except ElementTree.ParseError:
            continue
        when = [w for w in map(_trigger, task.findall("Triggers/*")) if w]
        if not when:
            continue  # it only runs when a program or a person asks for it
        program, arguments = _action(task)
        folder, _, name = path.rpartition("\\")
        windows_folder = path.startswith("\\Microsoft\\")
        if _part_of_windows(program) and _name(program) not in RUNNERS or not program or (
                # Anyone can create a task in Microsoft's folder, so being there is not enough.
                windows_folder and not CONCEALED.search(f"{program} {arguments}")
                and (_part_of_windows(program) or _in_program_files(program))):
            own += 1
            continue
        items.append(_item("task", name, program, arguments, when=when, folder=folder or "\\",
                           on=task.findtext("Settings/Enabled", "true").strip() != "false"))
    return items, own


def _in_program_files(path):
    return any(os.path.normcase(path).startswith(os.path.normcase(os.environ.get(v, "?")) + "\\")
               for v in ("ProgramFiles", "ProgramFiles(x86)"))


def _action(task):
    action = task.find("Actions/Exec")
    if action is not None:
        command = (action.findtext("Command") or "").strip().strip('"')
        return _full_path(os.path.expandvars(command)), (action.findtext("Arguments") or "").strip()
    identifier = (task.findtext("Actions/ComHandler/ClassId") or "").strip()
    if not identifier:
        return "", ""
    for place in ("InprocServer32", "LocalServer32"):
        found = _values(winreg.HKEY_CLASSES_ROOT, f"CLSID\\{identifier}\\{place}").get("")
        if isinstance(found, str) and found:
            return split_command(found)
    return "", ""


def _trigger(e):
    """When a task runs, or None if that trigger will not fire again."""
    if (e.findtext("Enabled") or "").strip() == "false":
        return None
    every = _seconds(e.findtext("Repetition/Interval") or "")
    if every and e.tag in ("TimeTrigger", "CalendarTrigger"):
        return _every(every)
    if e.tag == "TimeTrigger":
        return {"event": "date", "date": (e.findtext("StartBoundary") or "")[:10]}
    if e.tag == "CalendarTrigger":
        days = e.findtext("ScheduleByDay/DaysInterval")
        if days:
            return _every(int(days) * 86400)
        return {"event": "weekly" if e.find("ScheduleByWeek") is not None else "monthly"}
    return {"event": {"LogonTrigger": "logon", "BootTrigger": "boot", "IdleTrigger": "idle",
                      "SessionStateChangeTrigger": "session"}.get(e.tag, "event")}


def _seconds(text):
    """'PT1H30M' -> 5400"""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", text.strip())
    return sum(int(n or 0) * unit for n, unit in zip(m.groups(), (86400, 3600, 60, 1))) if m else 0


def _every(seconds):
    return {"event": EVERY[seconds]} if seconds in EVERY else {"event": "every", "seconds": seconds}


# ---------- Linux ----------

def _linux():
    items, failed = [], []
    system = {"services": 0, "tasks": 0}
    for source in (_desktop_files, _units, _cron):
        found = source()
        items += found[0]
        system["services"] += found[1]
        system["tasks"] += found[2]
    return items, system, failed


def _from_elsewhere(path):
    """Not put there by the distribution, as far as its place can tell."""
    return path.startswith(("/opt/", "/usr/local/", "/home/", "/root/", "/srv/", "/tmp/", "/var/tmp/", "/dev/shm/",
                            os.path.expanduser("~") + "/"))


def _worth_showing(program):
    """Parts of Linux that could be missed if closed are shown; the hidden machinery is only counted."""
    entry = find(program, "")
    return bool(entry) and _effect(entry) != "keep"


def _command_line(line):
    try:
        words = shlex.split(line)
    except ValueError:
        words = line.split()
    words = [w for w in words if not re.fullmatch(r"%[a-zA-Z]", w)]  # the place for a file, in .desktop files
    while words and (words[0] == "env" or re.match(r"\w+=", words[0])):
        words.pop(0)
    if not words:
        return "", ""
    program = words[0] if os.path.isabs(words[0]) else shutil.which(words[0]) or words[0]
    return program, " ".join(words[1:])


def _desktop_files():
    home = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")
    desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")) - {""}
    files, items, own = {}, [], 0
    for folder in (pathlib.Path("/etc/xdg/autostart"), home):  # the person's files replace the general ones
        files.update({f.name: f for f in _files(folder) if f.suffix == ".desktop"})
    for file in files.values():
        values = _ini(file).get("Desktop Entry", {})
        only, never = (set(values.get(k, "").split(";")) - {""} for k in ("OnlyShowIn", "NotShowIn"))
        if desktops and (only and not only & desktops or never & desktops):
            continue  # for another kind of desktop
        program, arguments = _command_line(values.get("Exec", ""))
        if file.parent != home and not _from_elsewhere(program) and not _worth_showing(program):
            own += 1
            continue
        off = values.get("Hidden", "").lower() == "true" or \
            values.get("X-GNOME-Autostart-enabled", "").lower() == "false"
        items.append(_item("desktop", values.get("Name", file.stem), program, arguments, on=not off, folder=str(file)))
    return items, own, 0


def _ini(file):
    """Sections of a .desktop file or a systemd unit. Keys can be repeated: the first one counts."""
    result, section = {}, {}
    try:
        lines = file.read_text("utf-8", "replace").replace("\\\n", " ").splitlines()
    except OSError:
        return {}
    for line in map(str.strip, lines):
        if line.startswith("[") and line.endswith("]"):
            section = result.setdefault(line[1:-1], {})
        elif "=" in line and not line.startswith(("#", ";")):
            key, value = line.split("=", 1)
            if value.strip():
                section.setdefault(key.strip(), value.strip())
    return result


def _units(root="/", home=None):
    """What systemd starts: enabling something leaves a link to it in a folder called *.wants."""
    root = pathlib.Path(root)
    home = pathlib.Path(home or os.path.expanduser("~"), ".config/systemd/user")
    items, services, tasks, seen = [], 0, 0, set()
    for folder, kind in ((root / "etc/systemd/system", "unit"), (root / "etc/systemd/user", "user-unit"),
                         (home, "user-unit")):
        for link in sorted(folder.glob("*.wants/*")) + sorted(folder.glob("*.requires/*")):
            name = link.name
            if link.suffix not in (".service", ".timer") or (kind, name) in seen:
                continue
            seen.add((kind, name))
            places = [folder, root / "usr/lib/systemd" / folder.name, root / "lib/systemd" / folder.name]
            unit, where = _unit(name, places, link)
            timer = unit.get("Timer")
            if timer is not None:
                target = unit["Timer"].get("Unit", name.rsplit(".", 1)[0] + ".service")
                unit, where = _unit(target, places)
            program, arguments = _command_line(unit.get("Service", {}).get("ExecStart", "").lstrip("-@:+!|"))
            written_here = not str(where).startswith((str(root / "usr/lib"), str(root / "lib"))) and where is not None
            if not program or not (written_here or _from_elsewhere(program) or _worth_showing(program)):
                services, tasks = services + (timer is None), tasks + (timer is not None)
                continue
            when = _timer(timer) if timer is not None else {"event": "boot" if kind == "unit" else "logon"}
            items.append(_item(kind, name, program, arguments, when=[when], folder=str(where)))
    return items, services, tasks


def _unit(name, places, link=None):
    """(its sections, its file). "getty@tty1.service" is described in "getty@.service"."""
    options = [link] if link else []
    for place in places:
        options += [place / name, place / re.sub(r"@.*\.", "@.", name)]
    for file in options:
        unit = _ini(file)
        if unit:
            return unit, pathlib.Path(os.path.realpath(file))
    return {}, None


def _timer(timer):
    calendar = timer.get("OnCalendar", "").lower()
    if calendar in ("minutely", "hourly", "daily", "weekly", "monthly"):
        return {"event": calendar}
    if calendar:
        if re.match(r"(mon|tue|wed|thu|fri|sat|sun)", calendar):
            return {"event": "weekly"}
        if re.match(r"\*-\*-\*\s+\d+(:|$)", calendar):
            return {"event": "daily"}
        return {"event": "monthly" if re.match(r"\*-\*-\d+", calendar) else "times"}
    again = timer.get("OnUnitActiveSec") or timer.get("OnUnitInactiveSec")
    if again:
        units = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
        seconds = sum(int(n) * units[u or "s"] for n, u in re.findall(r"(\d+)\s*([smhdw]?)", again.lower()))
        return _every(seconds) if seconds else {"event": "times"}
    return {"event": "boot"}


def _cron(root="/"):
    root = pathlib.Path(root)
    items, own = [], 0
    for period in ("hourly", "daily", "weekly", "monthly"):
        own += sum(not f.name.startswith(".") for f in _files(root / "etc" / f"cron.{period}"))
    for file in [root / "etc/crontab", *_files(root / "etc/cron.d")]:
        try:
            lines = file.read_text("utf-8", "replace")
        except OSError:
            continue
        for when, command in read_crontab(lines, True):
            program, arguments = _command_line(command)
            if "run-parts" in command:
                continue  # these are the folders counted above
            if _from_elsewhere(program) or CONCEALED.search(" " + command):
                items.append(_item("cron", os.path.basename(program), program, arguments, [when], folder=str(file)))
            else:
                own += 1
    tool = shutil.which("crontab")
    if tool and str(root) == "/":
        try:
            # The person's own list is in a folder nobody can open, so this tool is the only way to read it.
            done = subprocess.run([tool, "-l"], capture_output=True, timeout=10, stdin=subprocess.DEVNULL)
            for when, command in read_crontab(done.stdout.decode("utf-8", "replace"), False):
                program, arguments = _command_line(command)
                items.append(_item("crontab", os.path.basename(program), program, arguments, [when]))
        except (OSError, subprocess.SubprocessError):
            pass
    return items, 0, own


def read_crontab(text, with_user):
    """Pairs of (when, command) from a list such as "0 3 * * * root backup"."""
    for line in map(str.strip, text.splitlines()):
        if not line or line.startswith("#") or re.match(r"\w+\s*=", line):
            continue
        fields = line.split(None, (1 if line.startswith("@") else 5) + with_user)
        if len(fields) < (2 if line.startswith("@") else 6) + with_user:
            continue
        yield _cron_time(fields), fields[-1]


def _cron_time(fields):
    if fields[0].startswith("@"):
        word = fields[0][1:]
        others = {"reboot": "boot", "midnight": "daily", "yearly": "times", "annually": "times"}
        return {"event": others.get(word, word)}
    minute, hour, day, month, weekday = fields[:5]
    if month != "*":
        return {"event": "times"}
    if weekday != "*":
        return {"event": "weekly"}
    if day != "*":
        return {"event": "monthly"}
    for value, unit in ((hour, 3600), (minute, 60)):
        step = re.fullmatch(r"\*/(\d+)", value)
        if step:
            return _every(int(step.group(1)) * unit)
        if unit == 3600 and value != "*":
            return {"event": "daily" if value.isdigit() else "times"}
    return {"event": "minutely" if minute == "*" else "hourly" if minute.isdigit() else "times"}


# ---------- in words ----------

KEEP_CATEGORIES = ("system", "security")
SECTIONS = ("review", "optional", "feature", "unknown", "keep", "off")
IN_SECTION = {"messages": "feature", "spare": "optional", "updates": "keep"}


@functools.lru_cache(None)
def _helpers():
    """Updaters and helpers, which people meet here but rarely among the open programs."""
    return json.loads((DATA / "startup.json").read_text("utf-8"))


def _name(path):
    return re.split(r"[\\/]", path)[-1].lower()


def find(program, arguments):
    """What we know about it: first the helpers, which are more precise, and then the program catalogue."""
    name, whole = _name(program), f"{program} {arguments}".replace("\\", "/").lower()
    for entry in _helpers():
        if any(fnmatch.fnmatchcase(name, e.lower()) for e in entry.get("executables", ())) or \
                any(fnmatch.fnmatchcase(whole, c.lower()) for c in entry.get("commands", ())):
            return entry
    started = re.search(r"--processStart[ =]\"?([^\"]+?\.exe)", arguments, re.I)  # how Discord and others open
    return None if name in RUNNERS else catalog().find(started.group(1) if started else name)


def _effect(entry):
    """What happens when switching it off: keep, updates, feature, messages, optional or spare."""
    if "if_off" in entry:
        return entry["if_off"]
    closing, category = entry["if_closed"], entry["category"]
    if closing in ("no", "returns") or category == "security" and closing == "feature":
        return "keep"
    if category == "messages":
        return "messages"
    return "feature" if closing == "feature" or category in KEEP_CATEGORIES and closing != "safe" else "optional"


def _warnings(item, entry, lang):
    command = f"{item['program']} {item['arguments']}"
    place = item["program"].replace("\\", "/").lower()
    found = [t(lang, "program.misplaced", path=p) for p in misplaced(
        entry if entry and "if_closed" in entry else None, [item["program"]])]
    if CONCEALED.search(" " + command):
        found.append(t(lang, "startup.concealed"))
    if not found and any(folder in place for folder in TEMPORARY):
        found.append(t(lang, "startup.odd_place", path=item["program"]))
    if item["missing"]:
        found.append(t(lang, "startup.missing", path=item["program"]))
    return found


def _when(w, lang):
    return t(lang, "startup.when." + w["event"], time=duration(w.get("seconds", 0), lang), date=w.get("date", ""))


def _how(items, lang):
    """One instruction for each place, with the names that have to be looked for there."""
    places = {}
    for i in items:
        # Task Manager calls programs by the description inside their file.
        name = i["description"] or i["name"] if i["kind"] in ("run", "folder") else i["name"]
        names = places.setdefault((i["kind"], i["folder"] if i["kind"] != "folder" else ""), [])
        if name not in names:
            names.append(name)
    return list(dict.fromkeys(t(lang, "startup.how." + kind, folder=folder, name=t(lang, "startup.and").join(names))
                              for (kind, folder), names in places.items()))


def tell(data, lang):
    groups = {}
    for item in data["items"]:
        entry = find(item["program"], item["arguments"])
        runner = not entry and _name(item["program"]) in RUNNERS
        # Two commands run by PowerShell have nothing to do with each other.
        own_name = item["name"] if runner or not item["program"] else _name(item["program"])
        key = entry["id"] if entry else "?" + own_name
        if item["missing"] and item["on"]:
            key += "!"  # a leftover of a program is not the program
        group = groups.setdefault(key, {"entry": entry, "runner": runner, "items": []})
        group["items"].append(item)
    programs = [_program(key, group, lang) for key, group in groups.items()]
    programs.sort(key=lambda p: (p["leftover"], not p["at_start"], p["name"].lower()))
    sections = [{"id": s, "title": t(lang, "startup.section." + s),
                 "programs": [p for p in programs if p["section"] == s]}
                for s in SECTIONS]
    starting = sum(p["at_start"] for p in programs)
    later = sum(p["section"] != "off" and not p["at_start"] and not p["leftover"] for p in programs)
    key = "none" if not starting else "one" if starting == 1 else "many"
    lines = []
    if later:
        lines.append(t(lang, "startup.later.one" if later == 1 else "startup.later.many", n=later))
    spare = sum(p["section"] == "optional" for p in programs)
    if spare:
        lines.append(t(lang, "startup.spare.one" if spare == 1 else "startup.spare.many", n=spare))
    notices = [t(lang, "startup.failed." + f) for f in data["failed"]]
    if not data["admin"]:
        notices.append(t(lang, "startup.no_admin"))
    return {"headline": t(lang, "startup.headline." + key, n=starting), "summary": " ".join(lines),
            "system": t(lang, "startup.system." + ("windows" if data["windows"] else "linux"), **data["system"]),
            "notice": " ".join(notices), "sections": [s for s in sections if s["programs"]]}


def _program(key, group, lang):
    entry, items = group["entry"], group["items"]
    active = [i for i in items if i["on"]]
    shown = active or items
    first = shown[0]
    if entry:
        name, what = entry["name"][lang], entry["what"][lang]
    elif group["runner"] or not first["program"]:
        name, what = first["name"], t(lang, "startup.runner", program=_name(first["program"]) or "?")
    else:
        name, what = first["description"] or first["name"], t(lang, "program.unknown")
    notes = []
    if not entry and not group["runner"] and first["description"]:
        notes.append(t(lang, "program.claims_by" if first["company"] else "program.claims",
                       name=first["description"], company=first["company"]))
    warnings = list(dict.fromkeys(w for i in shown for w in _warnings(i, entry, lang)))
    leftover = bool(active) and first["missing"]
    effect = "gone" if leftover else _effect(entry) if entry else "unknown"
    if effect == "optional" and all(i["kind"] not in ("run", "folder", "store", "desktop", "once") for i in shown):
        effect = "feature"  # a hidden helper: nobody is going to open it by hand
    moments = sorted((w for i in shown for w in i["when"]), key=lambda w: w["event"] not in AT_START)
    when = list(dict.fromkeys(_when(w, lang) for w in moments))
    switch = [] if active and effect == "keep" and not warnings else _how(shown, lang)
    return {
        "id": key, "name": t(lang, "startup.leftover", name=name) if leftover else name, "leftover": leftover,
        "known": bool(entry),
        "section": "off" if not active else "review" if warnings else IN_SECTION.get(effect, effect),
        "at_start": not leftover and any(w["event"] in AT_START for i in active for w in i["when"]),
        "category_text": t(lang, "category." + entry["category"]) if entry else "",
        "what": what, "notes": notes, "warnings": warnings if active else [], "when": when,
        "advice": t(lang, "startup.advice." + effect) if active else t(lang, "startup.advice.off"),
        "how_title": t(lang, "startup.how" if active else "startup.how_back"), "how": switch,
        "commands": list(dict.fromkeys(f"{i['program']} {i['arguments']}".strip() or i["name"] for i in items)),
    }


def show(told, lang, everything):
    print(bold(told["headline"]))
    if told["summary"]:
        paragraph(told["summary"])
    for section in told["sections"]:
        print("\n" + bold(section["title"]))
        for p in section["programs"]:
            if section["id"] == "off" and not everything:
                continue
            print(f"  {bold(p['name'])}" + ("" if p["leftover"] or section["id"] == "off" else f"  ({p['when'][0]})"))
            for warning in p["warnings"]:
                paragraph("!! " + warning, 4)
            paragraph(p["what"], 4)
            if everything or section["id"] in ("review", "optional"):
                paragraph(p["advice"], 4)
                for how in p["how"]:
                    paragraph("> " + how, 4)
        if section["id"] == "off" and not everything:
            paragraph(", ".join(p["name"] for p in section["programs"]), 2)
    print()
    for text in (told["system"], told["notice"]):
        if text:
            paragraph(text)
    if not everything:
        paragraph(t(lang, "startup.more"))
