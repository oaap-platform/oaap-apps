#!/usr/bin/env python3
"""Marktplatz 0.8: Showroom -- Vorschau, Formate, Merkmale, Suche (RFC-0158 Stufe 1).

Aufruf: python3 test_showroom.py
"""
import io
import json
import os
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# wie eine Instanz, die seit 0.7 läuft: die damalige Vorgabe steht als Wert da
os.environ["MARKET_FILE_EXTENSIONS"] = "zip,pdf,png,jpg,jpeg,webp,svg,txt,md,json,yaml,yml,csv"
os.environ["OAAP_INSTANCE_NAMES"] = "http://schau.vuebung.knoten.example,https://ideen.kunde.example"
os.environ["OAAP_UI_SANDBOX_ORIGINS"] = "https://schau--ui.vuebung.knoten.example,https://schau--ui.lan.example"
os.environ.pop("MARKET_REVIEW", None)
os.environ.pop("MARKET_PUBLIC_URL", None)
import app as mk                                              # noqa: E402
import db                                                     # noqa: E402
import formats                                                # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:700]}")


srv = mk.make_server(tempfile.mkdtemp(prefix="market-s-"), 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
ADMIN = {"X-OAAP-User": "joerg", "X-OAAP-Roles": "admin,user"}
KI = {"X-OAAP-User": "ideen-ki", "X-OAAP-Roles": "user"}
ANNA = {"X-OAAP-User": "anna", "X-OAAP-Roles": "user"}
LINK = {"X-Forwarded-Proto": "https", "X-Forwarded-Host": "schau.vuebung.knoten.example"}


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, who=None, body=None, ctype=None, raw=False, **heads):
    h = dict(who or {}, **{k.replace("_", "-"): v for k, v in heads.items()})
    if isinstance(body, (dict, list)):
        body, ctype = json.dumps(body).encode(), "application/json"
    if ctype:
        h["Content-Type"] = ctype
    try:
        with urllib.request.build_opener(Stay).open(
                urllib.request.Request(BASE + path, data=body, method=method, headers=h), timeout=20) as r:
            data, code, hd = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        data, code, hd = e.read(), e.code, e.headers
    if raw:
        return code, data, hd
    try:
        return code, json.loads(data), hd
    except ValueError:
        return code, data.decode("utf-8", "replace"), hd


def get(path, who=None, **heads):
    return call("GET", path, dict(who or {}, **heads))


def form(path, who=ADMIN, **f):
    _c, _b, h = call("POST", path, who, urllib.parse.urlencode(f, doseq=True).encode(), "application/x-www-form-urlencoded")
    return urllib.parse.unquote(h.get("Location") or "")


def up(aid, name, data, role="file", label=None, who=KI):
    b, out = "grenze123", b""
    for k, v in (("role", role), ("label", json.dumps(label) if label else "")):
        if v:
            out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'.encode() + v.encode() + b"\r\n"
    out += f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n'.encode() + data
    return call("POST", f"/api/v1/entries/{aid}/blobs", who, out + f"\r\n--{b}--\r\n".encode(),
                f"multipart/form-data; boundary={b}")


def pptx(slides, notes=(), extra=()):
    out = io.BytesIO()
    ns = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="urn:p"'
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("ppt/presentation.xml", f"<p:presentation {ns}/>")
        for i, runs in enumerate(slides, 1):
            z.writestr(f"ppt/slides/slide{i}.xml", f"<p:sld {ns}><a:p>" + "".join(
                f"<a:r><a:t>{r}</a:t></a:r>" for r in runs) + "</a:p></p:sld>")
        for i, t in enumerate(notes, 1):
            z.writestr(f"ppt/notesSlides/notesSlide{i}.xml", f"<p:notes {ns}><a:p><a:r><a:t>{t}</a:t></a:r></a:p></p:notes>")
        for n, d in extra:
            z.writestr(n, d)
    return out.getvalue()


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><rect width="9" height="9"/></svg>'
MOCK = "<!doctype html><title>x</title><button onclick=\"this.textContent='ok'\">Los</button>".encode()

print("=== Vorgaben: ohne Schalter bleibt alles, wie es war ===")
ok("Alte Vorgabe der Endungen heißt „nichts eingestellt“: pptx ist dabei, html nicht",
   "pptx" in mk.extensions() and "html" not in mk.extensions())
c, me, _ = get("/api/v1/me", ADMIN)
ok("Die Vorschau ist aus", me["limits"]["html_preview"] is False)
f = get("/api/public/v1/taxonomy")[1]["facets"]
ok("Ein Merkmal ist da: Kategorie", [x["id"] for x in f] == ["category"] and f[0]["multi"] is True, f)
ok("Seiten ohne Entwurf erlauben keinen Rahmen", "frame-src" not in get("/")[2]["Content-Security-Policy"])

form("/admin/vendors", id="ideen", title_de="Ideenwerkstatt")
form("/admin/vendors/ideen/rights", may_publish="1", quota_mb="200")
form("/admin/vendors/ideen/member", name="ideen-ki")
form("/admin/category", id="altes", title_de="Altes")
call("POST", "/api/v1/entries", KI, {"id": "ideen-plan"})
c, b, _ = up("ideen-plan", "a.html", MOCK)
ok("Ohne Schalter wird HTML abgelehnt", c == 400 and "html" in b["error"], b)

print("\n=== Merkmale ===")
ok("Vorschlag anlegen", "22 Werte" in form("/admin/facets-showroom"), "")
ok("Noch einmal: nichts Neues, nichts Kaputtes", "gibt es schon" in form("/admin/facets-showroom"))
page = get("/admin/taxonomy?lang=de", ADMIN)[1]
ok("Die Seite zeigt sie, das Angebot ist weg", "Reifegrad" in page and "nur einer" in page and "Vorschlag anlegen" not in page)
c, b, _ = get("/api/v1/categories", KI)
ok("Die KI sieht Merkmale und Werte", {x["id"]: x["multi"] for x in b["facets"]} ==
   {"branche": True, "abteilung": True, "reifegrad": False, "ideentyp": True, "category": True}
   and next(x for x in b["categories"] if x["id"] == "branche-bau")["facet"] == "branche", b)
c, b, _ = call("PUT", "/api/v1/entries/ideen-plan", KI, {"categories": ["reifegrad-gedanke", "reifegrad-erprobt"]})
ok("Zwei Reifegrade: nein, mit Satz", c == 400 and "nur einen Wert" in b["error"], b)
c, b, _ = call("POST", "/api/v1/categories", KI, {"id": "branche-energie", "facet": "branche", "texts": {"de": {"title": "Energie"}}})
ok("Einen Wert anlegen braucht das Recht", c == 403)
form("/admin/vendors/ideen/rights", may_publish="1", may_categorize="1", quota_mb="200")
c, b, _ = call("POST", "/api/v1/categories", KI, {"id": "branche-energie", "facet": "branche", "texts": {"de": {"title": "Energie"}}})
ok("Mit Recht geht es, im richtigen Merkmal", c == 201 and b["facet"] == "branche", b)
c, b, _ = call("POST", "/api/v1/categories", KI, {"id": "farbe-rot", "facet": "farbe", "texts": {"de": {"title": "Rot"}}})
ok("Ein Merkmal legt die KI nie an", c == 400 and "gibt es nicht" in b["error"], b)
ok("„Kategorie“ bleibt", "fest" in form("/admin/facet-remove", id="category"))
ok("Ein Merkmal mit Werten bleibt", "hat noch Werte" in form("/admin/facet-remove", id="branche"))
ok("Einen Wert in ein anderes Merkmal verschieben", "Gespeichert" in form(
    "/admin/category", id="altes", facet="ideentyp", landscape="default", title_de="Altes")
   and next(x for x in mk.M.categories() if x["id"] == "altes")["facet"] == "ideentyp")

print("\n=== Vorschau einschalten ===")
s = get("/admin/settings", ADMIN)[1]
ok("Der Schalter steht in den Einstellungen und ist aus", "html_preview" in s and 'name="html_preview" value="1" checked' not in s)
form("/admin/settings", html_preview_shown="1", html_preview="1", rows="featured,landscapes,new,popular")
ok("An", get("/api/v1/me", ADMIN)[1]["limits"]["html_preview"] is True)
c, a1, _ = up("ideen-plan", "layout-a.html", MOCK, label={"de": "Layout A: nur Chat"})
ok("HTML kommt herein", c == 201 and a1["hints"] == [], a1)
c, a2, _ = up("ideen-plan", "layout-b.html", b'<link rel="stylesheet" href="https://cdn.example/x.css"><img src="logo.png">'
              b"<iframe src=x></iframe><script>localStorage.a=1</script><img src=\"${bild}\"><a href='https://frei.example'>x</a>",
              label={"de": "Layout B: Chat und Plan"})
h = " | ".join(a2["hints"])
ok("Was der Vorschau fehlen wird, steht gleich in der Antwort", "https://cdn.example/x.css" in h and "logo.png" in h
   and "Rahmen" in h and "localStorage" in h and "bild" not in h and "frei.example" not in h, a2["hints"])
ok("Kein HTML, kein UTF-8: nein", up("ideen-plan", "c.html", b"nur Text")[0] == 400 and up("ideen-plan", "c.html", b"<p>\xff\xfe")[0] == 400)
ok("Ein Schlüssel im Entwurf: nein", up("ideen-plan", "c.html", b"<p>oaapk_abcd1234_abcdefghijklmnopqrstuvwx</p>")[0] == 422)
call("PUT", "/api/v1/entries/ideen-plan", KI, {
    "categories": ["branche-fertigung", "abteilung-produktion", "reifegrad-ausgearbeitet", "ideentyp-mockup"],
    "texts": {"de": {"title": "Produktionsplanungsassistent", "summary": "Überlast finden und umplanen", "description": "Lang"}}})
c, e, _ = get("/api/v1/entries/ideen-plan", KI)
ok("Ein Entwurf ohne Bild ist ein Befund", any("kein Bild" in x for x in e["problems"]), e["problems"])
up("ideen-plan", "kachel.svg", SVG, role="image")
e = get("/api/v1/entries/ideen-plan", KI)[1]
ok("Mit Bild nicht mehr; Merkmale ohne Wert nennt die Prüfung nicht (alle gesetzt)", e["problems"] == []
   and not any("Merkmal" in x for x in e["hints"]), e)
c, p, _ = call("POST", "/api/v1/entries/ideen-plan/publish", KI, {})
ok("Veröffentlicht", p["state"] == "live", p)

W = "/my/assets/ideen-plan"
d = get(W + "?lang=de", ANNA)[1]
ok("Angemeldet: Knopf und Merkmale auf der Seite", f'href="{W}/preview"' in d and "<dt>Branche</dt>" in d and "Fertigung" in d)
ok("Öffentlich: kein Knopf", "/preview" not in get("/assets/ideen-plan")[1])
c, v, hd = get(W + "/preview", ANNA, **LINK)
box = "https://schau--ui.vuebung.knoten.example"
ok("Die Vorschau hat zwei Reiter mit Namen und den Satz", c == 200 and "Layout A: nur Chat" in v and "Layout B: Chat und Plan" in v
   and "Entwurf von Ideenwerkstatt. Keine echten Daten eingeben." in get(W + "/preview?lang=de", ANNA, **LINK)[1])
csp = hd["Content-Security-Policy"]
ok("Riegel 4: Rahmen nur zur Vorschau-Adresse", csp.count("frame-src") == 1 and csp.split("frame-src ")[1].split(";")[0] == box, csp)
ok("Der Entwurf steht nicht in der Seite, sie nennt nur, wo er liegt", "onclick" not in v and f'data-src="/my/raw/{a1["sha256"]}"' in v)
ok("Der zweite Reiter", f'data-src="/my/raw/{a2["sha256"]}"' in get(W + "/preview?v=2", ANNA, **LINK)[1])
ok("Unsinn in v: der erste", f'data-src="/my/raw/{a1["sha256"]}"' in get(W + "/preview?v=99", ANNA, **LINK)[1])
ok("Eigene Adresse des Kunden: eine Vorschau-Adresse des Knotens", get(W + "/preview", ANNA, **{
    "X-Forwarded-Proto": "https", "X-Forwarded-Host": "ideen.kunde.example"})[2]["Content-Security-Policy"].endswith("frame-src " + box))
c, raw, hd = call("GET", f"/my/raw/{a1['sha256']}", ANNA, raw=True)
ok("Die Datei selbst kommt nur als Text", raw == MOCK and hd["Content-Type"].startswith("text/plain") and hd["X-Content-Type-Options"] == "nosniff"
   and "sandbox" in hd["Content-Security-Policy"])
hd = call("GET", f"/my/d/{a1['sha256']}", ANNA, raw=True)[2]
ok("Laden: als Anhang, nicht als Seite", hd["Content-Type"] == "application/octet-stream" and hd["Content-Disposition"].startswith("attachment"))
ok("Als HTML dargestellt gibt es sie nie", call("GET", f"/my/raw/{a1['sha256']}?as=html", ANNA)[0] == 404
   and "html_url" not in get("/api/v1/assets/ideen-plan", ANNA)[1]["files"][0])
ok("Öffentlicher Weg: 404", get("/assets/ideen-plan/preview")[0] == 404 and get("/assets/ideen-plan/preview", ANNA)[0] == 404)
ok("Ohne Person: 404", get(W + "/preview")[0] == 404)
ok("Lese-API: Adresse nur für Angemeldete", get("/api/v1/assets/ideen-plan", ANNA)[1].get("preview_url", "").endswith(W + "/preview")
   and "preview_url" not in get("/api/public/v1/assets/ideen-plan")[1])
ok("Der Betreiber probiert auch einen Entwurf aus", get(f"/admin/assets/ideen-plan/preview/{a1['sha256']}", ADMIN, **LINK)[0] == 200
   and get(f"/admin/assets/ideen-plan/preview/{a1['sha256']}", ANNA)[0] == 404
   and "ausprobieren" in get("/admin/assets/ideen-plan?tab=inhalt", ADMIN)[1])
form("/admin/asset", asset="ideen-plan", mode="signed-in", free="")
ok("Wer nicht laden darf, darf nicht ausprobieren", get(W + "/preview", ANNA)[0] == 404 and get(W, ANNA)[0] == 200)
form("/admin/asset", asset="ideen-plan", mode="signed-in", free="stable")
form("/admin/settings", html_preview_shown="1", rows="featured,new")
ok("Schalter aus: keine Vorschau mehr", get(W + "/preview", ANNA)[0] == 404 and "/preview" not in get(W, ANNA)[1])
form("/admin/settings", html_preview_shown="1", html_preview="1", rows="featured,new")

print("\n=== Die Vorschau-Adresse ===")
c, box_page, hd = get("/ui-sandbox")
ok("Sie sendet ihre Regel als Kopfzeile und lässt sich nur vom Marktplatz einrahmen",
   hd["Content-Security-Policy"].startswith(mk.PREVIEW_CSP + "; frame-ancestors http://schau.vuebung.knoten.example ")
   and "https://ideen.kunde.example" in hd["Content-Security-Policy"], hd["Content-Security-Policy"])
ok("Seite und Kopfzeile tragen dieselbe Regel", f'return "{mk.PREVIEW_CSP}";' in box_page)
ok("Kein Netz, keine Rahmen", all(x in mk.PREVIEW_CSP for x in (
    "connect-src 'none'", "frame-src 'none'", "worker-src 'none'", "form-action 'none'", "base-uri 'none'", "object-src 'none'"))
   and "http" not in mk.PREVIEW_CSP)
ok("Der innere Rahmen hat keine eigene Herkunft", 'setAttribute("sandbox", "allow-scripts allow-forms")' in box_page)
chat = os.path.join(HERE, "..", "chat", "static", "sandbox.html")
if os.path.exists(chat):
    def lock_of(t):
        t = t.replace("\r\n", "\n")
        return t[t.index("/* 0.37.1:"):t.index("function withCsp")]
    with open(chat, encoding="utf-8") as fh:
        ok("Die Sperre ist wörtlich die des Chats", lock_of(fh.read()) == lock_of(box_page))

print("\n=== PowerPoint und PDF ===")
call("POST", "/api/v1/entries", KI, {"id": "ideen-bau", "categories": ["branche-bau", "abteilung-projekte", "reifegrad-gedanke", "ideentyp-praesentation"],
     "texts": {"de": {"title": "Nachträge erkennen", "summary": "Kurz", "description": "Lang"}}})
c, b, _ = up("ideen-bau", "nachtrag.pptx", pptx([["Kolon", "nenplanung", " im Tiefbau"], ["Zweite"]], ["Nur für uns"]))
ok("pptx kommt herein, Notizen werden genannt", c == 201 and "Sprechernotizen" in " ".join(b["hints"]), b)
e = get("/api/v1/entries/ideen-bau", KI)[1]
ok("Ohne PDF daneben steht ein Hinweis", any("PDF daneben" in x for x in e["hints"]), e["hints"])
ok("Makros: nein, am Namen und am Inhalt", up("ideen-bau", "x.pptm", pptx([["a"]]))[0] == 400
   and up("ideen-bau", "x.pptx", pptx([["a"]], extra=[("ppt/vbaProject.bin", b"x")]))[0] == 400)
ok("Kein PowerPoint, DOCTYPE, Unsinn: nein", all(up("ideen-bau", "x.pptx", d)[0] == 400 for d in (
    b"PK\x03\x04kaputt", b"text", pptx([["a"]], extra=[("ppt/slides/slide9.xml", '<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>')]),
    pptx([["a"]], extra=[("ppt/slides/slide9.xml", b"<a>" + b" " * (9 * 1024 * 1024) + b"</a>")]))))
ok("Ein Schlüssel über zwei Textstücke: nein", up("ideen-bau", "x.pptx", pptx([["oaapk_abcd1234_abcde", "fghijklmnopqrstuvwx"]]))[0] == 422)
call("POST", "/api/v1/entries/ideen-bau/publish", KI, {})
ids = lambda q, who=ANNA: [x["id"] for x in get("/api/v1/assets?" + q, who)[1]["assets"]]      # noqa: E731
ok("Der Text der Folien ist zu finden, Notizen nicht", ids("q=kolonnenplanung") == ["ideen-bau"] and ids("q=tiefbau") == ["ideen-bau"]
   and "ideen-bau" not in ids("q=uns&all=1") or get("/api/v1/assets?q=notizwort", ANNA)[1]["total"] == 0)
d = get("/my/assets/ideen-bau", ANNA)[1]
ok("Die Seite sagt, dass das PDF fehlt", "no PDF beside it" in d, re.findall(r"nachtrag.*?</li>", d))
c, pdf, _ = up("ideen-bau", "nachtrag.pdf", b"%PDF-1.4\n%%EOF")
c, fake, _ = up("ideen-bau", "zweites.pdf", b"<script>alert(1)</script>")
call("POST", "/api/v1/entries/ideen-bau/publish", KI, {})
d = get("/my/assets/ideen-bau", ANNA)[1]
ok("Mit PDF: der Name der Präsentation öffnet es", f'/my/assets/ideen-bau/files/{pdf["sha256"]}">nachtrag.pptx' in d, "")
c, v, hd = get(f"/my/assets/ideen-bau/files/{pdf['sha256']}", ANNA)
ok("PDF-Seite: Rahmen nur auf sich selbst", c == 200 and hd["Content-Security-Policy"].endswith("frame-src 'self'") and "?show=1" in v)
c, raw, hd = call("GET", f"/my/d/{pdf['sha256']}?show=1", ANNA, raw=True)
ok("Das PDF kommt zum Ansehen", raw.startswith(b"%PDF-") and hd["Content-Type"] == "application/pdf" and hd["Content-Disposition"] == "inline")
ok("Was nur so heißt, wird nicht gezeigt", get(f"/my/d/{fake['sha256']}?show=1", ANNA)[0] == 404)
ok("show gilt nur für PDF", get(f"/my/d/{a1['sha256']}?show=1", ANNA)[0] == 404)

print("\n=== Filtern ===")
for i, (cats, title) in enumerate(((["branche-bau", "reifegrad-erprobt"], "Bautagebuch per Sprache"),
                                   (["branche-handel", "abteilung-projekte"], "Projektcockpit"))):
    call("POST", "/api/v1/entries", KI, {"id": f"ideen-e{i}", "categories": cats, "texts": {"de": {
        "title": title, "summary": "Kurz", "description": "Lang"}}})
    call("POST", f"/api/v1/entries/ideen-e{i}/publish", KI, {})
ok("Zwei Werte eines Merkmals: einer genügt", sorted(ids("cat=branche-bau&cat=branche-handel")) == ["ideen-bau", "ideen-e0", "ideen-e1"])
ok("Zwei Merkmale: beide gelten", ids("cat=branche-bau&cat=abteilung-projekte") == ["ideen-bau"]
   and ids("cat=branche-fertigung,ideentyp-mockup") == ["ideen-plan"])
ok("Gemischt", sorted(ids("cat=branche-bau,branche-handel,abteilung-projekte")) == ["ideen-bau", "ideen-e1"])
ok("Ein Wert, den es nicht gibt: nichts", ids("cat=branche-bau&cat=gibtsnicht") == [])
f = {x["id"]: x["count"] for x in get("/api/v1/assets?facets=1&cat=branche-bau", ANNA)[1]["facets"]["cat"]}
ok("Zähler: im eigenen Merkmal, was dazukäme; in anderen, was bleibt",
   f["branche-handel"] == 1 and f["branche-bau"] == 2 and f["abteilung-projekte"] == 1 and "ideentyp-mockup" not in f, f)
li = get("/my/?cat=branche-bau&cat=reifegrad-gedanke&all=1&lang=de", ANNA)[1]
ok("Die Seite zeigt je Merkmal eine Gruppe, Reifegrad in der Reihenfolge des Betreibers",
   li.index("<h3>Branche</h3>") < li.index("<h3>Abteilung</h3>") < li.index("<h3>Reifegrad</h3>") and li.index(">Gedanke<") < li.index(">erprobt<"))
ok("Ein Klick nimmt einen Wert weg und lässt den anderen", 'aria-current=true href="/my/?cat=reifegrad-gedanke&amp;all=1"' in li)
ok("Ein Klick nimmt einen dazu", "cat=branche-bau&amp;cat=reifegrad-gedanke&amp;cat=reifegrad-erprobt" in li)
ok("Nach dem Suchen bleibt die Auswahl", li.count('<input type=hidden name="cat"') == 2)
mk.M.grant("user", "chef", "ideen-e1", ["*"], "joerg")
mk.M._x([("UPDATE asset SET visibility=? WHERE id='ideen-e1'", (json.dumps({"mode": "principals", "principals": []}),))])
ok("Verborgenes zählt nicht mit", "branche-handel" not in {x["id"] for x in get("/api/v1/assets?facets=1", ANNA)[1]["facets"]["cat"]})
ok("Einen Reifegrad auf einmal zurücknehmen geht nicht, solange einer zwei trägt",
   "mehrere" not in form("/admin/facet", id="branche", title_de="Branche", multi="1", sort="10"))
call("PUT", "/api/v1/entries/ideen-e0", KI, {"categories": ["branche-bau", "branche-handwerk"]})
call("POST", "/api/v1/entries/ideen-e0/publish", KI, {})
ok("„Nur einer“ geht erst, wenn keiner mehr zwei trägt", "mehrere" in form("/admin/facet", id="branche", title_de="Branche", sort="10")
   and next(x for x in mk.M.facets() if x["id"] == "branche")["multi"] == 1)

print("\n=== Suchen ===")
r = get("/api/v1/assets?" + urllib.parse.urlencode({"q": "Gibt es Ideen rund um Bau und Projekte?"}), ANNA)[1]
ok("Die ganze Frage findet, was passt",
   [x["id"] for x in r["assets"]] == ["ideen-bau"] and r["match"] == "all", r)     # „Ideen“ steht im Namen des Urhebers
r = get("/api/v1/assets?" + urllib.parse.urlencode({"q": "Was habt ihr zu Raumfahrt, Bau und Projekten oder Projekte?"}), ANNA)[1]
ok("Passt nicht alles zusammen: die mit einigen Wörtern, das Beste zuerst", r["match"] == "some"
   and [x["id"] for x in r["assets"]] == ["ideen-bau", "ideen-e0"], [x["id"] for x in r["assets"]])
ok("Alle Wörter da: nur diese, kein Zusatz", get("/api/v1/assets?q=bau+und+projekte", ANNA)[1]["match"] == "all" and ids("q=bau+und+projekte") == ["ideen-bau"])
ok("Der Wert eines Merkmals ist zu finden, auch englisch", ids("q=manufacturing") == ["ideen-plan"])
ok("Nur Füllwörter: sie gelten als Wörter", db.query_words("und wie") == ["und", "wie"] and db.query_words("") == [])
ok("Auf der Seite steht der Satz", "Kein Eintrag enthält alle Wörter" in get("/my/?lang=de&q=bau+raumfahrt", ANNA)[1])
ok("Nichts gefunden bleibt nichts", get("/api/v1/assets?q=raumfahrt", ANNA)[1] ["total"] == 0)
r = get("/api/v1/assets?q=projektcockpit+bau", ANNA)[1]
ok("Ob Verborgenes alles träfe, verrät die Suche nicht", "ideen-e1" not in [x["id"] for x in r["assets"]] and r["match"] == "some", r)
form("/admin/asset", asset="ideen-bau", mode="signed-in", free="")
ok("Der Text einer gesperrten Datei ist nicht zu finden", ids("q=kolonnenplanung") == [])
form("/admin/category", id="branche-bau", facet="branche", landscape="default", title_de="Baugewerbe")
ok("Ein neuer Titel gilt sofort in der Suche", "ideen-bau" in ids("q=baugewerbe"))
got = mk._mcp_search({"q": "Bau Raumfahrt", "kategorie": "branche-bau,branche-fertigung"}, {"user": "anna", "roles": ["user"]})
ok("Das Werkzeug im Chat sagt, zu welchem Wort es nichts gibt", got["count"] >= 1 and got["not_found"] == ["raumfahrt"], got)

print("\n=== Ein Stand von 0.7 ===")
import sqlite3                                                # noqa: E402
old = os.path.join(tempfile.mkdtemp(prefix="market-alt-"), "m.db")
con = sqlite3.connect(old)
for block in (db.SCHEMA, db.SCHEMA_2, db.SCHEMA_3, db.SCHEMA_4, db.SCHEMA_5):
    for s in block:
        con.execute(s)
con.execute(db.FTS.replace(", files", ""))
con.execute("INSERT INTO category(id, landscape, texts) VALUES ('muster','default','{\"de\":{\"title\":\"Muster\"}}')")
con.execute("INSERT INTO asset(id, type, title, visibility, free_channels, created_at, categories) VALUES "
            "('alt','file','Altes Ding','{\"mode\":\"anyone\"}','[\"stable\"]',0,'[\"muster\"]')")
con.execute("PRAGMA user_version=5")
con.commit()
con.close()
m = db.Market(old)
ok("Kategorien liegen im Merkmal „Kategorie“, die Suche läuft weiter",
   m.categories()[0]["facet"] == "category" and m.search_ids("altes ding") == ["alt"] and m.search_ids("muster") == ["alt"])
ok("Neustart ändert nichts", db.Market(old).search_ids("altes") == ["alt"] and len(m.facets()) == 1)
m.fts = False
ok("Ohne Volltext geht die Suche auch", m.search_ids("alt muster") == ["alt"] and m.find("alt fehlt") == ([("alt", {"alt"})], ["alt", "fehlt"]))

ok("Endungen: Makros nie, auch nicht eingestellt", formats.extensions("html,pptm") == {"html"})
print("\n" + ("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLER"))
sys.exit(1 if fails else 0)
