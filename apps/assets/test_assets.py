#!/usr/bin/env python3
"""Tests der Assets (RFC-0167). Aufruf: py -3 test_assets.py; die Raumansicht prüft test_raum.mjs"""
import concurrent.futures
import html
import http.client
import json
import os
import re
import sys
import tempfile
import threading
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import etikett  # noqa: E402
import qr  # noqa: E402
import store as st  # noqa: E402
import views  # noqa: E402

FAILS, COUNT = [], [0]


def ok(what, cond, got=""):
    COUNT[0] += 1
    if not cond:
        FAILS.append(what)
        print(f"  FEHL  {what}  {str(got)[:300]}")


def refused(what, code, f, *a):
    try:
        got = f(*a)
    except st.Problem as e:
        return ok(what, e.code == code, (e.code, e.text))
    ok(what, False, got)


NAMES = "https://assets.kix.knoten.example"
OWN = "https://chat.kix.knoten.example/?karte=ABC"
tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
srv = app.make_server(os.path.join(tmp.name, "a.db"), 0, NAMES, True, "127.0.0.1")
threading.Thread(target=srv.serve_forever, daemon=True).start()
s = srv.store
PORT = srv.server_address[1]


def call(method, path, body=None, role="keyuser", uid="u1", headers=None, raw=False):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    h = {"X-OAAP-User-Id": uid, "X-OAAP-User": uid, "X-OAAP-Roles": role, "Host": "assets.kix.knoten.example",
         "Origin": "https://assets.kix.knoten.example"} if role is not None else {}
    data = urlencode(body, doseq=True) if isinstance(body, (dict, list)) else body
    c.request(method, path, data, {**h, "Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
    r = c.getresponse()
    b = r.read()
    return r.status, (b if raw else b.decode("utf-8", "replace")), dict(r.getheaders())


def doc(title="Maschine 1", acts=(("Öffnen", OWN),), **more):
    return {"title": title, "kind": "Maschine", "plate": "", "actions": list(acts), "crop": 0, "state": "active", **more}


# -------------------------------------------------------------- der Code
text = "HTTPS://ASSETS.KIX.KNOTEN.EXAMPLE/E/ABCDEFGH23"
m = etikett.matrix(text)
ok("Großbuchstaben brauchen weniger Module", len(m) < len(etikett.matrix(text.lower())), len(m))
ok("Kleinbuchstaben gehen den alten Weg", etikett.matrix(text.lower()) == tuple(map(tuple, qr.encode(text.lower()))))
g = qr._Grid((len(m) - 17) // 4)
g.draw_functions()
n, bits, col, up = len(m), "", len(m) - 1, True
form = sum(m[8][i] << (14 - i) for i in range(6)) | m[8][7] << 8 | m[8][8] << 7 | m[7][8] << 6 | sum(m[i][8] << i for i in range(6))
mask = (form ^ 0x5412) >> 10 & 7
g.m = [list(r) for r in m]
g.apply_mask(mask)
while col > 0:
    col -= col == 6
    for r in range(n - 1, -1, -1) if up else range(n):
        for c in (col, col - 1):
            if not g.func[r][c]:
                bits += str(g.m[r][c])
    col, up = col - 2, not up
ok("der Anfang sagt: dichter Zeichensatz, richtige Länge", bits[:4] == "0010" and int(bits[4:13], 2) == len(text), bits[:13])
ALN = {i: c for c, i in etikett.ALNUM.items()}
back = "".join(ALN[int(bits[13 + 11 * i:24 + 11 * i], 2) // 45] + ALN[int(bits[13 + 11 * i:24 + 11 * i], 2) % 45] for i in range(len(text) // 2))
ok("zurückgelesen steht dort die Adresse", back == text, back)
for size in range(21, 58, 4):
    a, k = etikett.window(size)
    ok(f"Bildfenster bei {size} Modulen in der Mitte", k == 0 or a + k / 2 == size / 2, (a, k))
ok("29 Module tragen ein Bild von 7", etikett.window(29) == (11, 7))
ok("lange Titel werden umgebrochen", etikett._lines("Abfüllanlage Halle Nord") != ["Abfüllanlage Halle Nord"])

# ------------------------------------------------------------- Adressen
for good in (OWN, "https://halle.kix.knoten.example/x?y=1#z", "https://kix.knoten.example/", "https://chat.kix.knoten.example:443/"):
    ok("erlaubt: " + good, s.check_url(good) == good)
ok("Umlaute im Weg werden übersetzt", s.check_url("https://wiki.kix.knoten.example/Fräse").endswith("Fr%C3%A4se"))
for bad in ("https://chat.andere.knoten.example/", "https://boese.example/", "https://kix.knoten.example.boese.example/", "http://chat.kix.knoten.example/",
            "javascript:alert(1)", "//boese.example", "https://u:p@chat.kix.knoten.example/", "https://chat.kix.knoten.example@boese.example/",
            "https://boese.example\\@chat.kix.knoten.example/", "https://chat.kix.knoten.example:8443/", "https://a b/", "", "https://[::1", "data:text/html,x",
            "https://x.y.kix.knoten.example/", "https://xkix.knoten.example/", "https://chat.kix.knoten.example./",
            "https://assets.kix.knoten.example/e/ABCDEFGH23", "https://ASSETS.kix.knoten.example//E/x", "https://assets.kix.knoten.example/%65/x", "https://x\r\nSet-Cookie:a/"):
    refused("abgelehnt: " + repr(bad), 422, s.check_url, bad)
s.add_host("*.partner.example", "root")
ok("freigegebener Name mit Stern", s.check_url("https://a.partner.example/"))
refused("der Stern deckt den Namen selbst nicht", 422, s.check_url, "https://partner.example/")
for bad in ("*.de", "*", "https://", "a b.de", "foo/bar", "*.*.de"):
    refused("kein Name zum Freigeben: " + bad, 422, s.add_host, bad, "root")
plain = st.Site("https://dinge.fremd.example,https://assets.kix.knoten.example")
ok("ein eigener Zusatzname öffnet nicht seine Nachbarn", not plain.allowed("x.fremd.example") and plain.allowed("chat.kix.knoten.example"))
ok("ohne Plattformnamen ist nichts erlaubt", not st.Site("").allowed("x.example"))

# --------------------------------------------------------- Seiten, Rechte
ok("Gesundheit ohne Anmeldung", call("GET", "/healthz", role=None)[0] == 200)
ok("ohne Anmeldung nichts", call("GET", "/", role=None)[0] == 401 and call("GET", "/e/ABCDEFGH23", role=None)[0] == 401)
ok("ein Abo-Schlüssel ist keine Person", call("GET", "/", uid="api:x")[0] == 401)
FORM = {"title": "Maschine <1>", "kind": "Maschine", "at0": "Assistent", "au0": OWN, "plate": "Baujahr: 2026\nTyp: <Fräse>"}
code, _, h = call("POST", "/neu", FORM)
one = re.match(r"/a/([0-9a-f]{10})\?ok=1$", h.get("Location", ""))
ok("Keyuser legt an", code == 303 and one, (code, h))
one = one.group(1)
for path in ("/neu", "/drucken", "/einlesen", "/einstellungen", "/ausgabe.json", f"/a/{one}/aendern", "/blatt?code=x"):
    ok("Leser darf nicht: " + path, call("GET", path, role="user")[0] == 403)
for path in ("/neu", "/blatt", "/einlesen", f"/a/{one}/loeschen", f"/a/{one}/bild", "/etikett/x", "/zurueckholen"):
    ok("Leser schreibt nicht: " + path, call("POST", path, FORM, role="user")[0] == 403)
ok("nur Administratoren geben Namen frei", call("POST", "/einstellungen", {"do": "neu", "host": "x.example"})[0] == 403)
ok("nur Administratoren geben aus und holen zurück", call("GET", "/ausgabe.json")[0] == 403 and call("POST", "/zurueckholen", "{}")[0] == 403)
ok("fremde Seite schreibt nicht", call("POST", "/neu", FORM, headers={"Origin": "https://chat.kix.knoten.example"})[0] == 403)
code, page, h = call("GET", f"/a/{one}", role="user")
ok("Leser sieht Titel, Schild und Ziel, maskiert", code == 200 and "Maschine &lt;1&gt;" in page and "&lt;Fräse&gt;" in page and "<Fräse>" not in page
   and 'href="https://chat.kix.knoten.example/?karte=ABC"' in page and "Etiketten" not in page and "/aendern" not in page)
ok("strenge Kopfzeilen", "form-action 'self'" in h["Content-Security-Policy"] and h["Referrer-Policy"] == "same-origin")
code, page, _ = call("POST", "/neu", {**FORM, "au0": "https://boese.example/"})
ok("fremde Adresse: Satz, und die Eingabe bleibt stehen", code == 422 and "boese.example" in page and "Baujahr: 2026" in page and "Assistent" in page, page[-600:])
ok("Titel ist Pflicht", call("POST", "/neu", {"title": " "})[0] == 422)
ok("neun Zeilen sind zu viel", call("POST", "/neu", {**FORM, "plate": "\n".join("a: b" for _ in range(9))})[0] == 422)

# --------------------------------------------------------------- Drucken
code, page, _ = call("POST", "/blatt", {"a": [one], "s": ["wand40", "wand80", "boden"], "strip": "1", "plate": "1"})
labels = {x["sheet"]: x for x in s.labels(one)}
ok("ein Druck: vier Etiketten auf drei Seiten", code == 200 and set(labels) == set(etikett.SHEETS) and page.count('class="seite') == 3, (code, list(labels)))
ok("jede Seite trägt die Messlinie", page.count("genau 100 mm") == 3)
ok("Breite des Codes stimmt", all(f"width:{mm}mm" in page for mm in (32, 40, 80, 165)))
ok("der Abschnitt hat eine eigene Kennung", labels["abschnitt"]["partner"] == labels["boden"]["code"] and labels["abschnitt"]["code"] in page)
ok("Titel auf dem Bogen maskiert", "<1>" not in page and "Maschine &lt;1&gt;" in page)
call("POST", "/blatt", {"a": [one], "s": ["wand40", "wand80", "boden"], "strip": "1"})
ok("noch einmal drucken legt nichts Neues an", len(s.labels(one)) == 4)
code, _, h = call("POST", "/blatt", {"a": [one], "s": ["wand40"], "fresh": "1", "place": "Nordseite"})
ok("zusätzliches Etikett, Neuladen harmlos", code == 303 and h["Location"].startswith("/blatt?code=") and len(s.labels(one)) == 5)
call("POST", "/blatt", {"a": [one], "s": ["wand40"], "place": "Nordseite"})
ok("ein Ort findet sein Etikett wieder", len(s.labels(one)) == 5)
call("POST", "/blatt", {"a": [one], "s": ["wand40"], "place": "Südseite"})
ok("ein neuer Ort bekommt ein neues", len(s.labels(one)) == 6)
ok("ohne Auswahl kein Druck", call("POST", "/blatt", {"s": ["wand40"]})[0] == 422 and call("POST", "/blatt", {"a": [one], "s": ["abschnitt"]})[0] == 422)
ok("die Adresse steht in Großbuchstaben im Code", app.Handler.label_url(type("H", (), {"store": s, "server": srv})(), labels["boden"])
   == f"HTTPS://ASSETS.KIX.KNOTEN.EXAMPLE/E/{labels['boden']['code']}")
floor, wall = labels["boden"], labels["wand40"]

# --------------------------------------------------------------- Scannen
for path in (f"/e/{wall['code']}", f"/E/{wall['code']}", f"/e/{wall['code'].lower()}"):
    code, _, h = call("GET", path, role="user", uid="gast")
    ok("ein Ziel öffnet sich sofort: " + path[:3], code == 303 and h.get("Location") == OWN, (code, h))
ok("gezählt je Etikett", next(x for x in s.labels(one) if x["code"] == wall["code"])["scans"] == 3)
ok("die Zählung kennt keine Person", [c["name"] for c in s.rows("PRAGMA table_info(scans)")] == ["code", "day", "n"])
s.save(one, doc("Maschine 1", (("Assistent", OWN), ("Wiki", "https://a.partner.example/"))), "k")
code, page, _ = call("GET", f"/E/{wall['code']}", role="user")
ok("mehrere Ziele als Seite", code == 200 and page.count("oaap-btn primary") == 2 and OWN in page)
s.drop_host("*.partner.example", "root")
code, page, _ = call("GET", f"/E/{wall['code']}", role="user")
ok("ein entzogener Name ist kein Knopf mehr", code == 200 and "a.partner.example" not in page and "nicht freigegeben" in page)
unknown = call("GET", "/e/ABCDEFGH23", role="user", uid="a1")
s.change_label(wall["code"], "k", withdraw=True)
gone = call("GET", f"/e/{wall['code']}", role="user", uid="a1")
s.save(one, doc(state="inactive"), "k")
off = call("GET", f"/e/{floor['code']}", role="user", uid="a1")
ok("unbekannt, zurückgezogen, abgeschaltet: derselbe Satz", unknown[:2] == gone[:2] == off[:2] and unknown[0] == 404)
ok("abgeschaltet sieht ein Leser auch das Asset nicht", call("GET", f"/a/{one}", role="user")[0] == 404 and "Maschine 1" not in call("GET", "/", role="user")[1])
s.save(one, doc(), "k")
for _ in range(30):
    call("GET", "/e/22222ABCDE", role="user", uid="rater")
ok("wer rät, wartet", call("GET", f"/e/{floor['code']}", role="user", uid="rater")[0] == 429)
ok("andere merken davon nichts", call("GET", f"/e/{floor['code']}", role="user", uid="gast")[0] == 200)

# ------------------------------------------------------------- Etiketten
call("POST", f"/etikett/{floor['code']}", {"place": "Tor <2>", "line": "97,5"})
x = s.label(floor["code"])
ok("gemessene Linie berichtigt die Größe", x["size"] == 160.9 and x["place"] == "Tor <2>", x)
call("POST", f"/etikett/{floor['code']}", {"place": "Tor", "line": ""})
ok("leere Linie lässt die Größe stehen", s.label(floor["code"])["size"] == 160.9)
ok("Unsinn als Linie", call("POST", f"/etikett/{floor['code']}", {"place": "", "line": "nan"})[0] == 422
   and call("POST", f"/etikett/{floor['code']}", {"place": "", "line": "5"})[0] == 422)

# ----------------------------------------------------------------- Bilder
PNG = qr.png(qr.encode("x"))
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><path d="M0 0h1v1z"/></svg>'
ok("PNG", json.loads(call("POST", f"/a/{one}/bild", PNG)[1]).get("go"))
code, got, h = call("GET", f"/a/{one}/bild", role="user", raw=True)
ok("Bild kommt gesandet zurück", got == PNG and h["Content-Type"] == "image/png" and "sandbox" in h["Content-Security-Policy"])
page = call("GET", f"/blatt?code={floor['code']}")[1]
ok("Bild in der Mitte des Bodens", f'<image href="/a/{one}/bild' in page)
ok("auf dem kleinen Abschnitt nicht", page.count("<image ") == 1)
ok("Seitenverhältnis", st.ratio_of(PNG) == 1 and st.ratio_of(b'<svg a="1" viewBox="0 0 100 220">') == 2.2 and st.ratio_of(b"RIFF") == 1
   and st.ratio_of(b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08\x01\x90\x00\xc8" + b"0" * 9) == 2 and st.ratio_of(b'<svg viewBox="0 0 0 nan">') == 1)
ok("SVG", json.loads(call("POST", f"/a/{one}/bild", SVG)[1]).get("go"))
for what, bad in (("Skript in SVG", SVG.replace(b"<path", b"<script>1</script><path")), ("HTML", b"<html></html>"), ("GIF", b"GIF89a....")):
    ok("abgelehnt: " + what, "error" in json.loads(call("POST", f"/a/{one}/bild", bad)[1]))
ok("zu groß", call("POST", f"/a/{one}/bild", b"\xff\xd8\xff" + b"0" * st.MAX_PICTURE)[0] == 413)

# ------------------------------------------- Persona, die im Raum spricht (D9)
site = st.Site("https://assets.kix.knoten.example")
place = type("S", (), {"site": site})()
for url, want in (("https://personas.kix.knoten.example/c/sascha", True), ("https://personas.kix.knoten.example/c/sascha?g=1", True), ("https://personas.kix.knoten.example/c/", False),
                  ("https://personas.kix.knoten.example/c/a/b", False), ("https://personas.kix.knoten.example/p/a", False), ("https://boese.example/c/sascha", False),
                  ("http://personas.kix.knoten.example/c/sascha", False), ("https://x@personas.kix.knoten.example/c/sascha", False), ("https://personas.kix.knoten.example/c/a%2Fb", False)):
    ok("Persona erkannt nur daneben: " + url, bool(views.persona_at(place, [("t", url)])) == want, views.persona_at(place, [("t", url)]))
ok("… ohne Abfrage", views.persona_at(place, [("t", "https://personas.kix.knoten.example/c/sascha?g=1")]) == "https://personas.kix.knoten.example/c/sascha")

K = "https://chat.kix.knoten.example"
ok("Werte nur beim Chat daneben und nur zu einer Karte", [views.values_at(place, [("t", u)]) for u in (K + "/?karte=fk8p3cufwk", K + "?karte=FK8P3CUFWK", K + "/?karte=FK8P3CUFWK&x=1", K + "/a?karte=FK8P3CUFWK",
   "https://boese.example/?karte=FK8P3CUFWK", "https://x@chat.kix.knoten.example/?karte=FK8P3CUFWK")] == [K + "/api/board/at/FK8P3CUFWK"] * 2 + [""] * 4)

# ------------------------------------------- Boden: im Raum (Stufe 2)
code, page, h = call("GET", f"/e/{floor['code']}", role="user", uid="g2")
data = json.loads(html.unescape(re.search(r'data-asset="([^"]*)"', page)[1]))
ok("Bodenetikett: Seite mit „Im Raum ansehen“ statt Sprung", code == 200 and "Im Raum ansehen" in page and OWN in page and "ansehen.js" in page)
ok("… Größe aus dem Etikett, Form aus der Art, das einzige Ziel", data["mm"] == s.label(floor["code"])["size"] and data["form"] == "maschine"
   and data["code"] == floor["code"] and "weiter" not in data and "In Chrome öffnen" in page, data)
ok("… ohne Persona liest die Seite nur bei sich", "connect-src" not in h["Content-Security-Policy"] and data["spricht"] == "" and 'id="arfr"' not in page)
ok("… Kamera und Raum nur für diese App, WebAssembly nur im Leser", "xr-spatial-tracking=(self)" in h["Permissions-Policy"] and "wasm" not in h["Content-Security-Policy"]
   and "wasm-unsafe-eval" in call("GET", "/static/raum/leser.js", role="user")[2]["Content-Security-Policy"])
ok("nur die genannten Dateien", [call("GET", "/static/" + p)[0] for p in ("raum/raum.js", "raum/zxing_reader.wasm", "raum/ZXING-WASM-LICENSE", "../app.py", "raum/..%2f..%2fapp.py", "")] == [200, 200, 404, 404, 404, 404])
mk = s.save("", doc("Fräse", [("Öffnen", K + "/?karte=FK8P3CUFWK")]), "k")
mp = call("GET", f"/e/{s.for_print([mk], ['boden'], 'auto', '', False, False, 'k')[0]}", role="user")
ok("Maschine mit Karte: liest nur beim Chat, kein Mikrofon", f"connect-src 'self' {K}" in mp[2]["Content-Security-Policy"] and "microphone=()" in mp[2]["Permissions-Policy"]
   and json.loads(html.unescape(re.search(r'data-asset="([^"]*)"', mp[1])[1]))["werte"] == K + "/api/board/at/FK8P3CUFWK", mp[2])
s.delete(mk, "k")
evil = s.save("", doc('"><script>alert(1)</script>', kind="Ort", plate="</div>: '\""), "k")
ev = s.for_print([evil], ["boden"], "auto", "", False, False, "k")[0]
code, page, _ = call("GET", f"/e/{ev}", role="user")
ok("fremder Text bleibt Text, ohne Bild nur das Schild", "<script>alert" not in page and json.loads(html.unescape(re.search(r'data-asset="([^"]*)"', page)[1]))["form"] == "schild")
s.delete(evil, "k")

# ----------------------------------- eine andere App des Mandanten fragt
CHAT = "https://chat.kix.knoten.example"
ask = lambda c, origin, uid="kam": call("GET", f"/e/{c}?ziel=1", role="user", uid=uid, headers={"Origin": origin} if origin else {})      # noqa: E731
scans = lambda: sum(x["scans"] for x in s.labels(one))      # noqa: E731
had = scans()
code, body, h = ask(floor["code"], CHAT)
ok("führt zum Fragenden: Adresse, lesbar nur für ihn", code == 200 and json.loads(body) == {"go": OWN} and h["Access-Control-Allow-Origin"] == CHAT
   and h["Access-Control-Allow-Credentials"] == "true" and h["Vary"] == "Origin", (code, body, h))
ok("… und zählt als Scan", scans() == had + 1)
code, body, h = ask(floor["code"], "https://halle.kix.knoten.example")
seen = json.loads(body).get("asset", {})
ok("führt woandershin: eine App daneben erfährt, was jeder sieht", code == 200 and set(seen) == {"title", "kind", "plate", "goes", "picture"} and [u for _, u in seen["goes"]] == [OWN]
   and h["Access-Control-Allow-Origin"] == "https://halle.kix.knoten.example", (code, body))
ok("… und auch das ist ein Scan", scans() == had + 2)
had += 1
for who in ("https://a.halle.kix.knoten.example", "https://kix.knoten.example", "http://halle.kix.knoten.example", "https://chat.bec.knoten.example", "https://boese.example", "http://chat.kix.knoten.example", CHAT + ".boese.example", "null"):
    code, body, h = ask(floor["code"], who)
    ok("alle anderen erfahren nichts: " + who, code == 404 and OWN not in body and "Access-Control-Allow-Origin" not in h, (code, body))
ok("… auch nicht, dass es das Etikett gibt; gezählt wird nichts", ask("22222ABCDE", CHAT)[1] == body == ask("22222ABCDE", "https://halle.kix.knoten.example")[1] and scans() == had + 1, body)
s.save(one, doc(state="inactive"), "k")
ok("abgeschaltet: nichts", ask(floor["code"], CHAT)[0] == 404)
s.save(one, doc(), "k")
ok("ohne Anmeldung nichts", call("GET", f"/e/{floor['code']}?ziel=1", role=None, headers={"Origin": CHAT})[0] == 401)
for _ in range(30):
    ask("22222ABCDE", CHAT, "rater2")
ok("auch hier wartet, wer rät", ask(floor["code"], CHAT, "rater2")[0] == 404 and ask(floor["code"], CHAT, "kam2")[0] == 200)

# --------------------------------------------------------------- Einlesen
TABLE = "Titel;Art;Adresse;Typenschild\nMaschine 1;Maschine;https://halle.kix.knoten.example/1;Baujahr=2020|Typ=A:B\nSascha;Persona;ABC;\n"
rows = s.read_table(TABLE, "https://personas.kix.knoten.example/c/")
ok("Tabelle gelesen", [r["title"] for r in rows] == ["Maschine 1", "Sascha"] and rows[0]["id"] == one and not rows[1]["id"], rows)
ok("Vorsatz vor kurzen Adressen", rows[1]["url"] == "https://personas.kix.knoten.example/c/ABC")
ok("Typenschild aus der Tabelle", rows[0]["plate"] == [["Baujahr", "2020"], ["Typ", "A:B"]], rows[0]["plate"])
before = len(s.assets())
code, page, _ = call("POST", "/einlesen", {"text": TABLE, "prefix": "https://personas.kix.knoten.example/c/"})
ok("Vorschau ändert nichts", code == 200 and "Übernehmen" in page and len(s.assets()) == before)
code, _, h = call("POST", "/einlesen", {"text": TABLE, "prefix": "https://personas.kix.knoten.example/c/", "do": "ja"})
ok("übernommen, Etikett führt zum neuen Ziel", h.get("Location") == "/einlesen?n=2" and len(s.assets()) == before + 1
   and call("GET", f"/e/{s.strip_of(floor['code'])['code']}")[2].get("Location") == "https://halle.kix.knoten.example/1")
bad = TABLE + "X;Y;https://boese.example/;\nSascha;Persona;;\n"
code, page, _ = call("POST", "/einlesen", {"text": bad, "do": "ja", "prefix": "https://personas.kix.knoten.example/c/"})
ok("eine schlechte Zeile hält alles an", code == 200 and "boese.example" in page and "stehen schon weiter oben" in page and len(s.assets()) == before + 1)
ok("aus der Tabellenkalkulation, mit Tabulator", s.read_table("A\tOrt\t\tx\n")[0]["plate"] == [["", "x"]])

# ------------------------------------------------- Ausgeben, Zurückholen
dump = json.loads(call("GET", "/ausgabe.json", role="admin")[1])
other = st.Store(os.path.join(tmp.name, "b.db"), st.Site(NAMES))
n, notes = other.restore(dump, "root")
ok("Ausgabe zurückgeholt, Kennungen und Bilder gleich", n == before + 1 and not notes and other.scan(floor["code"])[1]["id"] == one
   and other.picture(one)["data"] == SVG and other.label(floor["code"])["size"] == 160.9, notes)
ok("zurückgezogen bleibt zurückgezogen", other.label(wall["code"])["state"] == "withdrawn")
ok("zweimal einlesen ist harmlos", other.restore(dump, "root")[0] == n and len(other.assets()) == n)
far = st.Store(os.path.join(tmp.name, "c.db"), st.Site("https://assets.bec.knoten.example"))
ok("in einem anderen Mandanten fallen fremde Ziele weg", len(far.restore(dump, "root")[1]) == 2 and not any(a["actions"] for a in far.assets()))
for what, x in (("falsch", {}), ("Liste", []), ("halb", {"format": st.FORMAT, "assets": [{"id": "0" * 10}]}),
                ("böse Kennung", {"format": st.FORMAT, "assets": [{**dump["assets"][0], "id": "../x"}]})):
    refused("keine Ausgabe: " + what, 422, far.restore, x, "root")
ok("eine kaputte Datei ändert nichts", len(far.assets()) == n)
code, body, _ = call("POST", "/zurueckholen", json.dumps(dump), role="admin", headers={"Content-Type": "application/json"})
ok("Zurückholen über die Seite", json.loads(body) == {"go": "/einstellungen?ok=1"}, body)

# ----------------------------------------------------- Löschen, Last
s.delete(one, "k")
ok("gelöscht: das Etikett ist tot, die Kennung bleibt belegt", call("GET", f"/e/{floor['code']}")[0] == 404 and s.label(floor["code"])["asset"] == "")
with concurrent.futures.ThreadPoolExecutor(12) as ex:
    got = list(ex.map(lambda i: call("POST", "/neu", {**FORM, "title": f"Last {i}"})[0], range(60)))
ok("sechzig gleichzeitig", got == [303] * 60 and sum(a["title"].startswith("Last") for a in s.assets()) == 60, got)
ids = [a["id"] for a in s.assets()]
code, page, _ = call("POST", "/blatt", {"a": ids, "s": ["wand40"], "plate": "1"})
ok("alle auf einmal, acht je Seite", code == 200 and page.count('class="seite') == -(-len(ids) // 8), page.count('class="seite'))
for k, per in etikett.PER_PAGE.items():
    page = call("POST", "/blatt", {"a": ids, "s": [k], "strip": "1"})[1]
    ok(f"die Druckmaske rechnet {k} richtig", page.count('class="seite') == -(-len(ids) // per), page.count('class="seite'))
ok("alle Seiten für alle Rollen erreichbar", all(call("GET", p, role="admin")[0] == 200 for p in ("/", "/?q=last", "/?art=Maschine", "/neu", "/drucken", "/einlesen", "/einstellungen")))
for name in ("qr.py", "svgcheck.py"):
    src = "wegweiser" if name == "qr.py" else "personas"
    a, b = (open(os.path.join(HERE, p, name), "rb").read().replace(b"\r\n", b"\n") for p in (".", f"../{src}"))
    ok(f"{name} ist dieselbe Datei wie in {src}", a == b)
srv.shutdown()
print(f"{COUNT[0] - len(FAILS)} von {COUNT[0]} bestanden")
sys.exit(bool(FAILS))
