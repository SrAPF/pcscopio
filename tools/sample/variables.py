"""Made-up environment variables for the screenshots, with the shape of pcscopio.variables.look()."""
HOME = "C:\\Users\\alex"


def _var(name, value, known="", user=None, system=None, windows=False, process=True, secret=False, **more):
    item = {"name": name, "secret": secret, "known": known, "value": None if secret else value,
            "length": 0 if secret or value is None else len(value), "exists": None, "missing": [], "proxy": "",
            "tls_off": False, "user": user, "system": system, "windows": windows, "process": process,
            "differs": False, "changed": False, "undefined": []}
    item.update(more)
    return item


def _saved(raw, expands=False):
    return {"raw": raw, "expands": expands}


def look():
    found = [
        _var("ANDROID_HOME", HOME + "\\AppData\\Local\\Android\\Sdk", "android",
             user=_saved("%LOCALAPPDATA%\\Android\\Sdk", True), exists=True),
        _var("APPDATA", HOME + "\\AppData\\Roaming", "your_folders", windows=True, exists=True),
        _var("ComSpec", "C:\\Windows\\system32\\cmd.exe", "comspec",
             system=_saved("%SystemRoot%\\system32\\cmd.exe", True), exists=True),
        _var("GITHUB_TOKEN", None, "", user=_saved(None), secret=True),
        _var("GOPATH", HOME + "\\go", "gopath", user=_saved("%USERPROFILE%\\go", True)),
        _var("HTTPS_PROXY", "proxy.example.com:3128", "proxy", user=_saved("http://***@proxy.example.com:3128"),
             proxy="proxy.example.com:3128"),
        _var("JAVA_HOME", "C:\\Program Files\\Eclipse Adoptium\\jdk-17.0.9.9-hotspot", "java_home",
             user=_saved("C:\\Program Files\\Eclipse Adoptium\\jdk-17.0.9.9-hotspot"),
             system=_saved("C:\\Program Files\\Java\\jdk-21"), exists=False, differs=True),
        _var("NODE_OPTIONS", "--max-old-space-size=4096", "node_options", user=_saved("--max-old-space-size=4096"),
             changed=True),
        _var("NODE_TLS_REJECT_UNAUTHORIZED", "0", "node_tls", user=_saved("0"), tls_off=True),
        _var("NUMBER_OF_PROCESSORS", "12", "windows_info", system=_saved("12")),
        _var("OneDrive", HOME + "\\OneDrive", "your_folders", user=_saved(HOME + "\\OneDrive"), exists=True),
        _var("OS", "Windows_NT", "windows_info", system=_saved("Windows_NT")),
        _var("PATHEXT", ".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC", "pathext",
             system=_saved(".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC")),
        _var("PhotoSyncData", "D:\\PhotoSync\\library", "", user=_saved("D:\\PhotoSync\\library"), exists=False),
        _var("PSModulePath", "C:\\Program Files\\WindowsPowerShell\\Modules;"
             "C:\\Windows\\system32\\WindowsPowerShell\\v1.0\\Modules", "psmodulepath",
             system=_saved("%ProgramFiles%\\WindowsPowerShell\\Modules;"
                           "%SystemRoot%\\system32\\WindowsPowerShell\\v1.0\\Modules", True)),
        _var("PYTHONHOME", "C:\\Python27", "pythonhome", user=_saved("C:\\Python27"), exists=False),
        _var("TEMP", HOME + "\\AppData\\Local\\Temp", "temp", user=_saved("%USERPROFILE%\\AppData\\Local\\Temp", True),
             system=_saved("%SystemRoot%\\TEMP", True), exists=True, differs=True),
        _var("USERNAME", "alex", "windows_info", windows=True),
        _var("USERPROFILE", HOME, "your_folders", windows=True, exists=True),
        _var("WT_SESSION", "4d1f7f8e-3b7c-4b2a-9a51-0c6e2d9f1a37", "terminal"),
    ]
    return {"system": "windows", "variables": found, "profile_d": [], "files": []}
