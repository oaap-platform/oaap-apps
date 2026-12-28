#!/usr/bin/env python3
"""Marktplatz 0.7: Freigaben, Qualitätsprüfung, Formate, Meldungen (RFC-0077 §17).

Aufruf: python3 test_quality.py
"""
import json
import os
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# wie eine Instanz, die seit 0.6 läuft: die alte Vorgabe steht als Wert da
os.environ["MARKET_FILE_EXTENSIONS"] = "zip,pdf,png,jpg,txt,md,json"
os.environ.pop("MARKET_REVIEW", None)
import app as mk                                              # noqa: E402
import formats                                                # noqa: E402
import render                                                 # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:600]}")


srv = mk.make_server(tempfile.mkdtemp(prefix="market-q-"), 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
ADMIN = {"X-OAAP-User": "joerg", "X-OAAP-Roles": "admin,user"}
BDT = {"X-OAAP-User": "bdt-ki", "X-OAAP-Roles": "user"}
ACME = {"X-OAAP-User": "acme-ki", "X-OAAP-Roles": "user"}
LESER = {"X-OAAP-User": "leser", "X-OAAP-Roles": "user"}


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, who=None, body=None, ctype=None, **heads):
    h = dict(who or {}, **heads)
    if isinstance(body, (dict, list)):
        body, ctype = json.dumps(body).encode(), "application/json"
    if ctype:
        h["Content-Type"] = ctype
    try:
        with urllib.request.build_opener(Stay).open(
                urllib.request.Request(BASE + path, data=body, method=method, headers=h), timeout=20) as r:
            raw, code, hd = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        raw, code, hd = e.read(), e.code, e.headers
    try:
        return code, json.loads(raw), hd
    except ValueError:
        return code, raw.decode("utf-8", "replace"), hd


def form(path, who=ADMIN, **f):
    _c, _b, h = call("POST", path, who, urllib.parse.urlencode(f, doseq=True).encode(), "application/x-www-form-urlencoded")
    return urllib.parse.unquote(h.get("Location") or "")


def up(aid, name, data, role="file", who=BDT):
    b, out = "grenze123", b""
    out += f'--{b}\r\nContent-Disposition: form-data; name="role"\r\n\r\n{role}\r\n'.encode()
    out += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n').encode() + data
    return call("POST", f"/api/v1/entries/{aid}/blobs", who, out + f"\r\n--{b}--\r\n".encode(),
                f"multipart/form-data; boundary={b}")


def entry(aid, **more):
    doc = {"id": aid, "categories": ["muster"],
           "texts": {"de": {"title": f"Titel {aid}", "summary": "Kurz", "description": "Lang"}}}
    return call("POST", "/api/v1/entries", BDT if aid.startswith("bdt") else ACME, dict(doc, **more))


def publish(aid, who=BDT):
    return call("POST", f"/api/v1/entries/{aid}/publish", who, {})[1]


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><style>.a{fill:url(#g)}</style><path class="a" d="M0 0h9v9z"/></svg>'
for v in ("bdt", "acme"):
    form("/admin/vendors", id=v, title_de=v.upper())
    form(f"/admin/vendors/{v}/member", name=f"{v}-ki")
mk.M.set_category("muster", "default", {"de": {"title": "Muster"}})

print("\n=== Freigaben finden ===")
for i in range(3):
    entry(f"bdt-e{i}")
    publish(f"bdt-e{i}")
entry("bdt-luecke", categories=[])
r = publish("bdt-luecke")
ok("ohne Recht wartet alles, die Antwort nennt die Befunde", r["pending"] and r["problems"] == ["keine Kategorie gesetzt"] and "Freigabe" in r["note"], r)
b = call("GET", "/my/", ADMIN)[1]
ok("Katalog führt den Betreiber hin, mit Zahl", 'href="/admin/reviews"' in b and "4 " in b.split("/admin/reviews")[1][:90], b[-900:])
ok("andere sehen davon nichts", "/admin" not in call("GET", "/my/", LESER)[1])
b = call("GET", "/admin", ADMIN)[1]
ok("Übersicht: Karte und Zahl am Reiter", "Wartet auf Ihre Freigabe (4)" in b
   and re.search(r'href="/admin/reviews"[^>]*>Freigaben <span class="oaap-count">4<', b))
ok("angekreuzt ist nur, was ohne Befund ist", b.count('name="id" value=') == 4 and b.count(" checked") == 3)
b = call("GET", "/admin/assets/bdt-e0", ADMIN)[1]
ok("am Eintrag selbst freigeben oder ablehnen", 'value="approve"' in b and 'value="reject"' in b and "Titel bdt-e0" in b)
for c in mk.M.waiting():
    mk.M._x([("UPDATE review SET created_at=created_at-999999 WHERE id=?", (c["id"],))])
ok("altes Warten heißt nicht „eskaliert“", mk.M.reviews("escalated") == [] and len(mk.M.waiting()) == 4)
case = {c["asset"]: c["id"] for c in mk.M.waiting()}
to = form("/admin/review", id=case["bdt-luecke"], verdict="reject", back="/admin/assets/bdt-luecke")
ok("Ablehnen ohne Begründung geht nicht, man bleibt am Eintrag", to.startswith("/admin/assets/bdt-luecke?err=1") and len(mk.M.waiting()) == 4, to)
ok("mehrere auf einmal", "2 freigegeben" in form("/admin/approve", id=[case["bdt-e0"], case["bdt-e1"]]) and len(mk.M.waiting()) == 2)
ok("nur der Betreiber", call("POST", "/admin/approve", BDT, f"id={case['bdt-e2']}".encode(), "application/x-www-form-urlencoded")[0] == 404
   and len(mk.M.waiting()) == 2)
ok("Unsinn wird gemeldet, nicht verschluckt", "err=1" in form("/admin/approve", id=["999", case["bdt-e0"]]))
ok("nichts gewählt", "Nichts" in form("/admin/approve"))

print("\n=== Selbst veröffentlichen, mit Qualitätsprüfung ===")
form("/admin/vendors/bdt/rights", may_publish="1")
r = publish("bdt-e2")
ok("was schon wartete, gilt mit dem neuen Recht beim nächsten publish", r["live"] == "1.0.0" and not r["pending"] and r["created"] is False, r)
r = publish("bdt-luecke")
ok("mit Befund wartet es trotzdem, und die Antwort sagt es", r["pending"] and not r["live"] and "Qualitätsprüfung" in r["note"], r)
call("PUT", "/api/v1/entries/bdt-luecke", BDT, {"categories": ["muster"]})
r = publish("bdt-luecke")
ok("behoben: gilt sofort", r["live"] == "1.0.1" and r["problems"] == [] and r["note"] == "" and mk.M.waiting() == [], r)
D = "/api/v1/entries/bdt-e0"
r = call("PUT", D, BDT, {"texts": {"en": {"title": "Only title"}}})[1]
ok("halbe Sprache ist ein Befund", r["problems"] == ["texts.en.summary fehlt", "texts.en.description fehlt"], r["problems"])
call("PUT", D, BDT, {"texts": {"en": None, "de": {"description": "![a](plan.svg) und ![b](https://example.org/x.png)"}}})
pr = call("GET", D, BDT)[1]["problems"]
ok("fehlendes und fremdes Bild im Text", len(pr) == 2 and "plan.svg" in pr[0] and "fremden Adresse" in pr[1], pr)
form("/admin/vendors/bdt/rights", may_publish="1", need_image="1", quota_mb="1")
ok("Bildpflicht je Urheber", any("kein Bild" in x for x in call("GET", D, BDT)[1]["problems"]))
me = call("GET", "/api/v1/me", BDT)[1]["vendor"]
ok("me nennt Rechte, Bildpflicht und Speicher", me["may_publish"] and me["need_image"] and me["quota_mb"] == 1 and not me["may_categorize"], me)
c, r, _ = up("bdt-e0", "gross.txt", b"x" * 1100000)
ok("Speicher voll: 413, nichts bleibt liegen", c == 413 and call("GET", D, BDT)[1]["uploads"] == [], (c, r))
ok("Speicher prüft die Eingabe", "err=1" in form("/admin/vendors/bdt/rights", quota_mb="viel"))
form("/admin/vendors/bdt/rights", may_publish="1", may_categorize="1", quota_mb="50")
ok("Kategorien durch die KI", call("POST", "/api/v1/categories", BDT, {"id": "neu", "texts": {"de": {"title": "Neu"}}})[0] == 201)

print("\n=== Bilder und Formate ===")
c, r, _ = up("bdt-e0", "plan.svg", SVG, "image")
ok("SVG als Bild", c == 201, r)
SV = r.get("sha256")
call("PUT", D, BDT, {"texts": {"de": {"description": "![Der Plan](plan.svg)\n\n```mermaid\ngraph TD; A-->B\n```\n\n- a\n  - b"}}})
bad = {n: up("bdt-e0", "b.svg", d, role)[0] for role in ("image", "file") for n, d in {
    f"{role} skript": SVG.replace(b"<path", b"<script>1</script><path"), f"{role} ereignis": SVG.replace(b"<path", b"<path onclick='x'"),
    f"{role} html": SVG.replace(b"<path", b"<foreignObject/><path"), f"{role} doctype": b'<!DOCTYPE svg [<!ENTITY a "x">]>' + SVG,
    f"{role} aussen": SVG.replace(b"<path", b"<image href='https://e.org/x'/><path"), f"{role} js": SVG.replace(b"<path", b"<a href='javascript:1'/><path"),
    f"{role} css": SVG.replace(b"url(#g)", b"url(https://e.org)"), f"{role} css-flucht": SVG.replace(b"url(#g)", b"u\\72l(//e.org)")}.items()}
ok("aktives SVG wird überall abgelehnt", set(bad.values()) == {400}, bad)
ok("kaputtes YAML nennt die Zeile", "Zeile 2" in up("bdt-e0", "k.yaml", b"a: 1\nb: [1")[1].get("error", ""))
ok("kaputtes JSON und falsche Kodierung auch", up("bdt-e0", "k.json", b"{")[0] == 400 and up("bdt-e0", "k.md", b"\xff\xfe")[0] == 400)
ok("Geheimnis in YAML: 422", up("bdt-e0", "g.yml", b"k: oaapk_k7f3a91c_" + b"Z" * 30)[0] == 422)
ok("unbekannte Endung bleibt draußen", up("bdt-e0", "x.exe", b"MZ")[0] == 400)
F = {n: up("bdt-e0", n, d)[1]["sha256"] for n, d in {
    "a.yaml": b"# Notiz\nname: <b>x</b>\nliste:\n  - eins\n", "lies.md": "# Größe\n<script>x</script>\n![p](plan.svg)\n".encode(),
    "d.json": b'{"a":[1,2]}', "bild.svg": SVG.replace(b"9z", b"8z"), "z.zip": b"PK"}.items()}
ok("vor der Veröffentlichung ist nichts davon öffentlich", all(call("GET", f"{w}/{x}")[0] == 404 for x in F.values() for w in ("/raw", "/d"))
   and call("GET", f"/raw/{F['a.yaml']}", BDT)[0] == 404)
b = call("GET", f"/admin/assets/bdt-e0/files/{F['lies.md']}", ADMIN)
ok("der Betreiber liest sie im Entwurf, dargestellt", b[0] == 200 and "<h1 id=" in b[1] and "&lt;script&gt;" in b[1] and "/blobs/" + SV in b[1], b[1][-700:])
r = publish("bdt-e0")
ok("veröffentlicht", r["live"] == "1.0.1", r)
a = call("GET", "/api/public/v1/assets/bdt-e0?html=1")[1]
fs = {x["name"]: x for x in a["files"]}
ok("Lese-API nennt Format und Wege", {n: x["format"] for n, x in fs.items()} == {
    "a.yaml": "yaml", "lies.md": "markdown", "d.json": "json", "bild.svg": "svg", "z.zip": "zip"} and "raw_url" not in fs["z.zip"]
   and all("html_url" in fs[n] for n in ("a.yaml", "lies.md", "d.json", "bild.svg")), fs)
ok("Beschreibung als HTML mit voller Bildadresse", f'src="{BASE}/img/{SV}"' in a["description_html"] and "mermaid-src" in a["description_html"]
   and a["images"][0]["name"] == "plan.svg", a["description_html"])
c, b, h = call("GET", f"/raw/{F['lies.md']}")
ok("roh: Text, kein HTML, aus jeder Webseite", c == 200 and b.startswith("# Größe") and h["Content-Type"].startswith("text/plain")
   and h["Access-Control-Allow-Origin"] == "*" and "sandbox" in h["Content-Security-Policy"], dict(h))
c, b, h = call("GET", f"/raw/{F['lies.md']}?as=html")
ok("dargestellt: sicheres HTML in der Sandbox", c == 200 and "<script" not in b and f"/img/{SV}" in b and "sandbox" in h["Content-Security-Policy"], b)
c, b, h = call("GET", f"/img/{SV}")
ok("SVG-Bild: Typ und Sandbox", c == 200 and h["Content-Type"] == "image/svg+xml" and h["Content-Security-Policy"].endswith("sandbox"), dict(h))
b = call("GET", "/assets/bdt-e0?lang=de")[1]
ok("Seite: Bild im Text, Diagramm, Liste in der Liste, Dateien zum Lesen", 'alt="Der Plan"' in b and "/static/md/view.js" in b
   and "<ul><li>a<ul><li>b" in b and f"/files/{F['a.yaml']}" in b and "Fehler zu melden" in b, b[-2500:])
ok("ohne Diagramm kein Skript dafür", "/static/md/view.js" not in call("GET", "/assets/bdt-e2")[1])
for n, has in (("a.yaml", '<span class="k-key">name</span>: &lt;b&gt;'), ("d.json", "&quot;a&quot;: ["), ("bild.svg", "data:image/svg+xml;base64,")):
    x, y = (call("GET", f"/assets/bdt-e0/files/{F[n]}{q}")[1] for q in ("", "?view=raw"))
    ok(f"{n}: dargestellt und roh", has in x and 'class=raw' not in x and "class=raw" in y, x[-600:])
ok("Datei eines anderen Eintrags, ZIP, Unsinn: 404", {call("GET", p)[0] for p in (
    f"/assets/bdt-e2/files/{F['a.yaml']}", f"/assets/bdt-e0/files/{F['z.zip']}", "/assets/bdt-e0/files/x", "/assets/bdt-e0/x", "/raw/x", f"/raw/{F['z.zip']}")} == {404})
big = b"\xef\xbb\xbf" + b'{"a":"' + b"x" * (3 << 20) + "ü\"}".encode()
over = b'{"a":"' + b"y" * (mk.RAW_BYTES + 1) + b'"}'
entry("bdt-gross")
G = {n: up("bdt-gross", n, d)[1]["sha256"] for n, d in {"gross.json": big, "riesig.json": over}.items()}
ok("große Datei vor der Veröffentlichung: 404", {call("GET", f"/raw/{x}")[0] for x in G.values()} == {404})
publish("bdt-gross")
gs = {x["name"]: x for x in call("GET", "/api/public/v1/assets/bdt-gross")[1]["files"]}
c, b, h = call("GET", f"/raw/{G['gross.json']}")
ok("über 2 MB: andere Web-Apps bekommen sie ganz (D26)", c == 200 and h["Access-Control-Allow-Origin"] == "*"
   and h["Content-Type"].startswith("text/plain") and "sandbox" in h["Content-Security-Policy"]
   and int(h["Content-Length"]) == len(big) - 3 and (b if isinstance(b, dict) else json.loads(b))["a"].endswith("xü"), dict(h))
ok("HEAD nennt die Größe", call("HEAD", f"/raw/{G['gross.json']}")[2]["Content-Length"] == str(len(big) - 3))
ok("die Ansicht auf der Seite bleibt bei 2 MB", "raw_url" in gs["gross.json"] and "html_url" not in gs["gross.json"]
   and call("GET", f"/raw/{G['gross.json']}?as=html")[0] == 404 and call("GET", f"/assets/bdt-gross/files/{G['gross.json']}")[0] == 404)
c, b, h = call("GET", f"/raw/{G['riesig.json']}")
ok("über der Grenze: 413 mit Grund, keine raw_url, Laden geht", c == 413 and "20 MB" in str(b) and h["Access-Control-Allow-Origin"] == "*"
   and "raw_url" not in gs["riesig.json"] and call("HEAD", f"/d/{G['riesig.json']}")[0] == 200, (c, str(b)[:200]))
ok("GET /me nennt die Grenze", call("GET", "/api/v1/me", BDT)[1]["limits"]["raw_mb"] == 20)
ok("Zeichenwerkzeug wird ausgeliefert, sonst nichts daneben", call("GET", "/static/md/mermaid.min.js")[0] == 200
   and call("GET", "/static/md/../../app.py")[0] == 404)
ok("eigene Endungen des Betreibers gelten", formats.extensions("pdf, .YAML") == {"pdf", "yaml"} and "yaml" in formats.extensions(""))

print("\n=== Frühere Fassungen ===")
call("PUT", D, BDT, {"images": [], "files": [], "texts": {"de": {"description": "Neu"}}})
publish("bdt-e0")
c, o, _ = call("GET", "/api/public/v1/assets/bdt-e0/versions/1.0.1")
ok("alte Fassung samt Bild und Datei lesbar", c == 200 and "Der Plan" in o["texts"]["de"]["description"] and len(o["files"]) == 5
   and call("GET", o["images"][0]["url"][len(BASE):])[0] == 200 and call("GET", o["files"][0]["url"][len(BASE):])[0] == 200, o)
call("POST", D + "/withdraw", BDT, {"version": "1.0.1", "reason": "x"})
ok("zurückgezogen: Fassung, Bild und Datei weg", {call("GET", x)[0] for x in (
    "/api/public/v1/assets/bdt-e0/versions/1.0.1", f"/img/{SV}", f"/raw/{F['a.yaml']}", f"/d/{F['a.yaml']}")} == {404})

print("\n=== Bearbeiten im Browser ===")
b = call("GET", "/admin/assets/bdt-e1?tab=bearbeiten", ADMIN)[1]
rev = re.search(r'name="rev" value="(\d+)"', b).group(1)
f = {"rev": rev, "langs": "de,en", "title_de": "Neu <b>", "summary_de": "Kurz", "description_de": "a\r\nb", "categories": ["muster", "neu"],
     "tags": "eins, zwei", "note": "Tippfehler"}
ok("Entwurf speichern", "gespeichert" in form("/admin/assets/bdt-e1/edit", do="save", **f))
e = call("GET", "/api/v1/entries/bdt-e1", BDT)[1]
ok("derselbe Entwurf, saubere Zeilen, keine leere Sprache, noch nicht öffentlich", e["draft"]["texts"] == {
    "de": {"title": "Neu <b>", "summary": "Kurz", "description": "a\nb"}} and e["draft"]["categories"] == ["muster", "neu"] and e["changed"], e)
ok("alter Stand: abgelehnt statt überschrieben", "err=1" in form("/admin/assets/bdt-e1/edit", do="publish", **f))
ok("veröffentlichen", "1.0.1 veröffentlicht" in form("/admin/assets/bdt-e1/edit", do="publish", **dict(f, rev=e["rev"]))
   and call("GET", "/api/public/v1/assets/bdt-e1?lang=de")[1]["title"] == "Neu <b>")
ok("nicht für die KI", call("POST", "/admin/assets/bdt-e1/edit", BDT, b"rev=1", "application/x-www-form-urlencoded")[0] == 404)

print("\n=== Fehler melden ===")
P = "/api/public/v1/assets/bdt-e1/reports"
MSG = {"kind": "content", "text": "Die Zahl stimmt nicht"}
ok("ohne Anmeldung erst nach Freischaltung", call("POST", P, None, MSG)[0] == 401 and call("OPTIONS", P)[0] == 404
   and "/my/assets/bdt-e1#report" in call("GET", "/assets/bdt-e1")[1])
ok("angemeldet auf der Seite", "m=Danke" in form("/my/assets/bdt-e1/report", LESER, **MSG) or "m=Thank" in form("/my/assets/bdt-e1/report", LESER, **MSG))
ok("von fremder Seite mit Anmeldung nicht", call("POST", "/my/assets/bdt-e1/report", LESER, b"kind=other&text=hallo", "application/x-www-form-urlencoded",
                                               **{"Sec-Fetch-Site": "cross-site"})[0] == 403)
r = call("GET", "/api/v1/reports", BDT)[1]
ok("die KI liest sie, ohne den Namen", r["total"] >= 1 and r["reports"][0]["text"] == MSG["text"] and "leser" not in json.dumps(r), r)
rid = r["reports"][0]["id"]
ok("ein anderer Urheber nicht", call("GET", "/api/v1/reports", ACME)[1]["total"] == 0 and call("GET", f"/api/v1/reports/{rid}", ACME)[0] == 404
   and call("POST", f"/api/v1/reports/{rid}", ACME, {"state": "resolved"})[0] == 404 and call("GET", "/api/v1/reports", LESER)[0] == 404)
ok("„kein Fehler“ nur mit Begründung, danach erledigt", call("POST", f"/api/v1/reports/{rid}", BDT, {"state": "rejected"})[0] == 400
   and call("POST", f"/api/v1/reports/{rid}", BDT, {"state": "resolved", "answer": "In 1.0.2"})[1]["state"] == "resolved")
b = call("GET", f"/admin/reports/{rid}", ADMIN)[1]
ok("der Betreiber sieht, wer gemeldet hat", "leser" in b and "In 1.0.2" in b and call("GET", "/admin/reports", BDT)[0] == 404)
form("/admin/settings", public_pages_shown="1", public_pages="1", reports_public_shown="1", reports_public="1")
c, _b, h = call("OPTIONS", P)
ok("freigeschaltet: Vorabfrage und Meldung von fremder Seite", c == 204 and h["Access-Control-Allow-Origin"] == "*"
   and call("POST", P, None, MSG, **{"Origin": "https://bdt.example", "Sec-Fetch-Site": "cross-site"})[0] == 201
   and call("GET", "/api/public/v1/assets/bdt-e1")[1]["report_url"].endswith(P))
ok("auch auf der öffentlichen Seite; ein mitgeschickter Name zählt nicht", form("/assets/bdt-e1/report", LESER, **MSG).startswith("/assets/bdt-e1?m=")
   and mk.reports.find(mk.M)[0]["by"] == "")
ok("Eingaben geprüft", [call("POST", P, None, x)[0] for x in ({"text": "x"}, {"text": "x" * 2001}, {"text": "hallo du", "kind": "q"}, [],
                                                               {"text": "oaapk_k7f3a91c_" + "Z" * 30})] == [400, 400, 400, 400, 422])
ok("Entwurf oder Unbekanntes: 404", call("POST", "/api/public/v1/assets/gibtsnicht/reports", None, MSG)[0] == 404)
codes = [call("POST", P, None, MSG)[0] for _ in range(12)]
ok("Obergrenze je Asset", codes[0] == 201 and codes[-1] == 429 and len(mk.reports.find(mk.M, "open", "bdt-e1")) <= 11, codes)

print("\n=== Markdown ===")
h = render.to_html('![x" onerror="y](plan.svg)\n\n![z](javascript:1) ![q](data:text/html,x)\n\n```svg\n<svg onload="x">\n```', image_for=lambda n: "/i" if n == "plan.svg" else None)
ok("nichts bricht aus", 'alt="x&quot; onerror=&quot;y"' in h and "javascript" not in h and "data:text" not in h and "<svg" not in h, h)
# CS 1299: Code in einer Adresse blieb roh stehen und wurde zu Attributen des Links
from html.parser import HTMLParser  # noqa: E402


def attributes(md, **k):
    seen = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            seen.extend(a for a, _ in attrs)
    P().feed(render.to_html(md, "d.md", **k))
    return set(seen)


EVIL = '`"onmouseover="alert(1)"style="position:fixed"x="`'
for md in (f"[a](https://e.org/{EVIL})", f"[a](#{EVIL})", f"[a](x.md#{EVIL})", f"![{EVIL}](a.png)", f"![x]({EVIL})",
           f"![x](https://e.org/{EVIL})", f"[![{EVIL}](a.png)](https://e.org/{EVIL})", f"[a](https://e.org/![x]({EVIL}))",
           f"| a |\n|---|\n| [a](https://e.org/{EVIL}) |", f"- [a](https://e.org/{EVIL})", f"# [a](https://e.org/{EVIL})"):
    got = attributes(md, image_for=lambda p: "/m/" + p)
    ok(f"keine fremden Attribute: {md[:28].splitlines()[0]}", got <= {"href", "rel", "target", "src", "alt", "loading", "id", "class"}, got)
h = render.to_html("[a `c` **f**](https://e.org/a_*b*_**c**?x=1&y=2)", "d.md")
ok("Köder: Text im Link behält Code und Fett, die Adresse bleibt, wie sie ist",
   'href="https://e.org/a_*b*_**c**?x=1&amp;y=2"' in h and "a <code>c</code> <strong>f</strong></a>" in h, h)
ok("Listen: Wechsel und Rücksprung", render.to_html("1. a\n   - b\n2. c\n\n- d") ==
   "<ol><li>a<ul><li>b</li></ul></li><li>c</li></ol>\n<ul><li>d</li></ul>", render.to_html("1. a\n   - b\n2. c\n\n- d"))

import time  # noqa: E402
t0 = time.monotonic()
render.to_html("# " + " " * 20000 + "x" + " " * 20000 + "y")
render.to_html("a | b\n" + " " * 20000 + "x")
ok("Überschrift mit vielen Leerzeichen hält nichts an (CS 1360)", time.monotonic() - t0 < 5, time.monotonic() - t0)
ok("Rauten am Ende fallen weg wie bisher", [render.heading(x) for x in ("## b ##", "# c # d #  ", "#x")]
   == [(2, "b"), (1, "c # d"), None])

print("\nALLE PRUEFUNGEN BESTANDEN" if not fails else f"\n{fails} FEHLER")
sys.exit(bool(fails))
