"""Made-up services for the screenshots, with the shape of pcscopio.services.look()."""
SYSTEM32 = "C:\\Windows\\System32\\"
FILES = "C:\\Program Files\\"
FILES86 = "C:\\Program Files (x86)\\"


def _service(name, title, state, start, program, group, company="Microsoft Corporation", missing=False, errors=0,
             error_code=0, on_demand=False, description="", user=False):
    return {"name": name, "title": title, "state": state, "start": start, "on_demand": on_demand, "program": program,
            "missing": missing, "group": group, "errors": errors, "error_code": error_code,
            "description": description, "company": company, "user": user}


def look():
    windows = [
        _service("wuauserv", "Windows Update", "running", "manual", SYSTEM32 + "wuaueng.dll", "system",
                 on_demand=True),
        _service("Spooler", "Print Spooler", "running", "auto", SYSTEM32 + "spoolsv.exe", "system"),
        _service("WSearch", "Windows Search", "running", "delayed", SYSTEM32 + "SearchIndexer.exe", "system"),
        _service("SysMain", "SysMain", "running", "auto", SYSTEM32 + "sysmain.dll", "system"),
        _service("bthserv", "Bluetooth Support Service", "running", "manual", SYSTEM32 + "bthserv.dll", "system",
                 on_demand=True),
        _service("AudioSrv", "Windows Audio", "running", "auto", SYSTEM32 + "audiosrv.dll", "system"),
        _service("Dnscache", "DNS Client", "running", "auto", SYSTEM32 + "dnsrslvr.dll", "system", on_demand=True),
        _service("DiagTrack", "Connected User Experiences and Telemetry", "running", "auto",
                 SYSTEM32 + "diagtrack.dll", "system"),
        _service("MapsBroker", "Downloaded Maps Manager", "stopped", "delayed", SYSTEM32 + "moshost.dll", "system",
                 errors=2, error_code=50),
        _service("Fax", "Fax", "stopped", "manual", SYSTEM32 + "fxssvc.exe", "system"),
        _service("RemoteRegistry", "Remote Registry", "stopped", "disabled", SYSTEM32 + "svchost.exe", "system"),
        _service("XblGameSave", "Xbox Live Game Save", "stopped", "manual", SYSTEM32 + "XblGameSave.dll", "system",
                 on_demand=True),
        _service("CDPUserSvc_3c5a1", "Connected Devices Platform User Service", "running", "auto",
                 SYSTEM32 + "CDPUserSvc.dll", "system", user=True),
        _service("WbioSrvc", "Windows Biometric Service", "stopped", "manual", SYSTEM32 + "wbiosrvc.dll", "system"),
    ]
    programs = [
        _service("edgeupdate", "Microsoft Edge Update Service (edgeupdate)", "stopped", "delayed",
                 FILES86 + "Microsoft\\EdgeUpdate\\MicrosoftEdgeUpdate.exe", "programs", on_demand=True),
        _service("Steam Client Service", "Steam Client Service", "stopped", "manual",
                 FILES86 + "Common Files\\Steam\\steamservice.exe", "programs", company="Valve Corporation"),
        _service("NVDisplay.ContainerLocalSystem", "NVIDIA Display Container LS", "running", "auto",
                 SYSTEM32 + "DriverStore\\FileRepository\\nv_dispi.inf_amd64\\Display.NvContainer\\"
                 "NVDisplay.Container.exe", "programs", company="NVIDIA Corporation"),
        _service("AdobeARMservice", "Adobe Acrobat Update Service", "running", "auto",
                 FILES86 + "Common Files\\Adobe\\ARM\\1.0\\armsvc.exe", "programs", company="Adobe Inc."),
        _service("PhotoEditorUpdate", "Photo Editor Updater", "stopped", "auto",
                 FILES + "Photo Editor\\Updater\\peupdate.exe", "unknown", company="", missing=True, errors=6,
                 error_code=2),
        _service("EasyAntiCheat_EOS", "EasyAntiCheat_EOS", "stopped", "manual",
                 FILES86 + "EasyAntiCheat_EOS\\EasyAntiCheat_EOS.exe", "programs", company="Epic Games, Inc."),
    ]
    unknown = [
        _service("SyncHelperSvc", "Sync Helper Service", "running", "auto", FILES + "SyncHelper\\synchelper.exe",
                 "unknown", company="Brightway Software", description="Sync Helper"),
        _service("PrinterToolsMonitor", "Printer Tools Monitor", "stopped", "auto",
                 FILES86 + "PrinterTools\\ptmon.exe", "unknown", company="", errors=4, error_code=1053),
    ]
    return {"windows": True, "admin": False, "failed": False, "days": 7, "services": windows + programs + unknown}
