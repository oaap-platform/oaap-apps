#!/usr/bin/env python3
"""Marktplatz 0.11: Kommentare, Stimmen, Neuigkeiten (RFC-0158 Stufe 4).

Aufruf: python3 test_talk.py
"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
for k in ("MARKET_REVIEW", "MARKET_PUBLIC_URL", "MARKET_FILE_EXTENSIONS"):
    os.environ.pop(k, None)
import app as mk                                              # noqa: E402
import db                                                     # noqa: E402
import entries                                                # noqa: E402
import people                                                 # noqa: E402
import talk                                                   # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:900]}")


DATA = tempfile.mkdtemp(prefix="market-t-")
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
HTML = b"<!doctype html><title>A</title><p>Layout %d</p>"
DORA = person("dora", "Dora")


def say(p_, aid, do="add", **f):
    return form(f"/my/assets/{aid}/talk", p_, do=do, **f)


def page(aid, who):
    return get(f"/my/assets/{aid}", who)[1]


def number(who):
    """Die Zahl an „Meine Ideen“ im Kopf."""
    m = re.search(r"Meine Ideen <span class=badge>(\d+)</span>", get("/my/", who)[1])
    return int(m.group(1)) if m else 0


def last():
    return mk.M._q("SELECT * FROM comment ORDER BY id DESC LIMIT 1")[0]


SET = {"rows": "new", "people_add": "on", "html_preview_shown": "1", "html_preview": "1"}
form("/admin/settings", **SET)
for w in (ANNA, BEN, CARLA, DORA):
    get("/my/", w)
_c, _b, loc = idea(ANNA, files=[("a.html", HTML % 1), ("b.html", HTML % 2), ("bild.svg", SVG)], c_name_0="carla", c_role_0="Fachlich")
aid = loc.split("/assets/")[-1].split("?")[0]
shas = [f["sha256"] for f in entries.entry(mk.M, aid)["draft_doc"]["files"]]

ok("die Meldung steht oben auf der Seite, auch bei Einträgen mit Dateien", "<p class=\"ok\" style=\"margin:0\">Veröffentlicht.</p>" in get(
    f"/my/assets/{aid}?m=" + urllib.parse.quote("Veröffentlicht."), ANNA)[1] and "<main>Ausprobieren" not in page(aid, ANNA))

print("=== Aus: alles bleibt, wie es war ===")
ok("keine Kommentare, kein Knopf, keine Schnittstelle", "id=talk" not in page(aid, BEN) and "Gefällt mir" not in page(aid, BEN)
   and say(BEN, aid, text="Hallo")[0] == 404 and get(f"/api/v1/assets/{aid}/comments", BEN)[0] == 404
   and "talk" not in get(f"/api/v1/assets/{aid}", BEN)[1])
form("/admin/settings", talk_shown="1", talk="1", **SET)
form(f"/my/ideas/{aid}/contact", CARLA, state="ok")              # sonst zählt ihre neue Nennung mit

print("\n=== Zwei Personen besprechen zwei Varianten ===")
p0 = page(aid, BEN)
ok("die Seite fragt nach der Variante, das Formular nennt beide", "Welche Variante?" in p0 and p0.count("<option value=") >= 3 and "Noch keine Kommentare" in p0)
c, loc = say(BEN, aid, text="Layout A ist mir zu voll.\nSiehe https://example.org/x", variant=shas[0])
first = last()["id"]
ok("Ben schreibt zu A und landet bei seinem Kommentar", c == 303 and loc == f"/my/assets/{aid}#c{first}", loc)
ok("er merkt sich Fassung und Variante", last()["version"] == mk.M.asset(aid)["live"] and last()["variant"] == shas[0])
ok("Anna (Autorin) und Carla (Ansprechpartnerin) haben eine Eins, Ben und Dora nicht", [number(w) for w in (ANNA, CARLA, BEN, DORA)] == [1, 1, 0, 0],
   [number(w) for w in (ANNA, CARLA, BEN, DORA)])
ok("„Meine Ideen“ führt hin", f'/my/assets/{aid}#talk">' in get("/my/ideas", ANNA)[1] and "1 neu" in get("/my/ideas", ANNA)[1])
pa = page(aid, ANNA)
ok("Anna liest: Name, Variante, neu, Adresse als Link", all(x in pa for x in ("Ben Beispiel", "<span class=badge>neu</span>", 'href="https://example.org/x"')))
ok("danach ist die Zahl weg, und die Marke auch", number(ANNA) == 0 and "<span class=badge>neu</span>" not in page(aid, ANNA) and number(CARLA) == 1)
page(aid, DORA)
ok("wer nur vorbeischaut, wird nicht vermerkt", {r["principal"] for r in mk.M._q("SELECT principal FROM talk_seen")} <= {"anna", "ben"},
   mk.M._q("SELECT * FROM talk_seen"))
say(ANNA, aid, text="Dann B?", variant=shas[1])
ok("Bens Eins: eine Antwort ist für ihn", number(BEN) == 1 and number(ANNA) == 0 and number(CARLA) == 2)
c, pv = get(f"/my/assets/{aid}/preview?v=2", BEN)
ok("unter der Vorschau von B steht nur, was B meint", "Dann B?" in pv and "zu voll" not in pv and f'name=variant value="{shas[1]}"' in pv)
c, loc = say(BEN, aid, text="B gefällt mir.", variant=shas[1], page="2")
ok("von dort geschrieben, kommt man dorthin zurück", loc.startswith(f"/my/assets/{aid}/preview?v=2#c"), loc)

print("\n=== Stimmen ===")
say(BEN, aid, "variant", value=shas[1])
say(CARLA, aid, "variant", value=shas[0])
say(CARLA, aid, "variant", value=shas[1])
say(BEN, aid, "like", value="1")
say(BEN, aid, "like", value="1")
v = get(f"/api/v1/assets/{aid}/comments", DORA)[1]
ok("eine je Person, änderbar: A 0, B 2, ein Gefällt mir", [x["votes"] for x in v["variants"]] == [0, 2] and v["likes"] == 1, v)
ok("die eigene ist erkennbar", "Ihre Wahl" in page(aid, BEN) and "Ihre Wahl" not in page(aid, DORA))
ok("die Kachel nennt Zahlen", "Gefällt 1 · 3 Kommentare" in get("/my/?all=1", DORA)[1])
ok("keine Namen: nicht für den Betreiber, nicht im Protokoll", not [e for e in mk.M.events(500) if "vote" in e["kind"] or "like" in e["kind"]]
   and "Carla" not in re.sub(r"(?s)<section id=contacts.*?</section>", "", page(aid, ADMIN)))
say(BEN, aid, "like", value="")
ok("zurückgenommen", get(f"/api/v1/assets/{aid}/comments", DORA)[1]["likes"] == 0)
ok("für eine fremde Datei stimmt niemand", "err=1" in say(BEN, aid, "variant", value="0" * 64)[1])
_c, _b, _l = idea(ANNA, aid, rev=rev(aid), drop=[shas[1]], files=[("b2.html", HTML % 3)], c_name_0="carla", c_role_0="Fachlich")
v = get(f"/api/v1/assets/{aid}/comments", DORA)[1]
ok("neue Datei statt B: ihre Stimmen zählen nicht für die neue", [x["votes"] for x in v["variants"]] == [0, 0], v)
pb = page(aid, BEN)
ok("die Seite sagt es, der Kommentar bleibt mit seiner Fassung", "nicht mitgezählt: 2" in pb and "Variante einer früheren Fassung" in pb and "Fassung 1.0.0" in pb)

print("\n=== Ändern, verbergen, löschen ===")
say(BEN, aid, "edit", id=first, text="Layout A ist mir viel zu voll.")
ok("Ben ändert seinen, und man sieht es", "viel zu voll" in page(aid, DORA) and "bearbeitet" in page(aid, DORA))
ok("Dora ändert, löscht, verbirgt nichts", all("err=1" in say(DORA, aid, k, id=first, text="X")[1] for k in ("edit", "delete", "hide", "show"))
   and "viel zu voll" in page(aid, DORA))
ok("Anna löscht und ändert Bens nicht", all("err=1" in say(ANNA, aid, k, id=first, text="X")[1] for k in ("edit", "delete")))
say(ANNA, aid, "hide", id=first)
ok("Anna verbirgt: Dora sieht nichts, Ben mit Vermerk", "viel zu voll" not in page(aid, DORA) and "Vom Autor des Eintrags verborgen" in page(aid, BEN)
   and "viel zu voll" not in json.dumps(get(f"/api/v1/assets/{aid}/comments", ADMIN)[1], ensure_ascii=False))
ok("Ben hebt das nicht auf, Anna schon", "err=1" in say(BEN, aid, "show", id=first)[1] and "err=1" not in say(ANNA, aid, "show", id=first)[1]
   and "viel zu voll" in page(aid, DORA))
say(ADMIN, aid, "hide", id=first)
ok("was der Betreiber verbirgt, zeigt nur er wieder", "err=1" in say(ANNA, aid, "show", id=first)[1] and "Vom Betreiber verborgen" in page(aid, BEN)
   and "err=1" not in say(ADMIN, aid, "show", id=first)[1])
say(CARLA, aid, text="Mein Irrtum")
gone = last()["id"]
say(CARLA, aid, "delete", id=gone)
ok("gelöscht ist aus der Datenbank", not mk.M._q("SELECT 1 FROM comment WHERE id=?", (gone,)))
say(CARLA, aid, text="Danach")
ok("eine Nummer kommt nicht wieder: sonst gälte Neues als gelesen", last()["id"] > gone)
other = idea(BEN, title="Andere")[2].split("/assets/")[-1].split("?")[0]
ok("eine Nummer von einem anderen Eintrag gilt hier nicht", "err=1" in say(BEN, other, "delete", id=first)[1] and mk.M._q("SELECT 1 FROM comment WHERE id=?", (first,)))

print("\n=== Was schiefgehen kann ===")
n = len(mk.M._q("SELECT * FROM comment"))
key = "AKIA" + "IOSFODNN7EXAMPLQ"
c, body, _h = call("POST", f"/my/assets/{aid}/talk", BEN, urllib.parse.urlencode({"do": "add", "text": f"aws_access_key_id = {key}"}).encode(),
                   "application/x-www-form-urlencoded")
ok("die Geheimnis-Sperre gilt, das Getippte bleibt", c == 422 and key in body and len(mk.M._q("SELECT * FROM comment")) == n, c)
ok("leer und zu lang: abgelehnt", say(BEN, aid, text="  ")[0] == 400 and say(BEN, aid, text="x" * 2001)[0] == 400
   and say(BEN, aid, "edit", id=first, text="")[0] == 400)
evil = '"></textarea><script>alert(1)</script>'
say(BEN, aid, text=evil)
ok("Markup bleibt Text", "<script>alert" not in page(aid, BEN) and "&lt;script&gt;alert" in page(aid, DORA))
ok("von fremder Seite geht nichts", call("POST", f"/my/assets/{aid}/talk", dict(BEN, **{"Sec-Fetch-Site": "cross-site"}), b"")[0] == 403)
ok("Unsinn wirft keinen Fehler", {say(BEN, aid, "edit", id="x", text="y")[0], say(BEN, aid, "nix")[0], say(BEN, aid, "delete")[0],
                                   say(BEN, "gibtsnicht", text="y")[0]} <= {303, 404})
get("/my/", person("eva", "Ben Beispiel"))
ok("gleicher Anzeigename: der Anmeldename steht dabei", "Ben Beispiel (ben)" in page(aid, DORA))
keep, talk.PER_HOUR = talk.PER_HOUR, 1
ok("Grenze je Stunde", say(BEN, aid, text="noch einer")[0] == 429)
talk.PER_HOUR = keep

print("\n=== Wer etwas nicht sehen darf ===")
priv = idea(ANNA, title="Vertraulich", who="principals", people=["ben"])[2].split("/assets/")[-1].split("?")[0]
say(BEN, priv, text="Nur unter uns")
ok("Dora: nichts lesen, nichts schreiben, nicht stimmen", say(DORA, priv, text="Ich auch")[0] == 404 and say(DORA, priv, "like", value="1")[0] == 404
   and get(f"/api/v1/assets/{priv}/comments", DORA)[0] == 404)
say(ANNA, priv, text="Antwort")
had = number(BEN)
idea(ANNA, priv, rev=rev(priv), title="Vertraulich", who="principals")
ok("verliert Ben die Sicht, verschwinden Zahl und Kommentare", had >= 1 and number(BEN) == had - 1 and get(f"/my/assets/{priv}", BEN)[0] == 404
   and "Vertraulich" not in get("/my/ideas", BEN)[1], (had, number(BEN)))
form("/admin/asset", asset=aid, mode="anyone", free="stable")
pub = get(f"/assets/{aid}")[1] + json.dumps(get(f"/api/public/v1/assets/{aid}")[1]) + get("/?all=1")[1]
ok("ohne Anmeldung nicht einmal Zahlen", "Tafel im Rohbau" in pub and "id=talk" not in pub and "Kommentar" not in pub and '"talk"' not in pub
   and get(f"/api/public/v1/assets/{aid}/comments")[0] == 404 and call("POST", f"/assets/{aid}/talk", None, b"")[0] in (401, 404))
form(f"/my/ideas/{aid}/contact", CARLA, state="out")
mk.M._x([("DELETE FROM comment WHERE by='carla'", ())])
say(BEN, aid, text="Geht Carla nichts mehr an")
ok("ausgetragene Ansprechpartner hören nichts mehr", number(CARLA) == 0)

print("\n=== Im Chat ===")
_c, r = call("POST", "/mcp", DORA, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "marketplace_read", "arguments": {"id": aid}}})[:2]
ok("marketplace_read nennt Zahlen und die letzten Kommentare", "Geht Carla nichts mehr an" in json.dumps(r, ensure_ascii=False)
   and "comment_count" in json.dumps(r), r)

print("\n=== Wieder aus, und Bestand von 0.10 ===")
n = len(mk.M._q("SELECT * FROM comment"))
form("/admin/settings", talk_shown="1", **SET)
ok("aus: nichts zu sehen, nichts gelöscht", "id=talk" not in page(aid, BEN) and number(ANNA) == 0 and len(mk.M._q("SELECT * FROM comment")) == n)
old = os.path.join(tempfile.mkdtemp(), "market.db")
keep, db.SCHEMA_8 = db.SCHEMA_8, []
db.Market(old)
con = sqlite3.connect(old)
con.execute("PRAGMA user_version=7")
con.execute("INSERT INTO person VALUES ('anna', 'Anna', 0)")
con.commit()
con.close()
db.SCHEMA_8 = keep
M2 = db.Market(old)
ok("wird ergänzt, Vorgabe aus", people.names(M2) == {"anna": "Anna"} and not talk.on(M2) and talk.counts(M2) == {})

print("\nALLE PRUEFUNGEN BESTANDEN" if not fails else f"\n{fails} FEHLER")
sys.exit(bool(fails))
