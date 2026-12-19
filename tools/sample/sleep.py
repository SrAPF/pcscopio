"""Made-up power settings for the screenshots, with the shape of pcscopio.sleep.look()."""
import time


def look():
    return {
        "system": "windows", "admin": False, "awake": {"system": True, "display": False, "away": False},
        "playing": [{"executable": "Spotify.exe", "description": "Spotify"}],
        "keepers": [{"name": "PowerToys Awake", "executable": "PowerToys.Awake.exe"}],
        "plan": {"name": "Balanced", "sleep": [0, 900], "screen": [600, 300], "hibernate": [0, 0],
                 "wake_timers": [2, 0]},
        "battery": True, "can_sleep": True, "modern": False,
        "wake_devices": ["HID Keyboard Device", "HID-compliant mouse", "Intel(R) Ethernet Connection I219-V"],
        "last": {"slept": time.time() - 11 * 3600, "woke": time.time() - 3 * 3600,
                 "source": "Intel(R) Ethernet Connection I219-V", "timer": "", "state": "sleep"},
        "inhibitors": None}
