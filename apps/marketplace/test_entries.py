#!/usr/bin/env python3
"""Marktplatz 0.6: Einträge, Urheber, Fassungen, Lese-API, Schalter (RFC-0077 §16).

Aufruf: python3 test_entries.py
"""
import json
import os
import sqlite3
import struct
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ.pop("MARKET_REVIEW", None)
import app as mk                                              # noqa: E402
import db                                                     # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:500]}")


# ---------------------------------------------------------------- Migration --
mig = os.path.join(tempfile.mkdtemp(prefix="market-mig-"), "market.db")
con = sqlite3.connect(mig)
for s in db.SCHEMA + db.SCHEMA_2 + db.SCHEMA_3:
    con.execute(s)
con.execute("PRAGMA user_version=3")
con.execute("INSERT INTO asset(id, type, title, visibility, free_channels, created_at, publisher) VALUES "
            "('alt','oaap-app','Alt','{\"mode\":\"anyone\"}','[\"stable\"]',0,'Frei')")
con.execute("INSERT INTO release(asset, version, created_at) VALUES ('alt','1.0.0',0)")
con.execute("INSERT INTO placement VALUES ('alt','1.0.0','stable',0,'x')")
con.commit()
con.close()
m = db.Market(mig)
ok("Stand 0.5 kommt mit: Asset, Release, Herausgeber", m.current("alt", "stable")["version"] == "1.0.0"
   and m.asset("alt")["vendor"] == "" and m.asset("alt")["publisher"] == "Frei")
db.Market(mig)
ok("zweiter Start ändert nichts", m._q("PRAGMA user_version")[0]["user_version"] == 8)

# ---------------------------------------------------------------- Server -----
DATA = tempfile.mkdtemp(prefix="market-ent-")
srv = mk.make_server(DATA, 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
ADMIN = {"X-OAAP-User": "joerg", "X-OAAP-Roles": "admin,user"}
BDT = {"X-OAAP-User": "bdt-ki", "X-OAAP-Roles": "user"}
ACME = {"X-OAAP-User": "acme-ki", "X-OAAP-Roles": "user"}
FREMD = {"X-OAAP-User": "wer", "X-OAAP-Roles": "user"}


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, who=None, body=None, ctype=None):
    h = dict(who or {})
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
        return code, raw, hd


def form(path, who=ADMIN, **f):
    c, _b, h = call("POST", path, who, urllib.parse.urlencode(f).encode(), "application/x-www-form-urlencoded")
    return c == 303 and "err=1" not in (h.get("Location") or "")


def multi(path, who, name, data, **fields):
    b, out = "grenze123", b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    out += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n').encode() + data + b"\r\n"
    return call("POST", path, who, out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}")


def png(n):
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + ch(b"IDAT", zlib.compress(bytes([0, n, n, n]))) + ch(b"IEND", b""))


KEY = "oaapk_k7f3a91c_" + "Z" * 30
pub = lambda q="": call("GET", "/api/public/v1/assets" + q)[1]               # noqa: E731
ids = lambda q="": [a["id"] for a in pub(q)["assets"]]                      # noqa: E731

print("\n=== Urheber ===")
ok("Betreiber legt an", form("/admin/vendors", id="bdt", title_de="BDT", title_en="BDT", summary_de="Werkzeuge")
   and form("/admin/vendors", id="acme", title_en="Acme GmbH"))
ok("überschneidende Kennung abgelehnt", not form("/admin/vendors", id="bdt-neu", title_de="X"))
ok("Benutzer zuordnen", form("/admin/vendors/bdt/member", name="bdt-ki") and form("/admin/vendors/acme/member", name="acme-ki"))
ok("ein Benutzer, ein Urheber", not form("/admin/vendors/acme/member", name="bdt-ki"))
ok("Verwaltung nur für den Betreiber", call("GET", "/admin/vendors", BDT)[0] == 404
   and call("POST", "/admin/vendors/bdt/rights", BDT, b"may_publish=1", "application/x-www-form-urlencoded")[0] == 404)
c, me, _ = call("GET", "/api/v1/me", BDT)
ok("me: Urheber, Anfang der Kennung, Grenzen", c == 200 and me["id_prefix"] == "bdt-" and not me["vendor"]["may_publish"]
   and me["limits"]["images"] == 20, me)
ok("ohne Urheber: 403 mit Weg", call("GET", "/api/v1/entries", FREMD)[0] == 403
   and "Urheber" in call("GET", "/api/v1/entries", FREMD)[1]["error"])
ok("ohne Anmeldung: nichts", call("POST", "/api/v1/entries", None, {"id": "bdt-x"})[0] == 401
   and call("GET", "/api/v1/entries")[0] == 404)

print("\n=== Kategorien ===")
CAT = {"id": "musterprojekte", "texts": {"de": {"title": "Musterprojekte"}, "en": {"title": "Sample projects"}}}
ok("KI darf ohne Erlaubnis nicht", call("POST", "/api/v1/categories", BDT, CAT)[0] == 403)
ok("mit Erlaubnis schon", form("/admin/vendors/bdt/rights", may_categorize="1") and call("POST", "/api/v1/categories", BDT, CAT)[0] == 201)
ok("doppelt: 409", call("POST", "/api/v1/categories", BDT, CAT)[0] == 409)
ok("Acme darf weiter nicht", call("POST", "/api/v1/categories", ACME, dict(CAT, id="anderes"))[0] == 403)

print("\n=== Entwurf ===")
E = "/api/v1/entries/bdt-muster-lager"
DOC = {"id": "bdt-muster-lager", "categories": ["musterprojekte"], "tags": ["lager"],
       "texts": {"de": {"title": "Lagerverwaltung", "summary": "Ein Musterprojekt", "description": "# Größe\n<b>x</b>"},
                 "en": {"title": "Warehouse", "summary": "A sample project"}}}
c, e, _ = call("POST", "/api/v1/entries", BDT, DOC)
ok("angelegt als Entwurf", c == 201 and e["state"] == "draft" and e["changed"] and e["rev"] == 1, e)
ok("Hinweise nennen Fehlendes", "texts.en.description fehlt" in e["hints"] and "kein Bild" in e["hints"], e["hints"])
ok("fremde oder schiefe Kennung abgelehnt", call("POST", "/api/v1/entries", BDT, dict(DOC, id="acme-x"))[0] == 400
   and call("POST", "/api/v1/entries", BDT, dict(DOC, id="lager"))[0] == 400
   and call("POST", "/api/v1/entries", BDT, dict(DOC, id="acme-x", vendor="acme"))[0] == 403)
ok("doppelt: 409", call("POST", "/api/v1/entries", BDT, DOC)[0] == 409)
ok("Entwurf ist nirgends öffentlich", ids() == [] and call("GET", "/api/public/v1/assets/bdt-muster-lager")[0] == 404
   and call("GET", "/assets/bdt-muster-lager")[0] == 404 and call("GET", "/my/assets/bdt-muster-lager", ADMIN)[0] == 404
   and "Lagerverwaltung" not in call("GET", "/my/?all=1", ADMIN)[1].decode())
ok("fremder Urheber: 404 überall", {call(mt, E + p, ACME, b)[0] for mt, p, b in (
    ("GET", "", None), ("PUT", "", {"tags": []}), ("DELETE", "", None), ("POST", "/publish", {}),
    ("POST", "/withdraw", {"reason": "x"}), ("GET", "/versions", None))} == {404})
c, e, _ = call("PUT", E, BDT, {"rev": 1, "texts": {"en": {"description": "Text"}}})
ok("Texte je Feld ergänzt", c == 200 and e["draft"]["texts"]["en"]["title"] == "Warehouse"
   and e["draft"]["texts"]["en"]["description"] == "Text" and e["rev"] == 2, e)
ok("alter Stand: 409", call("PUT", E, BDT, {"rev": 1, "tags": ["x"]})[0] == 409)
ok("Sprache weg mit null", call("PUT", E, BDT, {"texts": {"fr": {"title": "Entrepôt"}}})[1]["draft"]["texts"].get("fr")
   and "fr" not in call("PUT", E, BDT, {"texts": {"fr": None}})[1]["draft"]["texts"])
ok("zu lang wird abgelehnt, nicht gekürzt", "301" in call("PUT", E, BDT, {"texts": {"de": {"summary": "x" * 301}}})[1]["error"])
ok("falsche Eingaben: 400, nie 500", {call("PUT", E, BDT, x)[0] for x in (
    {"quatsch": 1}, {"tags": "a"}, {"tags": [f"t{i}" for i in range(21)]}, {"categories": ["gibtsnicht"]}, {"links": [1]},
    {"links": [{"url": "javascript:x"}]}, {"texts": []}, {"texts": {"de": "x"}}, {"texts": {"de": {"title": 5}}},
    {"images": ["0" * 64]}, {"images": 3}, {"images": [7]}, {"icon": 5}, {"rev": "1"}, {"rev": True})} == {400})
ok("kein JSON: 400", call("PUT", E, BDT, b"{", "application/json")[0] == 400)
ok("Geheimnis im Text: 422", call("PUT", E, BDT, {"texts": {"de": {"description": KEY}}})[0] == 422)
ok("alter Weg für Assets schreibt keinen Eintrag", call("PUT", "/api/v1/assets/bdt-muster-lager", ADMIN, {"tags": []})[0] == 404)

print("\n=== Bilder und Dateien ===")
c, r1, _ = multi(E + "/blobs", BDT, "a.png", png(1), role="image", caption='{"de": "Übersicht", "en": "Overview"}')
IMG1 = r1["sha256"]
IMG2 = multi(E + "/blobs", BDT, "b.png", png(2), role="image")[1]["sha256"]
ICON = multi(E + "/blobs", BDT, "i.png", png(3), role="icon")[1]["sha256"]
c2, r2, _ = multi(E + "/blobs", BDT, "projekt.md", b"# Projekt", role="file", caption='{"de": "Unterlagen"}')
FILE1 = r2["sha256"]
ok("hochgeladen und im Entwurf", c == 201 and c2 == 201 and [x["sha256"] for x in r2["draft"]["images"]] == [IMG1, IMG2]
   and r2["draft"]["icon"] == ICON and r2["draft"]["files"][0]["name"] == "projekt.md", r2)
ok("Reihenfolge und Unterschrift ändern", [x["sha256"] for x in call("PUT", E, BDT, {"images": [
    {"sha256": IMG2, "caption": {"de": "Zwei"}}, {"sha256": IMG1, "caption": {"de": "Eins"}}]})[1]["draft"]["images"]] == [IMG2, IMG1])
ok("noch nicht öffentlich, für den Urheber sichtbar", call("GET", f"/img/{IMG1}")[0] == 404 and call("GET", f"/d/{FILE1}")[0] == 404
   and call("GET", f"{E}/blobs/{IMG1}", BDT)[0] == 200 and call("GET", f"{E}/blobs/{IMG1}", ACME)[0] == 404)
call("POST", "/api/v1/entries", ACME, {"id": "acme-eins", "texts": {"en": {"title": "One", "summary": "S"}}})
ok("fremde Prüfsumme lässt sich nicht einhängen", call("PUT", "/api/v1/entries/acme-eins", ACME, {"images": [IMG1]})[0] == 400)
ok("kein Bild, falsche Endung, falsche Rolle, .env", [multi(E + "/blobs", BDT, *x)[0] for x in (
    ("x.png", b"<svg/>"),)] == [400] and multi(E + "/blobs", BDT, "x.exe", b"MZ", role="file")[0] == 400
   and multi(E + "/blobs", BDT, "x.png", png(9), role="quatsch")[0] == 400
   and multi(E + "/blobs", BDT, "k.md", KEY.encode(), role="file")[0] == 422)

print("\n=== Veröffentlichen mit Freigabe ===")
c, p1, _ = call("POST", E + "/publish", BDT, {"notes": {"de": "Erste Fassung"}})
ok("wartet auf den Betreiber", c == 201 and p1["version"] == "1.0.0" and p1["pending"] == "1.0.0" and p1["live"] is None, p1)
ok("noch nichts öffentlich", ids() == [] and call("GET", f"/img/{IMG1}")[0] == 404)
c, again, _ = call("POST", E + "/publish", BDT, {})
ok("noch einmal: nichts Neues", c == 200 and again["created"] is False and len(again["versions"]) == 1)
case = mk.M.reviews("open")[0]
c, b, _ = call("GET", f"/admin/reviews/{case['id']}", ADMIN)
b = b.decode()
ok("Betreiber sieht alle Sprachen, Bilder, Datei, kein HTML", c == 200 and "Lagerverwaltung" in b and "Warehouse" in b and IMG1 in b
   and "projekt.md" in b and "Erste Fassung" in b and "<b>x</b>" not in b)
mk.M.add_reviewer("user", "pruef-ki", "t")
ok("ein Prüfer gibt keinen Eintrag frei", call("POST", f"/api/v1/reviews/{case['id']}", {"X-OAAP-User": "pruef-ki", "X-OAAP-Roles": "user"},
                                             {"verdict": "approve"})[0] == 403)
ok("die KI selbst auch nicht", call("POST", f"/api/v1/reviews/{case['id']}", BDT, {"verdict": "approve"})[0] == 404)
ok("Freigabe", form("/admin/review", id=case["id"], verdict="approve", summary="Gut"))
a = call("GET", "/api/public/v1/assets/bdt-muster-lager?lang=de")[1]
ok("jetzt öffentlich mit allem", a["title"] == "Lagerverwaltung" and a["publisher"] == "BDT" and a["vendor"] == "bdt"
   and a["version"] == "1.0.0" and a["languages"] == ["de", "en"] and a["images"][0]["caption"] == {"de": "Zwei"}
   and a["files"][0]["label"] == {"de": "Unterlagen"} and a["icon_url"].endswith(ICON), a)
ok("Bild- und Dateiadressen gehen ohne Anmeldung", all(urllib.request.urlopen(u).status == 200 for u in
                                                    (a["images"][0]["url"], a["icon_url"], a["files"][0]["url"])))
e = call("GET", E, BDT)[1]
ok("KI sieht die Entscheidung", e["state"] == "live" and e["last_decision"] == {"version": "1.0.0", "result": "approved", "reason": "Gut"}
   and not e["changed"], e)

print("\n=== Zweite Fassung ===")
IMG4 = multi(E + "/blobs", BDT, "d.png", png(4), role="image")[1]["sha256"]
call("PUT", E, BDT, {"texts": {"de": {"title": "Lager 2"}}})
ok("Entwurf ändert die Seite nicht, neues Bild bleibt verborgen", pub("?lang=de")["assets"][0]["title"] == "Lagerverwaltung"
   and call("GET", f"/img/{IMG4}")[0] == 404)
ok("Entwurf auch nicht über die Suche zu finden", pub("?q=Lager+2")["match"] == "some")     # „2“ steht nur im Entwurf
call("POST", E + "/publish", BDT, {"version": "2.0.0"})
call("PUT", E, BDT, {"tags": ["lager", "neu"]})
v3 = call("POST", E + "/publish", BDT, {})[1]
ok("neuere Fassung überholt die wartende", v3["version"] == "2.0.1" and [x["state"] for x in v3["versions"]] == ["pending", "superseded", "approved"]
   and len(mk.M.reviews("open")) == 1, v3["versions"])
ok("Ablehnung mit Grund", form("/admin/review", id=mk.M.reviews("open")[0]["id"], verdict="reject", summary="Titel unklar"))
e = call("GET", E, BDT)[1]
ok("kommt an, Seite unverändert", e["last_decision"]["reason"] == "Titel unklar" and e["live"] == "1.0.0"
   and pub("?lang=de")["assets"][0]["title"] == "Lagerverwaltung")
ok("Versionen: höher oder gar nicht", [call("POST", E + "/publish", BDT, {"version": x})[0] for x in ("1.5.0", "1.0", 7)]
   == [409, 400, 400])

print("\n=== Selbst veröffentlichen, zurückziehen, zurückholen ===")
form("/admin/vendors/bdt/rights", may_publish="1", may_categorize="1")
r = call("POST", E + "/publish", BDT, {"version": "2.1.0", "notes": {"de": "Neu"}})
ok("gilt sofort", r[0] == 201 and r[1]["live"] == "2.1.0" and pub("?lang=de")["assets"][0]["title"] == "Lager 2"
   and call("GET", f"/img/{IMG4}")[0] == 200, r[1])
old = call("GET", E + "/versions/1.0.0", BDT)[1]
ok("alte Fassung vollständig lesbar", old["doc"]["texts"]["de"]["title"] == "Lagerverwaltung" and len(old["doc"]["images"]) == 2)
ok("benutztes Bild bleibt für die Fassung", call("DELETE", f"{E}/blobs/{IMG4}", BDT)[1]["deleted"] is False)
tmp = multi(E + "/blobs", BDT, "t.png", png(77), role="image")[1]["sha256"]
ok("unbenutztes Bild ist wirklich weg", call("DELETE", f"{E}/blobs/{tmp}", BDT)[1]["deleted"] is True
   and not os.path.exists(mk.B._path(tmp)))
ok("Zurückziehen braucht einen Grund", call("POST", E + "/withdraw", BDT, {})[0] == 400)
call("POST", E + "/withdraw", BDT, {"version": "2.1.0", "reason": "Fehler"})
ok("dann gilt die vorige, das neue Bild ist wieder verborgen", pub("?lang=de")["assets"][0]["version"] == "1.0.0"
   and call("GET", f"/img/{IMG4}")[0] == 404)
e = call("POST", E + "/versions/1.0.0/restore", BDT)[1]
ok("alte Fassung im Entwurf", e["draft"]["texts"]["de"]["title"] == "Lagerverwaltung" and not e["changed"])
ok("Entwurf mit Fassungen lässt sich nicht löschen", call("DELETE", E, BDT)[0] == 409)
e = call("POST", E + "/withdraw", BDT, {"reason": "Pause"})[1]
ok("ganzer Eintrag weg", e["state"] == "offline" and ids() == [] and call("GET", f"/d/{FILE1}")[0] == 404)
e = call("POST", E + "/publish", BDT, {})[1]
ok("wieder da nur mit neuer Version", e["live"] == "2.1.1" and ids() == ["bdt-muster-lager"], e)
ok("nie Veröffentlichtes lässt sich löschen", call("DELETE", "/api/v1/entries/acme-eins", ACME)[0] == 200
   and call("GET", "/api/v1/entries/acme-eins", ACME)[0] == 404)

print("\n=== Profil des Urhebers ===")
c, v, _ = call("PUT", "/api/v1/vendors/acme", ACME, {"texts": {"en": {"summary": "Boxes"}}, "links": [{"label": "Web", "url": "https://acme.example"}]})
ok("ohne Recht wartet die Änderung", c == 200 and v["applied"] is False and "summary" not in v["texts"]["en"] and v["pending"], v)
lg = multi("/api/v1/vendors/acme/logo", ACME, "l.png", png(50))[1]["pending"]["logo"]
ok("wartendes Logo ist nicht öffentlich, der Betreiber sieht es", call("GET", f"/logo/{lg}")[0] == 404
   and call("GET", "/api/v1/vendors/acme/logo", ADMIN)[0] == 200 and "wartet" in call("GET", "/admin/vendors/acme", ADMIN)[1].decode())
ok("öffentlich ohne Rechte und Wartendes", set(call("GET", "/api/public/v1/vendors/acme")[1]) == {"id", "texts", "links", "logo_url"})
ok("übernommen", form("/admin/vendors/acme/profile", do="accept") and call("GET", f"/logo/{lg}")[0] == 200
   and call("GET", "/api/public/v1/vendors/acme")[1]["texts"]["en"]["summary"] == "Boxes")
ok("fremdes Profil: 404", call("PUT", "/api/v1/vendors/acme", BDT, {"links": []})[0] == 404)

print("\n=== Lese-API ===")
call("POST", "/api/v1/categories", BDT, {"id": "anderes", "texts": {"de": {"title": "Anderes"}}})
for i in range(5):
    call("POST", "/api/v1/entries", BDT, {"id": f"bdt-n{i}", "categories": ["musterprojekte" if i % 2 else "anderes"],
                                          "texts": {"de": {"title": f"Übung {i}", "summary": "Kurz", "description": "Lang"}}})
    call("POST", f"/api/v1/entries/bdt-n{i}/publish", BDT, {})
c, d, h = call("GET", "/api/public/v1/assets?limit=2&offset=2&sort=title&lang=de")
ok("Blättern", c == 200 and (d["count"], d["total"], len(d["assets"])) == (2, 6, 2), d)
ok("alles ohne Lücke und Dopplung", len({x for o in (0, 2, 4) for x in ids(f"?limit=2&offset={o}&sort=title")}) == 6)
ok("Suche: Umlaut, Wortanfang, Urheber", len(ids("?q=ubun")) == 5 and len(ids("?q=bdt")) == 6 and ids("?q=warehouse") == ["bdt-muster-lager"])
ok("Filter: Urheber und Kategorie", len(ids("?vendor=bdt&cat=musterprojekte")) == 3 and ids("?vendor=acme") == [])
ok("Anzahl je Filterwert", pub("?facets=1")["facets"]["vendor"] == [{"id": "bdt", "count": 6}])
ok("neueste zuerst", ids("?sort=new")[0] == "bdt-n4")
ok("schlechte Werte: 400", {call("GET", "/api/public/v1/assets" + q)[0] for q in ("?limit=0", "?limit=x", "?limit=999", "?offset=-1", "?sort=x")} == {400})
ok("aus fremden Webseiten lesbar, nur die Lese-API", h.get("Access-Control-Allow-Origin") == "*"
   and not call("GET", "/api/v1/me", BDT)[2].get("Access-Control-Allow-Origin"))
ok("öffentlich steht nichts Internes", not {"draft", "draft_by", "created_by", "by"} & set(d["assets"][0])
   and "bdt-ki" not in json.dumps(call("GET", "/api/public/v1/assets/bdt-muster-lager")[1]))

print("\n=== Vorhandene Assets ===")
mk.M.create_asset("tool", "file", "Tool", "", "", "x")
ok("lassen sich einem Urheber zuordnen", form("/admin/assets/tool/meta", vendor="acme") and ids("?vendor=acme") == ["tool"])
ok("Feed nennt keine Einträge", call("GET", "/feed/v1/oaap-apps", FREMD)[1]["apps"] == [])

print("\n=== Seiten und Schalter ===")
ok("Eintrag, Liste, Startseite, Verwaltung", {call("GET", x, w)[0] for x, w in (
    ("/", None), ("/?vendor=bdt&all=1", None), ("/assets/bdt-muster-lager", None), ("/admin/vendors", ADMIN), ("/admin/vendors/bdt", ADMIN),
    ("/admin/assets", ADMIN), ("/admin/reviews", ADMIN), ("/admin/settings", ADMIN),
    *((f"/admin/assets/bdt-muster-lager?tab={t}", ADMIN) for t in ("inhalt", "entwurf", "fassungen", "zugang")))} == {200})
b = call("GET", "/assets/bdt-muster-lager?lang=de")[1].decode()
ok("Unterschrift und Beschriftung stehen auf der Seite", 'alt="Zwei"' in b and "Unterlagen" in b and "?vendor=bdt" in b)
ok("ein fremdes Formular ohne den Haken schaltet nichts ab", form("/admin/settings", rows="new") and call("GET", "/")[0] == 200)
ok("Schalter aus", form("/admin/settings", public_pages_shown="1", rows="new"))
off = [call("GET", x) for x in ("/", "/?all=1", "/assets/bdt-muster-lager")]
ok("Seiten führen zur Anmeldung", [(x[0], x[2]["Location"]) for x in off] == [(303, "/my/"), (303, "/my/?all=1"), (303, "/my/assets/bdt-muster-lager")])
ok("Lese-API, Bild und Datei bleiben", len(ids()) == 7 and call("GET", f"/img/{IMG1}")[0] == 200 and call("GET", f"/d/{FILE1}")[0] == 200)
ok("angemeldet geht die Seite", call("GET", "/my/assets/bdt-muster-lager", FREMD)[0] == 200)
ok("nach einem Neustart noch aus", db.Market(os.path.join(DATA, "market.db")).settings()["public_pages"] == "off")
ok("wieder an", form("/admin/settings", public_pages_shown="1", public_pages="1") and call("GET", "/")[0] == 200)

print("\n=== Beschreibung der Schnittstelle ===")
mk.M.set_setting("talk", "on", "test")               # die Kommentare antworten erst mit dem Schalter
for path, who, pre in (("/api/public/v1/openapi.json", None, "/api/public/v1"), ("/api/v1/openapi.json", BDT, "/api/v1")):
    c, spec, _ = call("GET", path, who)
    ok(f"{path}: Version", c == 200 and spec["info"]["version"] == mk.VERSION)
    fill = {"{id}": "bdt-muster-lager", "{vendor}": "bdt", "{sha256}": IMG1, "{version}": "2.1.1", "{report}": str(mk.reports.add(mk.M, mk.M.asset("bdt-muster-lager"), "other", "Testmeldung", ""))}
    bad = []
    for p, ops in spec["paths"].items():
        for k, x in fill.items():
            p = p.replace(k, x)
        if "get" in ops and call("GET", pre + p, who)[0] != 200 and not p.endswith("/logo"):
            bad.append(p)
    ok("jeder beschriebene Leseweg antwortet", not bad, bad)
    refs = set(__import__("re").findall(r'#/components/schemas/(\w+)', json.dumps(spec)))
    ok("alle Verweise treffen", refs <= set(spec["components"]["schemas"]), refs)

print("\nALLE PRUEFUNGEN BESTANDEN" if not fails else f"\n{fails} FEHLER")
sys.exit(bool(fails))
