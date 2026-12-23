"""Wohin ein gespeicherter Zugang gehört (CS 1302).

Ein Zugang wird nie angezeigt. Bliebe er bestehen, wenn jemand nur die Adresse ändert,
ginge er beim nächsten Aufruf an einen Server, für den ihn niemand eingetragen hat.
Verglichen wird der Server (Schema, Name, Port), nicht der Pfad.
"""
from urllib.parse import urlsplit


def server_of(address):
    """`https://API.x.de/v1` → `https://api.x.de:443`; `destination:sap/pfad` → `destination:sap`."""
    address = (address or "").strip()
    if address.startswith("destination:"):
        return address.split("/", 1)[0]
    try:
        u = urlsplit(address)
        port = u.port or {"http": 80, "https": 443}.get(u.scheme.lower(), 0)
    except ValueError:
        return address
    return f"{u.scheme.lower()}://{(u.hostname or '').lower()}:{port}" if u.hostname else address


def moved(old, new):
    return server_of(old) != server_of(new)
