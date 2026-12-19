"""Made-up keyboard settings, with the shape of pcscopio.keyboard.look(): a second layout switched on by accident."""


def look():
    return {
        "system": "windows", "source": "windows", "desktop": "",
        "layouts": [
            {"id": "040a0c0a", "language": "Spanish (Spain, International Sort)", "name": "Spanish",
             "code": "0000040a"},
            {"id": "04090409", "language": "English (United States)", "name": "US", "code": "00000409"},
        ],
        "current": "04090409", "switch": {"language": None, "layout": None}, "options": [],
        "caps": False, "num": True, "filter": False, "sticky": False,
    }
