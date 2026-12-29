"""Räume auf dem Knoten: ein zweiter Raum neben „Elbfabrik“, beide zugleich, danach gelöscht. Dauert etwa eine Minute.
  py -3 -u test_raeume.py http://<knoten>:<port der App> [räume, Vorgabe 2, höchstens 6]
Druckt den Code des Bildschirms von „Elbfabrik“ nie; legt ihn für test/gateway.py in die Datei aus HALLE_CODES."""
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ENV = os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 3, "oaap-reference", "test", ".env")
APP, N = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2
val = lambda k: next(l.split("=", 1)[1].strip().strip("\"'") for l in open(ENV, encoding="utf-8") if l.startswith(k + "="))
schlecht = []


def ok(was, gut, dazu=""):
    print("ok  " if gut else "FEHLER", was, dazu)
    gut or schlecht.append(was)


op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ruf(pfad, **w):
    r = op.open(urllib.request.Request(APP + pfad, urllib.parse.urlencode(w).encode() if w else None, {"Accept": "text/html"}), timeout=20)
    return r.geturl(), r.read().decode()


def anmelden(ziel):
    return op.open(APP + "/auth/login", urllib.parse.urlencode({"next": ziel, "username": val("OAAP_TEST_PORTAL_ADMIN_USER"), "password": val("OAAP_TEST_PORTAL_ADMIN_PASSWORD")}).encode(), timeout=20)


r = anmelden("/?code=ABC234")
ok("Team-Link übersteht die Anmeldung", r.geturl().endswith("/?code=ABC234") and 'value="ABC234"' in r.read().decode())
neu = []
try:
    for i in range(N - 1):
        u, _ = ruf("/raum_oeffnen", titel=f"Messung {i + 1}", teams=6, start=5, bis="")
        neu.append(re.search(r"raum=(r-\w{8})", u)[1])
    alle = ["elbfabrik", *neu]
    time.sleep(2)
    stand = json.loads(op.open(APP + "/healthz", timeout=20).read())["raeume"]
    ok("alle Räume leben", all(stand.get(k) == "verbunden" for k in alle), len(alle))
    codes = {}
    for k in alle:
        s = ruf("/zugaenge?raum=" + k)[1]
        codes[k] = re.search(r"/dashboard/halle\?raum=(\w{16})", s)[1]
        ok(f"{k}: sieben QR-Codes, Links mit der Adresse, die der Browser sieht", s.count('shape-rendering="crispEdges"') == 7 and f"{APP}/?code=" in s)
    if os.environ.get("HALLE_CODES"):
        json.dump(codes, open(os.environ["HALLE_CODES"], "w"))
    vorher = ruf("/leitung/stand?raum=elbfabrik")[1]
    for k in neu:
        ruf("/vorfuehrung", raum=k, an=1, minuten=5, schleife=1)
    time.sleep(int(os.environ.get("HALLE_DAUER", "20")))
    for k in neu:
        ok(f"{k}: Vorführung läuft", len(re.findall(r"<tr><td>\d{4,}</td>", ruf("/leitung/stand?reiter=auftraege&raum=" + k)[1])) >= 5 and "Vorführung beenden" in ruf("/leitung?reiter=spiel&raum=" + k)[1])
    ok("Elbfabrik hat ihren eigenen Zustand", ("Vorführung beenden" in ruf("/leitung?raum=elbfabrik&reiter=spiel")[1]) == (os.environ.get("HALLE_DEMO") == "an"))
finally:
    for k in neu:
        ruf("/raum_loeschen", raum=k)
ok("Räume wieder gelöscht", not any(k in ruf("/leitung")[1] for k in neu))
print("schlecht:", schlecht or "nichts")
sys.exit(bool(schlecht))
