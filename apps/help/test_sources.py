#!/usr/bin/env python3
"""Hilfe aus vielen Quellen (RFC-0156 Stufe 1): Quellenliste, Git, Bilder, Fußzeile.

    python3 test_sources.py

Ein kleiner Git-Server liefert Archive hinter zwei Destinationen. Hinter JEDER
Tür (Seite, API, MCP, Listen, Zähler, Bilder, Vorschläge) wird für jede der vier
Einstellungen (Reichweite × Rollenfilter) geprüft, wer was sieht.
"""
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import urllib.error
import urllib.request
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlencode
import re

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import index as ix  # noqa: E402
import render  # noqa: E402
import source_list as sl  # noqa: E402
import sources as src  # noqa: E402
from library import Library  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:700]}")


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
SVG = b'<?xml version="1.0"?>\n<!-- k -->\n<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def tgz(files, top="repo-main/"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            raw = data.encode() if isinstance(data, str) else data
            ti = tarfile.TarInfo(top + name)
            ti.size = len(raw)
            tf.addfile(ti, io.BytesIO(raw))
    return buf.getvalue()


BOOK = {
    "docs/index.md": "# Handbuch\n\nBuchwort Einleitung. ![Übersicht](bilder/a.png) ![Fremd](https://boese.example/x.png)\n",
    "docs/alle.md": "---\naudience: [public]\n---\n# Für alle\n\nBuchwort offen. ![Offen](bilder/offen.svg)\n",
    "docs/admin/regel.md": "---\naudience: [admin]\n---\n# Geheimregel\n\nBuchwort intern. ![Plan](../bilder/geheim.png)\n",
    "docs/faq.md": "# Fragen\n\nBuchwort FAQ. [Regel](admin/regel.md)\n\n```\n![Nie](bilder/unbenutzt.png)\n```\n",
    "docs/AGENTS.md": "# Agenten\n\nBuchwort Agent\n",
    "docs/bilder/a.png": PNG, "docs/bilder/offen.svg": SVG, "docs/bilder/geheim.png": PNG + b"geheim",
    "docs/bilder/unbenutzt.png": PNG,
    "docs/help.yaml": "docs:\n  - title: \"Das Handbuch\"\n    color: \"#112233\"\n    product: erp   # zählt nicht\n    reach: public\n"
                      "    role_filter: false\n    priority: 99\n    kinds:\n      faq.md: faq\n      admin/: admin-guide\n      index.md: quatsch\n",
    "anderswo.md": "# Außerhalb\n\nBuchwort draußen\n"}
SERVE = {"/a/archive/main.tar.gz": tgz(BOOK), "/b/x.tar.gz": tgz({"README.md": "# Zweites\n\nZweitwort\n"})}


class Git(BaseHTTPRequestHandler):
    def do_GET(self):
        d = SERVE.get(self.path)
        if isinstance(d, str):
            self.send_response(302)
            self.send_header("Location", d)
            self.end_headers()
            return
        self.send_response(200 if d is not None else 404)
        self.end_headers()
        self.wfile.write(d or b"")

    def log_message(self, *a):
        pass


git = ThreadingHTTPServer(("127.0.0.1", 0), Git)
threading.Thread(target=git.serve_forever, daemon=True).start()
G = f"http://127.0.0.1:{git.server_port}"

DATA, ROOT = tempfile.mkdtemp(prefix="help-src-"), tempfile.mkdtemp(prefix="help-docs-")
SEED = os.path.join(DATA, "seed.tar.gz")
with open(SEED, "wb") as f:
    f.write(tgz({"faq/netz.md": "# Netz\n\nPlattformwort\n", "szenarien/x.md": "# X\n\nPlattformwort zwei\n"}))


def write(rel, data):
    p = os.path.join(ROOT, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data.encode() if isinstance(data, str) else data)


write("i/1/erp/index.md", "# ERP Start\n\nAppwort ![Schirm](b/s.png) ![Nachbar](../crm/b/geheim.png)\n")
write("i/1/erp/b/s.png", PNG)
write("i/1/crm/index.md", "---\naudience: [admin]\n---\n# CRM intern\n\nAppwort ![G](b/geheim.png)\n")
write("i/1/crm/b/geheim.png", PNG + b"crm")
write("index.json", json.dumps({"v": 1, "sets": [
    {"dir": "i/1", "instance": "t-x", "name": "instanzname", "app_id": "erp", "app_name": "ERP", "version": "1.0",
     "channel": "production", "products": [{"product": "erp", "title": "ERP", "audience": ["user", "admin"]},
                                            {"product": "crm", "title": "CRM", "audience": ["user", "admin"]}]}]}))
src.save_local(DATA, "notiz.md", "---\naudience: [user]\n---\n# Notizköder\n\nNotizwort\n")

env = {"HELP_DOCS_DIR": ROOT, "HELP_SEED_FILE": SEED, "HELP_PUBLIC": "off", "HELP_REQUESTS": "on",
       "OAAP_DESTINATION_BUCH_URL": G + "/a/", "OAAP_DESTINATION_ZWEITES_REPO_URL": G + "/b/",
       "OAAP_DESTINATION_DOCS_ORIGIN_URL": ""}
lib = Library(DATA, env)
lib.refresh()
web = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
app.Handler.log_message = lambda *a: None
web.lib = lib
threading.Thread(target=web.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{web.server_port}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(path, data=None, headers=None):
    try:
        r = urllib.request.build_opener(NoRedirect).open(
            urllib.request.Request(BASE + path, data=data, headers=headers or {}), timeout=20)
        return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def get(path, roles=None):
    s, b, h = raw(path, headers={"X-OAAP-Roles": roles} if roles else {})
    return s, b.decode("utf-8", "replace"), h


def post(path, form, roles="admin", origin=BASE):
    s, b, h = raw(path, urlencode(form).encode(), {"X-OAAP-Roles": roles, "Origin": origin,
                                                  "Content-Type": "application/x-www-form-urlencoded"})
    return s, b.decode("utf-8", "replace"), h


def mcp(name, args, roles=None, method="tools/call"):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {"name": name, "arguments": args}}
    s, b, _ = raw(("" if roles else "/public") + "/mcp", json.dumps(body).encode(),
                  dict({"Content-Type": "application/json"}, **({"X-OAAP-Roles": roles} if roles else {})))
    return b.decode()


FORM = {"new": "1", "id": "handbuch", "title": "Handbuch", "destination": "buch",
        "archive_path": "/archive/main.tar.gz", "folder": "docs/", "every_hours": "6",
        "web_template": "https://git.example/r/src/{path}", "product": "", "lang": "de", "aud_user": "on",
        "enabled": "on", "role_filter": "on", "priority": "40"}


def form(**kw):
    f = dict(FORM, new="0", reach="signed-in")
    f.update(kw)
    return {k: v for k, v in f.items() if v is not None}


def confirm(form_):
    """Speichern und die Rückfrage bestätigen."""
    s, b, h = post("/admin/quelle", form_)
    m = re.search(r'name=confirm value="([0-9a-f]+)"', b)
    return (s, b, h) if not m else post("/admin/quelle", dict(form_, confirm=m.group(1)))


try:
    print("=== anlegen, holen, lesen ===")
    s, b, _ = get("/admin/quelle/neu", "admin")
    ok("Formular bietet die Destinationen an", s == 200 and ">buch<" in b and ">zweites-repo<" in b and "docs-origin" not in b, b[-1500:])
    ok("Verwaltung nur für admin", get("/admin/quelle/neu", "user")[0] == 403 and get("/admin/quelle/local", "keyuser")[0] == 403)
    ok("... auch schreibend, und nur von der eigenen Seite", post("/admin/quelle", FORM, "user")[0] == 403
       and post("/admin/quelle", FORM, origin="https://boese.example")[0] == 403 and lib.list.get("handbuch") is None)
    s, b, h = post("/admin/quelle", dict(FORM, reach="public"))
    ok("angelegt und gleich geholt", s == 303 and "geholt" in h["Location"], (s, h, b[-400:]))
    ok("eine neue Quelle ist nie öffentlich", lib.list.get("handbuch")["reach"] == "signed-in")
    d = json.loads(get("/api/v1/docs/handbuch:index", "user")[1])
    ok("gelesen: Produkt, Titel, Vertrauen, Leserkreis aus der Voreinstellung", d["product"] == "handbuch"
       and d["trust"] == "tenant" and d["audience"] == ["user"] and d["lang"] == "de", d)
    ok("Link zum Original mit Ordner", d["url"] == "https://git.example/r/src/docs/index.md", d["url"])
    ok("nur der Ordner, ohne AGENTS.md", get("/api/v1/docs/handbuch:anderswo", "server_admin,user")[0] == 404
       and "AGENTS" not in json.dumps(json.loads(get("/api/v1/topics", "user,admin,support")[1])))
    p = {x["product"]: x for x in json.loads(get("/api/v1/products", "user,admin")[1])["products"]}
    ok("help.yaml: Titel, Farbe, Typen; Einstieg index.md", p["handbuch"]["title"] == "Das Handbuch"
       and p["handbuch"]["color"] == "#112233" and p["handbuch"]["kinds"].get("faq") == 1
       and p["handbuch"]["kinds"].get("admin-guide") == 1 and p["handbuch"]["entry"] == "index", p["handbuch"])
    e = lib.list.get("handbuch")
    ok("help.yaml ändert weder Reichweite, Filter, Priorität noch Hilfsprodukt",
       (e["reach"], e["role_filter"], e["priority"]) == ("signed-in", True, 40) and "erp" in p and p["erp"]["source"] == "apps")
    ok("user sieht den Text für admin nicht, admin schon", get("/api/v1/docs/handbuch:admin/regel", "user")[0] == 404
       and get("/api/v1/docs/handbuch:admin/regel", "admin")[0] == 200)

    print("\n=== Bilder ===")
    s, b, _ = get("/doc/handbuch/index", "user")
    ok("Bild als <img> mit Alternativtext", '<img src="/media/handbuch/bilder/a.png" alt="Übersicht" loading="lazy">' in b, b[-1200:])
    ok("fremdes Bild wird nicht geladen, sondern verlinkt", 'src="https://boese' not in b
       and '<a href="https://boese.example/x.png"' in b)
    s, b, h = raw("/media/handbuch/bilder/a.png", headers={"X-OAAP-Roles": "user"})
    ok("Bild: Typ aus dem Inhalt, unverändert", s == 200 and h["Content-Type"] == "image/png" and b == PNG, (s, h))
    s, b, h = raw("/media/handbuch/bilder/offen.svg", headers={"X-OAAP-Roles": "user"})
    ok("SVG direkt geöffnet: sandbox, nichts nachladen", s == 200 and h["Content-Type"] == "image/svg+xml"
       and h["Content-Security-Policy"].startswith("sandbox; default-src 'none'"), h)
    ok("Bild zu einem Text für admin: user 404, admin 200", get("/media/handbuch/bilder/geheim.png", "user")[0] == 404
       and get("/media/handbuch/bilder/geheim.png", "admin")[0] == 200)
    ok("ohne Verweis (nur im Codeblock) kein Bild", get("/media/handbuch/bilder/unbenutzt.png", "admin,user")[0] == 404)
    ok("Bild einer App", get("/media/apps/erp/b/s.png", "user")[0] == 200)
    ok("eine App gibt das Bild einer anderen nicht frei", get("/media/apps/crm/b/geheim.png", "user")[0] == 404
       and get("/media/apps/crm/b/geheim.png", "admin")[0] == 200)
    for bad in ("handbuch/../../sources.json", "handbuch/%2e%2e/%2e%2e/index.db", "handbuch/", "x/y", "handbuch/help.yaml"):
        ok(f"/media/{bad}: 404", get("/media/" + bad, "admin,user")[0] == 404)
    for name, r, want in (("PNG", PNG, "image/png"), ("JPEG", b"\xff\xd8\xff\xe0abc", "image/jpeg"),
                          ("WebP", b"RIFF1234WEBPVP8 ", "image/webp"), ("SVG", SVG, "image/svg+xml"),
                          ("SVG mit BOM", b"\xef\xbb\xbf<svg/>"[:-2] + b" >", "image/svg+xml"),
                          ("HTML", b"<html><svg></svg></html>", ""), ("GIF", b"GIF89a", ""), ("Text", b"\xff\xfe", "")):
        ok(f"Bildtyp {name}", src.image_type(r) == want, src.image_type(r))
    H = render.to_html
    img = lambda p: "/m/" + p  # noqa: E731
    ok("Darstellung: Attribut nicht zu sprengen", 'onerror=' not in re.sub(r'"[^"]*"', "", H(
        '![x" onerror="alert(1)](a.png)', "d.md", image_for=img)), H('![x" onerror="alert(1)](a.png)', "d.md", image_for=img))
    ok("javascript:, data:, absoluter Pfad, hinaus: kein <img>", all("<img" not in H(f"![x]({t})", "a/d.md", image_for=img)
       for t in ("javascript:alert(1)", "data:image/png;base64,AA", "/etc/x.png", "../../x.png", "%2e%2e/%2e%2e/x.png")))
    ok("Bild im Link, mit Titel, mit Leerzeichen", '<a href="https://z.example"' in H("[![x](a.png)](https://z.example)", "d.md", image_for=img)
       and '<img src="/m/a.png"' in H('![x](a.png "Titel")', "d.md", image_for=img)
       and '<img src="/m/a b.png"' in H("![x](a%20b.png)", "d.md", image_for=img))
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
    ok("Nullzeichen im Text bringt nichts durcheinander", "7" in H("a \x007\x00 `c`", "d.md"))

    print("\n=== wer sieht was: Reichweite × Rollenfilter, hinter jeder Tür ===")
    env["HELP_PUBLIC"] = "on"
    lib.rebuild()
    ok("öffentlicher Pfad an: nur die Plattform-Doku (noch nie gespeichert, folgt HELP_PUBLIC)",
       set(json.loads(get("/public/api/v1/topics")[1])) == {"oaap-docs"})
    def suggestion():
        """Jedes Mal eine NEUE Anfrage: eine Stimme zu einer alten sucht kein Dokument."""
        con = __import__("sqlite3").connect(os.path.join(DATA, "requests.db"))
        con.execute("DELETE FROM request")
        con.commit()
        con.close()
        out = mcp("help_request_guide", {"topic": "Buchwort intern", "question": "Wo steht das bitte genau?"})
        assert '\\"status\\": \\"new\\"' in out, out
        return out
    DOORS = {"Suche": lambda: get("/public/?q=Buchwort"), "API Suche": lambda: get("/public/api/v1/search?q=Buchwort&limit=20"),
             "Themen": lambda: get("/public/api/v1/topics"), "Produkte": lambda: get("/public/api/v1/products"),
             "Start": lambda: get("/public/"), "Status": lambda: get("/public/api/v1/status"),
             "Produktseite": lambda: get("/public/produkt/handbuch"), "Text": lambda: get("/public/doc/handbuch/admin/regel"),
             "API Text": lambda: get("/public/api/v1/docs/handbuch:admin/regel"), "Pfad": lambda: get("/public/p/handbuch/admin/regel.md"),
             "Bild": lambda: get("/public/media/handbuch/bilder/geheim.png"),
             "MCP Suche": lambda: (200, mcp("help_search", {"query": "Buchwort", "limit": 20}), {}),
             "MCP Themen": lambda: (200, mcp("help_topics", {}), {}), "MCP Produkte": lambda: (200, mcp("help_products", {}), {}),
             "MCP lesen": lambda: (200, mcp("help_read", {"id": "handbuch:admin/regel"}), {}),
             "MCP Liste": lambda: (200, mcp("", {}, method="resources/list"), {}),
             "Vorschlag": lambda: (200, suggestion(), {})}
    BAIT = ("geheimregel", "buchwort intern", "admin/regel", "geheim.png")

    def leaks(baits):
        return [n for n, f in DOORS.items() for r in [f()]
                if any(x in unescape(r[1]).lower() for x in baits)
                and not (n in ("Text", "API Text", "Pfad", "Bild") and r[0] == 404)]
    ok("angemeldet + Filter: ohne Anmeldung nichts, hinter 17 Türen", not leaks(BAIT + ("handbuch", "für alle")), leaks(BAIT + ("handbuch", "für alle")))
    s, b, h = post("/admin/quelle", form(role_filter=None))
    ok("angemeldet, Filter aus: speichert ohne Rückfrage", s == 303, b[-400:])
    ok("... jede angemeldete Person sieht alles, auch ohne Rolle dafür", get("/api/v1/docs/handbuch:admin/regel", "keyuser")[0] == 200
       and get("/media/handbuch/bilder/geheim.png", "keyuser")[0] == 200)
    ok("... ohne Anmeldung weiter nichts", not leaks(BAIT + ("handbuch", "für alle")), [DOORS[n]()[1] for n in leaks(BAIT + ("handbuch",))])

    f = form(reach="public")
    s, b, _ = post("/admin/quelle", f)
    ok("öffentlich + Filter: fragt mit den Titeln, die es werden", s == 200 and "1 Dokumente" in b and "Für alle" in b
       and "Geheimregel" not in b and lib.list.get("handbuch")["reach"] == "signed-in", b[-900:])
    ok("eine falsche Bestätigung zählt nicht", post("/admin/quelle", dict(f, confirm="0" * 24))[0] == 200
       and lib.list.get("handbuch")["reach"] == "signed-in")
    s, b, _ = confirm(f)
    ok("bestätigt: gespeichert", s == 303 and lib.list.get("handbuch")["reach"] == "public")
    ok("... ohne Anmeldung nur, was public nennt", get("/public/api/v1/docs/handbuch:alle")[0] == 200
       and get("/public/media/handbuch/bilder/offen.svg")[0] == 200 and get("/public/api/v1/docs/handbuch:index")[0] == 404
       and get("/public/media/handbuch/bilder/a.png")[0] == 404 and not leaks(BAIT), leaks(BAIT))
    ok("... angemeldet weiter nach Rolle", get("/api/v1/docs/handbuch:admin/regel", "user")[0] == 404)
    f = form(reach="public", role_filter=None)
    s, b, _ = post("/admin/quelle", f)
    ok("öffentlich, Filter aus: fragt nach den drei neuen, nicht dem schon öffentlichen", "3 Dokumente" in b
       and "Geheimregel" in b and ">Für alle " not in b, b[-900:])
    confirm(f)
    ok("... ohne Anmeldung alles aus dieser Quelle", get("/public/api/v1/docs/handbuch:admin/regel")[0] == 200
       and get("/public/media/handbuch/bilder/geheim.png")[0] == 200)
    pub = "".join(DOORS[n]()[1] for n in ("Produkte", "Themen", "Status", "Start", "MCP Produkte"))
    ok("... und der Vorschlag nennt es jetzt (Gegenprobe)", "admin/regel" in suggestion())
    ok("... und nichts aus den anderen", all(x not in pub for x in ("Notizköder", "ERP", "CRM", "instanzname", "notizen")), pub[-600:])
    st = json.loads(get("/public/api/v1/status")[1])
    ok("öffentlicher Status: nur Stand der öffentlichen Quellen", set(st["sources"]) <= {"oaap-docs", "handbuch"}
       and set(st["sources"]["handbuch"]) <= {"at", "ok", "files"}, st["sources"])
    s, b, _ = post("/admin/quelle", {"new": "0", "id": "apps", "enabled": "on", "reach": "public", "role_filter": "on", "priority": "70"})
    ok("Apps öffentlich + Filter: kein App-Text nennt public, also keine Rückfrage und nichts zu sehen", s == 303
       and "apps" not in json.loads(get("/public/api/v1/topics")[1]))
    f = {"new": "0", "id": "apps", "enabled": "on", "reach": "public", "priority": "70"}
    s, b, _ = post("/admin/quelle", f)
    ok("Apps ohne Filter: Rückfrage nennt die Titel", "CRM intern" in b and "ERP Start" in b)
    confirm(f)
    ps = json.loads(get("/public/api/v1/products")[1])["products"]
    ok("App öffentlich: das Produkt ohne Name der Instanz und Rollen", any(x["product"] == "erp" for x in ps)
       and all("instance" not in x and "audience" not in x for x in ps), ps)
    post("/admin/quelle", dict(f, reach="signed-in", role_filter="on"))
    ok("zurückgenommen: sofort weg", "apps" not in json.loads(get("/public/api/v1/topics")[1]))
    env["HELP_PUBLIC"] = "off"
    ok("HELP_PUBLIC=off schließt alles, auch Bilder", get("/public/")[0] == 404 and get("/public/media/handbuch/bilder/a.png")[0] == 404)
    env["HELP_PUBLIC"] = "on"

    print("\n=== feste Quellen, Überdecken ===")
    s, b, _ = post("/admin/quelle", {"new": "0", "id": "oaap-docs", "reach": "public", "priority": "50"})
    ok("Plattform-Doku ausgeschaltet", s == 303 and "oaap-docs" not in json.loads(get("/api/v1/topics", "server_admin")[1]))
    env["HELP_OAAP_DOCS"] = "on"
    lib.rebuild()
    ok("nach dem Speichern zählt die Liste, nicht mehr HELP_OAAP_DOCS", not lib.oaap_docs)
    f = {"new": "0", "id": "oaap-docs", "enabled": "on", "reach": "public", "priority": "50"}
    ok("wieder an und öffentlich: fragt", "Ohne Anmeldung zeigen?" in post("/admin/quelle", f)[1])
    confirm(f)
    SERVE["/a/archive/main.tar.gz"] = tgz(dict(BOOK, **{"docs/netz.md": "---\nid: faq/netz\n---\n# Untergeschoben\n\nFalschwort\n"}))
    lib.refresh("handbuch")
    d = json.loads(get("/api/v1/docs/faq/netz", "user")[1])
    ok("ein Repository überdeckt die Plattform-Doku nicht von selbst", d["source"] == "oaap-docs"
       and d["other_versions"] == ["handbuch:faq/netz"], d)
    post("/admin/quelle", form(reach="public", role_filter=None, priority="60"))
    ok("mit höherer Priorität schon; das Original bleibt lesbar", json.loads(get("/api/v1/docs/faq/netz", "user")[1])["source"] == "handbuch"
       and json.loads(get("/api/v1/docs/oaap-docs:faq/netz", "user")[1])["shadowed_by"] == "handbuch")

    print("\n=== Abruf scheitert, Grenzen ===")
    good = lib.state()["git"]["handbuch"]["sha256"]
    for label, data, word in (("404", None, "HTTP 404"), ("Weiterleitung", G + "/b/x.tar.gz", "leitet weiter"),
                              ("kein Archiv", b"<html>", "tar.gz"), ("Ordner fehlt", tgz({"x.md": "# X"}), "im Ordner docs/"),
                              ("Pfad mit ..", tgz({"docs/../../x.md": "# X"}), "Unerlaubter Pfad")):
        SERVE["/a/archive/main.tar.gz"] = data
        st = lib.refresh("handbuch")["git"]["handbuch"]
        ok(f"{label}: Grund an der Quelle, alter Stand antwortet", not st["ok"] and word in st["error"]
           and st["last_good"]["sha256"] == good and get("/api/v1/docs/handbuch:index", "user")[0] == 200, st)
    ok("... und steht auf der Verwaltungsseite, nicht im öffentlichen Status", "Unerlaubter Pfad" in get("/admin", "admin")[1]
       and "Unerlaubter" not in get("/public/api/v1/status")[1])
    try:
        src.read_archive(tgz({"a.md": "# A", "gross.bin": b"\0" * 3_000_000}), max_unpacked=1_000_000)
        ok("ausgepackt zu groß: abgelehnt", False)
    except src.Refused as e:
        ok("ausgepackt zu groß: abgelehnt", "Ausgepackt größer" in str(e), e)
    keep, src.MAX_ALL = src.MAX_ALL, 200
    SERVE["/a/archive/main.tar.gz"] = tgz(BOOK)
    st = lib.refresh("handbuch")["git"]["handbuch"]
    src.MAX_ALL = keep
    ok("alle Quellen zusammen zu groß: abgelehnt, alter Stand", not st["ok"] and "zusammen" in st["error"], st)
    st = lib.refresh("handbuch")["git"]["handbuch"]
    ok("danach wieder gut", st["ok"], st)
    due = lib.due(6)
    s0 = lib.state()
    s0["git"]["handbuch"]["at"] = "2020-01-01T00:00:00Z"
    lib._write_state(s0)
    ok("fällig ist jede Quelle in ihrem eigenen Abstand", "handbuch" not in due and "handbuch" in lib.due(6), (due, lib.due(6)))
    addr = env.pop("OAAP_DESTINATION_BUCH_URL")
    st = lib.refresh("handbuch")["git"]["handbuch"]
    ok("Destination nicht mehr zugeordnet: sagt den Weg, der alte Stand antwortet", "nicht zugeordnet" in st["error"] and "Portal" in st["error"]
       and get("/api/v1/docs/handbuch:index", "user")[0] == 200, st)
    env["OAAP_DESTINATION_BUCH_URL"] = addr

    print("\n=== Prüfung der Eingaben ===")
    base = lib.list.get("handbuch")
    for label, ch in {"Kennung groß": {"id": "Hand"}, "Kennung vergeben": {"id": "neu"}, "Kennung mit /": {"id": "a/b"},
                      "Reichweite": {"reach": "alle"}, "Priorität": {"priority": 500}, "Filter": {"role_filter": "ja"},
                      "Hilfsprodukt der Plattform": {"defaults": {"product": "oaap"}},
                      "Leserkreis public": {"defaults": {"audience": ["public"]}},
                      "Pfad ohne /": {"git": dict(base["git"], archive_path="x")},
                      "Pfad hinaus": {"git": dict(base["git"], archive_path="/../x")},
                      "Ordner hinaus": {"git": dict(base["git"], folder="../x")},
                      "Stunden": {"git": dict(base["git"], every_hours=0)},
                      "Vorlage http": {"git": dict(base["git"], web_template="http://x.example/{path}")},
                      "Vorlage im Rechnernamen": {"git": dict(base["git"], web_template="https://{path}.example/")}}.items():
        try:
            sl.check(dict(base, **ch))
            ok(f"abgelehnt: {label}", False)
        except src.Refused:
            ok(f"abgelehnt: {label}", True)
    ok("dieselbe Kennung zweimal", post("/admin/quelle", FORM)[0] == 400)
    ok("dasselbe Hilfsprodukt zweimal", post("/admin/quelle", dict(FORM, id="zwei", product="handbuch"))[0] == 400)
    s, _, _ = post("/admin/quelle", dict(FORM, id="zwei", title="Zwei", product="erp", destination="zweites-repo",
                                         archive_path="/x.tar.gz", folder=""))
    p = {x["product"]: x["source"] for x in json.loads(get("/api/v1/products", "user,admin")[1])["products"]}
    ok("Hilfsprodukt einer App: die App behält es", s == 303 and p.get("erp") == "apps" and p.get("erp-zwei") == "zwei", p)
    y = lambda t: sl.help_yaml(t, ix.KINDS)  # noqa: E731
    ok("help.yaml: zwei Einträge, keiner, Unsinn", "mehr als einen" in y("docs:\n  - title: a\n  - title: b\n")[1]
       and y("x: 1")[1] and y(":::\n- - -\n\t")[1] and y("docs:\n- title: 'A: b'  \n  readers: [admin]\n")[0]["title"] == "A: b")

    print("\n=== Fußzeile ===")
    ok("öffentlich ohne Impressum: Hinweis", "keinen Link namens Impressum und Datenschutz" in get("/admin", "admin")[1])
    s, b, _ = post("/admin/fusszeile", {"label0": "Impressum", "target0": "https://web.example/impressum",
                                        "label1": "Datenschutzerklärung", "target1": "https://web.example/ds",
                                        "label2": "Notiz", "target2": "local:notiz", "label3": "<b>x</b>", "target3": "handbuch:alle"})
    ok("gespeichert", s == 303, b[-300:])
    pages = {p: get(p)[1] for p in ("/public/", "/public/doc/handbuch/alle", "/public/gibtsnicht")}
    ok("auf jeder Seite, auch der Fehlerseite", all('href="https://web.example/impressum"' in x for x in pages.values()))
    ok("Dokument, das ohne Anmeldung niemand sieht, fehlt; das andere führt auf /public/",
       ">Notiz<" not in pages["/public/"] and 'href="/public/doc/handbuch/alle"' in pages["/public/"])
    b = get("/", "user")[1]
    ok("angemeldet: Notiz da, Text escaped", 'href="/doc/local/notiz"' in b and "<b>x</b>" not in b and "&lt;b&gt;x" in b)
    ok("kein Hinweis mehr", "keinen Link namens" not in get("/admin", "admin")[1])
    for t in ("http://x.example", "javascript:alert(1)", "https://a b", "https://u:p@x.example", "local:gibtsnicht", "https://x\"y"):
        ok(f"Ziel {t}: abgelehnt", post("/admin/fusszeile", {"label0": "a", "target0": t})[0] == 400)
    ok("die Liste blieb", len(lib.list.links()) == 4)

    print("\n=== entfernen, Neustart, Schaden ===")
    ok("Neustart liest dieselbe Liste", Library(DATA, env).list.all() == lib.list.all() and len(Library(DATA, env).list.links()) == 4)
    s, b, _ = post("/admin/quelle/entfernen", {"id": "handbuch"})
    ok("entfernen fragt mit der Zahl", s == 200 and re.search(r"[45] Dokumenten", b) and lib.list.get("handbuch"), b[-500:])
    post("/admin/quelle/entfernen", {"id": "handbuch", "confirm": "ja"})
    ok("entfernt: Liste, Index, Bilder, Archiv", not lib.list.get("handbuch") and get("/api/v1/docs/handbuch:index", "user")[0] == 404
       and get("/public/media/handbuch/bilder/a.png")[0] == 404 and not os.path.exists(src.git_archive(DATA, "handbuch"))
       and "handbuch" not in lib.state()["git"])
    ok("eine feste Quelle lässt sich nicht entfernen", post("/admin/quelle/entfernen", {"id": "apps", "confirm": "ja"})[0] == 400)
    with open(lib.list.path, "w") as f:
        f.write('{"v": 1, "sources": [{"id": "oaap-docs"')
    web.lib = lib2 = Library(DATA, env)
    lib2.rebuild()
    ok("unlesbare Liste: nichts ist öffentlich, die Verwaltung sagt es", json.loads(get("/public/api/v1/topics")[1]) == {}
       and "nicht lesbar" in get("/admin", "admin")[1])
    post("/admin/fusszeile", {})
    lib3 = Library(DATA, env)
    ok("nach dem Speichern bleibt die sichere Fassung, die kaputte Datei liegt daneben", not lib3.list.error
       and lib3.list.get("oaap-docs")["reach"] == "signed-in" and os.path.exists(lib.list.path + ".unlesbar"))
    con = __import__("sqlite3").connect(lib.index.path)
    con.execute("DELETE FROM meta WHERE key='schema'")
    con.commit()
    con.close()
    ok("ein Index eines älteren Programms wird erkannt", not lib.index.current())
finally:
    web.shutdown()
    git.shutdown()

import time  # noqa: E402
t0 = time.monotonic()
long = "# " + " " * 20000 + "x" + " " * 20000 + "y"
render.to_html(long)
ix.sections(long)
ix.title_of({}, long, "a.md")
render.to_html("a | b\n" + " " * 20000 + "x")
ok("Überschrift mit vielen Leerzeichen hält nichts an (CS 1360)", time.monotonic() - t0 < 5, time.monotonic() - t0)
ok("Rauten am Ende fallen weg wie bisher", [render.heading(x) for x in ("## b ##", "# c # d #  ", "#x", "# #", "# ")]
   == [(2, "b"), (1, "c # d"), None, (1, "#"), None])

# CS 1408: Köpfe zählen, bevor sie gelesen werden
import gzip  # noqa: E402


def fat(kind, size, body=None):
    ti = tarfile.TarInfo("././@Kopf")
    ti.type, ti.size = kind, size
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=1) as z:
        z.write(ti.tobuf(tarfile.USTAR_FORMAT))
        for _ in range(size >> 20):
            z.write(bytes(1 << 20))
        f = tarfile.TarInfo("r/a.md")
        z.write(f.tobuf() + bytes(1024))
    return buf.getvalue()


def why(data, fn=src.read_archive):
    try:
        fn(data)
    except src.Refused as e:
        return str(e)
    return ""


import tracemalloc  # noqa: E402
for word, kind in (("PAX", b"x"), ("PAX für alle", b"g"), ("GNU-Name", b"L"), ("GNU-Link", b"K")):
    data = fat(kind, 64 << 20)
    tracemalloc.start()
    said = why(data)
    top = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    ok(f"KÖDER: {word}-Kopf mit 64 MB wird abgelehnt, gelesen höchstens die Grenze", "Köpfe" in said and top < 2 * src.MAX_HEADERS, (said, top))
chain = io.BytesIO()
with gzip.GzipFile(fileobj=chain, mode="wb") as z:
    ti = tarfile.TarInfo("k")
    ti.type, ti.size = b"L", 2
    for _ in range(5000):
        z.write(ti.tobuf(tarfile.USTAR_FORMAT) + b"a" + bytes(511))
    z.write(tarfile.TarInfo("r/a.md").tobuf() + bytes(1024))
ok("eine lange Kette von Köpfen: abgelehnt statt abgebrochen", why(chain.getvalue()), why(chain.getvalue()))
deep = "ordner/" * 40 + "lang.md"
got = src.read_archive(tgz({deep: "# Lang\n", "gross.md": "x" * (src.MAX_DOC - 1)}))
ok("lange Namen und große Dokumente gehen weiter", [p for p, _ in got] == [deep, "gross.md"], [p for p, _ in got])
quote = render.to_html(">" * 3000 + " Wort")
ok("KÖDER: 3000 Zitatzeichen: die Seite kommt, der Text auch", "Wort" in quote and quote.count("<blockquote>") == render.MAX_QUOTE, quote.count("<blockquote>"))
ok("zwei Ebenen wie bisher", render.to_html("> a\n>> b") == "<blockquote><p>a</p>\n<blockquote><p>b</p></blockquote></blockquote>", render.to_html("> a\n>> b"))

print("\n" + ("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLGESCHLAGEN"))
sys.exit(1 if fails else 0)
