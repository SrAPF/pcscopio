"""Made-up internet use, with the shape of pcscopio.traffic.look(): the 30 days Windows keeps."""
import math

V = "\\device\\harddiskvolume3\\"
HISTORY = [(V + "program files\\mozilla firefox\\firefox.exe", 9.4, .6),
           (V + "program files (x86)\\steam\\steam.exe", 31.2, .3),
           ("", 3.1, .4), (V + "users\\alex\\appdata\\roaming\\spotify\\spotify.exe", 2.2, .1),
           (V + "users\\alex\\appdata\\local\\discord\\app-1.0.9\\discord.exe", 1.4, .5),
           ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0", .3, .02),
           (V + "program files\\microsoft onedrive\\onedrive.exe", .4, 2.6),
           (V + "users\\alex\\appdata\\local\\photosync\\photosync.exe", .05, 1.9),
           ("Microsoft.WindowsStore_8wekyb3d8bbwe", .6, .03),
           (V + "program files (x86)\\microsoft\\edge\\application\\msedge.exe", .5, .04)]


def look():
    gb = 2**30
    return {"system": "windows", "live": None, "history": {
        "failed": False, "networks": 3, "service": "running", "down": int(52.5 * gb), "up": int(6.6 * gb),
        "programs": [{"id": i, "down": int(d * gb), "up": int(u * gb)} for i, d, u in HISTORY]}}


def linux():
    """The same screen on Linux: measured live while it is open."""
    samples = [[3.0, int((400 + 380 * math.sin(i / 4) ** 2) * 3072), int((40 + 30 * math.cos(i / 3) ** 2) * 3072)]
               for i in range(60)]
    programs = [("firefox", {"en": "Firefox", "es": "Firefox"}, "firefox", 9, 0, ["Cloudflare, Inc.", "Google LLC"]),
                ("spotify", {"en": "Spotify", "es": "Spotify"}, "spotify", 3, 0, ["Google LLC"]),
                ("?photosync", None, "photosync", 0, 140, ["Amazon.com, Inc."])]
    return {"system": "linux", "history": None, "live": {
        "adapter": "wlp2s0", "wifi": True, "seconds": 180, "samples": samples,
        "programs": [{"id": k, "names": n, "executable": e, "now": now, "most": max(now, 4), "companies": c,
                      "last": 0, "ago": ago} for k, n, e, now, ago, c in programs]}}
