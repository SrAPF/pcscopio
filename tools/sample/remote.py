"""Made-up remote access for the screenshots, with the shape of pcscopio.remote.look()."""
SVCHOST = "C:\\Windows\\System32\\svchost.exe"


def _program(pid, name, path, key, known=True, services=(), description="", company=""):
    return {"pid": pid, "name": name, "path": path, "key": key, "known": known, "description": description,
            "company": company, "services": [list(s) for s in services]}


def _listener(prog, port, reach, firewall, addresses=("0.0.0.0", "::")):
    return {"program": prog, "protocol": "tcp", "port": port, "reach": reach, "addresses": list(addresses),
            "firewall": firewall}


def look():
    system = _program(4, "System", "", "system")
    steam = _program(7012, "steam.exe", "C:\\Program Files (x86)\\Steam\\steam.exe", "steam")
    photos = _program(6230, "PhotoSync.exe", "C:\\Program Files\\PhotoSync\\PhotoSync.exe", "?photosync.exe",
                      known=False, description="Photo Sync", company="Acme Labs")
    rpc = _program(1012, "svchost.exe", SVCHOST, "svchost", services=[("RpcSs", "Remote Procedure Call (RPC)")])
    spooler = _program(2840, "spoolsv.exe", "C:\\Windows\\System32\\spoolsv.exe", "spoolsv")
    code = _program(9120, "Code.exe", "C:\\Users\\alex\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe",
                    "vscode")
    return {
        "windows": True, "admin": False, "failed": False,
        "listeners": [
            _listener(rpc, 135, "anywhere", "blocked"), _listener(system, 445, "anywhere", "home"),
            _listener(code, 9229, "self", None, ["127.0.0.1"]), _listener(steam, 27036, "anywhere", "home"),
            _listener(photos, 8085, "anywhere", "allowed"), _listener(spooler, 49668, "anywhere", "blocked")],
        "tools": [{"id": "anydesk", "running": True, "key": "remote-control", "service": None, "ports": [7070]}],
        "desktop": {"on": False, "port": 3389, "safer_sign_in": True, "home_edition": False, "firewall": None},
        "firewall": {"kind": "windows", "read": True, "running": True, "active": ["private"], "off": []},
    }
