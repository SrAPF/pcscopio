"""Made-up saved Wi-Fi networks, with the shape of pcscopio.remembered.look()."""
from pcscopio.remembered import saved


def look():
    networks = [saved("alex-home", security="wpa2", auto=True), saved("alex-home_5G", security="wpa3", auto=True),
                saved("Airport_Free_WiFi", security="open", auto=True),
                saved("Hotel Mirador Guests", security="open", auto=False),
                saved("CafeCentral", security="open", auto=True),
                saved("Grandma", security="wep", auto=True), saved("Office", security="enterprise", auto=True),
                saved("Train-WiFi", security="owe", auto=False),
                saved("alex's phone", security="wpa2", old_cipher=True, auto=False),
                saved("Garage", security="wpa2", auto=True, hidden=True)]
    networks[0].update(now=True, near=True)
    networks[1]["near"] = True
    networks.sort(key=lambda n: n["name"].lower())
    return {"system": "windows", "radio": True, "readable": True, "networks": networks}
