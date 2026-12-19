"""Made-up shares for the screenshots, with the shape of pcscopio.shared.look() on Windows."""
from pcscopio.shared import _share


def look():
    return {"system": "windows", "server": True, "sharing": ["private"], "discovery": ["private"],
            "networks": ["private"], "guest": False, "public_folder": False,
            "hidden": ["ADMIN$", "C$", "D$", "IPC$"],
            "shares": [
                _share(name="Photos", path="D:\\Photos", kind="folder", remark="Family photos", uses=1,
                       who=[{"who": "everyone", "name": None, "access": "change"}]),
                _share(name="Music", path="D:\\Music", kind="folder", remark="", uses=0,
                       who=[{"who": "account", "name": "kids", "access": "read"},
                            {"who": "account", "name": "alex", "access": "full"}]),
                _share(name="LaserJet", path=None, kind="printer", remark="Office printer", uses=0,
                       who=[{"who": "everyone", "name": None, "access": "read"}])]}
