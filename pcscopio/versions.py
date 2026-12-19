"""Which versions do I have? Developer tools, every copy found, and which one a console opens. It only reads."""
import datetime
import functools
import glob
import json
import os
import re
import threading
import time

from . import _path
from .console import bold, paragraph
from .texts import DATA, t

WINDOWS = _path.WINDOWS
if WINDOWS:
    import winreg

CACHE = 60  # seconds: tools are installed rarely, and reading them all takes a moment
TOOLS = ("python", "node", "java", "git", "dotnet", "go", "rust", "ruby", "php", "docker", "powershell", "wsl", "vcpp")
COMMANDS = {
    "python": ("python", "python3", "py", "pip") if WINDOWS else ("python", "python3", "pip", "pip3"),
    "node": ("node", "npm"), "java": ("java", "javac"), "git": ("git",), "dotnet": ("dotnet",), "go": ("go",),
    "rust": ("rustc", "cargo"), "ruby": ("ruby",), "php": ("php",), "docker": ("docker",),
    "powershell": ("powershell", "pwsh") if WINDOWS else ("pwsh",), "wsl": ("wsl",) if WINDOWS else (),
    "vcpp": (),
}
# The programs that are the tool itself, as opposed to helpers such as pip or npm.
MAIN = {"python": ("python", "python3"), "node": ("node",), "java": ("java",), "git": ("git",), "go": ("go",),
        "rust": ("rustc",), "ruby": ("ruby",), "php": ("php",), "docker": ("docker",), "powershell": ("pwsh",)}
EXE = ".exe" if WINDOWS else ""
HOME = os.path.expanduser("~")

_cache = {"at": -CACHE, "data": None}
_texts = {}
_lock = threading.Lock()


def look():
    with _lock:
        if time.monotonic() - _cache["at"] >= CACHE:
            _cache["data"] = _look()
            _cache["at"] = time.monotonic()
        return json.loads(json.dumps(_cache["data"]))  # a copy, so nobody changes the cached one


def _look():
    folders = _path.console_folders()
    tools = []
    for tool in TOOLS:
        if not WINDOWS and tool in ("wsl", "vcpp"):
            continue
        found = Found(folders)
        try:
            globals()["_" + tool](found)
        except OSError:
            pass  # a folder or key that vanished while reading: show what was found
        commands = [found.command(name) for name in COMMANDS[tool]]
        if tool == "vcpp":
            found.copies.sort(key=lambda c: c["label"])
        tools.append({"id": tool, "copies": found.copies, "commands": [c for c in commands if c["path"]],
                      "extra": found.extra})
    return {"system": "windows" if WINDOWS else "linux", "tools": tools}


class Found:
    """The copies of one tool, without repeating the same file found in two ways."""

    def __init__(self, folders):
        self.folders, self.copies, self.extra, self._keys = folders, [], {}, {}

    def add(self, path, version="", where="path", label="", key=None):
        key = key or _key(path)
        if key in self._keys:
            copy = self._keys[key]
            if copy["where"] == "path" and where != "path":
                copy["where"] = where
            copy["version"] = copy["version"] or version
            copy["label"] = copy["label"] or label
            return copy
        copy = {"path": path, "version": version, "where": where, "label": label, "default": False}
        self._keys[key] = copy
        self._keys.setdefault(_key(path), copy)
        self.copies.append(copy)
        return copy

    def get(self, path):
        return self._keys.get(_key(path))

    def in_path(self, *names):
        """Every copy of these commands in the PATH."""
        return [p for name in names for p in _path.find(name, self.folders)]

    def command(self, name):
        """What typing it opens: {"name", "path", "copy": its position among the copies, or -1}."""
        path = _path.which(name, self.folders)
        copy = self.get(path) if path else None
        return {"name": name, "path": path, "copy": self.copies.index(copy) if copy in self.copies else -1}


def _key(path):
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        real = path
    return os.path.normcase(real)


def _everywhere(*patterns):
    """Files matching patterns with %VARIABLES% or ~, sorted, each only once."""
    found = []
    for pattern in patterns:
        pattern = os.path.expanduser(os.path.expandvars(pattern))
        if "%" in pattern or "$" in pattern:
            continue  # a variable that isn't defined here
        found += sorted(os.path.normpath(p) for p in glob.glob(pattern))
    return list(dict.fromkeys(found))


def _text(path, limit=65536):
    """The start of a small text file, cached until it changes."""
    try:
        changed = os.stat(path).st_mtime_ns
    except OSError:
        return ""
    if _texts.get(path, (None,))[0] != changed:
        _texts[path] = (changed, _path.read_text(path, limit))
    return _texts[path][1]


def _version(path, *, arguments=("--version",), run=True):
    """The version inside a Windows program, or what the program says, as a last resort."""
    found = _path.file_version(path)
    if not found and run and os.path.isfile(path):
        found = _path.version_in(_path.run_version(path, arguments))
    return found


def _folder_version(path, pattern):
    m = re.search(pattern, path.replace("\\", "/"), re.I)
    return m.group(1) if m else ""


def _environment_variable(name):
    """As a new console would see it: the registry on Windows, where a change is saved before any console sees it."""
    if not WINDOWS:
        return os.environ.get(name, "")
    system, person = _path.environment()
    expand = _path.expander(system, person)
    for variables in (person, system):
        for k, v in variables.items():
            if k.upper() == name:
                return expand(v)
    return os.environ.get(name, "")


# ---------- Python ----------

def _python(found):
    if WINDOWS:
        _python_registry(found)
        _python_launcher(found)
    roots = ("~/anaconda3", "~/miniconda3", "~/miniforge3", "~/mambaforge", "%ProgramData%/anaconda3",
             "%ProgramData%/miniconda3", "%LOCALAPPDATA%/anaconda3", "%LOCALAPPDATA%/miniconda3", "/opt/conda",
             "/opt/anaconda3", "/opt/miniconda3")
    program = "python.exe" if WINDOWS else "bin/python"
    for root in _everywhere(*roots):
        for path in _everywhere(os.path.join(root, program), os.path.join(root, "envs", "*", program)):
            home = os.path.dirname(path) if WINDOWS else os.path.dirname(os.path.dirname(path))
            meta = _everywhere(os.path.join(home, "conda-meta", "python-[0-9]*.json"))
            found.add(path, _folder_version(meta[0], r"python-(\d+\.\d+\.\d+)") if meta else "", "conda")
    for path in _everywhere("~/.pyenv/pyenv-win/versions/*/python.exe", "~/.pyenv/versions/*/bin/python"):
        found.add(path, _folder_version(path, r"versions/(\d+\.\d+(?:\.\d+)?)"), "pyenv")
    if WINDOWS:
        for path in _everywhere("%LOCALAPPDATA%/Programs/Python/Python*/python.exe", "C:/Python*/python.exe",
                                "%ProgramFiles%/Python*/python.exe", "%ProgramFiles(x86)%/Python*/python.exe",
                                "%LOCALAPPDATA%/Python/*/python.exe"):
            found.add(path, _version(path, run=False), "folder")
    names = ("python", "python3") if WINDOWS else _python_names(found.folders)
    for path in found.in_path(*names):
        _python_copy(found, path)
    pip = found.command("pip" if WINDOWS or _path.which("pip", found.folders) else "pip3")
    if pip["path"]:
        found.extra["pip"] = {"path": pip["path"], "python": _pip_python(pip["path"])}


def _python_names(folders):
    names = set()
    for folder in folders:
        inside = _path.listing(folder)
        if inside:
            names.update(n for n in inside["programs"] if re.fullmatch(r"python[23]?(\.\d+)?", n))
    return sorted(names)


def _python_copy(found, path):
    if found.get(path):
        return
    store = _path.alias(path) if WINDOWS else None
    if store:
        package, app, target = store
        if app.endswith("!PythonRedirector") or "PythonRedirector" in target:
            found.add(path, "", "stub")
        elif package.startswith("PythonSoftwareFoundation.Python."):
            found.add(path, _folder_version(package, r"Python\.(\d+\.\d+)"), "store")
        else:
            found.add(path, "", "manager" if "PythonManager" in package else "store")
        return
    version = _version(path, run=False) or _folder_version(os.path.realpath(path), r"python(\d+\.\d+)$")
    if not version and not WINDOWS and "/shims/" not in path:  # pyenv's shims ask pyenv: they are not Pythons
        version = _path.version_in(_path.run_version(path))
    found.add(path, version, "path")


def _python_registry(found):
    """PEP 514: where the installers from python.org, Anaconda and others say they put Python."""
    seen = set()
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            for company in _path.registry_keys(root, "Software\\Python", view):
                if company == "PyLauncher":
                    continue
                for tag in _path.registry_keys(root, f"Software\\Python\\{company}", view):
                    key = f"Software\\Python\\{company}\\{tag}"
                    values = _path.registry_values(root, key, view)
                    place = _path.registry_values(root, key + "\\InstallPath", view)
                    folder = place.get("") if isinstance(place.get(""), str) else ""
                    program = place.get("ExecutablePath") or (os.path.join(folder, "python.exe") if folder else "")
                    version = values.get("Version") or _path.version_in(tag)
                    where = "conda" if company == "ContinuumAnalytics" else "registry"
                    if (company, tag, program) in seen:
                        continue
                    seen.add((company, tag, program))
                    if program and os.path.isfile(program):
                        found.add(program, version, where)
                        continue
                    # Uninstalled in part: the key remains, and sometimes the folder, but not the program.
                    paths = str(_path.registry_values(root, key + "\\PythonPath", view).get("", ""))
                    folder = folder or (os.path.dirname(paths.split(";")[0].rstrip("\\")) if paths else "")
                    if folder and not os.path.isfile(os.path.join(folder, "python.exe")):
                        found.add(folder, version, "leftover", key="leftover:" + _key(folder))


def _python_launcher(found):
    """py.exe opens the Python marked in py.ini or PY_PYTHON, or else the newest one registered."""
    launcher = _path.which("py", found.folders)
    if not launcher or _path.alias(launcher):
        return
    wanted = _environment_variable("PY_PYTHON")
    for ini in (os.path.expandvars("%LOCALAPPDATA%\\py.ini"), os.path.join(os.path.dirname(launcher), "py.ini")):
        m = re.search(r"^\s*python\s*=\s*(\S+)", _text(ini), re.M | re.I)
        if m and not wanted:
            wanted = m.group(1)
    registered = [c for c in found.copies if c["where"] in ("registry", "conda") and c["version"]]
    if wanted:
        registered = [c for c in registered if c["version"].startswith(wanted.split("-")[0])] or registered
    if registered:
        best = max(registered, key=lambda c: _numbers(c["version"]))
        found.extra["py"] = {"path": launcher, "opens": best["path"], "chosen": wanted}


def _pip_python(pip):
    """The Python a pip installs for: the one in its folder, or the one written on its first line."""
    if WINDOWS:
        folder = os.path.dirname(os.path.dirname(pip)) if os.path.basename(os.path.dirname(pip)).lower() == \
            "scripts" else os.path.dirname(pip)
        program = os.path.join(folder, "python.exe")
        return program if os.path.isfile(program) else ""
    m = re.match(r"#!\s*(\S+)", _text(pip, 256))
    return m.group(1) if m and os.path.isabs(m.group(1)) else ""


def _numbers(version):
    return tuple(int(n) for n in re.findall(r"\d+", version)[:3])


# ---------- the others ----------

def _node(found):
    for path in _everywhere("%NVM_HOME%/v*/node.exe", "%APPDATA%/nvm/v*/node.exe", "~/.nvm/versions/node/v*/bin/node"):
        found.add(path, _folder_version(path, r"/v(\d+\.\d+\.\d+)/"), "nvm")
    for path in _everywhere("%ProgramFiles%/nodejs/node.exe", "%ProgramFiles(x86)%/nodejs/node.exe") + \
            found.in_path("node"):
        copy = found.get(path)
        if copy:
            copy["default"] = copy["where"] == "nvm"  # nvm's chosen version is the one its link points to
        else:
            found.add(path, _version(path, run=not WINDOWS), "folder" if "nodejs" in path else "path")


def _java(found):
    home = _environment_variable("JAVA_HOME")
    if home:
        program = os.path.join(_path.clean(home), "bin", "java" + EXE)
        found.extra["java_home"] = {"value": home, "exists": _path.exists(home), "program": program}
        if os.path.isfile(program):
            _java_copy(found, program, "home")
    homes = []
    if WINDOWS:
        for key in ("JDK", "JRE", "Java Development Kit", "Java Runtime Environment"):
            for version in _path.registry_keys(winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\JavaSoft\\" + key):
                where = _path.registry_values(winreg.HKEY_LOCAL_MACHINE, f"SOFTWARE\\JavaSoft\\{key}\\{version}")
                if isinstance(where.get("JavaHome"), str):
                    homes.append(os.path.join(where["JavaHome"], "bin", "java.exe"))
    for path in homes + _everywhere("%ProgramFiles%/*/*/bin/java.exe", "%ProgramFiles(x86)%/*/*/bin/java.exe",
                                    "%ProgramFiles%/Android/Android Studio/jbr/bin/java.exe", "~/.jdks/*/bin/java.exe",
                                    "/usr/lib/jvm/*/bin/java", "~/.sdkman/candidates/java/*/bin/java") + \
            found.in_path("java"):
        if os.path.isfile(path):
            _java_copy(found, path, "path" if path in found.in_path("java") else "folder")


def _java_copy(found, program, where):
    if found.get(program):
        return
    release = _text(os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(program))), "release"))
    m = re.search(r'^JAVA_VERSION="([^"]+)"', release, re.M)
    # Some programs carry a Java of their own, only for themselves: PDF24, Android Studio...
    inside = re.search(r"[\\/]([^\\/]+)[\\/](jre|jbr|java)[\\/]bin[\\/]java(\.exe)?$", program, re.I)
    found.add(program, m.group(1) if m else _version(program, arguments=("-version",)), where,
              label=inside.group(1) if inside and where == "folder" else "")


def _git(found):
    places = ["%ProgramFiles%/Git/cmd/git.exe", "%LOCALAPPDATA%/Programs/Git/cmd/git.exe"]
    desktop = _everywhere("%LOCALAPPDATA%/GitHubDesktop/app-*/resources/app/git/cmd/git.exe")
    for path in _everywhere(*places) + desktop[-1:] + found.in_path("git"):
        # Git for Windows has several git.exe that are the same installation.
        root = re.sub(r"[\\/](cmd|bin|mingw64[\\/]bin|usr[\\/]bin)[\\/]git(\.exe)?$", "", path, flags=re.I)
        found.add(path, _version(path), "folder" if path not in found.in_path("git") else "path",
                  label="GitHub Desktop" if "GitHubDesktop" in path else "", key=_key(root))


def _dotnet(found):
    roots = ["%ProgramFiles%/dotnet", "%ProgramFiles(x86)%/dotnet", "~/.dotnet", "/usr/share/dotnet", "/usr/lib/dotnet",
             "/usr/lib64/dotnet", "/opt/dotnet"]
    command = _path.which("dotnet", found.folders)
    if command:
        roots.append(os.path.dirname(os.path.realpath(command)))
    parts = (("sdk", "sdk"), ("shared/Microsoft.NETCore.App", "runtime"),
             ("shared/Microsoft.WindowsDesktop.App", "desktop"), ("shared/Microsoft.AspNetCore.App", "aspnet"))
    for root in dict.fromkeys(_everywhere(*roots)):
        bits = "32" if "(x86)" in root else ""
        for folder, kind in parts:
            for path in _everywhere(os.path.join(root, folder, "[0-9]*")):
                found.add(path, os.path.basename(path), kind, label=bits)


def _go(found):
    places = _everywhere("%ProgramFiles%/Go/bin/go.exe", "~/sdk/go*/bin/go" + EXE, "/usr/local/go/bin/go",
                         "/usr/lib/go-*/bin/go")
    for path in places + found.in_path("go"):
        root = os.path.dirname(os.path.dirname(os.path.realpath(path)))
        m = re.match(r"go(\d+\.\d+(?:\.\d+)?)", _text(os.path.join(root, "VERSION"), 200))
        found.add(path, m.group(1) if m else _version(path, arguments=("version",)),
                  "path" if path not in places else "folder")


def _rust(found):
    """rustup keeps several "toolchains" and its rustc only passes the work on to the chosen one."""
    rustup = os.path.expanduser(os.path.expandvars(os.environ.get("RUSTUP_HOME") or "~/.rustup"))
    settings = _text(os.path.join(rustup, "settings.toml"))
    m = re.search(r'^default_toolchain\s*=\s*"([^"]+)"', settings, re.M)
    chosen = m.group(1) if m else ""
    for folder in _everywhere(os.path.join(rustup, "toolchains", "*")):
        program = os.path.join(folder, "bin", "rustc" + EXE)
        if not os.path.isfile(program):
            continue
        manifest = os.path.join(folder, "lib", "rustlib", "multirust-channel-manifest.toml")
        m = re.search(r'\[pkg\.rustc\]\s*version\s*=\s*"([\d.]+)', _text(manifest, 4 * 2**20))
        name = os.path.basename(folder)
        copy = found.add(program, m.group(1) if m else _path.version_in(name), "rustup", label=name.split("-")[0])
        copy["default"] = name == chosen or bool(chosen) and name.startswith(chosen + "-")
    for path in found.in_path("rustc"):
        if os.path.isfile(os.path.join(os.path.dirname(path), "rustup" + EXE)):
            found.extra["rustup"] = path  # a doorway to the chosen toolchain, not a copy of its own
            continue
        if not found.get(path):
            found.add(path, _version(path), "path")


def _ruby(found):
    places = _everywhere("C:/Ruby*/bin/ruby.exe", "~/.rbenv/versions/*/bin/ruby", "~/.rvm/rubies/*/bin/ruby")
    for path in places + found.in_path("ruby"):
        if not found.get(path):
            version = _folder_version(path, r"(?:versions/|ruby-)(\d+\.\d+\.\d+)") or _version(path)
            found.add(path, version, "folder" if path in places else "path")


def _php(found):
    places = _everywhere("C:/php*/php.exe", "C:/xampp/php/php.exe", "C:/laragon/bin/php/*/php.exe",
                         "C:/wamp64/bin/php/php*/php.exe")
    for path in places + found.in_path("php"):
        if not found.get(path):
            version = _folder_version(os.path.realpath(path), r"php(\d+\.\d+)$") or _version(path)
            found.add(path, version, "folder" if path in places else "path")


def _docker(found):
    places = _everywhere("%ProgramFiles%/Docker/Docker/resources/bin/docker.exe")
    for path in places + found.in_path("docker"):
        if not found.get(path):
            found.add(path, _version(path), "folder" if path in places else "path")


def _powershell(found):
    if WINDOWS:
        classic = os.path.expandvars("%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe")
        if os.path.isfile(classic):
            engine = _path.registry_values(winreg.HKEY_LOCAL_MACHINE,
                                           "SOFTWARE\\Microsoft\\PowerShell\\3\\PowerShellEngine")
            found.add(classic, ".".join(str(engine.get("PowerShellVersion", "5.1")).split(".")[:2]), "windows")
    places = _everywhere("%ProgramFiles%/PowerShell/*/pwsh.exe", "/opt/microsoft/powershell/*/pwsh")
    for path in places + found.in_path("pwsh"):
        if found.get(path):
            continue
        store = _path.alias(path) if WINDOWS else None
        if store:
            found.add(path, _folder_version(store[2], r"PowerShell[^_]*_(\d+\.\d+\.\d+)"), "store")
        else:
            found.add(path, _version(path), "folder" if path in places else "path")


def _wsl(found):
    key = "Software\\Microsoft\\Windows\\CurrentVersion\\Lxss"
    default = _path.registry_values(winreg.HKEY_CURRENT_USER, key).get("DefaultDistribution", "")
    for sub in _path.registry_keys(winreg.HKEY_CURRENT_USER, key):
        values = _path.registry_values(winreg.HKEY_CURRENT_USER, f"{key}\\{sub}")
        name = values.get("DistributionName")
        if isinstance(name, str):
            copy = found.add(str(values.get("BasePath", "")), str(values.get("Version", 1)), "distro", label=name,
                             key="wsl:" + sub)
            copy["default"] = sub == default


def _vcpp(found):
    """Visual C++ runtimes: pieces many programs need, installed once per year of Visual Studio and per size."""
    uninstall = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        for sub in _path.registry_keys(winreg.HKEY_LOCAL_MACHINE, uninstall, view):
            values = _path.registry_values(winreg.HKEY_LOCAL_MACHINE, f"{uninstall}\\{sub}", view)
            name = values.get("DisplayName")
            m = re.match(r"Microsoft Visual C\+\+ (\d{4}(?:-\d{4})?|v14)\b(?=.*Redistributable).*?(x64|x86|arm64)",
                         str(name), re.I)
            if m:
                label = f"Visual C++ {'2015-2022' if m.group(1) == 'v14' else m.group(1)} ({m.group(2).lower()})"
                found.add("", str(values.get("DisplayVersion", "")), "redist", label=label, key="vc:" + label)


# ---------- in words ----------

LEVELS = ("critical", "warning", "info")


@functools.lru_cache(None)
def _ends():
    """When each version stops getting fixes from its makers, as "YYYY-MM"."""
    return json.loads((DATA / "versions.json").read_text("utf-8"))


def series(tool, version):
    """The part of a version that its makers support as a whole: "3.12" for Python, "20" for Node."""
    numbers = re.findall(r"\d+", version or "")
    if not numbers:
        return ""
    if tool == "java":
        return numbers[1] if numbers[0] == "1" and len(numbers) > 1 else numbers[0]
    if tool == "node" or tool == "dotnet" and int(numbers[0]) >= 5:
        return numbers[0]
    return ".".join(numbers[:2])


def support(tool, version, today=None):
    """("ended" or "ending", "YYYY-MM") or None when nothing is known or it still has long."""
    end = _ends().get(tool, {}).get(series(tool, version))
    if not end:
        return None
    today = today or datetime.date.today()
    year, month = map(int, end.split("-"))
    months = (year - today.year) * 12 + month - today.month
    if months < 0:
        return "ended", end
    return ("ending", end) if months <= 6 else None


def _month(end, lang):
    year, month = end.split("-")
    return t(lang, "versions.month", month=t(lang, f"versions.month.{int(month)}"), year=year)


def tell(data, lang, today=None):
    findings, cards, absent = [], [], []
    for tool in data["tools"]:
        if not tool["copies"] and not tool["commands"]:
            absent.append(t(lang, f"versions.tool.{tool['id']}"))
            continue
        card = _card(tool, lang, today)
        cards.append(card)
        findings += card.pop("findings")
    findings.sort(key=lambda f: LEVELS.index(f["level"]))
    if findings and findings[0]["level"] != "info":
        headline = findings[0]["title"]
    elif cards:
        headline = t(lang, "versions.headline.fine", n=len(cards))
    else:
        headline = t(lang, "versions.headline.none")
    notes = [t(lang, "versions.how_found." + data["system"])]
    if absent:
        notes.insert(0, t(lang, "versions.absent", names=", ".join(absent)))
    return {"headline": headline, "findings": findings, "tools": cards, "notes": notes}


def _copy_name(tool, copy, lang):
    if copy["where"] == "stub":
        return t(lang, "versions.stub_name")
    if copy["where"] in ("distro", "redist"):
        return copy["label"]
    name = t(lang, f"versions.tool.{tool}")
    if copy["where"] in ("sdk", "runtime", "desktop", "aspnet"):
        name = t(lang, f"versions.dotnet.{copy['where']}")
    if copy["where"] == "windows":
        name = t(lang, "versions.windows_powershell")
    return f"{name} {copy['version']}".strip() if copy["version"] else t(lang, "versions.no_version", name=name)


def _card(tool, lang, today):
    tid, copies, extra = tool["id"], tool["copies"], tool["extra"]
    findings = []

    def finding(level, key, **values):
        findings.append({"level": level, "tool": tid, "title": t(lang, f"versions.find.{key}", **values),
                         "detail": t(lang, f"versions.find.{key}.detail", **values)})

    used = {}  # position of a copy -> the commands that open it
    rows = []
    for c in tool["commands"]:
        target = c["copy"]
        if c["name"] == "py" and "py" in extra:
            target = next((i for i, x in enumerate(copies) if x["path"] == extra["py"]["opens"]), -1)
        if c["name"] in ("pip", "pip3") and extra.get("pip", {}).get("python"):
            target = next((i for i, x in enumerate(copies) if _same(x["path"], extra["pip"]["python"])), -1)
        if c["name"] in ("rustc", "cargo", "wsl"):
            target = next((i for i, x in enumerate(copies) if x["default"]), target)
        if target >= 0:
            used.setdefault(target, []).append(c["name"])
        opens = _copy_name(tid, copies[target], lang) if target >= 0 else t(lang, "versions.opens_unknown")
        rows.append({"command": c["name"], "opens": opens, "path": c["path"], "copy": target,
                     "store": target >= 0 and copies[target]["where"] == "stub"})
    # A Java inside another program is only for that program: it doesn't count among yours.
    real = [c for c in copies if c["where"] not in ("stub", "leftover") and not (tid == "java" and c["label"])]
    shown = []
    for i, c in enumerate(copies):
        notes = []
        if c["where"] == "stub":
            notes.append(t(lang, "versions.note.stub"))
        elif c["where"] == "leftover":
            notes.append(t(lang, "versions.note.leftover"))
        elif c["where"] in ("store", "manager", "conda", "pyenv", "nvm", "rustup", "home", "windows", "registry"):
            notes.append(t(lang, "versions.where." + c["where"]))
        if c["default"]:
            notes.append(t(lang, "versions.note.default_" + ("wsl" if tid == "wsl" else "chosen")))
        if tid == "java" and c["label"]:
            notes.append(t(lang, "versions.note.bundled", program=c["label"]))
        if c["label"] == "32":
            notes.append(t(lang, "versions.note.bits32"))
        end = support(tid, c["version"], today) if c in real and c["where"] not in ("distro", "redist") else None
        if end:
            notes.append(t(lang, f"versions.note.{end[0]}", date=_month(end[1], lang)))
        shown.append({"name": _copy_name(tid, c, lang), "path": c["path"], "version": c["version"],
                      "uses": used.get(i, []), "notes": notes, "ended": bool(end and end[0] == "ended"),
                      "where": c["where"]})
    _python_findings(tid, copies, rows, used, real, extra, finding, lang)
    _general_findings(tid, copies, used, real, extra, finding, lang, today)
    summary = ""
    if tid in ("vcpp", "wsl"):
        summary = _plural(lang, f"versions.{tid}_summary", len(copies))
    elif tid == "dotnet":
        sdks = sum(c["where"] == "sdk" for c in copies)
        summary = t(lang, "versions.dotnet_summary" if sdks else "versions.dotnet_runtimes", sdks=sdks,
                    runtimes=len(copies) - sdks)
    elif len(real) > 1:
        summary = t(lang, "versions.copies", n=len(real))
    first = rows[0]["copy"] if rows else -1
    return {"id": tid, "name": t(lang, f"versions.tool.{tid}"), "what": t(lang, f"versions.what.{tid}"),
            "summary": summary, "commands": rows, "copies": shown, "findings": findings,
            "value": copies[first]["version"] if first >= 0 and copies[first]["where"] not in ("stub", "distro")
            else summary,
            "warned": any(f["level"] != "info" for f in findings)}


def _plural(lang, key, n):
    return t(lang, key + (".one" if n == 1 else ".many"), n=n)


def _same(a, b):
    return _key(a) == _key(b) if a and b else False


def _python_findings(tid, copies, rows, used, real, extra, finding, lang):
    if tid != "python":
        return
    python = next((r for r in rows if r["command"] == "python"), None)
    if python and python["store"]:
        finding("critical" if real else "info", "store_python" if real else "store_no_python")
    for r in rows:
        if r["command"] == "python3" and r["store"] and python and not python["store"]:
            finding("warning", "store_python3")
    leftovers = [c for c in copies if c["where"] == "leftover"]
    for c in leftovers:
        finding("warning", "leftover", version=c["version"] or "?", folder=c["path"])
    pip = extra.get("pip")
    first = next((i for i, c in enumerate(copies) if "python" in used.get(i, []) or "python3" in used.get(i, [])), -1)
    if pip and pip["python"] and first >= 0 and not _same(pip["python"], copies[first]["path"]):
        other = next((c for c in copies if _same(c["path"], pip["python"])), None)
        finding("warning", "pip", pip=_copy_name(tid, other, lang) if other else pip["python"],
                python=_copy_name(tid, copies[first], lang))


def _general_findings(tid, copies, used, real, extra, finding, lang, today):
    name = t(lang, f"versions.tool.{tid}")
    versioned = [c for c in real if c["version"] and c["where"] not in ("windows", "distro", "redist")]
    main = [i for i in used if set(used[i]) & set(MAIN.get(tid, ()))]
    if main and len(versioned) > 1 and tid not in ("dotnet", "powershell"):
        chosen = copies[main[0]]
        others = {series(tid, c["version"]) for c in versioned}
        if chosen["version"] and len(others) > 1 and _numbers(chosen["version"]) < max(
                _numbers(c["version"]) for c in versioned):
            finding("warning", "oldest" if _numbers(chosen["version"]) <= min(
                _numbers(c["version"]) for c in versioned) else "not_newest",
                tool=name, n=len(versioned), version=chosen["version"], command=used[main[0]][0],
                newest=max((c["version"] for c in versioned), key=_numbers))
    for c in real:
        end = support(tid, c["version"], today) if c["where"] not in ("distro", "redist", "windows") else None
        if tid == "java" and series(tid, c["version"]) == "8":
            finding("info", "java8", version=c["version"])
        elif end and end[0] == "ended" and tid != "dotnet":
            finding("warning", "ended", tool=name, version=c["version"], date=_month(end[1], lang))
    ended = sorted({series(tid, c["version"]) for c in real if tid == "dotnet" and
                    (support(tid, c["version"], today) or ("",))[0] == "ended"}, key=_numbers)
    if ended:
        finding("info", "dotnet_ended", versions=", ".join(ended))
    home = extra.get("java_home")
    if home and home["exists"] is False:
        finding("warning", "java_home_missing", folder=home["value"])
    elif home and main and not _same(home["program"], copies[main[0]]["path"]):
        java = next((c for c in copies if _same(c["path"], home["program"])), None)
        if java and java["version"] != copies[main[0]]["version"]:
            finding("info", "java_home_differs", home=java["version"] or "?", java=copies[main[0]]["version"] or "?")
    if tid == "powershell" and WINDOWS and not any(c["where"] != "windows" for c in real):
        finding("info", "no_pwsh")


def show(told, lang, everything):
    print(bold(told["headline"]))
    for f in told["findings"]:
        if f["level"] != "info" or everything:
            paragraph(("!! " if f["level"] == "critical" else "!  " if f["level"] == "warning" else "-  ") + f["title"])
            paragraph(f["detail"], 3)
    for tool in told["tools"]:
        print("\n" + bold(tool["name"]) + (f"  ({tool['summary']})" if tool["summary"] else ""))
        for row in tool["commands"]:
            paragraph(t(lang, "versions.cli.typing", command=row["command"], opens=row["opens"]), 2)
        if everything or len(tool["copies"]) > 1:
            for c in tool["copies"]:
                where = f"  {c['path']}" if everything and c["path"] else ""
                paragraph(f"- {c['name']}{where}" + ("" if not c["notes"] else f"  ({' '.join(c['notes'])})"), 4)
    print()
    for note in told["notes"]:
        paragraph(note)
    if not everything:
        paragraph(t(lang, "versions.more"))
