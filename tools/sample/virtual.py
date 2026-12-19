"""Made-up virtual machines for the screenshots, with the shape of pcscopio.virtual.look()."""
HOME = "C:\\Users\\alex"
GB = 2**30
BOXES = HOME + "\\VirtualBox VMs"


def _disk(path, gb, snapshot=False, exists=True):
    return {"path": path, "size": int(gb * GB) if exists else 0, "exists": exists, "snapshot": snapshot}


def _machine(kind, name, config, folder, disks, others=0, **more):
    total = sum(d["size"] for d in disks) + int(others * GB)
    return {"kind": kind, "name": name, "config": config, "folder": folder, "exists": True, "disks": disks,
            "total": total, "others": int(others * GB), **more}


def look():
    wsl = HOME + "\\AppData\\Local\\wsl\\{3f6c2a71-8e0d-4b5a-9c47-1d2e8f0a6b93}"
    docker = HOME + "\\AppData\\Local\\Docker\\wsl"
    gone = _machine("virtualbox", "Old Windows 7", BOXES + "\\Old Windows 7\\Old Windows 7.vbox",
                    BOXES + "\\Old Windows 7", [])
    gone["exists"] = False
    machines = [
        _machine("virtualbox", "Windows 11 test", BOXES + "\\Windows 11 test\\Windows 11 test.vbox",
                 BOXES + "\\Windows 11 test", [
                     _disk(BOXES + "\\Windows 11 test\\Windows 11 test.vdi", 38.4),
                     _disk(BOXES + "\\Windows 11 test\\Snapshots\\{8a1d0c3e-55f2-4f0e-a3b1-6c9d7e2f4a10}.vdi", 6.2,
                           True)], others=4.1),
        _machine("wsl", "Ubuntu-24.04", "", wsl, [_disk(wsl + "\\ext4.vhdx", 21.7)], version=2, default=True,
                 base_exists=True),
        _machine("docker", "docker-desktop", "", docker + "\\main", [
            _disk(docker + "\\main\\ext4.vhdx", 0.4), _disk(docker + "\\disk\\docker_data.vhdx", 17.9)],
                 version=2, default=False, base_exists=True),
        _machine("vmware", "Kali Linux", HOME + "\\Documents\\Virtual Machines\\Kali\\Kali.vmx",
                 HOME + "\\Documents\\Virtual Machines\\Kali", [
                     _disk(HOME + "\\Documents\\Virtual Machines\\Kali\\Kali.vmdk", 12.3),
                     _disk("E:\\Machines\\Kali-data.vmdk", 0, exists=False)], others=0.2),
        gone,
    ]
    loose = [
        dict(_disk(BOXES + "\\Ubuntu 20.04\\Ubuntu 20.04.vdi", 9.6), kind=""),
        dict(_disk("C:\\ProgramData\\Microsoft\\Windows\\Virtual Hard Disks\\Lab server.vhdx", 14.8), kind="hyperv"),
    ]
    return {"system": "windows", "machines": machines, "loose": loose, "hyperv": True, "private": "",
            "places": sorted([BOXES, HOME + "\\AppData\\Local\\wsl", docker,
                              "C:\\ProgramData\\Microsoft\\Windows\\Virtual Hard Disks"])}
