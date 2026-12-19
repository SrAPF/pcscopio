"""Made-up developer tools for the screenshots, with the shape of pcscopio.versions.look()."""

APPS = "C:\\Users\\alex\\AppData\\Local\\"
PY = APPS + "Programs\\Python\\"
JDK = "C:\\Program Files\\Eclipse Adoptium\\jdk-21.0.5.11-hotspot"


def _copy(path, version, where="path", label="", default=False):
    return {"path": path, "version": version, "where": where, "label": label, "default": default}


def _command(name, path, copy):
    return {"name": name, "path": path, "copy": copy}


def look():
    store = APPS + "Microsoft\\WindowsApps\\"
    return {"system": "windows", "tools": [
        {"id": "python", "copies": [
            _copy(PY + "Python39\\python.exe", "3.9.13", "registry"),
            _copy(PY + "Python312\\python.exe", "3.12.8", "registry"),
            _copy(store + "python3.exe", "", "stub")],
         "commands": [_command("python", PY + "Python39\\python.exe", 0), _command("python3", store + "python3.exe", 2),
                      _command("py", "C:\\Windows\\py.exe", -1),
                      _command("pip", PY + "Python312\\Scripts\\pip.exe", -1)],
         "extra": {"py": {"path": "C:\\Windows\\py.exe", "opens": PY + "Python312\\python.exe", "chosen": ""},
                   "pip": {"path": PY + "Python312\\Scripts\\pip.exe", "python": PY + "Python312\\python.exe"}}},
        {"id": "node", "copies": [_copy("C:\\Program Files\\nodejs\\node.exe", "22.12.0", "folder")],
         "commands": [_command("node", "C:\\Program Files\\nodejs\\node.exe", 0),
                      _command("npm", "C:\\Program Files\\nodejs\\npm.cmd", -1)], "extra": {}},
        {"id": "java", "copies": [
            _copy("C:\\Program Files\\Java\\jre1.8.0_421\\bin\\java.exe", "1.8.0_421", "folder"),
            _copy("C:\\Program Files\\Eclipse Adoptium\\jdk-21.0.5.11-hotspot\\bin\\java.exe", "21.0.5", "home")],
         "commands": [_command("java", "C:\\Program Files\\Common Files\\Oracle\\Java\\javapath\\java.exe", 0)],
         "extra": {"java_home": {"value": JDK, "exists": True, "program": JDK + "\\bin\\java.exe"}}},
        {"id": "git", "copies": [_copy("C:\\Program Files\\Git\\cmd\\git.exe", "2.47.1", "folder")],
         "commands": [_command("git", "C:\\Program Files\\Git\\cmd\\git.exe", 0)], "extra": {}},
        {"id": "dotnet", "copies": [
            _copy("C:\\Program Files\\dotnet\\sdk\\9.0.101", "9.0.101", "sdk"),
            _copy("C:\\Program Files\\dotnet\\shared\\Microsoft.NETCore.App\\6.0.36", "6.0.36", "runtime"),
            _copy("C:\\Program Files\\dotnet\\shared\\Microsoft.NETCore.App\\9.0.0", "9.0.0", "runtime"),
            _copy("C:\\Program Files\\dotnet\\shared\\Microsoft.WindowsDesktop.App\\9.0.0", "9.0.0", "desktop")],
         "commands": [_command("dotnet", "C:\\Program Files\\dotnet\\dotnet.exe", -1)], "extra": {}},
        {"id": "go", "copies": [], "commands": [], "extra": {}},
        {"id": "rust", "copies": [], "commands": [], "extra": {}},
        {"id": "ruby", "copies": [], "commands": [], "extra": {}},
        {"id": "php", "copies": [], "commands": [], "extra": {}},
        {"id": "docker", "copies": [
            _copy("C:\\Program Files\\Docker\\Docker\\resources\\bin\\docker.exe", "27.4.0", "folder")],
         "commands": [_command("docker", "C:\\Program Files\\Docker\\Docker\\resources\\bin\\docker.exe", 0)],
         "extra": {}},
        {"id": "powershell", "copies": [
            _copy("C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe", "5.1", "windows"),
            _copy("C:\\Program Files\\PowerShell\\7\\pwsh.exe", "7.4.6", "folder")],
         "commands": [_command("powershell", "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe", 0),
                      _command("pwsh", "C:\\Program Files\\PowerShell\\7\\pwsh.exe", 1)], "extra": {}},
        {"id": "wsl", "copies": [_copy(APPS + "wsl\\ubuntu", "2", "distro", "Ubuntu-24.04", True)],
         "commands": [_command("wsl", "C:\\Windows\\system32\\wsl.exe", -1)], "extra": {}},
        {"id": "vcpp", "copies": [_copy("", v, "redist", f"Visual C++ {year} ({bits})") for year, bits, v in (
            ("2010", "x64", "10.0.40219"), ("2010", "x86", "10.0.40219"), ("2013", "x64", "12.0.40664"),
            ("2013", "x86", "12.0.40664"), ("2015-2022", "x64", "14.42.34433"), ("2015-2022", "x86", "14.42.34433"))],
         "commands": [], "extra": {}},
    ]}
