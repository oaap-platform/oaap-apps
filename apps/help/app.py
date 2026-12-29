"""help -- die Dokumentation eines Mandanten für Menschen und jede KI
(RFC-0078 Stufen 1 und 2, RFC-0094 Stufe 1: die Doku der installierten Apps
als Hilfsprodukte, mit Kacheln und Filtern; RFC-0118: angemeldet im Rahmen
der Plattform, öffentlich mit eigenem Aussehen).

Drei Türen auf denselben Kern (library.py):
  /mcp              MCP (Streamable HTTP, JSON): help_search, help_read,
                    help_topics, Resources help://quelle/id, Prompts guide/cli
  /api/v1/...       dieselben Antworten als JSON
  /                 Such- und Leseseite
Zwei Pfade (O3): ohne Präfix angemeldet, mit Zielgruppenfilter nach den
Rollen der Person; unter /public/ dieselben Türen ohne Anmeldung -- nur mit
HELP_PUBLIC=on, und nur mit Quellen, die öffentlich gestellt sind (RFC-0156).
Seit 0.14.0 tragen die öffentlichen Seiten Logo und Akzentfarbe des Betriebs
und sind für Suchmaschinen gesperrt, bis die Verwaltung sie freigibt.
Dazu /admin (Route nur für admin): Quellenliste, Fußzeile, Aussehen, Abruf „jetzt
holen“, eigene Notizen ablegen (Quelle `local`). Und /oaap/setup (RFC-0104 §3.1, Route nur
für admin): die Einrichtungstür für den Aufbau aus einem Profil, geprüft nur
mit OAAP_SETUP_KEY (setup_door.py).

Keine eigene KI (D2). Kein Zustand eines Knotens (D1). Nach außen nur über
zugeordnete Destinationen (RFC-0068). Nur Standardbibliothek.
"""
import html
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

import admin_look
import admin_sources
import appearance
import appframe as af
import finding
import guide_requests
import maint_door
import multipart
import mcp_door
import render
import setup_door
import source_list
import sources as src
import write_door
import written
import index as ix
import apps_source
from library import APPS_SOURCE, ARCHIVE_SOURCE, LOCAL_SOURCE, Library

APP_ID = "help"
VERSION = "0.17.1"
PORT = int(os.environ.get("PORT", "8000"))
DATA_DIR = os.environ.get("HELP_DATA_DIR", "/data")
LIB = None

# Kit und Rahmen der Plattform (RFC-0118) kommen vom eigenen Ursprung.
CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'self'")
# Nur eine Leseseite mit einem Video darf YouTube einbetten, und nur dessen Adresse ohne Cookies (RFC-0156 §6.1).
VIDEO_CSP = CSP + "; frame-src https://www.youtube-nocookie.com"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "video.js"), encoding="utf-8") as _f:
    VIDEO_JS = _f.read()
VIDEO_STYLE = """
.video{margin:16px 0;max-width:48rem}.video button,.video iframe{display:flex;width:100%;aspect-ratio:16/9;border:0;border-radius:8px;background:#1f2a36}
.video button{flex-direction:column;gap:12px;align-items:center;justify-content:center;padding:16px;color:#fff;font:inherit;font-weight:600;white-space:normal;cursor:pointer}
.video button:hover{background:#2b3a4a}.video .play{font-size:2.6rem;line-height:1}.video figcaption{font-size:.86em;margin-top:6px}
"""

# Der öffentliche Pfad (/public/, zentrale Instanz) behält sein eigenes Aussehen
# (RFC-0118: öffentliche Seiten ohne Rahmen); angemeldet trägt die Hilfe den Rahmen.
STYLE = """
:root{--bg:#fbfbfa;--fg:#1d1d1b;--mute:#6b6b66;--line:#e2e1dc;--card:#fff;--acc:#2b5f8a;--code:#f2f1ec;--warn:#8a5a00;--onacc:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--fg:#e8e7e2;--mute:#9a9992;--line:#33322f;--card:#1f1f1d;--acc:#7fb0dc;--code:#262624;--warn:#e0b050;--onacc:#161615}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
header{border-bottom:1px solid var(--line);background:var(--card)}
.wrap{max-width:860px;margin:0 auto;padding:0 16px}
header .wrap{display:flex;gap:16px;align-items:center;min-height:56px;flex-wrap:wrap}
header a.brand{font-weight:650;color:var(--fg);text-decoration:none}
header form{flex:1;display:flex;gap:8px;min-width:220px}
input[type=search],input[type=text],textarea{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);font:inherit}
button{padding:8px 14px;border:1px solid var(--acc);background:var(--acc);color:var(--onacc);border-radius:6px;font:inherit;cursor:pointer}
button.ghost{background:transparent;color:var(--acc)}
a{color:var(--acc)}main{padding:24px 0 48px}
.hit{padding:14px 0;border-bottom:1px solid var(--line)}.hit h3{margin:0 0 4px;font-size:1.05em}
.meta{color:var(--mute);font-size:.86em}.snip{margin:6px 0 0}
.badge{display:inline-block;padding:0 6px;border:1px solid var(--line);border-radius:10px;font-size:.8em;color:var(--mute)}
.warn{color:var(--warn)}.err{color:#b3261e}
pre{background:var(--code);padding:12px;border-radius:6px;overflow-x:auto;font-size:.9em}
code{background:var(--code);padding:1px 4px;border-radius:4px;font-size:.92em}pre code{padding:0;background:none}
table{border-collapse:collapse;display:block;overflow-x:auto;font-size:.92em}td,th{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
blockquote{margin:0;padding:4px 14px;border-left:3px solid var(--line);color:var(--mute)}
.box{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:12px 16px;margin:0 0 20px}
.toc{columns:2;font-size:.9em}@media(max-width:640px){.toc{columns:1}}
ul.plain{list-style:none;padding:0}ul.plain li{padding:3px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;margin:16px 0 24px}
.tile{display:block;border:1px solid var(--line);border-radius:10px;background:var(--card);padding:14px 16px;color:var(--fg);text-decoration:none;border-top:4px solid var(--tc,var(--acc))}
.tile:hover{border-color:var(--tc,var(--acc))}.tile b{display:block;font-size:1.05em;margin-bottom:4px}
.tile .meta{display:block}.chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 14px}
.chip{display:inline-block;padding:2px 10px;border:1px solid var(--line);border-radius:14px;font-size:.86em;color:var(--fg);text-decoration:none}
.chip.on{background:var(--acc);border-color:var(--acc);color:var(--onacc)}
header a.brand{display:flex;gap:10px;align-items:center}header a.brand img{height:36px;width:auto;max-width:160px;object-fit:contain}
.doc img{max-width:100%;height:auto}.hfoot{border-top:1px solid var(--line);margin-top:32px;padding-top:12px;display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.9em}
""" + VIDEO_STYLE
ADMIN_TABS = [("/admin", "Quellen"), ("/admin?reiter=aussehen", "Aussehen"), ("/admin?reiter=suche", "Suchmaschinen"),
              ("/admin?reiter=anfragen", "Anfragen"), ("/admin?reiter=notizen", "Eigene Notizen")]


def admin_tab(path):
    """Der Reiter, auf dem das Formular mit diesem Ziel steht; dorthin geht es danach zurück."""
    for start, tab in (("/admin/aussehen", "aussehen"), ("/admin/webseite", "aussehen"), ("/admin/fusszeile", "aussehen"),
                       ("/admin/suche", "suche"), ("/admin/local", "notizen")):
        if path.startswith(start):
            return "/admin?reiter=" + tab
    return "/admin"


# Was der Hilfe im Rahmen eigen ist -- Farben nur aus dem Kit (var(--oaap-…)).
FRAME_STYLE = """
.hsearch{display:flex;gap:8px;margin:0 0 18px}.hsearch input{flex:1;min-width:0}
.hit{padding:14px 0;border-bottom:1px solid var(--oaap-color-border)}.hit h3{margin:0 0 4px;font-size:1.05em}
.meta{color:var(--oaap-color-text-muted);font-size:.86em}.snip{margin:6px 0 0}
.badge{display:inline-block;padding:1px 8px;border-radius:10px;font-size:.78em;font-weight:600;background:var(--oaap-badge-neutral-bg);color:var(--oaap-badge-neutral);text-decoration:none}
.badge.warn{background:var(--oaap-badge-test-bg);color:var(--oaap-badge-test)}
.warn{color:var(--oaap-color-warning)}.err{color:var(--oaap-color-danger)}
.doc{max-width:52rem;line-height:1.6}
.doc pre{background:var(--oaap-color-bg);border:1px solid var(--oaap-color-border);padding:12px;border-radius:var(--oaap-radius);overflow-x:auto;font-size:.9em}
.doc code{background:var(--oaap-color-bg);padding:1px 4px;border-radius:4px;font-size:.92em}.doc pre code{padding:0;background:none}
.doc table{border-collapse:collapse;display:block;overflow-x:auto;font-size:.92em}
.doc td,.doc th{border:1px solid var(--oaap-color-border);padding:4px 8px;text-align:left;vertical-align:top}
.doc blockquote{margin:0;padding:4px 14px;border-left:3px solid var(--oaap-color-border);color:var(--oaap-color-text-muted)}
.toc{columns:2;font-size:.9em}@media(max-width:640px){.toc{columns:1}}
ul.plain{list-style:none;padding:0}ul.plain li{padding:3px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:14px;margin:16px 0 24px}
.tile{display:block;border:1px solid var(--oaap-color-border);border-radius:var(--oaap-radius);background:var(--oaap-color-surface);padding:14px 16px;color:var(--oaap-color-text);text-decoration:none;border-top:4px solid var(--tc,var(--oaap-color-primary))}
.tile:hover{border-color:var(--tc,var(--oaap-color-primary));text-decoration:none}.tile b{display:block;font-size:1.05em;margin-bottom:4px}
.tile .meta{display:block}.chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 14px;align-items:center}
.chip{display:inline-block;padding:2px 10px;border:1px solid var(--oaap-color-border);border-radius:14px;font-size:.86em;color:var(--oaap-color-text);text-decoration:none}
.chip.on{background:var(--oaap-color-primary);border-color:var(--oaap-color-primary);color:var(--oaap-color-primary-text)}
.box{border:1px solid var(--oaap-color-border);background:var(--oaap-color-surface);border-radius:var(--oaap-radius);padding:12px 16px;margin:0 0 20px}
.doc img{max-width:100%;height:auto}.hfoot{border-top:1px solid var(--oaap-color-border);margin-top:32px;padding-top:12px;display:flex;flex-wrap:wrap;gap:6px 18px;font-size:.9em}
""" + VIDEO_STYLE + """
.pair{display:grid;grid-template-columns:1fr 2fr;gap:8px;margin:0 0 8px}@media(max-width:640px){.pair{grid-template-columns:1fr}}
.oaap-form label.tick{display:flex;gap:8px;align-items:center;font-weight:400}.oaap-form label.tick input{width:auto}
"""
LAYOUTS = ("kacheln", "nüchtern")


def esc(s):
    return html.escape(str(s or ""), quote=True)


APP_NAME = "Hilfe"       # app.name im Manifest; HELP_TITLE ändert ihn je Mandant (RFC-0118 §3.4)


def site_title():
    return (os.environ.get("HELP_TITLE") or APP_NAME).strip()[:60] or APP_NAME


def page(title, body, q="", base="", look=None, canonical=""):
    """Eine öffentliche Seite. Ohne `canonical` soll keine Suchmaschine sie aufnehmen (D10)."""
    t, look = site_title(), look or appearance.EMPTY
    found = (f'<link rel="canonical" href="{esc(canonical)}">' if canonical else '<meta name="robots" content="noindex">')
    found += "".join(f'<meta name="{n}" content="{esc(look[k])}">' for k, n in finding.METAS if look[k])
    logo = f'<img src="{base}/logo" alt="">' if look["logo"] else ""
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
{found}<title>{esc(title)} · {esc(t)}</title><style>{STYLE}{appearance.css(look['accent'])}</style></head><body>
<header><div class="wrap"><a class="brand" href="{base}/">{logo}{esc(t)}</a>
<form action="{base}/" method="get" role="search"><input type="search" name="q" value="{esc(q)}" placeholder="Wie richte ich …?" aria-label="Suchen"><button>Suchen</button></form>
</div></header><main><div class="wrap">{body}</div></main></body></html>"""


def doc_href(source, doc_id, anchor="", base=""):
    return f"{base}/doc/{quote(source)}/{quote(doc_id)}" + (f"#{quote(anchor)}" if anchor else "")


def stamp(m):
    bits = []
    if m.get("checked_against"):
        bits.append(f"geprüft gegen {esc(m['checked_against'])}"
                    + (f" am {esc(m['checked_on'])}" if m.get("checked_on") else ""))
    if m.get("applies_from"):
        bits.append(f"gilt ab {esc(m['applies_from'])}")
    if m.get("applies_until"):
        bits.append(f"bis {esc(m['applies_until'])}")
    return " · ".join(bits)


class Handler(BaseHTTPRequestHandler):
    server_version = f"oaap-help/{VERSION}"
    BODY_LIMIT = 2 * 1024 * 1024 + 4096

    @property
    def lib(self):
        """Der Kern -- auf dem öffentlichen Pfad der mit dem öffentlichen Index."""
        lib = getattr(self.server, "lib", None) or LIB
        return lib.public if getattr(self, "public", False) else lib

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s\n" % (self.command, self.path.split("?")[0]))

    # --- Antworten
    def send(self, code, body, ctype="text/html; charset=utf-8", headers=None, csp=CSP):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", csp)
        if getattr(self, "public", False) and not self.canonical:
            self.send_header("X-Robots-Tag", "noindex")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, code, doc):
        self.send(code, json.dumps(doc, ensure_ascii=False), "application/json; charset=utf-8")

    def roles(self):
        return {r.strip() for r in self.headers.get("X-OAAP-Roles", "").split(",") if r.strip()}

    # --- zwei Pfade, ein Paket (RFC-0078 O3, Jörg 11.11.)
    # `/…` ist angemeldet: die Plattform setzt X-OAAP-Roles, und der
    # Zielgruppenfilter gilt, wo die Quelle ihn hat. `/public/…` fragt den
    # öffentlichen Index als Person ohne Rollen -- aber nur, wenn HELP_PUBLIC=on gesetzt ist; sonst
    # antwortet er 404, als gäbe es ihn nicht. Auf dem öffentlichen Pfad
    # entfernt das Gateway gefälschte Identitäts-Kopfzeilen; gelesen werden
    # sie dort ohnehin nicht.
    def route(self, path):
        self.public, self.base, self.canonical = False, "", ""
        if path in ("/robots.txt", "/llms.txt"):       # feste Adressen, sie gelten dem öffentlichen Pfad
            path = "/public" + path
        if path == "/public" or path.startswith("/public/"):
            if (self.lib.env.get("HELP_PUBLIC") or "").strip().lower() != "on":
                return None
            self.public, self.base = True, "/public"
            path = path[len("/public"):] or "/"
            if path.startswith("/admin"):
                return None
        return path

    def view_roles(self):
        return ix.NOBODY if self.public else self.roles()

    def is_admin(self):
        """Wer den Weg zur Abhilfe lesen soll (L9) -- nie auf /public/."""
        return not self.public and bool({"admin", "tenant_admin"} & self.roles())

    def href(self, source, doc_id, anchor=""):
        return doc_href(source, doc_id, anchor, self.base)

    def page(self, title, body, q="", active="/", back=""):
        """Öffentlich das eigene Aussehen; angemeldet der Rahmen der Plattform
        mit der Suche oben und den Reitern Übersicht · Verwaltung (nur admin)."""
        body += self.footer()
        if self.public:
            return page(title, body, q, self.base, self.lib.look.get(), self.canonical)
        search = (f'<form class="hsearch" action="/" method="get" role="search">'
                  f'<input type="search" name="q" value="{esc(q)}" placeholder="Wie richte ich …?" '
                  f'aria-label="In der Hilfe suchen"><button class="primary">Suchen</button></form>')
        # In der Verwaltung stehen deren Reiter oben, sonst die der App: immer nur eine Leiste
        admin = "admin" in self.roles()
        tabs = [("/", "Übersicht")] + (ADMIN_TABS if admin and active.startswith("/admin") else [("/admin", "Verwaltung")] if admin else [])
        return af.page(title, back + search + body, app=site_title(), version=VERSION, product=APP_ID,
                       tabs=tabs, active=active, style=FRAME_STYLE)

    def findable(self, path):
        """Diese öffentliche Antwort darf in Suchmaschinen stehen, unter dieser Adresse --
        wenn die Verwaltung das freigegeben hat (RFC-0156 §7)."""
        if self.public and self.lib.searchable:
            self.canonical = self.lib.public_base + "/public" + path

    def sitemap(self):
        """Nur öffentliche Dokumente: derselbe Index wie der ganze öffentliche Pfad."""
        base = self.lib.public_base + "/public"
        urls = [base + "/"] + [base + "/produkt/" + quote(p) for p in self.product_titles()]
        for items in self.lib.topics(roles=self.view_roles(), links=True).values():
            urls += [d["link"] for d in items]
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                + "".join(f"<url><loc>{esc(u)}</loc></url>" for u in urls[:50000]) + "</urlset>")

    def by_product(self):
        """[(Thema, [(Titel, Adresse)])] aller öffentlichen Dokumente, für llms.txt."""
        out = []
        for pid, prod in self.product_titles().items():
            docs = self.lib.topics(roles=self.view_roles(), product=pid, links=True)
            out.append((prod.get("title") or pid, sorted((d["title"], d["link"]) for items in docs.values() for d in items)))
        return out

    def footer(self):
        """Die Links des Administrators, auf jeder Seite (RFC-0156 §7)."""
        links = self.lib.footer(roles=self.view_roles())
        return ('<nav class="hfoot" aria-label="Fußzeile">' + "".join(
            f'<a href="{esc(a)}"' + (' rel="noopener noreferrer"' if out else "") + f">{esc(t)}</a>"
            for t, a, out in links) + "</nav>") if links else ""

    def same_origin(self):
        origin = self.headers.get("Origin", "")
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
        return bool(origin) and urlparse(origin).netloc == host

    def read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > self.BODY_LIMIT:
            self.close_connection = True
            return None
        return self.rfile.read(n) if n else b""

    # --- Routen
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/healthz":
            return self.json(200, {"ok": True, "version": VERSION,
                                   "documents": self.lib.index.count()})
        if u.path == "/maint" or u.path.startswith("/maint/"):
            return self.maint_get(u.path, q)
        if u.path == setup_door_path():
            return self.setup_call(q=q)
        if is_write_door(u.path):
            return write_door.answer(self, "GET", u.path, u.query)
        p = self.route(u.path)
        if p is None:
            return self.send(404, self.page("Nicht gefunden", "<p>Diese Seite gibt es nicht.</p>"))
        one = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
        if p == "/mcp":
            return self.send(405, "", "text/plain", {"Allow": "POST"})
        if p == "/api/v1/search":
            tags = [t for t in one("tags").split(",") if t] or None
            hits = self.lib.search(one("q"), limit=one("limit", "8"), source=one("source") or None,
                                   tags=tags, version=one("version") or None, roles=self.view_roles(),
                                   product=one("product") or None, kind=one("kind") or None)
            return self.json(200, {"count": len(hits), "hits": hits})
        if p == "/api/v1/products":
            return self.json(200, {"products": self.lib.products(roles=self.view_roles())})
        if p.startswith("/api/v1/docs/"):
            doc = self.lib.read(unquote(p[len("/api/v1/docs/"):]), section=one("section") or None,
                                roles=self.view_roles(), version=one("version") or None)
            if doc:
                doc["media"] = self.lib.media_of(doc)
                doc["findable"] = self.public and self.lib.searchable
            return self.json(200, doc) if doc else self.json(404, {"error": "not found"})
        if p == "/api/v1/topics":
            return self.json(200, self.lib.topics(prefix=one("prefix"), roles=self.view_roles(),
                                                  product=one("product") or None, links=True))
        if p.startswith("/api/v1/media/"):
            return self.image(unquote(p[len("/api/v1/media/"):]))
        if p == "/api/v1/status":
            return self.json(200, self.status())
        if p == "/admin" or p == "/admin/":
            return self.admin_page(one("m"), one("reiter"))
        if p.startswith("/admin/"):
            return self.admin_sub(unquote(p), one("m"))
        if p == "/logo":
            logo = self.lib.look.logo()
            self.findable(p)
            return self.send(200, logo[1], logo[0]) if logo else self.send(404, "", "text/plain")
        if p in ("/robots.txt", "/llms.txt") and self.public:
            look, base = self.lib.look.get(), self.lib.public_base + "/public"
            if p == "/robots.txt":
                return self.send(200, finding.robots_txt(look["ai"], base + "/sitemap.xml" if self.lib.searchable else ""),
                                 "text/plain; charset=utf-8")
            if self.lib.searchable and look["ai"] != "no":
                return self.send(200, finding.llms_txt(site_title(), base, self.by_product()), "text/plain; charset=utf-8")
            return self.send(404, "", "text/plain")
        if p == "/sitemap.xml" and self.public and self.lib.searchable:
            return self.send(200, self.sitemap(), "application/xml; charset=utf-8")
        if p == "/video.js":
            return self.send(200, VIDEO_JS, "text/javascript; charset=utf-8")
        if p.startswith("/media/"):
            return self.image(unquote(p[len("/media/"):]))
        if p.startswith("/doc/"):
            return self.doc_page(unquote(p[len("/doc/"):]))
        if p.startswith("/p/"):
            # relativer Link zwischen Dokumenten: Pfad → id → Leseseite
            source, _, path = unquote(p[3:]).partition("/")
            doc_id = self.lib.index.id_by_path(source, path) if path else None
            if not doc_id and source:
                # RFC-0118 P4 / RFC-0094 §9: /p/<product> is where an app's
                # "Hilfe" lands -- the product's page, also for a document
                # this help does not have (any more)
                prods = {x.get("product") for x in self.lib.products(roles=self.view_roles())}
                if source in prods:
                    return self.send(303, "", headers={"Location": self.base + "/produkt/" + quote(source)})
                if not path:
                    # no product of that name (yet): search for it instead of a dead end
                    return self.send(303, "", headers={"Location": self.base + "/?q=" + quote(source)})
            if not doc_id or not self.lib.read(f"{source}:{doc_id}", roles=self.view_roles()):
                # Fehlt oder nicht sichtbar: dieselbe Antwort (0.11.0; vorher verriet 303, dass es das gibt)
                return self.send(404, self.page("Nicht gefunden", "<p>Dieses Dokument gibt es hier nicht.</p>"))
            return self.send(303, "", headers={"Location": self.href(source, doc_id)})
        if p.startswith("/produkt/"):
            return self.product_page(unquote(p[len("/produkt/"):]).strip("/"))
        if p == "/":
            return self.home(one("q"), one("product"), one("kind"))
        return self.send(404, self.page("Nicht gefunden", "<p>Diese Seite gibt es nicht.</p>"))

    def do_PUT(self):
        u = urlparse(self.path)
        if is_write_door(u.path):
            return write_door.answer(self, self.command, u.path, u.query)
        self.json(405, {"error": "method not allowed"})
        return write_door.discard(self)

    do_DELETE = do_PUT

    def do_POST(self):
        u = urlparse(self.path)
        if is_write_door(u.path):
            return write_door.answer(self, "POST", u.path, u.query)
        if u.path == "/admin/aussehen":
            self.route(u.path)
            return self.look_upload()
        if u.path == "/admin/paket":
            self.route(u.path)          # setzt Pfad und Ansicht für die Antwortseite
            return self.package_upload()
        body = self.read_body()
        if body is None:
            return self.json(413, {"error": "Rumpf zu groß"})
        raw = urlparse(self.path).path
        if raw == "/maint" or raw.startswith("/maint/"):
            return self.maint_post(raw, body)
        if raw == setup_door_path():
            return self.setup_call(body=body)
        p = self.route(raw)
        if p is None:
            return self.send(404, "")
        if p == "/mcp":
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self.json(415, {"error": "MCP spricht JSON."})
            try:
                msg = json.loads(body or b"{}")
            except ValueError:
                return self.json(400, {"jsonrpc": "2.0", "id": None,
                                       "error": {"code": -32700, "message": "Parse error"}})
            out = mcp_door.answer(self.lib, self.view_roles(), VERSION, msg)
            if out is None:
                return self.send(202, "", "text/plain")
            return self.json(200, out)
        if p.startswith("/admin/"):
            # Die Route /admin verlangt `admin` am Gateway; hier dieselbe Prüfung
            # noch einmal, und ein Formular nur von dieser Seite.
            if "admin" not in self.roles():
                return self.send(403, self.page("Nur für Administratoren",
                                                "<p>Diese Verwaltung ist nur für Administratoren.</p>", active="/admin"))
            if not self.same_origin():
                return self.send(403, self.page("Abgelehnt", "<p>Dieses Formular kam nicht von dieser Seite.</p>"))
            f = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}
            to = home = admin_tab(p)
            try:
                if p == "/admin/fetch":
                    sid = f.get("id") or None
                    st = self.lib.refresh(sid)
                    got = [st.get(ARCHIVE_SOURCE) or {}] if sid in (None, ARCHIVE_SOURCE) else []
                    got += [e for k, e in (st.get("git") or {}).items() if sid in (None, k)]
                    m = "geholt" if all(e.get("ok") for e in got) else "fehler"
                elif p.startswith("/admin/paket/") or p == "/admin/stand":
                    m, to = self.admin_written_post(p, f)
                    if m is None:
                        return None
                elif p == "/admin/suche":
                    if f.get("ai") not in dict(finding.AI):
                        raise src.Refused("KI-Assistenten: ja, nur für Antworten oder nein.")
                    self.lib.look.save(search=f.get("search") == "on", ai=f["ai"],
                                       **{k: finding.clean_verify(f.get(k)) for k, _n in finding.METAS})
                    m = "Gespeichert, wer die Seiten finden darf"
                elif p.startswith("/admin/webseite"):
                    m, to = self.admin_site_post(p, f)
                    if m is None:
                        return None
                elif p.startswith("/admin/quelle") or p == "/admin/fusszeile":
                    m, to = self.admin_source_post(p, f)
                    if m is None:
                        return None
                elif p == "/admin/local":
                    name = src.save_local(self.lib.data_dir, f.get("name"), f.get("text", ""))
                    self.lib.rebuild_local()
                    m = "gespeichert:" + name
                elif p == "/admin/local/delete":
                    src.delete_local(self.lib.data_dir, f.get("name"))
                    self.lib.rebuild_local()
                    m = "entfernt"
                else:
                    return self.send(404, "")
            except written.Conflict:
                return self.send(409, self.page("Inzwischen geändert", "<p class=err>Seit dieser Vorschau hat jemand diese "
                                                "Quelle geändert. Übernommen wurde nichts; bitte noch einmal prüfen.</p>"
                                                f"<p><a href='{home}'>Zurück</a></p>", active=home))
            except src.Refused as e:
                return self.send(400, self.page("Nicht möglich", f"<p class=err>{esc(e)}</p><p><a href='{home}'>Zurück</a></p>",
                                                active=home))
            return self.send(303, "", headers={"Location": to + ("&" if "?" in to else "?") + "m=" + quote(m)})
        return self.send(404, "")

    # --- die Einrichtungstür (RFC-0104 §3.1): nur OAAP_SETUP_KEY, nie Identität
    def setup_call(self, q=None, body=None):
        if not setup_door.authorized(self.headers, self.lib.env):
            return self.json(403, {"v": 1, "error": "Nur mit dem Einrichtungsschlüssel der Instanz."})
        actor = setup_door.actor_of(self.headers)
        if body is None:
            one = lambda k: (q.get(k) or [""])[0]  # noqa: E731
            code, doc = setup_door.get(self.lib, one("kind"), one("id"))
            return self.json(code, doc)
        try:
            code, doc = setup_door.post(self.lib, body, actor)
        except setup_door.Malformed as e:
            return self.json(400, {"v": 1, "error": str(e)})
        print("setup actor=%s %s" % (actor, json.dumps(
            [[r["kind"], r["id"], r["result"]] for r in doc["results"]], ensure_ascii=False)), flush=True)
        return self.json(code, doc)

    # --- die Bearbeitungstür (RFC-0078 §15.3): Schlüssel, nie die Plattform-Anmeldung
    def maint_ok(self):
        if maint_door.authorized(self.headers, self.lib.env):
            return True
        self.json(401, {"error": "Schlüssel fehlt oder stimmt nicht (Authorization: Bearer …)."})
        return False

    def maint_get(self, path, q):
        if not self.maint_ok():
            return None
        one = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
        rq = self.lib.requests
        try:
            if path == "/maint/api/v1/requests":
                return self.json(200, maint_door.call(self.lib, "requests_list",
                                                      {"status": one("status", "open"), "limit": one("limit", "50")}))
            if path.startswith("/maint/api/v1/requests/"):
                r = rq.read(unquote(path[len("/maint/api/v1/requests/"):]))
                return self.json(200, r) if r else self.json(404, {"error": "not found"})
            if path == "/maint/api/v1/gaps":
                return self.json(200, {"gaps": rq.gaps(one("days", "30"), one("limit", "50"))})
        except guide_requests.Refused as e:
            return self.json(400, {"error": str(e)})
        if path == "/maint/mcp":
            return self.send(405, "", "text/plain", {"Allow": "POST"})
        return self.json(404, {"error": "not found"})

    def maint_post(self, path, body):
        if not self.maint_ok():
            return None
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.json(415, {"error": "JSON erwartet."})
        try:
            msg = json.loads(body or b"{}")
        except ValueError:
            return self.json(400, {"error": "kein JSON"})
        if path == "/maint/mcp":
            out = maint_door.answer(self.lib, VERSION, msg)
            return self.send(202, "", "text/plain") if out is None else self.json(200, out)
        if path.startswith("/maint/api/v1/requests/") and path.endswith("/close") and isinstance(msg, dict):
            rid = unquote(path[len("/maint/api/v1/requests/"):-len("/close")])
            try:
                return self.json(200, maint_door.call(self.lib, "request_close", dict(msg, id=rid)))
            except guide_requests.Refused as e:
                return self.json(400, {"error": str(e)})
        return self.json(404, {"error": "not found"})

    # --- Inhalte
    def status(self):
        st = self.lib.state()
        entries = self.lib.list.all()
        sources = {k: st.get(k) for k in (ARCHIVE_SOURCE, APPS_SOURCE, LOCAL_SOURCE) if st.get(k)}
        sources.update({k: v for k, v in (st.get("git") or {}).items()})
        if self.public:
            # Öffentlich: nur die öffentlichen Quellen, und von ihnen nur der Stand --
            # kein Fehlertext, kein Ordner, nicht dass es andere gibt.
            pub = {e["id"] for e in entries if e["enabled"] and e["reach"] == "public"}
            sources = {k: {f: v[f] for f in ("at", "ok", "files") if f in v}
                       for k, v in sources.items() if k in pub}
            if ARCHIVE_SOURCE not in pub:
                st = {}
        return {"version": VERSION, "documents": self.lib.index.count(),
                "fts5": self.lib.index.fts5(), "destination": bool(src.destination_url(self.lib.env)),
                "public_path": (self.lib.env.get("HELP_PUBLIC") or "").strip().lower() == "on",
                "answering": st.get("answering", ""),
                "requests": {"enabled": self.lib.requests.enabled,
                             "maintainer_key": bool((self.lib.env.get("HELP_MAINT_KEY_SHA256") or "").strip())},
                "oaap_docs": self.lib.oaap_docs,
                "notice": self.lib.platform_notice(admin=not self.public),
                "sources": sources,
                "last_good": st.get("last_good")}

    def product_titles(self):
        return {p["product"]: p for p in self.lib.products(roles=self.view_roles())}

    def chips(self, q, product, kind, counts_p, counts_k, titles):
        """Filter als Links (RFC-0094 §5): Produkt und Typ, mit Zahlen,
        nur Werte, die es in den Treffern gibt."""
        def link(**kw):
            args = {"q": q, "product": product, "kind": kind}
            args.update(kw)
            return self.base + "/?" + "&".join(f"{k}={quote(v)}" for k, v in args.items() if v)
        out = []
        if counts_p:
            out.append("<div class=chips><span class=meta>Produkt:</span>"
                       + (f"<a class=chip href=\"{esc(link(product=''))}\">alle</a>" if product else "")
                       + "".join(f"<a class=\"chip{' on' if v == product else ''}\" href=\"{esc(link(product=v))}\">"
                                 f"{esc((titles.get(v) or {}).get('title') or v)} ({n})</a>"
                                 for v, n in sorted(counts_p.items(), key=lambda x: -x[1]))
                       + "</div>")
        if counts_k:
            out.append("<div class=chips><span class=meta>Typ:</span>"
                       + (f"<a class=chip href=\"{esc(link(kind=''))}\">alle</a>" if kind else "")
                       + "".join(f"<a class=\"chip{' on' if v == kind else ''}\" href=\"{esc(link(kind=v))}\">"
                                 f"{esc(ix.KIND_WORDS.get(v, v))} ({n})</a>"
                                 for v, n in sorted(counts_k.items(), key=lambda x: -x[1]))
                       + "</div>")
        return "".join(out)

    def hit_row(self, h, titles):
        pt = (titles.get(h.get("product")) or {}).get("title") or h.get("product") or h["source"]
        kind = ix.KIND_WORDS.get(h.get("kind") or "", "")
        return (f"<div class=hit><h3><a href=\"{esc(self.href(h['source'], h['id'], h['anchor']))}\">{esc(h['title'])}"
                + (f" — {esc(h['section'])}" if h["section"] and h["section"] != h["title"] else "")
                + f"</a></h3><div class=meta><span class=badge>{esc(pt)}</span>"
                + (f" <span class=badge>{esc(kind)}</span>" if kind and h.get("kind") != "unspecified" else "")
                + (" <span class=\"badge warn\">Vorschau (Test)</span>" if h.get("channel") == "test" else "")
                + (f" · Version {esc(h['app_version'])}" if h.get("app_version") else "")
                + (f" · {stamp(h)}" if stamp(h) else "") + "</div>"
                + f"<p class=snip>{render.inline(h['snippet'])}</p>"
                # L20 (0.6.0): weitere passende Abschnitte desselben Dokuments, als Links
                + ("<p class=meta>Auch: " + " · ".join(
                    f"<a href=\"{esc(self.href(h['source'], h['id'], m['anchor']))}\">{esc(m['section'] or h['title'])}</a>"
                    for m in h["more"]) + "</p>" if h.get("more") else "")
                + "</div>")

    def home(self, q, product="", kind=""):
        titles = self.product_titles()
        if q.strip():
            roles = self.view_roles()
            # Erst ungefiltert für die Zahlen der Filter, dann gefiltert für die Liste.
            pool = self.lib.search(q, limit=20, roles=roles)
            counts_p, counts_k = {}, {}
            for h in pool:
                if not kind or h.get("kind") == kind:
                    counts_p[h.get("product") or ""] = counts_p.get(h.get("product") or "", 0) + 1
                if not product or h.get("product") == product:
                    counts_k[h.get("kind") or ""] = counts_k.get(h.get("kind") or "", 0) + 1
            counts_p.pop("", None)
            counts_k.pop("", None)
            hits = (self.lib.search(q, limit=20, roles=roles, product=product or None,
                                    kind=kind or None) if (product or kind) else pool)
            body = self.chips(q, product, kind, counts_p, counts_k, titles)
            note = self.lib.platform_notice(admin=self.is_admin())
            if not hits:
                body += (f"<h1>Keine Treffer</h1><p>Für „{esc(q)}“ gibt es nichts. Andere oder weniger Wörter versuchen.</p>"
                         + (f"<div class=box><p class=warn>{esc(note)}</p></div>" if note else ""))
            else:
                more = (" – die besten; mit Produkt, Typ oder mehr Wörtern eingrenzen"
                        if len(hits) >= ix.MAX_LIMIT else "")
                body += (f"<p class=meta>{len(hits)} Treffer für „{esc(q)}“{more}</p>"
                         + "".join(self.hit_row(h, titles) for h in hits))
            return self.send(200, self.page(q, body, q))
        self.findable("/")
        st = self.status()
        layout = (self.lib.env.get("HELP_LAYOUT") or "kacheln").strip().lower()
        products = list(titles.values())
        intro = (("Anleitungen und Referenz zur Plattform." if set(p["source"] for p in products) <= {ARCHIVE_SOURCE}
                  else "Anleitungen und Referenz.") + " Oben suchen oder ein Thema wählen."
                 if self.public else
                 "Anleitungen, Funktionsbeschreibungen und FAQ zu den Apps dieses Mandanten. "
                 "Oben suchen oder ein Thema wählen. "
                 "Im Chat beantwortet ein Assistent Fragen aus derselben Hilfe.")
        parts = [f"<h1>{esc(site_title())}</h1><p>{intro}</p>"]
        note = self.lib.platform_notice(admin=self.is_admin())
        if note:
            parts.append(f"<div class=box><p class=warn>{esc(note)}</p></div>")
        if products and layout != "nüchtern":
            tiles = []
            for pr in products:
                color = pr.get("color") or ""
                style = f" style=\"--tc:{esc(color)}\"" if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else ""
                kinds = ", ".join(f"{ix.KIND_WORDS.get(k, k)} {n}" for k, n in list(pr["kinds"].items())[:3]
                                  if k != "unspecified")
                tiles.append(
                    f"<a class=tile{style} href=\"{esc(self.base + '/produkt/' + quote(pr['product']))}\">"
                    f"<b>{esc(pr['title'])}</b>"
                    f"<span class=meta>{pr['documents']} Dokumente"
                    + (f" · Version {esc(pr['version'])}" if pr.get("version") else "")
                    + (" · Vorschau (Test)" if pr.get("channel") == "test" else "") + "</span>"
                    + (f"<span class=meta>{esc(kinds)}</span>" if kinds else "") + "</a>")
            parts.append("<div class=tiles>" + "".join(tiles) + "</div>")
        elif products:
            parts.append("<ul class=plain>" + "".join(
                f"<li><a href=\"{esc(self.base + '/produkt/' + quote(pr['product']))}\">{esc(pr['title'])}</a>"
                f" <span class=meta>{pr['documents']} Dokumente</span></li>" for pr in products) + "</ul>")
        if not products and not st["documents"]:
            parts.append("<div class=box><p class=warn>Noch keine Dokumente geladen.</p>"
                         + (f"<p class=meta>{esc((st['sources'].get(ARCHIVE_SOURCE) or {}).get('error'))}</p>" if st["sources"].get(ARCHIVE_SOURCE) else "")
                         + "</div>")
        good = st.get("last_good") or {}
        parts.append(f"<p class=meta>{st['documents']} Dokumente"
                     + (f" · Plattform-Doku vom {esc(good.get('at'))}" if good.get("at") and st.get("oaap_docs") else "")
                     + "</p>")
        return self.send(200, self.page("Übersicht", "".join(parts)))

    def product_page(self, pid):
        titles = self.product_titles()
        pr = titles.get(pid)
        if not pr:
            return self.send(404, self.page("Nicht gefunden", "<p>Dieses Thema gibt es hier nicht. "
                                            f"<a href=\"{self.base}/\">Zur Übersicht</a></p>"))
        self.findable("/produkt/" + quote(pid))
        tree = self.lib.topics(roles=self.view_roles(), product=pid)
        docs = [d for items in tree.values() for d in items]
        by_kind = {}
        for d in docs:
            by_kind.setdefault(d.get("kind") or "unspecified", []).append(d)
        src_of = {d["id"]: s for s, items in tree.items() for d in items}
        parts = [f"<h1>{esc(pr['title'])}</h1><p class=meta>{pr['documents']} Dokumente"
                 + (f" · Version {esc(pr['version'])}" if pr.get("version") else "")
                 + (f" · aus {esc(pr['app'])}" if pr.get("app") and pr.get("app") != "OAAP" else "")
                 + (" · <span class=warn>Vorschau aus einer Test-Instanz</span>" if pr.get("channel") == "test" else "")
                 + "</p>"]
        if pr.get("entry") and pr["entry"] in src_of:
            parts.append(f"<p><a href=\"{esc(self.href(src_of[pr['entry']], pr['entry']))}\">Einstieg lesen</a></p>")
        parts.append(f"<form action=\"{self.base}/\" method=get><input type=hidden name=product value=\"{esc(pid)}\">"
                     f"<p><input type=search name=q placeholder=\"In {esc(pr['title'])} suchen …\"></p></form>")
        for kind in [k for k in ix.KINDS if k in by_kind]:
            items = sorted(by_kind[kind], key=lambda d: d["title"].lower())
            gen = [d for d in items if "cli" in d.get("tags", [])]
            if len(gen) > 12:
                items = [d for d in items if d not in gen and d["id"] != "cli/generated"]
                items.append({"id": "cli/generated", "title": f"Erzeugte CLI-Referenz ({len(gen)} Seiten)"})
            li = "".join(f"<li><a href=\"{esc(self.href(src_of.get(d['id'], ARCHIVE_SOURCE), d['id']))}\">{esc(d['title'])}</a></li>"
                         for d in items)
            parts.append(f"<h2>{esc(ix.KIND_WORDS.get(kind, kind))}</h2><ul class=plain>{li}</ul>")
        back = "" if self.public else af.back("/", "Zur Übersicht")
        return self.send(200, self.page(pr["title"], "".join(parts), back=back))

    def doc_page(self, ref):
        source, _, doc_id = ref.partition("/")
        doc = self.lib.read(f"{source}:{doc_id}", roles=self.view_roles())
        if not doc:
            return self.send(404, self.page("Nicht gefunden", "<p>Dieses Dokument gibt es hier nicht.</p>"))
        if not doc["shadowed_by"]:          # eine überdeckte Fassung steht auch nicht in der Sitemap
            self.findable(f"/doc/{quote(doc['source'])}/{quote(doc['id'])}")

        def link_for(rel_path):
            return self.base + "/p/" + quote(source) + "/" + quote(rel_path)

        def image_for(rel_path):
            return (self.base + "/media/" + quote(source) + "/" + quote(rel_path)
                    if self.lib.index.has_image(source, rel_path) else None)

        titles = self.product_titles()
        pt = (titles.get(doc.get("product")) or {}).get("title") or doc.get("product") or doc["source"]
        info = [f"<a class=badge href=\"{esc(self.base + '/produkt/' + quote(doc.get('product') or ''))}\">{esc(pt)}</a>"
                + (f" <span class=badge>{esc(ix.KIND_WORDS.get(doc.get('kind'), ''))}</span>"
                   if doc.get("kind") and doc["kind"] != "unspecified" else "")
                + (f" Version {esc(doc['app_version'])}" if doc.get("app_version") else "")
                + (" <span class=\"badge warn\">Vorschau (Test)</span>" if doc.get("channel") == "test" else "")]
        if stamp(doc):
            info.append(stamp(doc))
        if doc["url"]:
            info.append(f"<a href=\"{esc(doc['url'])}\" rel=\"noopener noreferrer\" target=\"_blank\">Original öffnen</a>")
        if doc["shadowed_by"]:
            info.append(f"<span class=warn>überdeckt von <a href=\"{esc(self.href(doc['shadowed_by'], doc['id']))}\">{esc(doc['shadowed_by'])}</a></span>")
        elif doc["other_versions"]:
            info.append("weitere Fassungen: " + ", ".join(
                f"<a href=\"{esc(self.href(v.split(':', 1)[0], doc['id']))}\">{esc(v.split(':', 1)[0])}</a>"
                for v in doc["other_versions"]))
        toc = ""
        if len(doc["sections"]) > 2:
            toc = "<div class=box><div class=toc>" + "".join(
                f"<div><a href=\"#{esc(s['anchor'])}\">{esc(s['heading'])}</a></div>" for s in doc["sections"]) + "</div></div>"
        text = render.to_html(doc["markdown"], doc["path"], link_for, image_for)
        video = render.VIDEO_MARK in text
        body = (f"<div class=meta>{' · '.join(info)}</div>" + toc + "<div class=doc>" + text + "</div>"
                + (f'<script src="{esc(self.base)}/video.js" defer></script>' if video else ""))
        back = "" if self.public or not doc.get("product") else af.back(
            "/produkt/" + quote(doc["product"]), f"Zu {pt}")
        return self.send(200, self.page(doc["title"], body, back=back), csp=VIDEO_CSP if video else CSP)

    # --- Bilder (RFC-0156 §6)
    def image(self, ref):
        source, _, path = ref.partition("/")
        found = self.lib.index.image(source, path, self.view_roles()) if path else None
        if not found:
            return self.send(404, self.page("Nicht gefunden", "<p>Dieses Bild gibt es hier nicht.</p>"))
        self.findable("/media/" + quote(ref))
        # Direkt geöffnet darf ein SVG nichts ausführen und nichts nachladen.
        return self.send(200, found[1], found[0], {
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
            "Cross-Origin-Resource-Policy": "same-origin"})

    # --- Verwaltung
    def admin_page(self, msg, tab=""):
        if "admin" not in self.roles():
            return self.send(403, self.page("Nur für Administratoren",
                                            "<p>Diese Verwaltung ist nur für Administratoren.</p>"))
        here = "/admin?reiter=" + tab
        title = dict(ADMIN_TABS).get(here)
        if not title:
            here, title = "/admin", "Quellen"
        body = (af.pagehead(title, '<form method=post action="/admin/fetch"><button class="primary">Jetzt holen</button></form>'
                            if here == "/admin" else "")
                + (af.msg(f"Erledigt: {msg}") if msg else ""))
        if title == "Aussehen":
            body += admin_look.look_card(self.lib) + admin_sources.footer_card(self.lib) + admin_look.site_card(self.lib)
        elif title == "Suchmaschinen":
            body += admin_look.finding_card(self.lib)
        elif title == "Anfragen":
            rq = self.lib.requests
            body += af.card("Anfragen nach Anleitungen",
                            f"<p>{'An' if rq.enabled else 'Aus'} (<code>HELP_REQUESTS</code>) · offen: {rq.counts()['open']}"
                            f" · Bearbeitungstür <code>/maint/mcp</code>: "
                            f"{'Schlüssel gesetzt' if self.status()['requests']['maintainer_key'] else 'kein Schlüssel (HELP_MAINT_KEY_SHA256)'}</p>")
        elif title == "Eigene Notizen":
            files = "".join(
                f"<li><code>{esc(n)}</code> <form method=post action=\"/admin/local/delete\" style=\"display:inline\">"
                f"<input type=hidden name=name value=\"{esc(n)}\"><button class=danger>entfernen</button></form></li>"
                for n, _t in src.read_local(self.lib.data_dir)) or "<li class=meta>keine</li>"
            body += af.card("Notizen auf diesem Server", "<p>Eine Notiz mit derselben <code>id</code> wie ein Plattformtext überdeckt "
                            "ihn auf diesem Server; das Original bleibt lesbar.</p>"
                            f"<ul class=plain>{files}</ul>"
                            '<form method=post action="/admin/local" class="oaap-form" style="max-width:none">'
                            '<label>Dateiname<input type=text name=name placeholder="dateiname.md (a-z, 0-9, / _ . -)" required></label>'
                            '<label>Text (Markdown)<textarea name=text rows=12 placeholder="---&#10;id: szenarien/server-aufsetzen&#10;---&#10;# …"></textarea></label>'
                            '<p><button class="primary">Speichern</button></p></form>')
        else:
            body += admin_look.hint(self.lib) + admin_sources.overview(self.lib, self.status())
        return self.send(200, self.page(title, body, active=here))

    def admin_sub(self, path, msg=""):
        """/admin/quelle/neu, /admin/quelle/neu-geschrieben und /admin/quelle/<id>"""
        if "admin" not in self.roles():
            return self.admin_page("")
        sid = path[len("/admin/quelle/"):] if path.startswith("/admin/quelle/") else ""
        kind = {"neu": "git", "neu-geschrieben": "written"}.get(sid)
        entry = None if kind else self.lib.list.get(sid)
        if not kind and not entry:
            return self.send(404, self.page("Nicht gefunden", "<p>Diese Quelle gibt es nicht.</p>", active="/admin"))
        title, body = admin_sources.form(self.lib, entry, kind or "git")
        return self.send(200, self.page(title, (af.msg(f"Erledigt: {msg}") if msg else "") + body, active="/admin",
                                        back=af.back("/admin", "Zu den Quellen")))

    def admin_source_post(self, p, f):
        """(Meldung, Ziel) nach dem Speichern -- oder eine fertige Antwort, wenn
        die Änderung noch einmal bestätigt werden muss."""
        ask = lambda t, b: (None, self.send(200, self.page(t, b, active="/admin", back=af.back("/admin", "Zu den Quellen"))))  # noqa: E731
        lib, sid = self.lib, f.get("id", "").strip()
        if p == "/admin/fusszeile":
            lib.list.save_links(admin_sources.links_from(f, lib))
            return "Fußzeile gespeichert", admin_tab(p)
        if p == "/admin/quelle/entfernen":
            entry = lib.list.get(sid)
            if not entry or entry["kind"] not in source_list.OWN:
                raise src.Refused("Diese Quelle gibt es nicht.")
            if f.get("confirm") != "ja":
                return ask("Quelle entfernen?", admin_sources.remove_question(lib, entry))
            lib.remove_source(sid)
            return f"Quelle {entry['title']} entfernt", "/admin"
        new = f.get("new") == "1"
        old = None if new else lib.list.get(sid)
        if not new and not old:
            raise src.Refused("Diese Quelle gibt es nicht.")
        entry = admin_sources.entry_from(f, old)
        if not new:
            gained = lib.newly_public(entry)
            if gained and f.get("confirm") != admin_sources.digest(gained):
                return ask("Ohne Anmeldung zeigen?", admin_sources.public_question(lib, entry, gained, f))
        entry = lib.save_source(entry, new)
        if entry["kind"] == "git" and entry["enabled"] and (new or old["git"] != entry["git"] or not old["enabled"]):
            got = (lib.refresh(entry["id"]).get("git") or {}).get(entry["id"]) or {}
            return ("Quelle gespeichert und geholt" if got.get("ok") else
                    "Quelle gespeichert; der Abruf scheiterte, der Grund steht unten"), "/admin/quelle/" + entry["id"]
        return "Quelle gespeichert", "/admin/quelle/" + entry["id"]


    # --- Aussehen und Webseite (RFC-0156 §7, §8.1)
    def look_upload(self):
        if "admin" not in self.roles() or not self.same_origin():
            self.send(403, self.page("Abgelehnt", "<p>Das Aussehen ändern nur Administratoren, von dieser Seite aus.</p>"))
            return write_door.discard(self)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        files, limit = {}, appearance.MAX_LOGO + (1 << 16)
        try:
            f, files = multipart.parse(self.rfile, self.headers.get("Content-Type", ""), n, limit)
            up, look = files.get("logo"), self.lib.look
            # Wer nur die Farbe wählt und den Haken vergisst, meint sie auch.
            accent = f.get("accent", "").strip().lower()
            if f.get("own_color") != "on" and accent == (look.get()["accent"] or appearance.DEFAULT_ACCENT):
                accent = ""
            if up and up["bytes"]:           # zuerst: ein abgelehntes Logo ändert auch den Rest nicht
                with open(up["path"], "rb") as z:
                    look.set_logo(z.read())
            elif f.get("nologo") == "on":
                look.drop_logo()
            look.save(accent=accent)
        except (multipart.MultipartError, src.Refused) as x:
            self.send(400, self.page("Nicht möglich", f"<p class=err>{esc(x)}</p><p><a href='/admin?reiter=aussehen'>Zurück</a></p>",
                                     active=admin_tab("/admin/aussehen")))
            return write_door.discard(self) if n > limit else None
        finally:
            multipart.cleanup(files)
        return self.send(303, "", headers={"Location": admin_tab("/admin/aussehen") + "&m=" + quote("Aussehen gespeichert")})

    def admin_site_post(self, p, f):
        """(Meldung, Ziel) -- oder (None, Antwort): erst zeigen, was die Webseite anbietet."""
        lib = self.lib
        if p == "/admin/webseite/vergessen":
            lib.look.save(site=None)
            return "Webseite vergessen; Links, Logo und Farbe bleiben", admin_tab(p)
        site = lib.look.look_at_site(f.get("destination", ""), lib.env)
        if p == "/admin/webseite":
            return None, self.send(200, self.page("Von der Webseite übernehmen", admin_look.site_question(lib, site),
                                                  active=admin_tab(p), back=af.back(admin_tab(p), "Zum Aussehen")))
        if p != "/admin/webseite/ja":
            raise src.Refused("Das gibt es hier nicht.")
        picked = {v for k, v in f.items() if k.startswith("page")}
        links = appearance.merge(lib.list.links(), site, picked)
        if len(links) > source_list.MAX_LINKS:
            raise src.Refused(f"Das wären {len(links)} Links; in die Fußzeile passen {source_list.MAX_LINKS}.")
        lib.look.take(site, lib.env, f.get("logo") == "on", f.get("color") == "on")
        lib.list.save_links(links)
        return "Von der Webseite übernommen", admin_tab(p)

    # --- geschriebene Quellen im Browser (RFC-0156 §5)
    def written_source(self, sid):
        e = self.lib.list.get((sid or "").strip())
        if not e or e["kind"] != "written":
            raise src.Refused("Diese geschriebene Quelle gibt es nicht.")
        return e, written.Store(self.lib.data_dir, e["id"])

    def package_upload(self):
        """Erst wer, dann woher, dann der Rumpf -- und noch nichts übernehmen."""
        if "admin" not in self.roles() or not self.same_origin():
            self.send(403, self.page("Abgelehnt", "<p>Hochladen können nur Administratoren, von dieser Seite aus.</p>"))
            return write_door.discard(self)
        files = {}
        try:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            f, files = multipart.parse(self.rfile, self.headers.get("Content-Type", ""), n,
                                       write_door.MAX_PACKAGE + (1 << 20))
            e, store = self.written_source(f.get("id"))
            up = files.get("file")
            if not up or not up["bytes"]:
                raise src.Refused("Es kam keine Datei an.")
            strip = f.get("strip") == "on"
            with open(up["path"], "rb") as z:
                got, ignored = written.read_zip(z, strip=strip)
            base = store.current()["n"]
            d = store.diff(store.listing(got))
            page = admin_sources.package_question(self.lib, e, d, ignored, store.keep_pending(up["path"]), base, strip)
        except (multipart.MultipartError, src.Refused) as x:
            self.send(400, self.page("Nicht möglich", f"<p class=err>{esc(x)}</p><p>Übernommen wurde nichts. "
                                     "<a href='/admin'>Zurück</a></p>", active="/admin"))
            # Ein zu großes Formular wurde nicht gelesen, ein geprüftes ist schon ganz da.
            return write_door.discard(self) if n > write_door.MAX_PACKAGE + (1 << 20) else None
        finally:
            multipart.cleanup(files)
        return self.send(200, self.page("Paket übernehmen?", page, active="/admin",
                                        back=af.back("/admin/quelle/" + quote(e["id"]), f"Zu {e['title']}")))

    def admin_written_post(self, p, f):
        """(Meldung, Ziel) -- oder (None, Antwort), wenn erst gefragt werden muss."""
        lib = self.lib
        e, store = self.written_source(f.get("id"))
        to, who = "/admin/quelle/" + e["id"], (self.headers.get("X-OAAP-User") or "").strip()[:100] or "Verwaltung"
        if p == "/admin/paket/nein":
            store.drop_pending()
            return "Nichts übernommen", to
        try:
            base = int(f.get("base") or "")
        except ValueError:
            raise src.Refused("Die Angabe zum Stand fehlt; bitte noch einmal prüfen.")
        if p == "/admin/paket/ja":
            if not os.path.exists(store.pending) or written.digest_of(store.pending) != f.get("digest"):
                raise src.Refused("Dieses Paket liegt nicht mehr hier. Bitte noch einmal hochladen.")
            with open(store.pending, "rb") as z:
                got, _ignored = written.read_zip(z, strip=f.get("strip") == "on")
            d, n = store.replace(got, who, base=base)
            store.drop_pending()
            write_door.log(e, who, "paket", d["added"] + d["changed"] + d["removed"])
            lib.rebuild()
            return f"Paket übernommen, Stand {n}", to
        if p == "/admin/stand":
            old = next((s for s in store.states() if str(s["n"]) == f.get("n")), None)
            if not old:
                raise src.Refused("Diesen Stand gibt es nicht mehr.")
            d = store.diff(old["pages"])
            if f.get("confirm") != "ja":
                return None, self.send(200, self.page(f"Zurück zu Stand {old['n']}?", admin_sources.restore_question(
                    lib, e, d, old["n"], base), active="/admin", back=af.back(to, f"Zu {e['title']}")))
            n = store.restore(old["n"], who, base)
            write_door.log(e, who, f"zurück zu {old['n']}", d["added"] + d["changed"] + d["removed"])
            lib.rebuild()
            return f"Stand {old['n']} ist wieder da, als Stand {n}", to
        raise src.Refused("Das gibt es hier nicht.")


def is_write_door(path):
    """Nur ohne Präfix, nie unter /public/."""
    return path == write_door.PREFIX or path.startswith(write_door.PREFIX + "/")


def setup_door_path():
    """Wie im Manifest (`setup.path`); nur ohne Präfix, nie unter /public/."""
    return "/oaap/setup"


def watch_loop(lib, seconds=30):
    """Ändert der Knoten die App-Doku (Installation, Update, Entfernen),
    baut die Hilfe neu -- ohne die Plattform-Doku neu zu holen."""
    while True:
        time.sleep(seconds)
        try:
            if lib.apps_changed():
                lib.rebuild()
                st = lib.state().get(APPS_SOURCE) or {}
                print(f"App-Doku neu gelesen: {st.get('products', 0)} Produkte, "
                      f"{st.get('files', 0)} Dateien", flush=True)
        except Exception as e:                  # noqa: BLE001
            print(f"App-Doku nicht gelesen: {e}", flush=True)


def report(st, sid):
    e = (st.get(sid) if sid == ARCHIVE_SOURCE else (st.get("git") or {}).get(sid)) or {}
    print(f"Abruf {sid}: {'ok, ' + str(e.get('files')) + ' Dateien' if e.get('ok') else e.get('error')}", flush=True)


def fetch_loop(lib, hours, seconds=60):
    """Beim Start alles holen, danach jede Quelle in ihrem Abstand (§3.1, RFC-0156 §4)."""
    time.sleep(2)
    first = True
    while True:
        try:
            lib.look.recheck_due(lib.env)
            for sid in [None] if first else lib.due(hours):
                st = lib.refresh(sid)
                for k in ([ARCHIVE_SOURCE] if lib.oaap_docs else []) + list(st.get("git") or {}) if first else [sid]:
                    report(st, k)
            note = lib.platform_notice(admin=True) if first else None
            if note:
                print(f"Hinweis: {note}", flush=True)
            first = False
        except Exception as e:                  # noqa: BLE001
            print(f"Abruf gescheitert: {e}", flush=True)
        time.sleep(seconds)


def main():
    global LIB
    os.makedirs(DATA_DIR, exist_ok=True)
    LIB = Library(DATA_DIR)
    # Sofort bauen, auch ohne Archiv, und nach jedem Update, das den Aufbau
    # des Index ändert (auch wenn der nächste Abruf scheitert).
    if not LIB.index.current() or not LIB.public.index.current() or not LIB.index.count():
        LIB.rebuild()
    try:
        hours = float(os.environ.get("HELP_FETCH_HOURS") or 6)
    except ValueError:
        hours = 6.0
    threading.Thread(target=fetch_loop, args=(LIB, hours), daemon=True).start()
    threading.Thread(target=watch_loop, args=(LIB,), daemon=True).start()
    print(f"help {VERSION} on :{PORT} (FTS5: {LIB.index.fts5()})", flush=True)
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
