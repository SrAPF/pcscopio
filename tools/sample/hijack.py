"""A made-up network and browsers with a couple of changes, with the shape of pcscopio.hijack.look()."""


def look():
    return {"system": "windows", "computer": "desktop-alex",
            "hosts": {"path": "C:\\Windows\\System32\\drivers\\etc\\hosts", "read": True, "entries": [
                {"address": "127.0.0.1", "names": ["localhost"]},
                {"address": "192.168.1.20", "names": ["nas.home"]},
                {"address": "0.0.0.0", "names": ["www.malwarebytes.com"]},
                {"address": "0.0.0.0", "names": ["updates.kaspersky-labs.com"]}]},
            "proxy": [{"scope": "user", "server": "127.0.0.1:8888", "pac": "", "bypass": "<local>",
                       "program": "Fiddler"}],
            "dns": [{"adapter": "Wi-Fi", "servers": ["192.168.1.1"], "manual": False},
                    {"adapter": "Ethernet", "servers": ["1.1.1.1", "1.0.0.1"], "manual": True}],
            "browsers": [
                {"browser": "chrome", "name": "Google Chrome", "profile": "Alex",
                 "search": {"name": "Quick Search", "url": "https://search.quick-tab.example/?q={searchTerms}"},
                 "homepage": "", "startup": [],
                 "extensions": [{"name": {"en": "Quick Search Tab", "es": "Quick Search Tab"},
                                 "overrides": ["search", "newtab"]}]},
                {"browser": "firefox", "name": "Firefox", "profile": "default-release",
                 "search": {"name": "DuckDuckGo", "url": ""}, "homepage": "", "startup": [], "extensions": []}],
            "policies": [{"browser": "chrome", "name": "Google Chrome", "groups": ["extensions"],
                          "values": {"ExtensionInstallForcelist": "['kpmjjdhbcfebfjgdnpjagcndoelnidfj']"}}]}
