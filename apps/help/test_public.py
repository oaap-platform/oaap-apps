#!/usr/bin/env python3
"""Der öffentliche Pfad zeigt nur, was öffentlich ist (RFC-0156 §3, F1).

    python3 test_public.py

Eine Hilfe mit allen drei Quellen: Plattform-Doku, Doku einer App (mit einem
Text nur für Administratoren) und eigene Notizen. Jede nicht öffentliche
Quelle trägt ein Köderwort; hinter keiner öffentlichen Tür darf eines
auftauchen, auch nicht in Listen, Zählern, Pfaden, Vorschlägen und Fehlern.
Gegenprobe: angemeldet ist alles wie vorher da.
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
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import sources as src  # noqa: E402
from library import Library  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:600]}")


DATA, ROOT = tempfile.mkdtemp(prefix="help-pub-"), tempfile.mkdtemp(prefix="help-docs-")
SEED = os.path.join(DATA, "seed.tar.gz")
with tarfile.open(SEED, "w:gz") as tf:
    for name, text in {
        "szenarien/backup.md": "---\nid: szenarien/backup\naudience: [server_admin]\n---\n# Backup einrichten\n\nOriginaltext zum Backup.\n",
        "faq/netz.md": "# Netz\n\nFragen zum Netz.\n"}.items():
        raw = text.encode()
        ti = tarfile.TarInfo("oaap-docs-main/" + name)
        ti.size = len(raw)
        tf.addfile(ti, io.BytesIO(raw))


def write(rel, text):
    p = os.path.join(ROOT, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


# Auch ein Text mit `audience: [public]` der App bleibt drinnen: so weit ist
# erst Stufe 1 (Reichweite je Quelle).
write("i/1.0/erp/index.md", "# Appköder Start\n\nAppköder Backup Netz Anleitung.\n")
write("i/1.0/erp/geheim.md", "---\naudience: [admin]\n---\n# Appköder Betrieb\n\nAppköder Kennwortregel.\n")
write("i/1.0/erp/offen.md", "---\naudience: [public]\n---\n# Appköder offen\n\nAppköder für alle.\n")
write("index.json", json.dumps({"v": 1, "sets": [
    {"dir": "i/1.0", "instance": "t-erp", "name": "erp", "app_id": "erp", "app_name": "Appköder ERP",
     "version": "1.0", "channel": "production",
     "products": [{"product": "erp", "title": "Appköder ERP", "audience": ["user", "admin"]}]}]}))
src.save_local(DATA, "intern/kunden.md", "# Notizköder Kunden\n\nNotizköder Backup Netz.\n")
src.save_local(DATA, "backup.md", "---\nid: szenarien/backup\naudience: [public]\n---\n# Backup Notizköder\n\nNotizköder überdeckt.\n")

env = {"HELP_DOCS_DIR": ROOT, "HELP_SEED_FILE": SEED, "HELP_PUBLIC": "on", "HELP_REQUESTS": "on",
       "OAAP_INSTANCE_NAMES": "https://hilfe.example.test"}
lib = Library(DATA, env)
lib.refresh()
web = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
web.lib = lib
threading.Thread(target=web.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{web.server_port}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(path, body=None, roles=None):
    h = {"X-OAAP-Roles": roles} if roles else {}
    if body is not None:
        h["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    try:
        r = urllib.request.build_opener(NoRedirect).open(
            urllib.request.Request(BASE + path, data=body, headers=h), timeout=10)
        return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def rpc(method, params=None, path="/public/mcp", roles=None):
    return http(path, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, roles)[1]


def tool(name, args=None, **kw):
    return rpc("tools/call", {"name": name, "arguments": args or {}}, **kw)


BAIT = ("köder", "k\\u00f6der", "erp", "intern/kunden", "kunden.md")
clean = lambda t: not any(b in t.lower() for b in BAIT)  # noqa: E731

try:
    print("=== Seite und API ohne Anmeldung ===")
    Q = "K%C3%B6der"
    for label, path in {
        "Startseite": "/public/", "Suche nach dem Köder": "/public/?q=Backup+Netz",
        "API Suche": "/public/api/v1/search?q=Backup+Netz&limit=20",
        "API Suche je Quelle local": "/public/api/v1/search?q=Backup&source=local",
        "API Suche je Quelle apps": "/public/api/v1/search?q=Backup&source=apps",
        "API Suche je Produkt": "/public/api/v1/search?q=Anleitung&product=er" + "p",
        "API Produkte": "/public/api/v1/products", "API Themen": "/public/api/v1/topics",
        "API Status": "/public/api/v1/status",
        "Produktseite": "/public/produkt/oaap",
        "überdecktes Dokument": "/public/api/v1/docs/szenarien/backup",
        "überdeckte Leseseite": "/public/doc/oaap-docs/szenarien/backup"}.items():
        s, b, _ = http(path)
        ok(f"{label}: 200 und kein Köder", s == 200 and clean(b), (s, b[:500]))
    s, b, _ = http("/public/api/v1/search?q=" + "App" + Q.lower())
    ok("Köderwort gesucht: 0 Treffer", s == 200 and json.loads(b)["count"] == 0, b)
    for ref in ("local:intern/kunden", "apps:erp/geheim", "apps:erp/offen", "erp/index", "intern/kunden",
                "local:szenarien/backup"):
        s, b, _ = http("/public/api/v1/docs/" + ref)
        ok(f"API lesen {ref}: 404 wie ein fehlendes", s == 404 and json.loads(b) == {"error": "not found"}, (s, b))
    for p in ("/public/doc/local/intern/kunden", "/public/doc/apps/erp/geheim",
              "/public/p/local/intern/kunden.md", "/public/p/apps/erp/geheim.md", "/public/produkt/erp",
              "/public/produkt/notizen"):
        s, b, _ = http(p)
        ok(f"{p}: 404, kein Titel", s == 404 and clean(b), (s, b[-300:]))
    s, b, _ = http("/public/api/v1/docs/szenarien/backup")
    d = json.loads(b)
    ok("öffentlich antwortet das Original, ohne Hinweis auf die Notiz", "Originaltext" in d["markdown"]
       and not d["shadowed_by"] and not d["other_versions"], d)
    s, b, _ = http("/public/api/v1/status")
    st = json.loads(b)
    ok("Status zählt nur Öffentliches und nennt weder Apps noch Notizen",
       st["documents"] == 2 and set(st["sources"]) <= {"oaap-docs"}, st)
    s, b, _ = http("/public/api/v1/search?q=Backup")
    ok("Link des Treffers führt auf den öffentlichen Pfad",
       json.loads(b)["hits"][0]["link"].startswith("https://hilfe.example.test/public/doc/oaap-docs/"), b)

    print("\n=== MCP ohne Anmeldung ===")
    for label, out in {
        "help_search": tool("help_search", {"query": "Backup Netz", "limit": 20}),
        "help_topics": tool("help_topics"), "help_products": tool("help_products"),
        "resources/list": rpc("resources/list"),
        "help_read local": tool("help_read", {"id": "local:intern/kunden"}),
        "resources/read apps": rpc("resources/read", {"uri": "help://apps/x/geheim"}),
        "help_request_guide (Vorschlag)": tool("help_request_guide", {"topic": "Anleitung Kennwortregel"}),
    }.items():
        ok(f"{label}: kein Köder", clean(out), out)
    out = tool("help_request_guide", {"topic": "Originaltext zum Backup"})
    ok("... ein öffentliches Dokument nennt der Vorschlag weiter", "szenarien/backup" in out, out)

    print("\n=== angemeldet wie vorher ===")
    s, b, _ = http("/api/v1/products", roles="user,admin")
    ok("Apps und Notizen als Produkte", {"erp"} <= {p["product"] for p in json.loads(b)["products"]}, b)
    s, b, _ = http("/api/v1/docs/apps:erp/geheim", roles="admin")
    ok("admin liest den Text für Administratoren", s == 200)
    s, b, _ = http("/api/v1/docs/apps:erp/geheim", roles="user")
    ok("user nicht", s == 404)
    s, _, _ = http("/p/apps/erp/geheim.md", roles="user")
    s2, _, _ = http("/p/apps/erp/geheim.md", roles="admin")
    ok("/p/ verrät einem user nicht, dass es das gibt", (s, s2) == (404, 303), (s, s2))
    s, b, _ = http("/api/v1/docs/szenarien/backup", roles="server_admin")
    ok("die Notiz überdeckt weiter", s == 200 and "Notizköder" in b, b)
    s, b, _ = http("/api/v1/search?q=Backup", roles="server_admin")
    ok("Link des Treffers ohne /public", "/public/" not in b, b)
    s, b, _ = http("/admin", roles="admin")
    ok("Verwaltung sagt, was öffentlich erscheint", "an -- 2 Dokumente ohne Anmeldung aus: OAAP-Plattform-Doku" in b, b[-800:])

    print("\n=== Update von 0.10.0, Doku aus ===")
    os.remove(lib.public.index.path)
    s, b, _ = http("/public/api/v1/search?q=Backup")
    ok("fehlt der öffentliche Index: nichts statt alles", s == 200 and json.loads(b)["count"] == 0, b)
    lib.rebuild()
    ok("neu gebaut: wieder da", lib.public.index.count() == 2)
    env["HELP_OAAP_DOCS"] = "off"
    lib.refresh()
    s, b, _ = http("/public/api/v1/topics")
    ok("HELP_OAAP_DOCS=off: öffentlich leer", s == 200 and json.loads(b) == {}, b)
finally:
    web.shutdown()

print("\n" + ("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLGESCHLAGEN"))
sys.exit(1 if fails else 0)
