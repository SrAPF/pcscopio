"""A made-up PATH for the screenshots, with the shape of pcscopio.path.look()."""

APPS = "C:\\Users\\alex\\AppData\\Local\\"


def _part(origin, folder, programs, known="", raw=None, exists=True, examples=(), same_as=-1, libraries=0, hides=()):
    return {"from": origin, "raw": raw or folder, "folder": folder, "exists": exists, "is_folder": exists,
            "programs": programs, "libraries": libraries, "known": known, "examples": list(examples),
            "description": "", "company": "", "catalog": "", "quotes": False, "spaces": False, "relative": False,
            "empty": False, "undefined": [], "others": "", "same_as": same_as,
            "hides": [{"folder": f, "commands": list(c), "count": len(c)} for f, c in hides]}


def look():
    parts = [
        _part("system", "C:\\Windows\\system32", 612, "windows-commands", "%SystemRoot%\\system32",
              examples=("ipconfig", "ping", "tasklist")),
        _part("system", "C:\\Windows", 14, "windows-folder", "%SystemRoot%", examples=("notepad", "regedit")),
        _part("system", "C:\\Windows\\System32\\Wbem", 9, "wmi", "%SystemRoot%\\System32\\Wbem", examples=("wmic",)),
        _part("system", "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\", 2, "windows-powershell",
              "%SYSTEMROOT%\\System32\\WindowsPowerShell\\v1.0\\", examples=("powershell", "powershell_ise")),
        _part("system", "C:\\Windows\\System32\\OpenSSH\\", 6, "openssh", "%SYSTEMROOT%\\System32\\OpenSSH\\",
              examples=("scp", "ssh", "ssh-keygen")),
        _part("system", "C:\\Program Files\\Git\\cmd", 3, "git", examples=("git", "gitk", "git-gui")),
        _part("system", "C:\\Program Files\\nodejs\\", 5, "node", examples=("node", "npm", "npx")),
        _part("system", "C:\\Program Files\\Docker\\Docker\\resources\\bin", 7, "docker",
              examples=("docker", "docker-compose", "kubectl")),
        _part("system", "C:\\Program Files (x86)\\OldScanner\\bin", 0, exists=False),
        _part("user", APPS + "Programs\\Python\\Python39\\Scripts\\", 8, "python-scripts",
              examples=("pip", "pip3", "pytest"), hides=((11, ("pip", "pip3", "pytest")),)),
        _part("user", APPS + "Programs\\Python\\Python39\\", 2, "python", examples=("python", "pythonw"),
              hides=((12, ("python", "pythonw")), (13, ("python",)))),
        _part("user", APPS + "Programs\\Python\\Python312\\Scripts\\", 11, "python-scripts",
              examples=("black", "pip", "pip3", "pytest")),
        _part("user", APPS + "Programs\\Python\\Python312\\", 2, "python", examples=("python", "pythonw")),
        _part("user", APPS + "Microsoft\\WindowsApps", 9, "windowsapps",
              "%USERPROFILE%\\AppData\\Local\\Microsoft\\WindowsApps", examples=("python", "python3", "winget", "wt")),
        _part("user", "C:\\Users\\alex\\AppData\\Roaming\\npm", 4, "npm-global", examples=("tsc", "yarn")),
        _part("user", "C:\\Program Files\\Git\\cmd", 3, "git", same_as=5),
        _part("user", APPS + "Programs\\Microsoft VS Code\\bin", 2, "vscode", examples=("code",)),
    ]
    return {"system": "windows", "parts": parts, "lengths": {"system": 402, "user": 455, "total": 1013}}
