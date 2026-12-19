"""The screens that live in a module of their own, named like the screen (or as MODULES says), and how they are reached.

Each module has look() to read the computer, tell(data, lang) to put it into words, and show(told, lang, everything)
to print it in the console. Its page is web/<name>.js, with a function <name>View, and its texts data/texts/*/<name>.json.
A screen whose page doesn't exist yet stays out of the menu.
"""

# "look": the page asks for it every so often.  "ask": it explains what the person writes, look(text).
# "watch": it takes a while, only one at a time, and only when the person presses a button.
SCREENS = {
    "slow": "watch", "memory": "look", "startup": "look", "health": "look", "machine": "look", "usage": "look",
    "duplicates": "watch", "unused": "look",
    "protection": "look", "privacy": "look", "remote": "look", "extensions": "look", "accounts": "look",
    "shared": "look", "certificates": "look", "hijack": "look",
    "devices": "watch", "wifi": "look", "traffic": "look",
    "screens": "look", "sound": "look", "printer": "look", "sleep": "look", "usb": "look", "bluetooth": "look",
    "problems": "look",
    "versions": "look", "path": "look", "ports": "look", "server": "look",
    "command": "ask", "permissions": "ask", "error": "ask", "events": "look",
    "services": "look", "battery": "look", "outdated": "look", "sources": "look", "defaults": "look", "updates": "look",
    "activation": "look", "notifications": "look", "grown": "watch", "virtual": "look", "remembered": "look",
    "graphics": "look", "camera": "look", "keyboard": "look", "clock": "look", "variables": "look",
    "timespent": "look", "installed": "look", "drivers": "look", "drives": "look", "upnp": "watch", "links": "look",
}

# The menu, in order: each group and its screens. The page builds its menu from it, and the console its help.
GROUPS = {
    "now": ["status", "programs", "slow", "memory", "battery", "traffic"],
    "pc": ["machine", "health", "usage", "timespent", "startup", "services", "sleep", "clock"],
    "apps": ["installed", "unused", "outdated", "sources", "updates", "activation", "defaults", "notifications"],
    "space": ["disk", "duplicates", "grown", "virtual"],
    "security": ["protection", "privacy", "remote", "extensions", "accounts", "shared", "certificates", "hijack"],
    "network": ["network", "internet", "wifi", "remembered", "devices", "links", "drives", "upnp"],
    "hardware": ["screens", "graphics", "sound", "camera", "keyboard", "printer", "usb", "bluetooth", "drivers"],
    "explain": ["command", "error", "events", "problems"],
    "dev": ["versions", "path", "variables", "ports", "permissions", "server"],
}

# Screens whose module can't take their name, because another part of PCscopio already has it.
MODULES = {"server": "server_review", "screens": "displays"}


def module(name):
    """The module of a screen."""
    import importlib
    return importlib.import_module("." + MODULES.get(name, name), __package__)
