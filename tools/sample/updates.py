"""A made-up update history for the screenshots, with the shape of pcscopio.updates.look()."""
import time

DAY = 86400


def look():
    now = int(time.time())

    def entry(days, title, result=2, code=0, products=()):
        kb = title.split("(KB")[1].split(")")[0] if "(KB" in title else \
            title.split("KB")[1].split(" ")[0] if " KB" in title else ""
        return {"title": title, "kb": kb, "on": now - days * DAY, "result": result, "code": code,
                "products": list(products)}

    history = [
        entry(0, "Security Intelligence Update for Microsoft Defender Antivirus - KB2267602 (Version 1.421.88.0)",
              products=["Microsoft Defender Antivirus"]),
        entry(1, "Security Intelligence Update for Microsoft Defender Antivirus - KB2267602 (Version 1.421.61.0)",
              products=["Microsoft Defender Antivirus"]),
        entry(3, "2026-12 Cumulative Update for Windows 10 Version 22H2 for x64-based Systems (KB5071234)",
              result=4, code=0x80070070, products=["Windows 10, version 1903 and later"]),
        entry(3, "2026-12 Cumulative Update for .NET Framework 3.5, 4.8 and 4.8.1 for Windows 10 Version 22H2 "
                 "(KB5071301)", products=["Windows 10, version 1903 and later"]),
        entry(3, "Windows Malicious Software Removal Tool x64 - v5.148 (KB890830)", products=["Windows 10"]),
        entry(9, "Realtek Semiconductor Corp. - Extension - 10.0.19041.1"),
        entry(18, "Update for Microsoft Defender Antivirus antimalware platform - KB4052623 (Version 4.18.25110.5)",
              products=["Microsoft Defender Antivirus"]),
        entry(36, "2026-11 Cumulative Update for Windows 10 Version 22H2 for x64-based Systems (KB5068781) "
                  "(19045.6456)", products=["Windows 10, version 1903 and later"]),
        entry(36, "Windows Malicious Software Removal Tool x64 - v5.147 (KB890830)", products=["Windows 10"]),
        entry(41, "9WZDNCRFJ3PT-MICROSOFT.ZUNEMUSIC"),
        entry(66, "2026-10 Cumulative Update for Windows 10 Version 22H2 for x64-based Systems (KB5066791) "
                  "(19045.6396)", products=["Windows 10, version 1903 and later"]),
        entry(70, "Intel Corporation - Display - 31.0.101.4502"),
    ]
    return {"system": "windows", "build": 19045, "revision": 6456, "version": "22H2", "restart": True, "paused": "",
            "history_read": True, "history": history,
            "installed": [{"kb": "5068781", "description": "Security Update", "on": now - 36 * DAY},
                          {"kb": "5071301", "description": "Update", "on": now - 3 * DAY},
                          {"kb": "5011048", "description": "Update", "on": now - 400 * DAY}]}
