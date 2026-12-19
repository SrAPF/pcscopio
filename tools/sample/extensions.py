"""Made-up browser extensions, with the shape of pcscopio.extensions.look()."""
from pcscopio.extensions import _extension


def _names(text):
    return {"en": text, "es": text}


def look():
    return {"system": "windows", "browsers": [
        {"browser": "chrome", "name": "Google Chrome", "profile": "Alex", "extensions": [
            _extension(id="cjpalhdlnbpafiamejdnhcphjbkeiagm", name=_names("uBlock Origin"),
                       description=_names("Finally, an efficient blocker. Easy on CPU and memory."), version="1.62.0",
                       enabled=True, store=True, source="user",
                       permissions=["contextMenus", "storage", "tabs", "webNavigation", "webRequest"],
                       hosts=["<all_urls>"]),
            _extension(id="nngceckbapebfimnlniiiahkandclblb", name=_names("Bitwarden Password Manager"),
                       description=_names("A secure and free password manager for all of your devices."),
                       version="2026.10.2", enabled=True, store=True, source="user",
                       permissions=["clipboardRead", "clipboardWrite", "nativeMessaging", "tabs", "storage"],
                       hosts=["http://*/*", "https://*/*"]),
            _extension(id="ghbmnnjooekpmoecnnnilnnbdlolhkhi", name=_names("Google Docs Offline"),
                       description=_names("Edit, create and view your documents offline."), version="1.111.1",
                       enabled=True, store=True, source="default", permissions=["storage"],
                       hosts=["https://docs.google.com/*", "https://drive.google.com/*"]),
            _extension(id="kpmjjdhbcfebfjgdnpjagcndoelnidfj", name=_names("Quick Search Tab"),
                       description=_names("Search faster from every new tab."), version="3.4.1", enabled=True,
                       store=False, source="policy", permissions=["tabs", "history", "storage"],
                       hosts=["<all_urls>"], overrides=["search", "newtab"])]},
        {"browser": "firefox", "name": "Firefox", "profile": "default-release", "extensions": [
            _extension(id="addon@darkreader.org", name=_names("Dark Reader"),
                       description=_names("Dark mode for every website."), version="4.9.99", enabled=True,
                       store=True, source="user", permissions=["storage", "tabs", "contextMenus"],
                       hosts=["<all_urls>"]),
            _extension(id="{d634138d-c276-4fc8-924b-40a0ea21d284}", name=_names("1Password"),
                       description=_names("The best way to experience 1Password in your browser."), version="8.10.60",
                       enabled=False, store=True, source="user",
                       permissions=["nativeMessaging", "clipboardWrite", "tabs"], hosts=["<all_urls>"])]},
    ]}
