#!/usr/bin/env python3
"""Aussehen, Suchmaschinen und „Von der Webseite übernehmen“ (RFC-0156 Stufe 3).

    python3 test_look.py

Eine Attrappe der Lesetür des Webbaukastens; die Hilfe hat eine öffentliche und
eine nicht öffentliche geschriebene Quelle (Köderwort „Internwort“).
"""
import json
import os
import re
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import appearance  # noqa: E402
import finding  # noqa: E402
import written  # noqa: E402
from library import Library  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:700]}")


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
W = "https://verein.example"
INFO = {"v": 1, "name": "TV Muster", "url": W, "primary": "#ffee00", "accent": "#112233", "logo": True, "test": False,
        "pages": [{"title": "Startseite", "url": W + "/", "legal": False}, {"title": "Impressum", "url": W + "/impressum/", "legal": True},
                  {"title": "Datenschutz", "url": W + "/datenschutz/", "legal": True},
                  {"title": "Fremd", "url": "https://boese.example/x/", "legal": True},
                  {"title": "Skript", "url": "javascript:alert(1)", "legal": True}]}
SITE = {"info": INFO, "logo": PNG, "code": 200}


class Door(BaseHTTPRequestHandler):
    def do_GET(self):
        body = {"/_seite/v1/info": json.dumps(SITE["info"]).encode(), "/_seite/v1/logo": SITE["logo"]}.get(self.path)
        self.send_response(SITE["code"] if body is not None else 404)
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *a):
        pass


door = ThreadingHTTPServer(("127.0.0.1", 0), Door)
threading.Thread(target=door.serve_forever, daemon=True).start()

DATA = tempfile.mkdtemp(prefix="help-look-")
ENV = {"HELP_PUBLIC": "on", "HELP_OAAP_DOCS": "off", "HELP_TITLE": "Hilfe TV", "HELP_SEED_FILE": os.path.join(DATA, "nein"),
       "OAAP_INSTANCE_NAMES": "https://hilfe.example",
       "OAAP_DESTINATION_WEBSEITE_URL": f"http://127.0.0.1:{door.server_port}/_seite/v1"}
lib = Library(DATA, ENV)
for sid, pages in (("offen", {"index.md": b"# Offenes Buch\n\nOffenwort ![Bild](b/a.png)\n\n## Teil zwei\n\nTeilwort\n", "b/a.png": PNG}),
                   ("innen", {"index.md": b"# Internes Buch\n\nInternwort\n"})):
    lib.save_source({"id": sid, "kind": "written", "title": sid.title(), "enabled": True, "reach": "signed-in",
                     "role_filter": False, "priority": 40, "defaults": {"product": sid, "lang": "de", "audience": []}}, True)
    written.Store(DATA, sid).replace(pages, "test")
e = lib.list.get("offen")
lib.save_source(dict(e, reach="public"))
lib.rebuild()
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
srv.lib = lib
app.Handler.log_message = lambda *a: None
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_port}"
ADMIN = {"X-OAAP-Roles": "admin,user", "X-OAAP-User": "chefin", "Origin": B}


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(path, data=None, headers=None, ctype=None):
    h = dict(headers or {})
    if isinstance(data, dict):
        data = urlencode(data).encode()
    if ctype:
        h["Content-Type"] = ctype
    try:
        with urllib.request.build_opener(Stay).open(urllib.request.Request(B + path, data=data, headers=h), timeout=20) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as x:
        return x.code, x.read(), x.headers


def page(path, headers=None):
    c, b, h = call(path, headers=headers)
    return c, b.decode("utf-8", "replace"), h


def form(fields, logo=None, headers=ADMIN):
    b, out = "xxGrenzexx", b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    if logo is not None:
        out += f'--{b}\r\nContent-Disposition: form-data; name="logo"; filename="l.png"\r\n\r\n'.encode() + logo + b"\r\n"
    return call("/admin/aussehen", out + f"--{b}--\r\n".encode(), headers, f"multipart/form-data; boundary={b}")


print("=== nicht für Suchmaschinen, solange niemand es freigibt ===")
DOC = "/public/doc/offen/" + quote("index")
for p in ("/public/", "/public/produkt/offen", DOC, "/public/?q=Offenwort", "/public/doc/innen/index"):
    c, b, h = page(p)
    ok(f"noindex auf {p}", '<meta name="robots" content="noindex">' in b and h.get("X-Robots-Tag") == "noindex"
       and 'rel="canonical"' not in b, b[:300])
ok("auch API und Bilder", all(call(p)[2].get("X-Robots-Tag") == "noindex" for p in (
    "/public/api/v1/topics", "/public/media/offen/b/a.png")))
ok("keine Sitemap", call("/public/sitemap.xml")[0] == 404)
ok("angemeldet kein X-Robots-Tag", call("/", headers=ADMIN)[2].get("X-Robots-Tag") is None)

print("\n=== Aussehen ===")
ok("nur Administratoren", form({"search": "on"}, headers=dict(ADMIN, **{"X-OAAP-Roles": "user"}))[0] == 403)
ok("nur von dieser Seite", form({"search": "on"}, headers=dict(ADMIN, Origin="https://boese.example"))[0] == 403)
ok("beides ändert nichts", lib.look.get() == appearance.EMPTY)
ok("SVG als Logo abgelehnt", form({}, b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")[0] == 400)
ok("zu großes Logo abgelehnt", form({}, PNG + b"x" * (600 * 1024))[0] == 400 and not lib.look.get()["logo"])
ok("schlechte Farbe abgelehnt", form({"own_color": "on", "accent": "red;}body{x"})[0] == 400)
ok("Farbe wie vorgeschlagen, ohne Haken = keine eigene",
   form({"accent": appearance.DEFAULT_ACCENT})[0] == 303 and lib.look.get()["accent"] == "")
ok("andere Farbe ohne Haken zählt", form({"accent": "#ffee00"})[0] == 303 and lib.look.get()["accent"] == "#ffee00")
ok("Logo und Freigabe", form({"own_color": "on", "accent": "#ffee00"}, PNG)[0] == 303
   and lib.look.get() == dict(appearance.EMPTY, accent="#ffee00", logo="image/png"), lib.look.get())
suche = lambda **f: call("/admin/suche", dict({"ai": "yes"}, **f), ADMIN)[0]          # noqa: E731
ok("vor der Freigabe: robots.txt sperrt nicht aus, sonst liest niemand das noindex",
   page("/robots.txt")[:2] == (200, "User-agent: *\nAllow: /\n"), page("/robots.txt"))
ok("vor der Freigabe: keine llms.txt", call("/llms.txt")[0] == 404)
ok("Freigabe", suche(search="on") == 303 and lib.look.get()["search"] and lib.look.get()["logo"] == "image/png")
c, b, h = page("/public/")
ok("Logo öffentlich", 'src="/public/logo"' in b and call("/public/logo")[1] == PNG and
   call("/public/logo")[2]["Content-Type"] == "image/png")
light, dark = re.findall(r"--acc:(#[0-9a-f]{6})\}", b)[-2:]
ok("zu helles Gelb wird lesbar gemacht, hell und dunkel", appearance.contrast(light, appearance.LIGHT_BG) >= 4.5
   and appearance.contrast(dark, appearance.DARK_BG) >= 4.5, (light, dark))
ok("eine lesbare Farbe bleibt", appearance.fit("#1d4ed8", appearance.LIGHT_BG) == "#1d4ed8")
ok("angemeldet bleibt der Rahmen der Plattform", "--acc:" not in page("/", ADMIN)[1])

print("\n=== freigegeben ===")
A = "https://hilfe.example/public"
ok("Startseite kanonisch", f'<link rel="canonical" href="{A}/">' in b and "noindex" not in b and h.get("X-Robots-Tag") is None)
c, b, h = page(DOC)
ok("Dokument kanonisch", f'<link rel="canonical" href="{A}/doc/offen/index">' in b and h.get("X-Robots-Tag") is None, b[:300])
ok("Bild ohne Sperre", call("/public/media/offen/b/a.png")[2].get("X-Robots-Tag") is None)
for p in ("/public/?q=Offenwort", "/public/doc/innen/index", "/public/gibtsnicht", "/public/api/v1/topics"):
    c, b, h = page(p)
    ok(f"weiter noindex: {p}", h.get("X-Robots-Tag") == "noindex" and "canonical" not in b)
c, b, h = page("/public/sitemap.xml")
ok("Sitemap nur mit Öffentlichem", c == 200 and set(re.findall("<loc>(.*?)</loc>", b)) == {
    A + "/", A + "/produkt/offen", A + "/doc/offen/index"}, b)
ENV["OAAP_INSTANCE_NAMES"] = ""
c, b, h = page("/public/")
ok("ohne Adresse bleibt es gesperrt", "noindex" in b and call("/public/sitemap.xml")[0] == 404
   and "keinen eigenen Namen" in page("/admin?reiter=suche", ADMIN)[1])
ENV["OAAP_INSTANCE_NAMES"] = "https://hilfe.example"


print("\n=== Gefunden werden (0.15.0) ===")
ok("robots.txt nennt die Sitemap", page("/robots.txt")[1] == f"User-agent: *\nAllow: /\nSitemap: {A}/sitemap.xml\n", page("/robots.txt"))
b = page("/llms.txt")[1]
ok("llms.txt: Karte mit Themen und Adressen, nur Öffentliches", b.startswith("# Hilfe\n") and f"({A}/doc/offen/index)" in b and "ntern" not in b, b)
ok("nur Antworten: Lernende ausgesperrt, Antwortende nicht", suche(search="on", ai="answers") == 303
   and "User-agent: GPTBot\n" in page("/robots.txt")[1] and "Claude-User" not in page("/robots.txt")[1] and call("/llms.txt")[0] == 200)
ok("nein: alle KI-Dienste, keine llms.txt, Suchmaschinen weiter", suche(search="on", ai="no") == 303
   and "Claude-User" in page("/robots.txt")[1] and page("/robots.txt")[1].endswith(f"User-agent: *\nAllow: /\nSitemap: {A}/sitemap.xml\n")
   and call("/llms.txt")[0] == 404)
ok("unbekannte Wahl abgelehnt", suche(search="on", ai="vielleicht") == 400 and lib.look.get()["ai"] == "no")
ok("Codes: ganzes Schnipsel oder der Code", suche(search="on", verify_google='<meta name="google-site-verification" content="abc_DEF-12345" />',
   verify_bing="0123456789ABCDEF") == 303 and (lib.look.get()["verify_google"], lib.look.get()["verify_bing"]) == ("abc_DEF-12345", "0123456789ABCDEF"))
b = page("/public/")[1]
ok("stehen im Kopf der öffentlichen Seite", '<meta name="google-site-verification" content="abc_DEF-12345">' in b
   and '<meta name="msvalidate.01" content="0123456789ABCDEF">' in b)
ok("fremdes Zeug als Code abgelehnt", suche(search="on", verify_google='x"><script>') == 400)
ok("nur Administratoren, nur von dieser Seite", call("/admin/suche", {"ai": "yes"}, dict(ADMIN, **{"X-OAAP-Roles": "user"}))[0] == 403
   and call("/admin/suche", {"ai": "yes"}, dict(ADMIN, Origin="https://boese.example"))[0] == 403)
ok("Aussehen speichern lässt die Freigabe stehen", form({"accent": "#ffee00", "own_color": "on"})[0] == 303 and lib.look.get()["search"])
ok("Neustart behält alles", appearance.Appearance(DATA).get() == lib.look.get())
for ch in ("test", "rehearsal"):
    ENV["OAAP_INSTANCE_CHANNEL"] = ch
    ok(f"Instanz {ch}: bleibt gesperrt und sagt es", "noindex" in page("/public/")[1] and "Sitemap" not in page("/robots.txt")[1]
       and call("/public/sitemap.xml")[0] == 404 and "zum Testen da" in page("/admin?reiter=suche", ADMIN)[1])
ENV["OAAP_INSTANCE_CHANNEL"] = "production"
ENV["OAAP_PORTAL_URL"] = "https://portal.example/instances/hilfe"
ok("Weg zum Schalter KI-Abrufer", 'href="https://portal.example/instances/hilfe?tab=statistik"' in page("/admin?reiter=suche", ADMIN)[1])
ENV["HELP_PUBLIC"] = "off"
ok("öffentlicher Pfad aus: beide 404", call("/robots.txt")[0] == 404 and call("/llms.txt")[0] == 404)
ENV["HELP_PUBLIC"] = "on"
wb = os.path.join(HERE, "..", "webbau", "webbau", "render.py")
if os.path.exists(wb):
    t = open(wb, encoding="utf-8").read()
    ns = {}
    exec(t[t.index("AI_TRAIN = "):t.index("def robots_txt")], ns)          # nur die zwei Listen
    ok("dieselben KI-Kennungen wie im Webbaukasten", (ns["AI_TRAIN"], ns["AI_ANSWER"]) == (finding.AI_TRAIN, finding.AI_ANSWER))

print("\n=== Artikel für den Webbaukasten ===")
d = json.loads(call("/public/api/v1/docs/offen:index")[1])
ok("Bilder des Dokuments genannt", d["media"] == {"b/a.png": "offen/b/a.png"}, d.get("media"))
ok("Bild unter dem Pfad der API", call("/public/api/v1/media/offen/b/a.png")[1] == PNG)
s = json.loads(call("/public/api/v1/docs/offen:index?section=teil-zwei")[1])
ok("Abschnitt ohne Bild", s["section"] == "Teil zwei" and s["media"] == {})
ok("Themen mit Adresse", json.loads(call("/public/api/v1/topics?product=offen")[1])["offen"][0]["link"] == A + "/doc/offen/index")
ok("Internes gibt es dort nicht", call("/public/api/v1/docs/innen:index")[0] == 404 and
   b"ntern" not in call("/public/api/v1/topics")[1])
with open(os.path.join(HERE, "oaap-app.yaml"), encoding="utf-8") as f:
    man = f.read()
ok("Manifest: calls auf die öffentliche API", "calls: /public/api/v1" in man and 'oaap_manifest: "0.31"' in man)
with open(os.path.join(HERE, "Dockerfile"), encoding="utf-8") as f:
    dock = f.read()
ok("neue Module im Abbild", "appearance.py" in dock and "admin_look.py" in dock)

print("\n=== von der Webseite übernehmen ===")
lib.list.save_links([{"label": "Kontakt", "target": "offen:index"}])
Q = {"destination": "webseite"}
c, b, h = call("/admin/webseite", Q, dict(ADMIN, **{"X-OAAP-Roles": "user"}))
ok("nur Administratoren", c == 403)
c, b, h = call("/admin/webseite", Q, ADMIN)
b = b.decode()
ok("zeigt die Seiten und ändert nichts", c == 200 and "Impressum" in b and lib.look.get()["site"] is None and len(lib.list.links()) == 1)
ok("Impressum und Datenschutz vorgewählt, Startseite nicht", b.count(" checked") == 2
   and not re.search(r'value="https://verein.example/" checked', b), b.count(" checked"))
ok("fremde Adressen fehlen", "boese" not in b and "javascript" not in b)
ok("sagt, dass die Farbe angepasst wird", "zum Lesen angepasst" in b)
c, b, h = call("/admin/webseite/ja", dict(Q, page1=W + "/impressum/", page2=W + "/datenschutz/", page9="https://boese.example/x/",
                                          logo="on", color="on"), ADMIN)
ok("übernommen", c == 303 and lib.list.links() == [{"label": "Kontakt", "target": "offen:index"},
   {"label": "Impressum", "target": W + "/impressum/"}, {"label": "Datenschutz", "target": W + "/datenschutz/"}], lib.list.links())
ok("Erinnerung an Impressum ist weg", lib.legal_missing() == [])
ok("Link steht auf der öffentlichen Seite", f'href="{W}/impressum/"' in page("/public/")[1])
INFO["pages"][1]["url"] = W + "/anbieter/"
lib.look.recheck(ENV)
ok("verschwundene Seite ist markiert", lib.look.dead(lib.list.links()) == {W + "/impressum/"}
   and "steht nicht mehr auf der Webseite" in page("/admin?reiter=aussehen", ADMIN)[1] and "stimmt etwas nicht" in page("/admin", ADMIN)[1])
call("/admin/webseite/ja", dict(Q, page1=W + "/anbieter/"), ADMIN)
ok("erneutes Übernehmen: neue Adresse am alten Platz, Abgewähltes fällt weg", lib.list.links() == [
   {"label": "Kontakt", "target": "offen:index"}, {"label": "Impressum", "target": W + "/anbieter/"}], lib.list.links())
SITE["code"] = 502
lib.look.recheck(ENV)
site = lib.look.get()["site"]
ok("Webseite antwortet nicht: Links bleiben, Hinweis", site["error"] and site["pages"] and not lib.look.dead(lib.list.links())
   and "nicht wie erwartet" in page("/admin?reiter=aussehen", ADMIN)[1] and "stimmt etwas nicht" in page("/admin", ADMIN)[1], site)
ok("und das Übernehmen sagt es", call("/admin/webseite", Q, ADMIN)[0] == 400)
SITE["code"] = 200
SITE["info"] = {"documents": 3}
ok("keine Lesetür: abgelehnt", call("/admin/webseite", Q, ADMIN)[0] == 400)
ok("unbekannte Destination: abgelehnt", call("/admin/webseite", {"destination": "x"}, ADMIN)[0] == 400)
ok("vergessen", call("/admin/webseite/vergessen", {}, ADMIN)[0] == 303 and lib.look.get()["site"] is None and lib.look.get()["logo"])

print("\n=== Neustart, Schaden ===")
ok("Aussehen übersteht den Neustart", appearance.Appearance(DATA).get() == lib.look.get())
with open(os.path.join(DATA, "appearance.json"), "w") as f:
    f.write("{kaputt")
ok("unlesbar: nicht für Suchmaschinen", appearance.Appearance(DATA).get() == appearance.EMPTY)

print("\n" + ("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLER"))
sys.exit(1 if fails else 0)
