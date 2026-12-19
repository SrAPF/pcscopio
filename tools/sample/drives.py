"""Made-up network drives for the screenshots, with the shape of pcscopio.drives.look()."""
GB = 2**30


def _d(letter, path, state, answers, free=None, total=None, user="", kind="smb"):
    return {"letter": letter, "path": path, "where": "", "kind": kind, "state": state, "answers": answers,
            "free": free, "total": total, "user": user, "credentials": "", "source": "mapped"}


def look():
    return {"system": "windows", "offline": True, "drives": [
        _d("M:", "\\\\NAS\\music", "connected", "yes", 412 * GB, 1862 * GB, "alex"),
        _d("P:", "\\\\NAS\\photos", "connected", "yes", 412 * GB, 1862 * GB, "alex"),
        _d("S:", "\\\\OLD-OFFICE-PC\\scans", "connected", "no"),
        _d("W:", "\\\\192.168.1.20\\work", "remembered", "unchecked")],
        "shortcuts": [{"name": "Router USB disk", "target": "\\\\192.168.1.1\\usb"}]}
