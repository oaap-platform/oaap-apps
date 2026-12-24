#!/usr/bin/env python3
"""Marktplatz 0.10: Ideen im Browser, Ansprechpartner, Verweise (RFC-0158 Stufe 3).

Aufruf: python3 test_ideas.py
"""
import json
import os
import re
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
for k in ("MARKET_REVIEW", "MARKET_PUBLIC_URL", "MARKET_FILE_EXTENSIONS"):
    os.environ.pop(k, None)
import app as mk                                              # noqa: E402
import db                                                     # noqa: E402
import entries                                                # noqa: E402
import people                                                 # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:900]}")


DATA = tempfile.mkdtemp(prefix="market-i-")
srv = mk.make_server(DATA, 0)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def person(user, name="", roles="user"):
    return {"X-OAAP-User": user, "X-OAAP-Roles": roles, "X-OAAP-Display-Name": urllib.parse.quote(name), "Accept-Language": "de"}


ADMIN = person("joerg", "Jörg", "admin,user")
ANNA, BEN, CARLA = person("anna", "Änne Muster"), person("ben", "Ben Beispiel"), person("carla", "Carla")
KI = person("bdt-ki")


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, who=None, body=None, ctype=None):
    h = dict(who or {})
    if isinstance(body, dict):
        body, ctype = json.dumps(body).encode(), "application/json"
    if ctype:
        h["Content-Type"] = ctype
    try:
        with urllib.request.build_opener(Stay).open(
                urllib.request.Request(BASE + path, data=body, method=method, headers=h), timeout=20) as r:
            data, code, hd = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        data, code, hd = e.read(), e.code, e.headers
    text = data.decode("utf-8", "replace")
    try:
        return code, json.loads(text), hd
    except ValueError:
        return code, text, hd


def get(path, who=None):
    return call("GET", path, who)[:2]


def form(path, who=ADMIN, **f):
    c, _b, h = call("POST", path, who, urllib.parse.urlencode(f, doseq=True).encode(), "application/x-www-form-urlencoded")
    return c, urllib.parse.unquote(h.get("Location") or "")


def idea(p_, key="new", files=(), do="publish", **f):
    """Das Formular absenden, wie ein Browser es tut."""
    b, out = "grenze123", b""
    f = dict({"title": "Tafel im Rohbau", "summary": "Zeigt den Tagesplan.", "who": "signed-in", "lang": "de", "do": do}, **f)
    for k, vals in f.items():
        for v in vals if isinstance(vals, (list, tuple)) else [vals]:
            out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for name, data in files or [("", b"")]:              # ein leeres Dateifeld schickt der Browser auch
        out += (f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    c, body, h = call("POST", f"/my/ideas/{key}", p_, out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}")
    return c, body, urllib.parse.unquote(h.get("Location") or "")


def rev(aid):
    return entries.entry(mk.M, aid)["draft_rev"]


PDF = b"%PDF-1.4\n%%EOF\n"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><rect width="9" height="9"/></svg>'

print("=== Aus: alles bleibt, wie es war ===")
_c, home = get("/my/", ANNA)
ok("kein Knopf, keine Seite, kein Einstellen", "/my/ideas" not in home and get("/my/ideas", ANNA)[0] == 404
   and get("/my/ideas/new", ANNA)[0] == 404 and idea(ANNA)[0] == 403)
ok("kein Name wird gemerkt, kein Urheber entsteht", not mk.M._q("SELECT * FROM person") and not entries.vendors(mk.M))
ok("die Schnittstelle bleibt für Fremde zu", call("GET", "/api/v1/entries", ANNA)[0] == 403)

print("\n=== An: eine Person legt ein PDF hinein ===")
form("/admin/facets-showroom")
form("/admin/settings", people_add="on", rows="new")
for w in (ANNA, BEN, CARLA):
    get("/my/", w)
ok("Namen kommen richtig an (Umlaut)", people.names(mk.M)["anna"] == "Änne Muster", people.names(mk.M))
c, page = get("/my/ideas/new", ANNA)
ok("die Seite hat das Formular, Knopf im Kopf", c == 200 and "Idee einstellen" in page and 'type=file name=files multiple' in page)
ok("Reifegrad: eine Wahl; Branche: mehrere", 'type=radio name="cat_reifegrad"' in page and 'type=checkbox name="cat" value="branche-bau"' in page)
ok("sie sieht sich nicht selbst in der Liste, andere schon", 'name=people value="ben"' in page and 'name=people value="anna"' not in page)
c, _b, loc = idea(ANNA, files=[("plan.pdf", PDF), ("bild.svg", SVG)], cat=["branche-bau", "abteilung-projekte"], cat_reifegrad="reifegrad-gedanke")
aid = loc.split("/assets/")[-1].split("?")[0]
ok("veröffentlicht und sofort offen", c == 303 and loc.startswith("/my/assets/p") and "Veröffentlicht." in loc, loc)
a = entries.entry(mk.M, aid)
ok("Bild ist Bild, PDF ist Datei", len(a["draft_doc"]["images"]) == 1 and [f["name"] for f in a["draft_doc"]["files"]] == ["plan.pdf"])
ok("die Adresse verrät den Anmeldenamen nicht", re.match(r"^p[0-9a-f]{8}-tafel-im-rohbau$", aid), aid)
c, detail = get(f"/my/assets/{aid}", BEN)
ok("Ben findet und liest sie, ohne Bearbeiten", c == 200 and "Änne Muster" in detail and f"/my/ideas/{aid}" not in detail
   and aid in get("/my/?q=rohbau", BEN)[1])
ok("Anna hat den Knopf Bearbeiten", f"/my/ideas/{aid}" in get(f"/my/assets/{aid}", ANNA)[1])
sha = a["draft_doc"]["files"][0]["sha256"]
pic = a["draft_doc"]["images"][0]["sha256"]
ok("Ben lädt das PDF", get(f"/my/d/{sha}", BEN)[0] == 200)
ok("ohne Anmeldung: Liste, Eintrag, Datei, Bild, Urheber leer oder 404", get("/api/public/v1/assets")[1]["total"] == 0
   and {get(x)[0] for x in (f"/api/public/v1/assets/{aid}", f"/assets/{aid}", f"/d/{sha}", f"/img/{pic}",
                            f"/api/public/v1/vendors/{a['vendor']}")} == {404} and get("/api/public/v1/vendors")[1]["vendors"] == [])
ok("auch Angemeldeten nennt die Liste der Urheber keine Personen", get("/api/v1/vendors", BEN)[1]["vendors"] == []
   and len(get("/api/v1/vendors", ANNA)[1]["vendors"]) == 1)

print("\n=== Was schiefgehen kann ===")
n = len(mk.M.assets())
c, body, _l = idea(ANNA, title="", description="Mein langer Text")
ok("ohne Titel: nichts angelegt, das Getippte bleibt", c == 400 and "Mein langer Text" in body and len(mk.M.assets()) == n)
c, body, _l = idea(ANNA, cat=["reifegrad-gedanke", "reifegrad-erprobt"])
ok("zwei Reifegrade: abgelehnt mit Satz", c == 400 and "nur einen Wert" in body and len(mk.M.assets()) == n)
c, _b, loc = idea(ANNA, title="Zwei Dateien", files=[("gut.pdf", PDF), ("boese.exe", b"MZ"), ("leer.txt", b"")])
two = loc.split("/ideas/")[1].split("?")[0]
ok("eine schlechte Datei: der Rest bleibt als Entwurf, der Name steht dabei", "boese.exe" in loc and "leer.txt" in loc and "err=1" in loc
   and [f["name"] for f in entries.entry(mk.M, two)["draft_doc"]["files"]] == ["gut.pdf"] and not mk.M.asset(two)["live"], loc)
ok("den Entwurf sieht Ben nicht", get(f"/my/assets/{two}", BEN)[0] == 404 and get(f"/my/ideas/{two}", BEN)[0] == 404
   and get(f"/api/v1/entries/{two}", BEN)[0] != 200)
ok("Ben speichert, löscht und zieht nichts zurück", idea(BEN, two, rev=rev(two))[0] == 404 and form(f"/my/ideas/{aid}/withdraw", BEN)[0] == 404
   and form(f"/my/ideas/{two}/delete", BEN)[0] == 404 and mk.M.asset(aid)["live"] and mk.M.asset(two))
c, body, _l = idea(ANNA, two, rev=0, title="Alt")
ok("in zwei Fenstern geändert: das ältere überschreibt nicht", c == 409 and entries.entry(mk.M, two)["draft_doc"]["texts"]["de"]["title"] == "Zwei Dateien")
key = "AKIA" + "IOSFODNN7EXAMPLQ"
c, body, _l = idea(ANNA, title="Geheim", description=f"aws_access_key_id = {key}")
ok("die Geheimnis-Sperre gilt auch hier", c == 422 and not any("geheim" in x["id"] for x in mk.M.assets()), (c, body[-300:]))
evil = '"><script>alert(1)</script>'
c, _b, loc = idea(ANNA, title=evil, summary=evil, r_name_0=evil, r_note_0=evil, c_name_0=evil, c_reach_0=evil, agreed="1")
xss = loc.split("/assets/")[-1].split("?")[0]
ok("Markup im Text bleibt Text, auf jeder Seite", c == 303 and not [x for x, w in (
    (f"/my/assets/{xss}", BEN), (f"/my/ideas/{xss}", ANNA), ("/my/ideas", ANNA), ("/my/?all=1", BEN),
    (f"/admin/assets/{xss}?tab=inhalt", ADMIN)) if "<script>alert" in get(x, w)[1] or get(x, w)[0] != 200], loc)
ok("von fremder Seite geht nichts", call("POST", f"/my/ideas/{aid}/withdraw", dict(ANNA, **{"Sec-Fetch-Site": "cross-site"}), b"")[0] == 403)
ok("Löschen eines Entwurfs räumt auf", form(f"/my/ideas/{two}/delete", ANNA)[0] == 303 and not mk.M.asset(two))
ok("dieselbe Datei an einer anderen Idee überlebt das", get(f"/my/d/{sha}", BEN)[0] == 200)

print("\n=== Ansprechpartner ===")
c, body, _l = idea(ANNA, aid, rev=rev(aid), c_name_0="Dora Draussen", c_role_0="Fachlich")
ok("Fremde ohne Weg: abgelehnt", c == 400 and "erreicht" in body and "Dora Draussen" in body)
c, body, _l = idea(ANNA, aid, rev=rev(aid), c_name_0="Dora Draussen", c_reach_0="dora@example.org")
ok("Fremde ohne Einverständnis: abgelehnt", c == 400 and "einverstanden" in body)
c, _b, loc = idea(ANNA, aid, rev=rev(aid), agreed="1", c_name_0="Ben Beispiel (ben)", c_role_0="Fachlich", c_name_1="Dora Draussen",
                  c_role_1="Entwurf", c_reach_1="dora@example.org", r_kind_0="product", r_name_0="Kranwerk", r_url_0="https://example.org/k",
                  r_note_0="passt dazu")
doc = entries.live_doc(mk.M, mk.M.asset(aid))
ok("gespeichert: Ben als Person, Dora mit Weg", doc["contacts"] == [
    {"user": "ben", "role": "Fachlich"}, {"name": "Dora Draussen", "reach": "dora@example.org", "role": "Entwurf", "agreed": True}], doc["contacts"])
_c, detail = get(f"/my/assets/{aid}", CARLA)
ok("Carla sieht beide und den Verweis mit dem Vorbehalt", all(x in detail for x in (
    "Ben Beispiel – Fachlich", "mailto:dora@example.org", "Kranwerk", "keine Vereinbarung") if x != "keine Vereinbarung") and "besagt nicht" in detail)
ok("die Suche findet den Verweis", aid in get("/my/?q=Kranwerk", CARLA)[1])
_c, home = get("/my/", BEN)
_c, mine = get("/my/ideas", BEN)
ok("Ben sieht die Eins im Kopf und den Eintrag", "Meine Ideen <span class=badge>1</span>" in home and "Tafel im Rohbau" in mine and "Mich austragen" in mine)
form(f"/my/ideas/{aid}/contact", BEN, state="ok")
ok("bestätigt: die Eins geht weg", "<span class=badge>1</span>" not in get("/my/", BEN)[1])
form(f"/my/ideas/{aid}/contact", BEN, state="out")
ok("ausgetragen: weg von der Seite und aus der API", "Ben Beispiel" not in get(f"/my/assets/{aid}", CARLA)[1]
   and [x["name"] for x in get(f"/api/v1/assets/{aid}", CARLA)[1]["contacts"]] == ["Dora Draussen"])
idea(ANNA, aid, rev=rev(aid), title="Tafel im Rohbau 2", c_name_0="ben", c_role_0="Fachlich")
ok("Anna nennt Ben erneut: er bleibt draußen, sie erfährt es", "Ben Beispiel" not in get(f"/my/assets/{aid}", CARLA)[1]
   and any("ausgetragen" in h for h in entries.hints(mk.M, entries.entry(mk.M, aid)["draft_doc"], aid)))
old = mk.M.releases(aid)[-2]["version"]
ok("auch in älteren Fassungen", "ben" not in json.dumps(get(f"/api/v1/assets/{aid}/versions/{old}", CARLA)[1]["contacts"]).lower())
form(f"/my/ideas/{aid}/contact", BEN, state="ok")
ok("nur Ben selbst macht es rückgängig", "Ben Beispiel" in get(f"/my/assets/{aid}", CARLA)[1]
   and form(f"/my/ideas/{aid}/contact", CARLA, state="out")[0] == 404)

print("\n=== Nur diese Personen ===")
c, _b, loc = idea(ANNA, title="Vertraulich", who="principals", people=["ben"], c_name_0="carla")
priv = loc.split("/assets/")[-1].split("?")[0]
ok("Anna, Ben und die Ansprechpartnerin sehen sie", [get(f"/my/assets/{priv}", w)[0] for w in (ANNA, BEN, CARLA)] == [200] * 3, loc)
DORA = person("dora", "Dora")
ok("Dora nicht: Seite, Suche, API", get(f"/my/assets/{priv}", DORA)[0] == 404 and priv not in get("/my/?all=1", DORA)[1]
   and priv not in json.dumps(get("/api/v1/assets?facets=1", DORA)[1]))
ok("eine unbekannte Person: abgelehnt", idea(ANNA, title="X", who="principals", people=["nie-da"])[0] == 400)
ok("öffentlich macht nur der Betreiber", idea(ANNA, title="Y", who="anyone")[0] == 403 and not any(
    mk.access.visibility_of(x)["mode"] == "anyone" for x in mk.M.assets() if x.get("vendor", "").startswith("p")))
form("/admin/asset", asset=aid, mode="anyone", free="stable")
pub = get(f"/api/public/v1/assets/{aid}")[1]
ok("macht er es, nennt die Lese-API Verweise, aber nie Ansprechpartner", "references" in pub and "contacts" not in pub
   and "Beispiel" not in json.dumps(pub) and "Ben" not in get(f"/assets/{aid}")[1]
   and "contacts" not in get(f"/api/public/v1/assets/{aid}/versions/{pub['version']}")[1], pub)

print("\n=== Freigabe, Zurückziehen, Abschalten ===")
form("/admin/settings", people_add="review", rows="new")
c, _b, loc = idea(BEN, title="Wartet", files=[("a.pdf", PDF)])
wait = next(x["id"] for x in mk.M.assets() if x["id"].endswith("-wartet"))
ok("mit Freigabe: wartet, niemand sieht sie", "freigibt" in loc and not mk.M.asset(wait)["live"] and get(f"/my/assets/{wait}", ANNA)[0] == 404)
case = mk.M.waiting()[0]["id"]
form("/admin/review", id=case, verdict="reject", summary="Bitte genauer")
ok("abgelehnt: Ben liest den Grund", "Bitte genauer" in get(f"/my/ideas/{wait}", BEN)[1])
idea(BEN, wait, rev=rev(wait), title="Wartet genauer")
form("/admin/review", id=mk.M.waiting()[0]["id"], verdict="approve")
ok("freigegeben: da", get(f"/my/assets/{wait}", ANNA)[0] == 200)
ok("auch über die Schnittstelle wartet sie", call("POST", f"/api/v1/entries/{wait}/publish", BEN, {"version": "2.0.0"})[1]["pending"] == "2.0.0")
ok("zurückgezogen: weg, Entwurf bleibt", form(f"/my/ideas/{aid}/withdraw", ANNA)[0] == 303 and get(f"/my/assets/{aid}", BEN)[0] == 404
   and get(f"/my/ideas/{aid}", ANNA)[0] == 200)
form("/admin/settings", people_add="off", rows="new")
ok("aus: nicht einstellen, nicht veröffentlichen", idea(ANNA)[0] == 403 and get("/my/ideas/new", ANNA)[0] == 404
   and call("POST", f"/api/v1/entries/{aid}/publish", ANNA, {})[0] == 403)
ok("aus: Eigenes lesen und zurückziehen geht", get("/my/ideas", ANNA)[0] == 200 and form(f"/my/ideas/{priv}/withdraw", ANNA)[0] == 303
   and not mk.M.asset(priv)["live"])

print("\n=== 0.11.2: Namen, Grenzen, Ablage (CS 1322) ===")
form("/admin/settings", people_add="on", rows="new")
MAL, DANA = person("mallory", "Dana Weber"), person("dana", "Dana Weber")
get("/my/", MAL)
c, body, _l = idea(ANNA, title="Heikel", who="principals", c_name_0="Dana Weber", c_role_0="Leitung")
ok("ein bloßer Anzeigename trifft niemanden: Nachfrage mit Anmeldename, Getipptes bleibt", c == 400 and "Meinen Sie Dana Weber (mallory)?" in body
   and 'value="Heikel"' in body and not any(x["id"].endswith("-heikel") for x in mk.M.assets()), body[:300])
c, _b, loc = idea(ANNA, title="Heikel", who="principals", agreed="1", c_name_0="Dana Weber", c_reach_0="dana@example.org")
hot = loc.split("/assets/")[-1].split("?")[0]
ok("mit Weg angegeben: genannt, aber die Namensvetterin liest nicht mit", c == 303 and get(f"/my/assets/{hot}", MAL)[0] == 404)
get("/my/", DANA)
ok("aus den Vorschlägen gewählt: genau diese Person", idea(ANNA, hot, rev=rev(hot), title="Heikel", who="principals", c_name_0="Dana Weber (dana)")[0] == 303
   and [get(f"/my/assets/{hot}", w)[0] for w in (DANA, MAL)] == [200, 404])

form(f"/my/ideas/{hot}/contact", DANA, state="ok")
mk.M.update_asset(hot, {"visibility": {"mode": "principals", "principals": [{"kind": "user", "name": "ben"}]}}, "joerg", operator=True)
r0 = rev(hot)
ok("der Betreiber hat begrenzt: der Autor öffnet nicht weiter, auch nicht mit einem Entwurf", all(idea(
    ANNA, hot, rev=rev(hot), do="save", **x)[0] == 403 for x in ({"who": "signed-in"}, {"who": "principals", "people": ["ben", "carla"]},
    {"who": "principals", "people": ["ben"], "c_name_0": "carla"})) and rev(hot) == r0 and get(f"/my/assets/{hot}", CARLA)[0] == 404)
ok("enger geht, und danach zurück bis zur Grenze", idea(ANNA, hot, rev=rev(hot), who="principals")[0] == 303 and get(f"/my/assets/{hot}", BEN)[0] == 404
   and idea(ANNA, hot, rev=rev(hot), who="principals", people=["ben"])[0] == 303 and get(f"/my/assets/{hot}", BEN)[0] == 200
   and idea(ANNA, hot, rev=rev(hot), who="signed-in")[0] == 403)
form("/admin/asset", asset=hot, mode="principals", free="stable,beta")
ok("nur die Kanäle gesetzt: „nur diese“ behält seine Personen", get(f"/my/assets/{hot}", BEN)[0] == 200)
form("/admin/asset", asset=hot, mode="signed-in", free="stable")
ok("der Betreiber hebt die Grenze", get(f"/my/assets/{hot}", CARLA)[0] == 200 and idea(ANNA, hot, rev=rev(hot), who="signed-in")[0] == 303)
form("/admin/settings", people_add="review", rows="new")
idea(BEN, title="Eng", who="principals", people=["anna"])
eng = next(x["id"] for x in mk.M.assets() if x["id"].endswith("-eng"))
ok("wer freigibt, liest für wen", "nur Berechtigte: ben, anna" in get("/admin/", ADMIN)[1] + get("/admin/vendors/" + people.own(mk.M, "ben")["id"], ADMIN)[1])
ok("eingereicht: nicht weiter öffnen", idea(BEN, eng, rev=rev(eng), title="Eng", who="signed-in")[0] == 403)
form("/admin/review", id=next(r["id"] for r in mk.M.waiting() if r["asset"] == eng), verdict="approve")
ok("freigegeben: nicht weiter öffnen", idea(BEN, eng, rev=rev(eng), do="save", title="Eng", who="signed-in")[0] == 403
   and get(f"/my/assets/{eng}", CARLA)[0] == 404 and get(f"/my/assets/{eng}", ANNA)[0] == 200)
form(f"/my/ideas/{eng}/withdraw", BEN)
c, _b, loc = idea(BEN, eng, rev=rev(eng), title="Eng", who="signed-in")
ok("zurückgezogen, geändert, neu eingereicht: wartet wieder", c == 303 and not mk.M.asset(eng)["live"] and any(
    r["asset"] == eng for r in mk.M.waiting()) and get(f"/my/assets/{eng}", CARLA)[0] == 404, loc)

PNG = lambda i: (b"\x89PNG\r\n\x1a\n" + b"".join(struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d)) for t, d in (   # noqa: E731
    (b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)), (b"IDAT", zlib.compress(bytes([0, i, i, i]))), (b"IEND", b""))))


def logo(who, vid, i):
    data = b'--g1\r\nContent-Disposition: form-data; name="file"; filename="l.png"\r\n\r\n' + PNG(i) + b"\r\n--g1--\r\n"
    return call("POST", f"/api/v1/vendors/{vid}/logo", who, data, "multipart/form-data; boundary=g1")[0]


def stored():
    return {f for _d, _s, fs in os.walk(os.path.join(DATA, "blobs")) for f in fs}


had = stored()
ok("eine Person hat kein Logo, und das abgelehnte bleibt nicht liegen", logo(ANNA, people.own(mk.M, "anna")["id"], 1) == 409 and stored() == had)
form("/admin/vendors", id="acme", title_de="ACME")
form("/admin/vendors/acme/member", name="acme-ki")
AC = person("acme-ki")
ok("ersetzte Logos eines Urhebers räumt der Marktplatz weg", [logo(AC, "acme", i) for i in (2, 3, 4)] == [200] * 3 and len(stored() - had) == 1)
form("/admin/vendors/acme/profile", do="accept")
one = entries.logos(mk.M, "acme")
ok("nach der Freigabe liegt genau das geltende da", len(one) == 1 and stored() - had == one, (one, stored() - had))

print("\n=== Neben den Urhebern ===")
form("/admin/settings", people_add="on", rows="new")
form("/admin/vendors", id="bdt", title_de="BDT")
form("/admin/vendors/bdt/member", name="bdt-ki")
form("/admin/vendors/bdt/member", name="anna")
c, b = call("POST", "/api/v1/entries", KI, {"id": "bdt-eins", "texts": {"de": {"title": "Eins", "summary": "Zwei"}}, "contacts": [
    {"user": "ben", "role": "Fachlich"}], "references": [{"kind": "partner", "name": "ACME"}]})[:2]
ok("eine KI nennt Ansprechpartner und Verweise", c == 201 and b["draft"]["references"] == [
    {"kind": "partner", "name": "ACME", "url": "", "note": ""}], b)
ok("und bekommt Fehler mit Satz", all(call("PUT", "/api/v1/entries/bdt-eins", KI, x)[0] == 400 for x in (
    {"contacts": [{"user": "nie-da"}]}, {"contacts": [{"name": "X", "reach": "y"}]}, {"contacts": "x"}, {"contacts": [{"user": ["ben"]}]},
    {"references": [{"name": "X", "url": "javascript:alert(1)"}]}, {"references": [{"kind": "x", "name": "X"}]}, {"references": [{}]})))
ok("Anna pflegt beides, bleibt aber sie selbst", call("GET", "/api/v1/entries/bdt-eins", ANNA)[0] == 200
   and call("GET", f"/api/v1/entries/{aid}", ANNA)[0] == 200 and "bdt-eins" not in get("/my/ideas", ANNA)[1])
ok("Fassungen eines Urhebers bleiben öffentlich wie bisher", mk.access.visibility_of(mk.M.asset("bdt-eins"))["mode"] == "anyone")
me = people.own(mk.M, "anna")["id"]
ok("eine Person benennt sich hier nicht um und bekommt keine Mitglieder", call("PUT", f"/api/v1/vendors/{me}", ANNA, {"texts": {
    "de": {"title": "Geschäftsführung"}}})[0] == 409 and "err=1" in form(f"/admin/vendors/{me}/member", name="ben")[1])
get("/my/", person("anna", "Änne Neu"))
ok("ändert sie ihren Namen im Portal, folgt der Urheber", entries.vendor_name(mk.M, me, "de") == "Änne Neu")
ok("die Verwaltung zeigt Personen und Schalter", all(get(x, ADMIN)[0] == 200 for x in ("/admin/vendors", f"/admin/vendors/{me}", "/admin/settings"))
   and "Person anna" in get("/admin/vendors", ADMIN)[1])

print("\n=== Bestand von 0.9 ===")
old = os.path.join(tempfile.mkdtemp(), "market.db")
keep, db.SCHEMA_7, db.SCHEMA_8 = (db.SCHEMA_7, db.SCHEMA_8), [], []
db.Market(old)
con = sqlite3.connect(old)
con.execute("PRAGMA user_version=6")
con.execute("INSERT INTO vendor(id, texts) VALUES ('alt', '{}')")
con.commit()
con.close()
db.SCHEMA_7, db.SCHEMA_8 = keep
M2 = db.Market(old)
ok("wird ergänzt, vorhandene Urheber sind keine Personen", entries.vendor(M2, "alt")["person"] == "" and people.mode(M2) == "off")

def sprache(path):
    c, b, h = call("GET", path, dict(ANNA, **{"Accept-Language": "en"}))
    return c, "<html lang=de>" in b, "market_lang=de" in (h.get("Set-Cookie") or "")


mk.M.set_setting("people_add", "on", "test")
_c, liste, _h = call("GET", "/my/ideas", ANNA)
eigene = re.search(r'href="(/my/ideas/(?!new)[^"?/]+)"', liste)
ok("Sprache: ?lang=de gilt in Formular, Liste und eigener Idee und wird gemerkt",
   bool(eigene) and [sprache(x + "?lang=de") for x in ("/my/ideas/new", "/my/ideas", eigene.group(1))] == [(200, True, True)] * 3,
   eigene and eigene.group(1))

print("\nALLE PRUEFUNGEN BESTANDEN" if not fails else f"\n{fails} FEHLER")
sys.exit(bool(fails))
