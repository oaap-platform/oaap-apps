"""Marktplatz 0.4 -- digitale Assets mit Kanälen, Sichtbarkeit und Berechtigungen
(RFC-0077 Stufen 1 und 2, abgeschlossen in §15.8).

Ein Asset hat unveränderliche Releases und Kanäle (stable, beta), die auf
Releases zeigen. Ob jemand ein Asset SIEHT und ob er es BEKOMMT, sind zwei
Fragen -- beide beantwortet `access.py`, an genau einer Stelle. Neu in 0.3:
Landschaften und Kategorien, Texte je Sprache, der Typ oaap-profile
(Aufbau-Vorlage), die Geheimnis-Sperre vor jedem Speichern (`secretguard.py`),
das Review mit vier Augen, die Detailseite als ObjectPage mit Teilen-Link und
QR-Code, Partner light. Neu in 0.4 (RFC-0118): Verwaltung und „Meine Assets“
im Rahmen der Plattform (admin_views.py) mit Listenberichten und Objektseiten,
eine MCP-Tür zum Lesen (/mcp), die Hilfe in docs/.

Wege (Manifest):
  /, /assets/*, /d/*, /img/*, /logo/*, /static/*, /api/public/v1/*   öffentlich
  /my/*                         dieselben Seiten angemeldet; /my/manage = Partner light
  /api/v1/*                     Suche, Details, Veröffentlichen, Review (Sitzung oder API-Schlüssel)
  /feed/v1/*                    Empfänger, z. B. ein Paketkatalog im Spiegelmodus
  /admin/*                      Verwaltung (admin)
  /mcp                          MCP-Tür (lesen; dieselben Regeln wie die Seiten)

Die App führt nichts Hochgeladenes aus und entpackt nichts außer dem Manifest
eines OAAP-Pakets und den Textdateien, die die Sperre liest (im Speicher).
"""
import base64
import hashlib
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

import access
import admin_views
import blobs
import contentinfo
import db
import entries
import entries_api
import formats
import i18n
import ideas
import images
import chatview
import mcpdoor
import multipart
import people
import profileinfo
import render
import reports
import secretguard
import talk
import views
import zipinfo

VERSION = "0.12.3"
PORT = 8000
DATA_DIR = os.environ.get("MARKET_DATA_DIR", "/data")
APP_NAME = "Marktplatz"          # RFC-0118 §3: derselbe Name wie im Manifest
# Leer = der Name der App (auf Englisch „Marketplace“ im Schaufenster).
NAME = (os.environ.get("MARKET_NAME") or "").strip()[:60]
try:
    MAX_MB = max(1, min(1024, int(os.environ.get("MARKET_MAX_FILE_MB") or 256)))
except ValueError:
    MAX_MB = 256
MAX_BYTES = MAX_MB * 1024 * 1024
# D26: so große Textdateien darf eine andere Web-App abrufen (/raw/). Die Ansicht
# auf der Seite bleibt bei formats.MAX_SHOW; mehr als MAX_TEXT kommt nie herein.
try:
    RAW_MB = max(1, min(formats.MAX_TEXT >> 20, int(os.environ.get("MARKET_MAX_RAW_MB") or 20)))
except ValueError:
    RAW_MB = 20
RAW_BYTES = RAW_MB * 1024 * 1024
CHANNELS = [c.strip() for c in (os.environ.get("MARKET_CHANNELS") or "stable,beta").split(",")
            if c.strip()]
KNOWN_TYPES = {"oaap-app", "oaap-profile", "oaap-content", "file"}
TYPES = {t.strip() for t in (os.environ.get("MARKET_TYPES") or "oaap-app,oaap-profile,oaap-content,file").split(",")
         if t.strip()} & KNOWN_TYPES
EXTENSIONS = formats.extensions(os.environ.get("MARKET_FILE_EXTENSIONS"))


def origins(key):
    """Adressen aus der Umgebung, je mit http und https: Hinter einem Edge spricht der Knoten http,
    der Browser sieht https; im LAN ohne TLS ist es umgekehrt."""
    raw = [o.strip().rstrip("/") for o in (os.environ.get(key) or "").split(",") if o.strip()]
    return list(dict.fromkeys(raw + ["https://" + o[7:] for o in raw if o.startswith("http://")]
                              + ["http://" + o[8:] for o in raw if o.startswith("https://")]))


# RFC-0158 §4: die Vorschau läuft auf der zweiten Herkunft der Instanz (ui_sandbox)
SANDBOX_PATH = "/ui-sandbox"
OWN_ORIGINS, BOX_ORIGINS = origins("OAAP_INSTANCE_NAMES"), origins("OAAP_UI_SANDBOX_ORIGINS")
# Riegel 2: kein Netz, keine Rahmen. Dieselbe Regel setzt static/sandbox.html dem inneren Rahmen;
# test_showroom.py vergleicht beide. 'unsafe-eval' steht nur hier, nicht im Chat.
PREVIEW_CSP = ("default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; style-src 'unsafe-inline'; "
               "img-src data: blob:; font-src data: blob:; media-src data: blob:; connect-src 'none'; "
               "frame-src 'none'; child-src 'none'; worker-src 'none'; object-src 'none'; "
               "base-uri 'none'; form-action 'none'")
PAGE_CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "script-src 'self'; connect-src 'self'; form-action 'self'; frame-ancestors 'none'")
REVIEW = (os.environ.get("MARKET_REVIEW") or "off").strip().lower() in ("on", "1", "true", "yes")
try:
    REVIEW_HOURS = max(1, int(os.environ.get("MARKET_REVIEW_ESCALATE_HOURS") or 24))
except ValueError:
    REVIEW_HOURS = 24
DEFAULT_LANG = (os.environ.get("MARKET_DEFAULT_LANG") or "en").strip().lower()[:2] or "en"
MAX_FORM = 64 * 1024
MAX_Q = 200                      # eine ganze Frage passt hinein; gesucht wird mit höchstens db.MAX_WORDS Wörtern
PUBLIC_PREFIXES = ("/assets", "/d/", "/img/", "/logo/", "/api/public/", "/static/", "/raw/")
# Die Lese-API kennt keine Identität: jede Webseite darf sie aus dem Browser lesen.
CORS = {"Access-Control-Allow-Origin": "*"}
# Bilder (auch SVG) und dargestellte Dateien, falls sie jemand direkt öffnet: kein Skript, nichts von außen.
SANDBOX = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; sandbox"
STATIC = {"/static/md/view.js": "md/view.js", "/static/md/mermaid.min.js": "md/mermaid.min.js",
          "/static/preview.js": "preview.js", "/static/ideas.js": "ideas.js"}
HERE = os.path.dirname(os.path.abspath(__file__))
SAFE_INLINE = {"application/pdf", "image/png", "image/jpeg", "text/plain"}

M = None          # db.Market
B = None          # blobs.BlobStore


def is_public_path(path):
    """Öffentliche Wege tragen keine Identität -- die App liest dort keine."""
    return path == "/" or path == "/healthz" or path.startswith(PUBLIC_PREFIXES)


def leak(e):
    """Ein Fund der Sperre -> Ereignis (nur Ort und Regel) und 422."""
    M.event("gate-refused", detail=f"{e.where[:200]} | {e.rule}")
    return db.Refused(422, str(e))


def preview_on():
    """Nimmt diese Instanz HTML-Entwürfe an und zeigt sie zum Ausprobieren? (Einstellungen, RFC-0158 §3)"""
    return M.settings().get("html_preview") == "on"


def extensions():
    return EXTENSIONS | ({"html"} if preview_on() else set())


def check_file(up):
    """Eine Datei annehmen dürfen: Endung, Größe, Sperre -> (Name, Medientyp)."""
    name = os.path.basename((up.get("filename") or "file").replace("\\", "/"))[:120]
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in formats.MACROS:
        raise db.Refused(400, "PowerPoint mit Makros wird nicht angenommen. Bitte als .pptx speichern.")
    if ext not in extensions():
        raise db.Refused(400, f"Die Endung „.{ext}“ ist für Dateien nicht erlaubt.")
    if os.path.getsize(up["path"]) > MAX_BYTES:
        raise db.Refused(413, f"Größer als {MAX_MB} MB.")
    try:
        secretguard.check_name(name)
        if ext == "pptx":
            try:
                got = formats.read_pptx(up["path"])
            except formats.Bad as e:
                raise db.Refused(400, str(e))
            secretguard.scan_text(got["text"] + "\n" + got["notes"], f"Datei „{name}“")
        if ext in ("zip", "pptx"):
            try:
                secretguard.scan_zip(up["path"])
            except Exception as e:          # noqa: BLE001 -- kein ZIP: Name reicht
                if isinstance(e, secretguard.Leak):
                    raise
        elif formats.kind(name):
            with open(up["path"], "rb") as f:
                data = f.read(MAX_BYTES)
            if ext == "json":
                secretguard.scan_json_bytes(data, f"Datei „{name}“")
            else:
                secretguard.scan_text(data.decode("utf-8", "replace"), f"Datei „{name}“")
            try:
                formats.check_text(name, data)
            except formats.Bad as e:
                raise db.Refused(400, str(e))
    except secretguard.Leak as e:
        raise leak(e)
    return name, formats.media(name)


def paging(q):
    """limit und offset aus der Adresse: 1 bis 200, sonst 400."""
    try:
        lim, off = int(q.get("limit") or 100), int(q.get("offset") or 0)
    except ValueError:
        lim = off = -1
    if not 1 <= lim <= 200 or off < 0:
        raise db.Refused(400, "limit ist 1 bis 200, offset ab 0.")
    return lim, off


def public_pages():
    """§16: zeigt der Marktplatz seine Seiten ohne Anmeldung? (Einstellungen)"""
    return M.settings().get("public_pages") != "off"


# ---------------------------------------------------------------- views -----
def chosen_of(q):
    """Die gewählten Filter einer Adresse: {Schlüssel: [Werte]}. Mehrere Werte: `cat=a&cat=b` oder `cat=a,b`."""
    out = {k: list(dict.fromkeys(v.strip()[:40] for part in q.get(k, []) for v in part.split(",") if v.strip()))[:20]
           for k, _l in views.FACETS}
    return {k: v for k, v in out.items() if v}


def asset_view(p, a, ents, detail=False, lang=None, origin=""):
    st = access.state(p, a, ents, M.channels)
    per = {}
    for ch in M.channels:
        cur = M.current(a["id"], ch)
        if cur:
            per[ch] = {"version": cur["version"],
                       "obtainable": access.can_obtain(p, a, ch, ents)}
    t = db.resolve(a.get("texts_map") or {}, lang or DEFAULT_LANG)
    v = {"id": a["id"], "type": a["type"], "title": t.get("title") or a.get("title") or a["id"],
         "summary": t.get("summary") or "", "lang": t.get("_lang"), "state": st, "channels": per,
         "free_channels": sorted(access.free_channels(a)),
         "tags": a.get("tags_list", []), "categories": a.get("categories_list", []),
         "facets": views.facet_groups(M, a.get("categories_list", [])),
         "landscapes": a.get("landscapes_list", []), "featured": bool(a.get("featured")),
         "content": views.content_of(M, a),
         "publisher": views.publisher_name(M, a, lang or DEFAULT_LANG), "vendor": a.get("vendor") or "",
         "languages": sorted(a.get("texts_map") or {}), "license": a.get("license") or "",
         "links": a.get("links_list", []), "icon": a.get("icon") or "",
         "screenshots": a.get("screenshots_list", [])}
    way = origin + ("" if p["anon"] else "/my")
    v["icon_url"] = f"{way}/img/{v['icon']}" if v["icon"] else None
    live = entries.live_doc(M, a) or {}
    caps = {x["sha256"]: x["caption"] for x in live.get("images", [])}
    names = {s: n for n, s in entries.image_names(M, a["id"], live).items()} if live else {}
    v["images"] = [{"url": f"{way}/img/{s}", "caption": caps.get(s, {}), "name": names.get(s, "")}
                   for s in v["screenshots"]]
    latest = next((M.current(a["id"], ch) for ch in M.channels if ch in per), None)
    v["version"] = latest["version"] if latest else None
    v["updated"] = _date(latest["created_at"]) if latest else None
    if a["type"] == "entry":
        labels = {x["sha256"]: x["label"] for x in live.get("files", [])}
        rel = M.release(a["id"], a["live"]) if a.get("live") else None
        v["files"] = [file_entry(way, x, labels.get(x["sha256"], {}))
                      for x in sorted(rel["files"] if rel else [], key=lambda x: list(labels).index(x["sha256"])
                                      if x["sha256"] in labels else 99)
                      ] if any(x["obtainable"] for x in per.values()) else []
        if preview_on() and not p["anon"] and any(x["format"] == "html" for x in v["files"]):
            v["preview_url"] = f"{origin}/my/assets/{quote(a['id'])}/preview"
        v["references"] = live.get("references", [])
        if not p["anon"]:                      # nie in einer öffentlichen Antwort (RFC-0158 §7)
            v["contacts"] = people.contacts_of(M, a["id"], live)
            if detail and live and talk.on(M):       # die letzten; alle unter /api/v1/assets/<id>/comments
                v["talk"] = talk.view(M, p, a, lang or DEFAULT_LANG, talk.CHAT_LAST)
    if detail:
        v["description"] = t.get("description") or ""
        v["texts"] = a.get("texts_map") or {}
        manage = access.is_admin(p) or access.can_manage(p, a["id"], M.publishers())
        rels = []
        for r in M.releases(a["id"]):
            if (r["yanked_at"] or not db.counts(r)) and not manage:
                continue
            item = {"version": r["version"], "channels": r["channels"],
                    "notes": r.get("notes") or "", "notes_i18n": r["notes_map"],
                    "yanked": bool(r["yanked_at"]), "review": r.get("review") or "approved"}
            ok = (any(access.can_obtain(p, a, ch, ents) for ch in r["channels"])
                  and not r["yanked_at"] and db.counts(r))
            if ok:
                item["files"] = [{"sha256": f["sha256"], "name": f["name"],
                                  "size": f["size"]} for f in r["files"]]
            rels.append(item)
        v["releases"] = rels
    return v


def file_entry(way, x, label):
    """Eine Datei in der Lese-API: laden, und bei Textformaten roh oder dargestellt lesen (§17)."""
    out = {"url": f"{way}/d/{x['sha256']}", "name": x["name"], "size": x["size"], "sha256": x["sha256"],
           "label": label, "format": formats.kind(x["name"]) or formats.ext(x["name"])}
    if formats.kind(x["name"]) and x["size"] <= RAW_BYTES:
        out["raw_url"] = f"{way}/raw/{x['sha256']}"
        if formats.kind(x["name"]) in formats.RENDERED and x["size"] <= formats.MAX_SHOW:
            out["html_url"] = out["raw_url"] + "?as=html"
    return out


def edition_view(p, a, r, origin):
    """Eine ältere (oder die heutige) Fassung zum Lesen: der eingefrorene Stand."""
    doc = entries.full(db._loads(r.get("doc"), {}))
    way = origin + ("" if p["anon"] else "/my")
    names = {s: n for n, s in entries.image_names(M, a["id"], doc).items()}
    sizes = {x["sha256"]: x for x in r["files"]}
    free = any(access.can_obtain(p, a, ch, M.entitlements(a["id"])) for ch in r["channels"])
    named = {} if p["anon"] else {"contacts": people.contacts_of(M, a["id"], doc)}
    return {**named, "references": doc["references"],
            "id": a["id"], "version": r["version"], "date": _date(r["created_at"]), "notes_i18n": r["notes_map"],
            "texts": doc["texts"], "categories": doc["categories"], "landscapes": doc["landscapes"],
            "tags": doc["tags"], "links": doc["links"], "license": doc["license"],
            "icon_url": f"{way}/img/{doc['icon']}" if doc["icon"] else None,
            "images": [{"url": f"{way}/img/{x['sha256']}", "caption": x["caption"], "name": names.get(x["sha256"], "")}
                       for x in doc["images"]],
            "files": [file_entry(way, sizes[x["sha256"]], x["label"]) for x in doc["files"]
                      if x["sha256"] in sizes] if free else []}


def file_obtainable(p, sha):
    """Eine Datei darf laden, wer EIN freigegebenes, nicht zurückgerufenes,
    platziertes Release mit ihr auf einem Kanal beziehen darf."""
    for ref in M.releases_with_file(sha):
        a = M.asset(ref["asset"])
        r = M.release(ref["asset"], ref["version"])
        if not a or not r or r["yanked_at"] or not db.counts(r):
            continue
        ents = M.entitlements(a["id"])
        if any(access.can_obtain(p, a, ch, ents) for ch in r["channels"]):
            return a, r
    return None, None


def feed_doc(p, channel):
    ents_all = M.entitlements()
    apps, withdrawn = [], []
    for a in M.assets():
        if a["type"] != "oaap-app":
            continue
        ents = [e for e in ents_all if e["asset"] == a["id"]]
        if not access.can_obtain(p, a, channel, ents):
            continue
        cur = M.current(a["id"], channel)
        if cur:
            f = next((x for x in cur["files"] if x["role"] == "primary"), None)
            if f:
                t = db.resolve(a.get("texts_map") or {}, DEFAULT_LANG)
                apps.append({"id": a["id"], "name": t.get("title") or a.get("title") or a["id"],
                             "version": cur["version"],
                             "released": _date(cur["created_at"]),
                             "summary": (t.get("summary") or "")[:300],
                             "description": t.get("description") or "",
                             "package": {"url": "files/" + f["sha256"],
                                         "sha256": f["sha256"], "size": f["size"]}})
        for r in M.withdrawn(a["id"], channel):
            withdrawn.append({"id": a["id"], "version": r["version"],
                              "reason": r.get("yank_reason") or ""})
    return {"schema": "oaap.marketplace.feed/0.1", "name": NAME or APP_NAME, "channel": channel,
            "apps": apps, "withdrawn": withdrawn}


def newest(a):
    return max([r["created_at"] or 0 for r in (M.current(a["id"], ch) for ch in M.channels) if r], default=0)


def _date(ts):
    import datetime
    return datetime.datetime.fromtimestamp(float(ts or 0), datetime.timezone.utc).strftime("%Y-%m-%d")


def review_case_doc(r, base_url):
    """Was die Prüf-KI zu einem Fall bekommt: alles, um zu urteilen."""
    a = M.asset(r["asset"])
    doc = {"id": r["id"], "kind": r["kind"], "asset": r["asset"], "version": r["version"],
           "state": r["effective"], "created_by": r["created_by"], "created_at": r["created_at"],
           "precheck": r["precheck_map"], "detail": r.get("detail") or ""}
    if a:
        doc["type"] = a["type"]
        doc["texts"] = a.get("texts_map") or {}
        doc["tags"], doc["links"] = a["tags_list"], a["links_list"]
        doc["landscapes"], doc["categories"] = a["landscapes_list"], a["categories_list"]
        doc["license"], doc["publisher"] = a.get("license") or "", a.get("publisher") or ""
        doc["images"] = [{"role": i["role"], "media_type": i["media_type"],
                          "url": f"{base_url}/api/v1/reviews/{r['id']}/blob/{i['sha256']}"}
                         for i in M.images(a["id"])]
        rel = M.release(a["id"], r["version"]) if r["version"] else None
        if rel:
            doc["notes"] = rel.get("notes") or ""
            doc["notes_i18n"] = rel["notes_map"]
            if r["kind"] == "entry":
                doc["entry"] = entries.full(db._loads(rel.get("doc"), {}))
            doc["files"] = [{"name": f["name"], "size": f["size"], "sha256": f["sha256"],
                             "media_type": f.get("media_type") or "",
                             "url": f"{base_url}/api/v1/reviews/{r['id']}/blob/{f['sha256']}"}
                            for f in rel["files"]]
    return doc


# ---------------------------------------------------------------- handler ---
class Handler(BaseHTTPRequestHandler):
    server_version = f"marketplace/{VERSION}"

    def log_message(self, fmt, *args):   # keine Anfragezeilen: Pfade tragen Namen
        pass

    def send(self, status, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        heads = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                 "Content-Security-Policy": PAGE_CSP}
        if getattr(self, "set_lang", None):
            self.send_header("Set-Cookie", f"market_lang={self.set_lang}; Path=/; Max-Age=31536000; "
                                           "SameSite=Lax")
        for k, v in dict(heads, **(extra or {})).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def json(self, status, doc, extra=None):
        self.send(status, json.dumps(doc, ensure_ascii=False, indent=1),
                  "application/json; charset=utf-8",
                  dict(CORS, **(extra or {})) if self.path.startswith("/api/public/") else extra)

    def entries_api(self):
        return entries_api.Api(self, M, B, {"leak": leak, "check_file": check_file, "paging": paging,
                                            "date": _date, "lang": DEFAULT_LANG, "max_bytes": MAX_BYTES, "raw_mb": RAW_MB,
                                            "extensions": extensions, "preview": preview_on})

    def redirect(self, where, msg):
        sep = "&" if "?" in where else "?"
        return self.send(303, "", extra={"Location": f"{where}{sep}m=" + quote(msg)})

    def ctx(self, p, base, path="/", query=""):
        settings_lang = M.settings().get("default_lang") or DEFAULT_LANG
        q = parse_qs(query)
        lang, set_cookie = i18n.choose((q.get("lang") or [""])[0], self.headers.get("Cookie"),
                                       self.headers.get("Accept-Language"), settings_lang)
        self.set_lang = lang if set_cookie else None
        return views.Ctx(M, NAME, p, base, lang, self.origin(), path, query,
                         app_name=APP_NAME, version=VERSION)

    def origin(self):
        fixed = (os.environ.get("MARKET_PUBLIC_URL") or "").strip().rstrip("/")
        if fixed:
            return fixed
        host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "localhost").split(",")[0].strip()
        proto = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
        if not proto:
            proto = "http" if host.startswith(("127.", "localhost")) else "https"
        return f"{proto}://{host}"

    def not_found(self, api=False):
        if api:
            return self.json(404, {"error": "not found"})
        c = self.ctx(access.ANON, "")
        return self.send(404, views.page(c, c.t("not_found"), f"<h1>{c.t('not_found')}</h1>"))

    def who(self, path):
        return access.principal(self.headers, is_public_path(path))

    def cross_site(self):
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "same-site", "none"):
            return True
        origin = self.headers.get("Origin")
        return bool(origin) and urlparse(origin).netloc != self.headers.get("Host", "")

    def body_bytes(self, limit=MAX_FORM):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > limit:
            raise db.Refused(413, "Die Anfrage ist zu groß.")
        return self.rfile.read(n) if n else b""

    def form(self, limit=MAX_FORM):
        raw = self.body_bytes(limit).decode("utf-8", "replace")
        out = {}
        for k, v in parse_qs(raw, keep_blank_values=True).items():
            out[k] = v[0] if len(v) == 1 else v
        return out

    def idea_limits(self):
        return {"max_mb": MAX_MB, "types": extensions()}

    def box(self):
        """Die Adresse der Vorschau zu der Adresse, unter der die Seite gerade offen ist, oder ""."""
        proto, _, host = self.origin().partition("://")
        if (os.environ.get("MARKET_PUBLIC_URL") or "").strip():
            host = (self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or "").split(",")[0].strip()
            proto = (self.headers.get("X-Forwarded-Proto") or proto).split(",")[0].strip()
        rest = host.split(":")[0].partition(".")[2]
        fit = [o for o in BOX_ORIGINS if o.startswith(proto + "://")]
        return next((o for o in fit if rest and o.split("://")[1].partition(".")[2] == rest), fit[0] if fit else "")

    def frame_csp(self, src):
        """Riegel 4: eine Seite mit Rahmen darf nur genau diese Adresse einrahmen (M3)."""
        return {"Content-Security-Policy": f"{PAGE_CSP}; frame-src {src or chr(39) + 'none' + chr(39)}"}

    def send_pdf(self, sha):
        """Ein PDF zum Ansehen im Betrachter des Browsers -- nur, wenn es wirklich eines ist."""
        with B.open(sha) as f:
            data = f.read()
        if not data.startswith(b"%PDF-"):
            return self.not_found()
        return self.send(200, data, "application/pdf",
                         {"Content-Disposition": "inline",
                          "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; "
                                                     "object-src 'self'; frame-ancestors 'self'"})

    def send_file(self, sha, name, media_type):
        try:
            f = B.open(sha)
        except (OSError, ValueError):
            return self.not_found()
        with f:
            size = os.fstat(f.fileno()).st_size
            self.send_response(200)
            ctype = media_type if media_type in SAFE_INLINE else "application/octet-stream"
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            safe = "".join(c for c in (name or sha) if c.isalnum() or c in "._-")[:120] or sha
            self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
            self.send_header("ETag", f'"{sha}"')
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command == "HEAD":
                return
            for block in iter(lambda: f.read(1 << 20), b""):
                self.wfile.write(block)

    def send_image(self, sha, media_type):
        try:
            f = B.open(sha)
        except (OSError, ValueError):
            return self.not_found()
        with f:
            data = f.read()
        return self.send(200, data, media_type,
                         {"Content-Disposition": "inline",
                          "Content-Security-Policy": SANDBOX})

    # -- GET ------------------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        path, q = u.path, parse_qs(u.query)
        one = lambda k, d="": (q.get(k) or [d])[0]  # noqa: E731
        if path == "/healthz":
            return self.json(200, {"status": "ok", "version": VERSION})
        if path == "/static/market.js":
            return self.send(200, views.JS, "text/javascript; charset=utf-8")
        if path in STATIC:
            with open(os.path.join(HERE, "static", *STATIC[path].split("/")), "rb") as f:
                return self.send(200, f.read(), "text/javascript; charset=utf-8", {"Cache-Control": "public, max-age=86400"})
        if path == SANDBOX_PATH:
            # zweite Herkunft, ohne Person: spricht nur mit den eigenen Adressen, trägt selbst keinen Inhalt
            with open(os.path.join(HERE, "static", "sandbox.html"), encoding="utf-8") as f:
                body = f.read().replace("__HOSTS__", json.dumps(OWN_ORIGINS))
            return self.send(200, body, extra={"Content-Security-Policy":
                                               f"{PREVIEW_CSP}; frame-ancestors {' '.join(OWN_ORIGINS) or chr(39) + 'none' + chr(39)}"})
        if path == "/mcp":
            return DOOR.serve(self)
        if path in ("/api/public/v1/openapi.json", "/api/v1/openapi.json"):
            name = "openapi.json" if "/public/" in path else "pflege-openapi.json"
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "api", name), "rb") as f:
                return self.send(200, f.read(), "application/json; charset=utf-8", CORS)
        p = self.who(path)
        try:
            if path == "/my" or path.startswith(("/my/", "/admin")):
                people.remember(M, p)
            if path == "/my/ideas" or path.startswith("/my/ideas/"):
                return ideas.get(self, M, p, path, u.query, one, self.idea_limits())
            if (path == "/" or path.startswith("/assets/")) and not public_pages():
                # Die Seiten gibt es dann nur angemeldet; Lese-API, Bilder und Dateien bleiben.
                return self.send(303, "", extra={"Location": "/my" + path + (f"?{u.query}" if u.query else "")})
            if path.startswith("/api/v1/") and not p["anon"] and self.entries_api().serve(
                    p, "GET", path[len("/api/v1/"):].strip("/").split("/")):
                return None
            chosen = chosen_of(q)
            if path in ("/", "/my", "/my/"):
                base = "" if path == "/" else "/my"
                c = self.ctx(p, base, path, u.query)
                if base and p["anon"]:
                    return self.send(401, views.page(c, c.t("sign_in"), f"<p>{c.t('please_sign_in')}</p>"))
                if not one("q") and not chosen and not one("all"):
                    return self.send(200, views.render_home(c))
                return self.send(200, views.render_list(c, one("q")[:MAX_Q], chosen))
            if path == "/my/manage" or path.startswith("/my/manage/"):
                if p["anon"]:
                    return self.not_found()
                return self.manage_page(p, path, u.query)
            for base in ("", "/my"):
                if path.startswith(base + "/assets/"):
                    aid, _, sub = unquote(path[len(base + "/assets/"):]).strip("/").partition("/")
                    a = M.asset(aid)
                    ents = M.entitlements(aid) if a else []
                    if not a or not access.can_see(p, a, ents):
                        return self.not_found()
                    c = self.ctx(p, base, path, u.query)
                    if sub == "preview":
                        # nie auf einem öffentlichen Weg (RFC-0158 §3); wer laden darf, darf ausprobieren
                        shows = (views.previews(M, a) if base and not p["anon"] and preview_on()
                                 and any(access.can_obtain(p, a, ch, ents) for ch in M.channels if M.current(aid, ch)) else [])
                        if not shows:
                            return self.not_found()
                        box = self.box()
                        return self.send(200, views.render_preview(c, a, shows, one("v"), box, one("m")[:300]), extra=self.frame_csp(box))
                    if sub.startswith("files/") and self.may_read(p, sub[6:], aid)[1] and formats.ext(
                            self.may_read(p, sub[6:], aid)[1]) == "pdf":
                        return self.send(200, views.render_pdf(c, a, self.may_read(p, sub[6:], aid)[1], sub[6:]),
                                         extra=self.frame_csp("'self'"))
                    if sub:
                        f = self.readable(p, sub[len("files/"):], aid) if sub.startswith("files/") else None
                        if not f:
                            return self.not_found()
                        return self.send(200, views.render_file(c, a, f, one("view") == "raw"))
                    return self.send(200, views.render_detail(c, a, ents, one("m")[:300], not one("err")))
                if path.startswith(base + "/d/"):
                    sha = path[len(base + "/d/"):].strip("/")
                    if one("show"):                 # im Rahmen ansehen, kein Laden
                        ok = formats.ext(self.may_read(p, sha)[1] or "") == "pdf"
                        return self.send_pdf(sha) if ok else self.not_found()
                    return self.download(p, sha)
                if path.startswith(base + "/img/"):
                    return self.image(p, path[len(base + "/img/"):].strip("/"))
                if path.startswith(base + "/raw/"):
                    return self.raw(p, path[len(base + "/raw/"):].strip("/"), one("as") == "html")
            if path.startswith("/logo/"):
                sha = path[len("/logo/"):].strip("/")
                if not blobs.SHA_RE.match(sha) or not M.is_logo(sha):
                    return self.not_found()
                with B.open(sha) as f:
                    mt = images.media_type(f.read(16)) or "application/octet-stream"
                return self.send_image(sha, mt)
            if path == "/admin" or path.startswith("/admin/"):
                if not access.is_admin(p):
                    return self.not_found()
                return self.admin_page(p, path, u.query, one)
            lang = one("lang") if db.LANG_RE.match(one("lang")) else DEFAULT_LANG
            if path in ("/api/public/v1/assets", "/api/v1/assets"):
                hits, facets, partial = views.search(M, p, one("q")[:MAX_Q], chosen)
                if one("sort", "relevance") == "new":
                    hits.sort(key=lambda x: -newest(x[0]))
                elif one("sort") == "title":
                    hits.sort(key=lambda x: (db.resolve(x[0]["texts_map"], lang).get("title") or x[0]["id"]).lower())
                elif one("sort", "relevance") != "relevance":
                    raise db.Refused(400, "sort ist relevance, new oder title.")
                lim, off = paging({"limit": one("limit"), "offset": one("offset")})
                items = [asset_view(p, a, e, lang=lang, origin=self.origin()) for a, e in hits[off:off + lim]]
                doc = {"count": len(items), "total": len(hits), "limit": lim, "offset": off,
                       "match": "some" if partial else "all", "assets": items}
                if one("facets") == "1":
                    doc["facets"] = {k: [{"id": v, "count": n} for v, n in vals] for k, vals in facets.items()}
                return self.json(200, doc)
            if path == "/api/public/v1/vendors" or path.startswith("/api/public/v1/vendors/"):
                api, key = self.entries_api(), unquote(path[len("/api/public/v1/vendors"):]).strip("/")
                if not key:
                    return self.json(200, {"vendors": [api.vendor_view(v, False) for v in entries.vendors(M)
                                                       if not v["person"]]})
                v = entries.vendor(M, key)
                return self.json(200, api.vendor_view(v, False)) if v and not v["person"] else self.not_found(api=True)
            if path in ("/api/public/v1/taxonomy", "/api/v1/taxonomy"):
                return self.json(200, {
                    "landscapes": [{"id": x["id"], "texts": x["texts_map"], "fixed": bool(x["fixed"])}
                                   for x in M.landscapes()],
                    "facets": entries_api.facets_view(M),
                    "categories": [{"id": x["id"], "facet": x["facet"], "landscape": x["landscape"],
                                    "texts": x["texts_map"]} for x in M.categories()]})
            for pre in ("/api/public/v1/assets/", "/api/v1/assets/"):
                if path.startswith(pre):
                    aid, _, sub = unquote(path[len(pre):]).strip("/").partition("/")
                    a = M.asset(aid)
                    ents = M.entitlements(aid) if a else []
                    if not a or not access.can_see(p, a, ents):
                        return self.not_found(api=True)
                    if sub:
                        if sub == "comments" and not p["anon"] and a["type"] == "entry" and talk.on(M):
                            return self.json(200, talk.view(M, p, a, lang))
                        r = M.release(aid, sub[len("versions/"):]) if sub.startswith("versions/") else None
                        if a["type"] != "entry" or not r or r["yanked_at"] or not db.counts(r):
                            return self.not_found(api=True)
                        return self.json(200, edition_view(p, a, r, self.origin()))
                    doc = asset_view(p, a, ents, detail=True, lang=lang, origin=self.origin())
                    if one("html") == "1":
                        way = self.origin() + ("" if p["anon"] else "/my") + "/img/"
                        doc["description_html"] = render.to_html(doc["description"], image_for=entries.image_for(
                            M, aid, entries.live_doc(M, a) or entries.full({}), way))
                    if reports.public_on(M):
                        doc["report_url"] = f"{self.origin()}/api/public/v1/assets/{quote(aid)}/reports"
                    return self.json(200, doc)
            if path == "/api/v1/reviews":
                return self.reviews_list(p, one("state", "open"))
            if path.startswith("/api/v1/reviews/"):
                return self.review_get(p, path[len("/api/v1/reviews/"):].strip("/").split("/"))
            if path == "/feed/v1/oaap-apps":
                return self.feed(p, one("channel", "stable"))
            if path.startswith("/feed/v1/files/"):
                return self.download(p, path[len("/feed/v1/files/"):].strip("/"), api=True)
        except db.Refused as e:
            return self.json(e.status, {"error": str(e)})
        return self.not_found(api=path.startswith(("/api/", "/feed/")))

    # -- Verwaltung und „Meine Assets“ im Rahmen (RFC-0118) -------------------------
    def admin_page(self, p, path, query, one):
        """Die Seiten unter /admin -- access.is_admin ist schon geprüft."""
        c = self.ctx(p, "/my", path, query)
        rest = path[len("/admin"):].strip("/")
        parts = [unquote(x) for x in rest.split("/")] if rest else []
        if not parts:
            return self.send(200, admin_views.render_admin(c, REVIEW, REVIEW_HOURS))
        head, key = parts[0], (parts[1] if len(parts) > 1 else "")
        if head == "assets":
            if not key:
                return self.send(200, admin_views.render_assets(c))
            a = M.asset(key)
            if not a:
                return self.not_found()
            if len(parts) == 4 and parts[2] == "preview" and a["type"] == "entry" and preview_on():
                b = entries.blobs_of(M, key).get(parts[3])       # auch ein Entwurf: der Betreiber gibt ihn frei
                if not b or b["kind"] != "file" or formats.kind(b["name"]) != "html":
                    return self.not_found()
                box = self.box()
                return self.send(200, admin_views.render_preview(c, a, b, box), extra=self.frame_csp(box))
            if len(parts) == 4 and parts[2] == "files" and a["type"] == "entry":
                b = entries.blobs_of(M, key).get(parts[3])
                f = self.text_of(parts[3], b["name"], a) if b and b["kind"] == "file" else None
                return (self.send(200, admin_views.render_file(c, a, f, one("view") == "raw")) if f
                        else self.not_found())
            lang = one("lang", "en")
            lang = lang if db.LANG_RE.match(lang) else "en"
            return self.send(200, admin_views.render_asset(c, a, one("tab"), lang))
        if head == "requests":
            if not key:
                return self.send(200, admin_views.render_requests(c))
            r = next((x for x in M.requests() if str(x["id"]) == key), None)
            return self.send(200, admin_views.render_request(c, r)) if r else self.not_found()
        if head == "rights" and not key:
            return self.send(200, admin_views.render_rights(c))
        if head == "grants" and key:
            e = next((x for x in M.entitlements() if str(x["id"]) == key), None)
            return self.send(200, admin_views.render_grant(c, e)) if e else self.not_found()
        if head == "publishers" and key:
            r = next((x for x in M.publishers() if str(x["id"]) == key), None)
            return self.send(200, admin_views.render_publisher(c, r)) if r else self.not_found()
        if head == "reviews":
            if not key:
                return self.send(200, admin_views.render_reviews(c, REVIEW, REVIEW_HOURS))
            r = M.review(key) if key.isdigit() else None
            return self.send(200, admin_views.render_review(c, r)) if r else self.not_found()
        if head == "reports":
            if not key:
                return self.send(200, admin_views.render_reports(c))
            r = reports.get(M, key)
            return self.send(200, admin_views.render_report(c, r)) if r else self.not_found()
        if head == "reviewers" and key:
            r = next((x for x in M.reviewers() if str(x["id"]) == key), None)
            return self.send(200, admin_views.render_reviewer(c, r)) if r else self.not_found()
        if head == "taxonomy" and not key:
            return self.send(200, admin_views.render_taxonomy(c))
        if head in ("landscapes", "categories") and key:
            rows = M.landscapes() if head == "landscapes" else M.categories()
            row = next((x for x in rows if x["id"] == key), None)
            if not row:
                return self.not_found()
            return self.send(200, admin_views.render_taxon(c, head[:-1] if head == "landscapes" else "category", row))
        if head == "facets" and key:
            row = next((x for x in M.facets() if x["id"] == key), None)
            return self.send(200, admin_views.render_facet(c, row)) if row else self.not_found()
        if head == "vendors":
            v = entries.vendor(M, key) if key else None
            if key and not v:
                return self.not_found()
            return self.send(200, admin_views.render_vendor(c, v) if key else admin_views.render_vendors(c))
        if head == "settings" and not key:
            return self.send(200, admin_views.render_settings(c, bool(BOX_ORIGINS)))
        return self.not_found()

    def manage_page(self, p, path, query):
        """Partner light: nur Assets, in die diese Person einstellen darf --
        alles andere ist 404, wie auf jeder Seite (verborgen heißt 404)."""
        c = self.ctx(p, "/my", path, query)
        pubs = M.publishers()
        own = lambda aid: bool(M.asset(aid)) and access.can_manage(p, aid, pubs)  # noqa: E731
        rest = path[len("/my/manage"):].strip("/")
        parts = [unquote(x) for x in rest.split("/")] if rest else []
        if not parts:
            mine = [a for a in M.assets() if access.can_manage(p, a["id"], pubs)]
            return self.send(200, admin_views.render_manage(c, mine))
        if len(parts) != 2:
            return self.not_found()
        head, key = parts
        if head == "assets" and own(key):
            return self.send(200, admin_views.render_manage_asset(c, M.asset(key)))
        if head == "requests":
            r = next((x for x in M.requests() if str(x["id"]) == key), None)
            if r and own(r["asset"]):
                return self.send(200, admin_views.render_manage_request(c, r))
        if head == "grants":
            e = next((x for x in M.entitlements() if str(x["id"]) == key), None)
            if e and own(e["asset"]):
                return self.send(200, admin_views.render_grant(c, e, partner=True))
        return self.not_found()

    def download(self, p, sha, api=False):
        if not blobs.SHA_RE.match(sha or ""):
            return self.not_found(api)
        a, r = file_obtainable(p, sha)
        if not a:
            return self.not_found(api)            # verborgen oder gesperrt: 404, nie 403
        f = next(x for x in r["files"] if x["sha256"] == sha)
        # Feed-Abrufe der Kataloge zählen nicht als Download (§15.8.6)
        M.event("fetch" if api else "download", a["id"], r["version"],
                principal=p["user"] or "anonymous")
        return self.send_file(sha, f["name"], f.get("media_type") or "")

    # -- Lesen auf der Seite (§17, D21) --------------------------------------------
    def text_of(self, sha, name, a):
        """Eine Textdatei zum Zeigen: {sha, name, text, a}, sonst None."""
        size = B.stat(sha)
        if not formats.kind(name) or size is None or size > formats.MAX_SHOW:
            return None
        with B.open(sha) as f:
            return {"sha": sha, "name": name, "text": f.read().decode("utf-8-sig", "replace"), "asset": a, "size": size}

    def may_read(self, p, sha, aid=None):
        """(Asset, Dateiname), wenn diese Person die Datei laden darf, sonst (None, None)."""
        a, r = file_obtainable(p, sha) if blobs.SHA_RE.match(sha or "") else (None, None)
        if not a or (aid and all(x["asset"] != aid for x in M.releases_with_file(sha))):
            return None, None
        return a, next(x["name"] for x in r["files"] if x["sha256"] == sha)

    def readable(self, p, sha, aid=None):
        """Wie text_of, aber nur, was diese Person auch laden darf."""
        a, name = self.may_read(p, sha, aid)
        return self.text_of(sha, name, a) if a else None

    def send_text(self, sha, extra):
        """Eine geprüfte Textdatei in Stücken: so belegt eine große keinen Speicher."""
        with B.open(sha) as f:
            size, bom = os.fstat(f.fileno()).st_size, f.read(3) == b"\xef\xbb\xbf"
            f.seek(3 if bom else 0)
            self.send_response(200)
            for k, v in dict({"Content-Type": "text/plain; charset=utf-8", "Content-Length": str(size - 3 * bom),
                              "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                              "Content-Security-Policy": SANDBOX}, **extra).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                for block in iter(lambda: f.read(1 << 20), b""):
                    self.wfile.write(block)

    def raw(self, p, sha, as_html):
        cors = CORS if p["anon"] else {}
        if not as_html:
            a, name = self.may_read(p, sha)
            size = B.stat(sha) if a and formats.kind(name) else None
            if size is None:
                return self.not_found(api=True)
            if size > RAW_BYTES:                  # sagt nur, was die Lese-API ohnehin nennt
                return self.json(413, {"error": f"Größer als {RAW_MB} MB; über /d/ laden.", "max_mb": RAW_MB}, cors)
            return self.send_text(sha, cors)
        f = self.readable(p, sha)
        if not f:
            return self.not_found(api=True)
        way = self.origin() + ("" if p["anon"] else "/my") + "/img/"
        out = formats.rendered(f["name"], f["text"], views.images_of(M, f["asset"], way))
        if out is None:
            return self.not_found(api=True)
        return self.send(200, out, extra=dict(cors, **{"Content-Security-Policy": SANDBOX}))

    def image(self, p, sha):
        """Ein Bild sieht, wer EIN Asset sieht, das es trägt -- sonst 404."""
        if not blobs.SHA_RE.match(sha or ""):
            return self.not_found()
        for aid in M.image_assets(sha):
            a = M.asset(aid)
            if a and access.can_see(p, a, M.entitlements(aid)):
                return self.send_image(sha, M.image_row(aid, sha)["media_type"])
        for aid, media in entries.public_images(M, sha):
            if access.can_see(p, M.asset(aid), M.entitlements(aid)):
                return self.send_image(sha, media)
        return self.not_found()

    def feed(self, p, channel):
        if p["anon"]:
            return self.json(401, {"error": "Der Feed braucht einen Empfänger (API-Schlüssel)."})
        M.check_channel(channel)
        doc = feed_doc(p, channel)
        # §15.8.7: die eigene Adresse -- ein Katalog vergleicht damit einen eingefügten Link
        doc["origin"] = (os.environ.get("MARKET_PUBLIC_URL") or "").rstrip("/") or self.origin()
        body = json.dumps(doc, ensure_ascii=False, sort_keys=True)
        etag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
        M.note_poll(p["user"], channel, ", ".join(f"{x['id']} {x['version']}" for x in doc["apps"]))
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return
        doc["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return self.json(200, doc, {"ETag": etag})

    # -- Review (§15.8.5) ----------------------------------------------------------
    def may_review(self, p):
        return access.is_reviewer(p, M.reviewers()) or access.is_admin(p)

    def reviews_list(self, p, state):
        if not self.may_review(p):
            return self.not_found(api=True)
        if state not in ("open", "escalated", "approved", "rejected", "all"):
            raise db.Refused(400, "state ist open, escalated, approved, rejected oder all.")
        rs = M.reviews(None if state == "all" else state, escalate_after_h=REVIEW_HOURS)
        base = self.origin()
        return self.json(200, {"review": "on" if REVIEW else "off",
                               "cases": [review_case_doc(r, base) for r in rs[:100]]})

    def review_get(self, p, parts):
        if not self.may_review(p) or not parts or not parts[0].isdigit():
            return self.not_found(api=True)
        r = M.review(parts[0])
        if not r:
            return self.not_found(api=True)
        if len(parts) == 1:
            return self.json(200, review_case_doc(r, self.origin()))
        if len(parts) == 3 and parts[1] == "blob" and blobs.SHA_RE.match(parts[2]):
            sha = parts[2]
            rel = M.release(r["asset"], r["version"]) if r["version"] else None
            f = next((x for x in (rel or {}).get("files", []) if x["sha256"] == sha), None)
            if f:
                return self.send_file(sha, f["name"], f.get("media_type") or "")
            img = M.image_row(r["asset"], sha)
            if img:
                return self.send_image(sha, img["media_type"])
        return self.not_found(api=True)

    def review_post(self, p, rid):
        r = M.review(rid) if rid.isdigit() else None
        if not r:
            return self.not_found(api=True)
        admin = access.is_admin(p)
        reviewer = access.is_reviewer(p, M.reviewers())
        if not (admin or reviewer):
            return self.not_found(api=True)
        try:
            doc = json.loads(self.body_bytes() or b"{}")
        except ValueError:
            raise db.Refused(400, "kein JSON")
        if not isinstance(doc, dict):
            raise db.Refused(400, "ein JSON-Objekt erwartet")
        as_ = "reviewer" if reviewer and r["effective"] != "escalated" else "admin" if admin else "reviewer"
        if as_ == "reviewer" and r["created_by"] == p["user"]:
            raise db.Refused(403, "Vier Augen: Wer einstellt, prüft nicht selbst.")
        state = M.decide_review(r["id"], str(doc.get("verdict") or ""), p["user"], as_,
                                str(doc.get("summary") or ""), doc.get("findings") or [])
        return self.json(200, {"id": r["id"], "state": state, "decided_as": as_})

    # -- Fehler melden (§17, D20) ----------------------------------------------------
    REPORT_API = "/api/public/v1/assets/"

    def do_OPTIONS(self):
        """Nur das Melden von einer fremden Webseite aus braucht eine Vorabfrage."""
        path = urlparse(self.path).path
        if path.startswith(self.REPORT_API) and path.endswith("/reports") and reports.public_on(M):
            return self.send(204, "", extra=dict(CORS, **{"Access-Control-Allow-Methods": "POST",
                                                          "Access-Control-Allow-Headers": "Content-Type",
                                                          "Access-Control-Max-Age": "3600"}))
        return self.not_found(api=True)

    def report(self, p, aid, kind, text):
        a = M.asset(aid)
        if not a or not access.can_see(p, a, M.entitlements(aid)):
            raise db.Refused(404, "Das gibt es nicht.")
        if p["anon"] and not reports.public_on(M):
            raise db.Refused(401, "Bitte anmelden, um einen Fehler zu melden.")
        try:
            secretguard.scan_text(str(text or ""), "Meldung")
        except secretguard.Leak as e:
            raise leak(e)
        return reports.add(M, a, kind, text, p["user"])

    def talk(self, p, aid):
        """Kommentieren und abstimmen (RFC-0158 §8.2); die Regeln stehen in talk.py."""
        def scan(text):
            try:
                secretguard.scan_text(text, "Kommentar")
            except secretguard.Leak as e:
                raise leak(e)

        def again(c, a, msg, status, draft):
            return self.send(status, views.render_detail(c, a, M.entitlements(a["id"]), msg, False, draft))
        return talk.post(self, M, p, aid, self.form(), scan, again)

    def report_api(self, p, aid):
        try:
            doc = json.loads(self.body_bytes() or b"{}")
        except ValueError:
            raise db.Refused(400, "kein gültiges JSON")
        if not isinstance(doc, dict):
            raise db.Refused(400, "ein JSON-Objekt erwartet")
        rid = self.report(p, aid, str(doc.get("kind") or "other"), doc.get("text"))
        return self.json(201, {"id": rid, "state": "open"})

    def report_form(self, p, base, aid):
        form = {k: v[0] for k, v in parse_qs(self.body_bytes().decode("utf-8", "replace")).items()}
        c, page = self.ctx(p, base), f"{base}/assets/{quote(aid)}"
        try:
            self.report(p, aid, form.get("kind", ""), form.get("text"))
        except db.Refused as e:
            if e.status == 404:
                return self.not_found()
            return self.send(303, "", extra={"Location": f"{page}?err=1&m=" + quote(str(e))})
        return self.redirect(page, c.t("report_thanks"))

    # -- POST / PUT / DELETE ----------------------------------------------------
    def do_POST(self):
        self.write("POST")

    def do_PUT(self):
        self.write("PUT")

    def do_DELETE(self):
        self.write("DELETE")

    def write(self, method):
        path = urlparse(self.path).path
        if path == "/mcp":                  # vor der Anmeldeprüfung: die Tür prüft je Werkzeug
            return DOOR.serve(self)
        p = self.who(path)
        if method == "POST" and path.startswith((self.REPORT_API, "/assets/")):
            # ohne Identität und ohne Wirkung auf den Eintrag: deshalb auch von fremden Seiten erlaubt
            try:
                if path.startswith("/assets/") and path.endswith("/report") and public_pages():
                    return self.report_form(p, "", unquote(path[len("/assets/"):-len("/report")]))
                if path.startswith(self.REPORT_API) and path.endswith("/reports"):
                    return self.report_api(p, unquote(path[len(self.REPORT_API):-len("/reports")]))
            except db.Refused as e:
                return self.json(e.status, {"error": str(e)})
            return self.not_found(api=True)
        if p["anon"]:
            return self.json(401, {"error": "Anmeldung oder API-Schlüssel nötig."})
        if self.cross_site():
            return self.json(403, {"error": "Anfrage von fremder Seite abgelehnt."})
        try:
            if path == "/api/v1/releases" and method == "POST":
                return self.publish(p)
            if path.startswith("/api/v1/reviews/") and method == "POST":
                return self.review_post(p, path[len("/api/v1/reviews/"):].strip("/"))
            if path.startswith("/api/v1/") and self.entries_api().serve(
                    p, method, path[len("/api/v1/"):].strip("/").split("/")):
                return None
            if path.startswith("/api/v1/assets/") and path.endswith("/reports") and method == "POST":
                return self.report_api(p, unquote(path[len("/api/v1/assets/"):-len("/reports")]))
            if path.startswith("/my/assets/") and path.endswith("/report") and method == "POST":
                return self.report_form(p, "/my", unquote(path[len("/my/assets/"):-len("/report")]))
            if path.startswith("/api/v1/assets/"):
                return self.asset_write(p, method, path[len("/api/v1/assets/"):].strip("/").split("/"))
            if path.startswith("/my/assets/") and path.endswith("/talk") and method == "POST":
                return self.talk(p, unquote(path[len("/my/assets/"):-len("/talk")]))
            if path.startswith("/my/assets/") and path.endswith("/request") and method == "POST":
                return self.request_access(p, unquote(path[len("/my/assets/"):-len("/request")]))
            if path.startswith("/my/ideas/") and method == "POST":
                return ideas.post(self, M, B, p, path, {"max_bytes": MAX_BYTES, "check_file": check_file}, self.idea_limits())
            if path.startswith("/my/manage/") and method == "POST":
                return self.manage_form(p, path)
            if path.startswith("/admin/") and method == "POST":
                if not access.is_admin(p):
                    return self.not_found()
                return self.admin_form(p, path)
        except db.Refused as e:
            back = None
            if path.startswith("/admin/vendor"):
                vid = path[len("/admin/vendors/"):].split("/")[0] if path.startswith("/admin/vendors/") else ""
                back = "/admin/vendors" + (f"/{vid}" if vid else "")
            elif path.startswith("/admin/assets/"):
                back = f"/admin/assets/{path[len('/admin/assets/'):].split('/')[0]}"
            elif path.startswith(("/admin/landscape", "/admin/category", "/admin/facet")):
                back = "/admin/taxonomy"
            elif path.startswith("/admin/settings"):
                back = "/admin/settings"
            elif path.startswith("/admin/reports/"):
                back = f"/admin/reports/{path[len('/admin/reports/'):].split('/')[0]}"
            elif path.startswith(("/admin/review", "/admin/approve")):
                back = "/admin/reviews"
                m = getattr(self, "form_back", "")
                back = m.split("?")[0] if m else back
            elif path.startswith("/admin/request"):
                back = "/admin/requests"
            elif path.startswith(("/admin/grant", "/admin/revoke", "/admin/publisher")):
                back = "/admin/rights"
            elif path == "/admin/asset":
                back = "/admin/assets"
            elif path.startswith("/admin/"):
                back = "/admin"
            elif path.startswith("/my/manage/"):
                back = "/my/manage"
            elif path.startswith("/my/assets/"):
                aid = path[len("/my/assets/"):].split("/")[0]
                return self.send(303, "", extra={"Location": f"/my/assets/{aid}?err=1&m=" + quote(str(e))})
            if back:
                return self.send(303, "", extra={"Location": f"{back}?err=1&m=" + quote(str(e))})
            return self.json(e.status, {"error": str(e)})
        return self.not_found(api=True)

    # -- Einchecken (§6, §15.8.2, §15.8.4, §15.8.5) ----------------------------------
    def publish(self, p):
        if not access.may_publish_anything(p, M.publishers()):
            # wegwerfen, nicht aufheben: ungelesen käme der Satz oft nicht an
            left = min(int(self.headers.get("Content-Length") or 0), MAX_BYTES + 1024 * 1024)
            while left > 0:
                got = len(self.rfile.read(min(left, 65536)))
                left = left - got if got else 0
            self.close_connection = True
            return self.json(403, {"error": "Du darfst hier nichts veröffentlichen."})
        files = {}
        try:
            try:
                fields, files = multipart.parse(
                    self.rfile, self.headers.get("Content-Type", ""),
                    int(self.headers.get("Content-Length") or 0),
                    MAX_BYTES + 1024 * 1024, tmpdir=B.tmp_dir())
            except multipart.MultipartError as e:
                raise db.Refused(400, str(e))
            up = files.get("file")
            if not up:
                raise db.Refused(400, "Es kam keine Datei an (Feld „file“).")
            typ = (fields.get("type") or "oaap-app").strip()
            if typ not in TYPES:
                raise db.Refused(400, f"Den Asset-Typ „{typ}“ gibt es hier nicht.")
            lang = (fields.get("lang") or DEFAULT_LANG).strip().lower()
            if not db.LANG_RE.match(lang):
                raise db.Refused(400, "lang ist ein Sprachkürzel wie en oder de.")
            chans = [c.strip() for c in (fields.get("channels") or "").split(",") if c.strip()]
            for ch in chans:
                M.check_channel(ch)
            notes = fields.get("notes") or ""
            try:
                notes_i18n = json.loads(fields.get("notes_i18n") or "{}")
            except ValueError:
                raise db.Refused(400, "notes_i18n ist JSON {sprache: text}.")
            name = os.path.basename(up.get("filename") or "file")
            try:
                secretguard.scan_text(notes, "Release-Notizen")
                secretguard.scan_value(notes_i18n, "Release-Notizen")
                if typ == "oaap-app":
                    try:
                        info = zipinfo.read(up["path"], MAX_BYTES)
                    except zipinfo.PackageError as e:
                        raise db.Refused(400, str(e))
                    secretguard.scan_zip(up["path"])
                    app = info["app"]
                    aid, version = app["id"], app["version"]
                    title, summary, desc = app["name"], app["description"][:300], app["description"]
                    media = "application/zip"
                    name = f"{aid}-{version}.zip"
                elif typ == "oaap-profile":
                    try:
                        prof = profileinfo.read(up["path"])
                    except profileinfo.ProfileError as e:
                        raise db.Refused(400, str(e))
                    secretguard.scan_profile(prof)
                    aid, version = prof["id"], prof["version"]
                    title = str(prof.get("title") or aid)[:120]
                    desc = str(prof.get("description") or "")
                    summary = desc[:300]
                    media = "application/json"
                    name = f"{aid}-{version}.json"
                elif typ == "oaap-content":                 # RFC-0161 Stufe 3
                    try:
                        pack = contentinfo.read(up["path"])
                    except contentinfo.ContentError as e:
                        raise db.Refused(400, str(e))
                    secretguard.scan_zip(up["path"])
                    aid, version, title = pack["id"], pack["version"], pack["title"]
                    summary, desc = pack["summary"][:300], pack["summary"]
                    media = "application/zip"
                    name = f"{aid}-{version}.zip"
                else:
                    aid = (fields.get("asset") or "").strip()
                    version = (fields.get("version") or "").strip()
                    if not db.ID_RE.match(aid):
                        raise db.Refused(400, "asset fehlt oder ist keine gültige Kennung.")
                    if not db.VERSION_RE.match(version):
                        raise db.Refused(400, "version fehlt oder ist keine Version wie 1.2.3.")
                    name, media = check_file(up)
                    title, summary, desc = (fields.get("title") or aid)[:120], "", ""
                secretguard.scan_value([title, summary, desc], "Texte aus dem Paket")
            except secretguard.Leak as e:
                raise leak(e)
            ents_pub = M.publishers()
            if not access.can_publish(p, aid, None, ents_pub):
                raise db.Refused(403, f"Du darfst in „{aid}“ nicht veröffentlichen.")
            for ch in chans:
                if not access.can_publish(p, aid, ch, ents_pub):
                    raise db.Refused(403, f"Du darfst „{aid}“ nicht in „{ch}“ legen.")
            a = M.asset(aid)
            if a and a["type"] != typ:
                raise db.Refused(409, f"„{aid}“ ist ein Asset vom Typ {a['type']}, nicht {typ}.")
            sha, size = B.put_file(up["path"])
            files.pop("file", None)
            if not a:
                M.create_asset(aid, typ, title, summary, desc, p["user"], lang)
            rel, created = M.add_release(aid, version, sha, size, name, media, notes, p["user"],
                                         "pending" if REVIEW else "approved", notes_i18n)
            if created and REVIEW:
                M.open_review("release", aid, version, p["user"],
                              {"gate": "passed", "type": typ, "sha256": sha, "size": size})
            for ch in chans:
                M.place(aid, version, ch, p["user"])
            rel = M.release(aid, version)
            return self.json(201 if created else 200,
                             {"asset": aid, "version": version, "sha256": sha, "size": size,
                              "created": created, "review": rel.get("review") or "approved",
                              "channels": rel["channels"]})
        finally:
            multipart.cleanup(files)

    def request_access(self, p, aid):
        a = M.asset(aid)
        if not a or not access.can_see(p, a, M.entitlements(aid)):
            return self.not_found()
        form = {k: v[0].strip() for k, v in parse_qs(self.body_bytes().decode("utf-8", "replace")).items()}
        ch = form.get("channel", "")
        _rid, new = M.request_access(aid, p["user"], [ch] if ch else [], form.get("note", ""))
        c = self.ctx(p, "/my")
        msg = ("Request sent. The operator decides; you will see the answer here."
               if c.ul == "en" else "Anfrage gestellt. Der Betreiber entscheidet; du siehst die Antwort hier.")
        if not new:
            msg = "Your open request was updated." if c.ul == "en" else "Deine offene Anfrage ist ergänzt."
        return self.send(303, "", extra={"Location": f"/my/assets/{quote(aid)}?m=" + quote(msg)})

    def take_image(self, p, aid, role_default="screenshot", target=None):
        """Ein Bild aus einem multipart-Formular annehmen -> (sha, role). Metadaten
        werden VOR dem Ablegen entfernt; die Prüfsumme gilt dem bereinigten Bild."""
        files = {}
        try:
            try:
                fields, files = multipart.parse(
                    self.rfile, self.headers.get("Content-Type", ""),
                    int(self.headers.get("Content-Length") or 0),
                    images.MAX_IMAGE_BYTES + 64 * 1024, tmpdir=B.tmp_dir())
            except multipart.MultipartError as e:
                raise db.Refused(400, str(e))
            up = files.get("file")
            if not up:
                raise db.Refused(400, "Es kam keine Datei an (Feld „file“).")
            try:
                mt = images.check(up["path"], up["bytes"])
                images.strip_metadata(up["path"], mt)
            except images.ImageRefused as e:
                raise db.Refused(400, str(e))
            role = (fields.get("role") or role_default).strip()
            sha, size = B.put_file(up["path"])
            files.pop("file", None)
            if target:
                target(sha)
            else:
                M.add_image(aid, sha, mt, size, role, p["user"])
            return sha, role
        finally:
            multipart.cleanup(files)

    def drop_image(self, p, aid, sha):
        M.remove_image(aid, sha, p["user"])
        if M.blob_unreferenced(sha) and not M.is_logo(sha):
            B.delete(sha)

    def listing_changed(self, p, aid, what):
        """Listing-Review (§15.8.5): sichtbar sofort, geprüft danach -- nicht für den
        Betreiber im Browser (der ist schon ein Mensch)."""
        if REVIEW and not access.is_admin(p):
            M.open_review("listing", aid, "", p["user"], {"gate": "passed"}, what)

    def asset_write(self, p, method, parts):
        aid = unquote(parts[0]) if parts else ""
        a = M.asset(aid)
        if not a or not access.can_see(p, a, M.entitlements(aid)):
            return self.not_found(api=True)
        if a["type"] == "entry":
            raise db.Refused(409, f"„{aid}“ ist ein Eintrag; er wird unter /api/v1/entries/{aid} gepflegt.")
        pubs = M.publishers()
        if len(parts) >= 2 and parts[1] == "images":
            if not access.can_publish(p, aid, None, pubs):
                raise db.Refused(403, f"Du darfst „{aid}“ nicht ändern.")
            if len(parts) == 2 and method == "POST":
                sha, role = self.take_image(p, aid)
                self.listing_changed(p, aid, "images")
                return self.json(201, {"asset": aid, "sha256": sha, "role": role})
            if len(parts) == 3 and method == "DELETE":
                self.drop_image(p, aid, parts[2])
                return self.json(200, {"asset": aid, "removed": parts[2]})
            return self.not_found(api=True)
        if len(parts) == 1 and method == "PUT":
            if not access.can_publish(p, aid, None, pubs):
                raise db.Refused(403, f"Du darfst „{aid}“ nicht ändern.")
            try:
                doc = json.loads(self.body_bytes(512 * 1024) or b"{}")
            except ValueError:
                raise db.Refused(400, "kein JSON")
            if not isinstance(doc, dict):
                raise db.Refused(400, "ein JSON-Objekt erwartet")
            if ("visibility" in doc or "free_channels" in doc or "featured" in doc) and not access.is_admin(p):
                raise db.Refused(403, "Sichtbarkeit, freie Kanäle und „Empfohlen“ setzt der Betreiber.")
            try:
                secretguard.scan_value(doc, "Asset")
            except secretguard.Leak as e:
                raise leak(e)
            M.update_asset(aid, doc, p["user"])
            self.listing_changed(p, aid, ",".join(sorted(k for k in doc if k != "lang")))
            return self.json(200, asset_view(p, M.asset(aid), M.entitlements(aid), detail=True))
        if len(parts) == 5 and parts[1] == "releases" and parts[3] == "channels":
            version, ch = unquote(parts[2]), unquote(parts[4])
            if not access.can_publish(p, aid, ch, pubs):
                raise db.Refused(403, f"Du darfst „{aid}“ nicht in „{ch}“ legen.")
            if method == "POST":
                M.place(aid, version, ch, p["user"])
            elif method == "DELETE":
                M.unplace(aid, version, ch, p["user"])
            else:
                return self.not_found(api=True)
            return self.json(200, {"asset": aid, "version": version,
                                   "channels": (M.release(aid, version) or {}).get("channels", [])})
        if len(parts) == 4 and parts[1] == "releases" and parts[3] == "yank" and method == "POST":
            if not access.can_publish(p, aid, None, pubs):
                raise db.Refused(403, f"Du darfst „{aid}“ nicht zurückrufen.")
            try:
                doc = json.loads(self.body_bytes() or b"{}")
            except ValueError:
                raise db.Refused(400, "kein JSON")
            M.yank(aid, unquote(parts[2]), (doc or {}).get("reason", ""), p["user"])
            return self.json(200, {"asset": aid, "version": unquote(parts[2]), "yanked": True})
        return self.not_found(api=True)

    # -- Partner light (§15.8.9) -----------------------------------------------------
    def manage_form(self, p, path):
        form = {k: (v if isinstance(v, str) else v[0]).strip() for k, v in self.form().items()}
        pubs = M.publishers()

        def own(aid):
            if not M.asset(aid) or not access.can_manage(p, aid, pubs):
                raise db.Refused(403, "Das darfst du nur für Assets, in die du einstellen darfst.")

        def check_chans(aid, chans):
            for ch in chans:
                if ch != "*" and not access.can_publish(p, aid, ch, pubs):
                    raise db.Refused(403, f"Den Kanal „{ch}“ darfst du für „{aid}“ nicht vergeben.")
                if ch == "*" and not access.can_publish(p, aid, "*", pubs) and not access.is_admin(p):
                    raise db.Refused(403, "Alle Kanäle darfst du nicht vergeben; nenne deine Kanäle.")

        def own_chans(aid):
            return [ch for ch in M.channels if access.can_publish(p, aid, ch, pubs)]

        chans = [c.strip() for c in form.get("channels", "").split(",") if c.strip()]
        if path == "/my/manage/grant":
            aid = form.get("asset", "")
            own(aid)
            chans = chans or own_chans(aid)
            check_chans(aid, chans)
            M.grant(form.get("kind"), form.get("name"), aid, chans, p["user"], note="Partner")
            msg = "Berechtigt."
        elif path == "/my/manage/revoke":
            e = next((x for x in M.entitlements() if str(x["id"]) == form.get("id", "")), None)
            if not e:
                raise db.Refused(404, "Diese Berechtigung gibt es nicht.")
            own(e["asset"])
            M.revoke(e["id"], p["user"])
            msg = "Entzogen."
        elif path == "/my/manage/request":
            r = next((x for x in M.requests("open") if str(x["id"]) == form.get("id", "")), None)
            if not r:
                raise db.Refused(404, "Diese offene Anfrage gibt es nicht.")
            own(r["asset"])
            answer = form.get("answer", "")
            try:
                secretguard.scan_text(answer, "Antwort")
            except secretguard.Leak as e:
                raise leak(e)
            if form.get("do") == "grant":
                chans = chans or [c for c in json.loads(r["channels"] or "[]") if c != "*"] or own_chans(r["asset"])
                check_chans(r["asset"], chans)
                M.decide_request(r["id"], True, p["user"], chans, answer)
                msg = "Freigeschaltet."
            else:
                M.decide_request(r["id"], False, p["user"], answer=answer)
                msg = "Abgelehnt."
        else:
            return self.not_found()
        return self.redirect(_back(form, "/my/manage", ("/my/manage",)), msg)

    # -- Verwaltung ----------------------------------------------------------------------
    def vendor_form(self, p, path):
        """Urheber anlegen, Rechte, Benutzer, Freigabe des Profils (nur der Betreiber)."""
        parts = [unquote(x) for x in path[len("/admin/vendors"):].strip("/").split("/") if x]
        form = self.form(512 * 1024)
        texts = {}
        for code in ("en", "de"):
            f = {k: form[f"{k}_{code}"] for k in ("title", "summary", "description") if f"{k}_{code}" in form}
            if f:
                texts[code] = f
        try:
            secretguard.scan_value(texts, "Urheber")
        except secretguard.Leak as e:
            raise leak(e)
        if not parts:
            vid = form.get("id", "").strip().lower()
            entries.add_vendor(M, vid, texts, p["user"])
            return self.redirect(f"/admin/vendors/{quote(vid)}", "Angelegt. Jetzt fehlt der Benutzer, der pflegt.")
        vid, act = parts[0], (parts[1] if len(parts) == 2 else "")
        if not entries.vendor(M, vid):
            return self.not_found()
        back, msg = f"/admin/vendors/{quote(vid)}", "Gespeichert."
        if act == "rights":
            entries.set_vendor_rights(M, vid, form.get("may_publish"), form.get("may_categorize"), p["user"],
                                      form.get("need_image"), form.get("quota_mb"))
        elif act == "texts":
            entries.save_profile(M, vid, {"texts": texts}, p["user"], True)
        elif act == "member":
            entries.add_member(M, vid, form.get("name"), p["user"])
        elif act == "member-remove":
            entries.remove_member(M, vid, form.get("name"), p["user"])
            msg = "Entfernt."
        elif act == "profile":
            had = entries.logos(M, vid)
            entries.decide_profile(M, vid, form.get("do") == "accept", p["user"])
            self.entries_api().gc(had)
            msg = "Übernommen." if form.get("do") == "accept" else "Verworfen."
        elif act == "remove":
            entries.delete_vendor(M, vid, p["user"])
            back, msg = "/admin/vendors", "Gelöscht."
        else:
            return self.not_found()
        return self.redirect(back, msg)

    def admin_form(self, p, path):
        if path == "/admin/vendors" or path.startswith("/admin/vendors/"):
            return self.vendor_form(p, path)
        if path.startswith("/admin/assets/"):
            return self.admin_asset(p, path)
        for table in ("landscape", "category"):
            if path.startswith(f"/admin/{table}-logo/"):
                rid = unquote(path[len(f"/admin/{table}-logo/"):])
                self.take_image(p, None, target=lambda sha, t=table, r=rid: M.set_logo(t, r, sha, p["user"]))
                return self.send(303, "", extra={"Location": "/admin/taxonomy?m=" + quote("Logo gesetzt.")})
        if path == "/admin/settings-logo":
            self.take_image(p, None, target=lambda sha: M.set_setting("logo", sha, p["user"]))
            return self.send(303, "", extra={"Location": "/admin/settings?m=" + quote("Logo gesetzt.")})
        raw = self.form()
        form = {k: (v if isinstance(v, str) else v[0]).strip() for k, v in raw.items()}
        chans = [c.strip() for c in form.get("channels", "").split(",") if c.strip()]
        back = "/admin"
        if path == "/admin/approve":
            n, bad = self.approve_many(p, raw.get("id") or [])
            to = _back(form, "/admin/reviews", ("/admin",))
            msg = f"{n} freigegeben und sofort veröffentlicht." if n else "Nichts ausgewählt." if not bad else ""
            return self.send(303, "", extra={"Location": f"{to}?{'err=1&' if bad else ''}m=" + quote(
                " ".join([msg] + bad).strip()[:280])})
        if path.startswith("/admin/reports/"):
            r = reports.get(M, path[len("/admin/reports/"):])
            if not r:
                return self.not_found()
            reports.decide(M, r["id"], form.get("state", ""), form.get("answer"), p["user"])
            return self.redirect("/admin/reports", "Gespeichert.")
        if path == "/admin/grant":
            M.grant(form.get("kind"), form.get("name"), form.get("asset"), chans, p["user"])
            msg, back = "Berechtigt.", "/admin/rights"
        elif path == "/admin/revoke":
            M.revoke(form.get("id", "0"), p["user"])
            msg, back = "Entzogen.", "/admin/rights"
        elif path == "/admin/publisher":
            M.add_publisher(form.get("kind"), form.get("name"), form.get("pattern"), chans, p["user"])
            msg, back = "Erlaubt.", "/admin/rights"
        elif path == "/admin/publisher-remove":
            M.remove_publisher(form.get("id", "0"), p["user"])
            msg, back = "Entfernt.", "/admin/rights"
        elif path == "/admin/request-grant":
            M.decide_request(form.get("id", "0"), True, p["user"], chans or None, form.get("answer", ""))
            msg, back = "Freigeschaltet.", "/admin/requests"
        elif path == "/admin/request-reject":
            M.decide_request(form.get("id", "0"), False, p["user"], answer=form.get("answer", ""))
            msg, back = "Abgelehnt.", "/admin/requests"
        elif path == "/admin/asset":
            free = [c.strip() for c in form.get("free", "").split(",") if c.strip()]
            aid, mode, patch = form.get("asset", ""), form.get("mode", "anyone"), {"free_channels": free}
            # Unverändert heißt unverändert: Sonst verlöre „nur diese Personen“ beim Setzen der Kanäle seine Personen.
            if mode != access.visibility_of(M.asset(aid) or {})["mode"]:
                patch["visibility"] = {"mode": mode}
            M.update_asset(aid, patch, p["user"], operator=True)
            msg, back = "Gesetzt.", f"/admin/assets/{quote(form.get('asset', ''))}?tab=zugang"
        elif path == "/admin/facets-showroom":
            n = M.showroom_facets(p["user"])
            msg, back = f"{n} Werte angelegt." if n else "Alle vorgeschlagenen Merkmale gibt es schon.", "/admin/taxonomy"
        elif path == "/admin/facet-remove":
            M.delete_facet(form.get("id", ""), p["user"])
            msg, back = "Gelöscht.", "/admin/taxonomy"
        elif path in ("/admin/landscape", "/admin/category", "/admin/facet"):
            texts = {}
            for code in ("en", "de"):
                texts[code] = {"title": form.get(f"title_{code}", ""),
                               "description": form.get(f"description_{code}", "")}
            try:
                secretguard.scan_value(texts, "Texte")
            except secretguard.Leak as e:
                raise leak(e)
            sort = int(form.get("sort") or 100) if (form.get("sort") or "100").lstrip("-").isdigit() else 100
            if path == "/admin/landscape":
                M.set_landscape(form.get("id", "").lower(), texts, sort, p["user"])
            elif path == "/admin/facet":
                M.set_facet(form.get("id", "").lower(), texts, bool(form.get("multi")), sort, p["user"])
            else:
                M.set_category(form.get("id", "").lower(), form.get("landscape", db.DEFAULT_LANDSCAPE),
                               texts, sort, p["user"], form.get("facet") or None)
            msg, back = "Gespeichert.", "/admin/taxonomy"
        elif path == "/admin/landscape-remove":
            M.delete_landscape(form.get("id", ""), p["user"])
            msg, back = "Gelöscht.", "/admin/taxonomy"
        elif path == "/admin/category-remove":
            M.delete_category(form.get("id", ""), p["user"])
            msg, back = "Gelöscht.", "/admin/taxonomy"
        elif path == "/admin/settings":
            if form.get("public_pages_shown"):          # nur, wenn das Formular den Haken auch gezeigt hat
                M.set_setting("public_pages", "on" if form.get("public_pages") else "off", p["user"])
            if form.get("accent_reset"):
                M.set_setting("accent", "", p["user"])
            elif views.HEX_RE.match(form.get("accent", "")):
                M.set_setting("accent", form["accent"], p["user"])
            if form.get("reports_public_shown"):
                M.set_setting("reports_public", "on" if form.get("reports_public") else "off", p["user"])
            if form.get("people_add") in people.MODES:
                M.set_setting("people_add", form["people_add"], p["user"])
            if form.get("talk_shown"):
                M.set_setting("talk", "on" if form.get("talk") else "off", p["user"])
            if form.get("html_preview_shown"):
                M.set_setting("html_preview", "on" if form.get("html_preview") else "off", p["user"])
            rows = [r.strip() for r in form.get("rows", "").split(",") if r.strip() in views.ROWS]
            M.set_setting("rows", ",".join(rows), p["user"])
            if form.get("default_lang") in i18n.UI_LANGS:
                M.set_setting("default_lang", form["default_lang"], p["user"])
            msg, back = "Gespeichert.", "/admin/settings"
        elif path == "/admin/review":
            self.form_back = _back(form, "", ("/admin",))
            r = M.review(form.get("id", "0")) if form.get("id", "").isdigit() else None
            if not r:
                raise db.Refused(404, "Diesen Fall gibt es nicht.")
            M.decide_review(r["id"], form.get("verdict", ""), p["user"], "admin", form.get("summary", ""))
            msg, back = "Entschieden.", "/admin/reviews"
        elif path == "/admin/reviewer":
            M.add_reviewer(form.get("kind"), form.get("name"), p["user"])
            msg, back = "Prüfer hinzugefügt.", "/admin/reviews"
        elif path == "/admin/reviewer-remove":
            M.remove_reviewer(form.get("id", "0"), p["user"])
            msg, back = "Entfernt.", "/admin/reviews"
        else:
            return self.not_found()
        return self.redirect(_back(form, back, ("/admin",)), msg)

    def approve_many(self, p, ids):
        """Mehrere wartende Einträge auf einmal freigeben (§17, D18). -> (Anzahl, was nicht ging)."""
        n, bad = 0, []
        for rid in [ids] if isinstance(ids, str) else ids:
            r = M.review(rid) if rid.isdigit() else None
            if not r or r["kind"] != "entry":
                bad.append(f"Fall {rid[:10]} gibt es nicht.")
                continue
            try:
                M.decide_review(r["id"], "approve", p["user"], "admin")
                n += 1
            except db.Refused as e:
                bad.append(f"{r['asset']}: {e}")
        return n, bad

    def edit_entry(self, p, a, form, first):
        """Der Betreiber verbessert einen Eintrag im Browser (§17, D25): derselbe Entwurf wie der der
        KI, mit `rev` gegen gleichzeitige Änderungen."""
        langs = [x for x in first.get("langs", "").split(",") if db.LANG_RE.match(x)]
        cats = form.get("categories") or []
        patch = {"texts": _edit_texts(first, langs), "tags": [t.strip() for t in first.get("tags", "").split(",") if t.strip()],
                 "categories": [cats] if isinstance(cats, str) else cats}
        # eine Sprache, die es nicht gab und die leer blieb, soll auch nicht entstehen
        have = entries.entry(M, a["id"])["draft_doc"]["texts"]
        patch["texts"] = {k: (v if any(x.strip() for x in v.values()) else None) for k, v in patch["texts"].items()
                          if k in have or any(x.strip() for x in v.values())}
        secretguard.scan_value(patch, "Eintrag")
        rev = first.get("rev", "")
        entries.save(M, a["id"], patch, p["user"], int(rev) if rev.isdigit() else -1)
        if first.get("do") != "publish":
            return "Entwurf gespeichert. Sichtbar wird er erst mit dem Veröffentlichen."
        note = first.get("note", "").strip()
        rel, new = entries.publish(M, a["id"], None, {"de": note} if note else {}, p["user"], True, gate=False)
        return f"Fassung {rel['version']} veröffentlicht." if new else "Nichts geändert, keine neue Fassung."

    def admin_asset(self, p, path):
        parts = path[len("/admin/assets/"):].split("/")
        aid, action = unquote(parts[0]), (parts[1] if len(parts) > 1 else "")
        a = M.asset(aid)
        if not a:
            return self.not_found()
        lang, tab = "en", "texte"
        if a["type"] == "entry" and action not in ("withdraw", "featured", "edit"):
            raise db.Refused(409, "Ein Eintrag wird von seinem Urheber gepflegt.")
        if action == "image":
            self.take_image(p, aid)
            msg, tab = "Bild aufgenommen.", "bilder"
        else:
            form = self.form(512 * 1024)
            first = {k: (v if isinstance(v, str) else v[0]) for k, v in form.items()}
            try:
                if action == "texts":
                    lang = first.get("lang", "en")
                    texts = {lang: {k: first.get(k, "") for k in db.TEXT_FIELDS}}
                    secretguard.scan_value(texts, "Texte")
                    M.update_asset(aid, {"texts": texts}, p["user"])
                    msg = "Texte gespeichert."
                elif action == "meta":
                    as_list = lambda k: ([form[k]] if isinstance(form.get(k), str) else form.get(k) or [])  # noqa: E731
                    links = _links_from_text(first.get("links", ""))
                    secretguard.scan_value([first.get("tags", ""), first.get("publisher", ""),
                                            first.get("license", ""), links], "Asset")
                    M.update_asset(aid, {"tags": first.get("tags", ""),
                                         "landscapes": as_list("landscapes"),
                                         "categories": as_list("categories"),
                                         "featured": bool(first.get("featured")),
                                         "publisher": first.get("publisher", ""),
                                         "license": first.get("license", ""),
                                         "links": links}, p["user"])
                    if "vendor" in first and first["vendor"] != (a.get("vendor") or ""):
                        M.set_vendor(aid, first["vendor"], p["user"])
                    msg, tab = "Gespeichert.", "merkmale"
                elif action == "image-remove":
                    self.drop_image(p, aid, first.get("sha", ""))
                    msg, tab = "Bild entfernt.", "bilder"
                elif action == "edit" and a["type"] == "entry":
                    tab = "bearbeiten"
                    msg = self.edit_entry(p, a, form, first)
                elif action == "withdraw" and a["type"] == "entry":
                    entries.withdraw(M, aid, first.get("version") or None, first.get("reason", ""), p["user"])
                    msg, tab = "Zurückgezogen.", "fassungen"
                elif action == "featured" and a["type"] == "entry":
                    M.update_asset(aid, {"featured": bool(first.get("featured"))}, p["user"])
                    msg, tab = "Gespeichert.", "zugang"
                else:
                    return self.not_found()
            except secretguard.Leak as e:
                raise leak(e)
        return self.send(303, "", extra={"Location": f"/admin/assets/{quote(aid)}?tab={tab}&lang={lang}&m="
                                                     + quote(msg)})


def _edit_texts(first, langs):
    """Die Textfelder eines Formulars je Sprache; ein Browser schickt Zeilenenden als CRLF."""
    return {code: {k: first.get(f"{k}_{code}", "").replace("\r\n", "\n") for k in db.TEXT_FIELDS} for code in langs}


def _links_from_text(text):
    out = []
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        label, _, url = line.rpartition("|") if "|" in line else ("", "", line)
        out.append({"label": label.strip() or url.strip(), "url": url.strip()})
    return out


def _back(form, default, prefixes):
    """Wohin nach einem Formular: das Feld back, wenn es ein eigener Weg ist."""
    v = str(form.get("back") or "")
    if v.startswith(prefixes) and "//" not in v and "\\" not in v and not any(ch in v for ch in "\r\n"):
        return v
    return default


# ------------------------------------------------------------- MCP-Tür ---
# RFC-0118 §9, RFC-0073: lesen, was die Person auch auf den Seiten sieht.
# Dieselbe Regel (access.py) wie Liste, Detailseite und „Meine Assets“;
# keine Datei-Inhalte, keine Schlüssel. Schreibende Werkzeuge gibt es nicht.
DOOR = chatview.ViewDoor(
    "oaap-marketplace", VERSION,
    "Der Marktplatz des Mandanten: Einträge, Ideen und Assets (OAAP-Apps, Aufbau-Vorlagen, Dateien) suchen, lesen "
    "und als Karten zeigen, so wie die Person sie im Katalog sieht. Betreiber und Partner sehen offene "
    "Freischalt-Anfragen; entschieden wird in der Verwaltung, nicht hier.")
MAX_HITS, MAX_ANSWER, MAX_SHOW = 25, 9000, 6      # der Chat schneidet bei 12000 Zeichen ab


def _principal(who):
    """Die Person aus der Tür als Prinzipal von access.py -- wie im Browser."""
    if not who.get("user"):
        return access.ANON
    return {"anon": False, "user": who["user"], "groups": frozenset(), "roles": frozenset(who.get("roles") or [])}


def _lang(args):
    lang = str(args.get("sprache") or "de")[:2].lower()
    return lang if db.LANG_RE.match(lang) else DEFAULT_LANG


def own_address():
    """Die Adresse für Links in einer Chat-Antwort. Eine Anfrage an die Tür kommt vom Gateway, nicht vom
    Browser: ihr Host taugt dafür nicht."""
    fixed = (os.environ.get("MARKET_PUBLIC_URL") or "").strip().rstrip("/")
    return fixed or (OWN_ORIGINS[0] if OWN_ORIGINS else "")      # der erste Name ist der kanonische


def _title(row, lang):
    return db.resolve(row.get("texts_map") or {}, lang).get("title") or row["id"]


def _named(ids, lang):
    """{Merkmal: [Werte]} mit Namen statt Kennungen -- so liest es das Modell und die Person."""
    cats = {c["id"]: c for c in M.categories()}
    facets = {f["id"]: f for f in M.facets()}
    return {_title(facets[f], lang): [_title(cats[c], lang) for c in vals]
            for f, vals in views.facet_groups(M, ids).items()}


def _values(args):
    """(Kennungen, unbekannte, mehrdeutige) aus `merkmale` (Kennung, Name oder „Merkmal: Wert“, jede Sprache)
    und dem älteren `kategorie`."""
    raw = args.get("merkmale")
    raw = [str(x) for x in raw] if isinstance(raw, list) else str(raw or "").split(",")
    raw += str(args.get("kategorie") or "").split(",")
    facets = {f["id"]: {f["id"]} | {str(t.get("title") or "").lower() for t in f["texts_map"].values()} for f in M.facets()}
    got, unknown, unclear = [], [], []
    for w in [x.strip()[:80] for x in raw if x.strip()][:20]:
        def match(low, facet=""):
            return [c for c in M.categories() if (not facet or facet in facets.get(c["facet"], ()))
                    and (c["id"] == low or low in {str(t.get("title") or "").lower() for t in c["texts_map"].values()})]
        low = w.lower()
        hit = match(low)
        if not hit and ":" in low:
            facet, _, val = low.partition(":")
            hit = match(val.strip(), facet.strip())
        if len(hit) == 1:
            got.append(hit[0]["id"])
        else:
            (unclear if hit else unknown).append(w if not hit else f"{w}: " + ", ".join(c["id"] for c in hit))
    return got, unknown, unclear


def _short(p, a, ents, lang):
    v = asset_view(p, a, ents, lang=lang, origin=own_address())
    out = {"id": v["id"], "title": v["title"], "summary": v["summary"], "content": v["content"],
           "merkmale": _named(v["categories"], lang), "publisher": v["publisher"], "tags": v["tags"],
           "versions": {ch: x["version"] for ch, x in v["channels"].items()},
           "obtainable": sorted(ch for ch, x in v["channels"].items() if x["obtainable"]), "state": v["state"]}
    if own_address():
        out["url"] = f"{own_address()}{'' if p['anon'] else '/my'}/assets/{quote(v['id'])}"
        if v.get("preview_url"):
            out["try_url"] = v["preview_url"]
    out["contacts"] = [x["name"] + (f" ({x['role']})" if x["role"] else "") for x in v.get("contacts") or []]
    return {k: x for k, x in out.items() if x not in ("", [], {})}


@DOOR.tool("marketplace_search", "Marktplatz durchsuchen",
           "Sucht Einträge, Ideen und Assets im Marktplatz. Gib als q die Worte der Frage weiter, gern die ganze "
           "Frage; auch die Werte der Merkmale (z. B. Branche, Abteilung, Reifegrad) werden durchsucht. Liefert nur, "
           "was die Person sehen darf. match=all: alle Suchwörter treffen zu, match=some: nur einige.",
           {"q": {"type": "string", "description": "Suchwörter oder die ganze Frage; leer = alle"},
            "merkmale": {"type": "array", "items": {"type": "string"},
                         "description": "Meist weglassen. Nur setzen, wenn die Person „nur …“ sagt, mit genau ihrem Wort. "
                                        "Werte desselben Merkmals sind Alternativen, verschiedene Merkmale gelten "
                                        "zusammen. Welche es gibt, steht in der Antwort."},
            "landschaft": {"type": "string", "description": "Kennung einer Landschaft, z. B. oaap"},
            "inhalt": {"type": "string", "description": "entry, app, template, pdf, json, image, text, archive oder file"},
            "sprache": {"type": "string", "description": "Sprache der Texte, z. B. de oder en"}})
def _mcp_search(args, who):
    p, lang = _principal(who), _lang(args)
    cats, unknown, unclear = _values(args)
    chosen = dict(chosen_of({"ls": [str(args.get("landschaft") or "")], "content": [str(args.get("inhalt") or "")]}),
                  **({"cat": cats} if cats else {}))
    q = str(args.get("q") or "")[:MAX_Q]
    items, facets, words = views.ranked(M, p, q, chosen)
    loose, more = False, []
    if cats and words:
        # Ein kleines Modell rät gern Merkmale dazu; die Antwort sagt, was sie ausschließen.
        found = views.ranked(M, p, q, {k: v for k, v in chosen.items() if k != "cat"})
        if found[0] and not items:
            (items, facets, words), loose = found, True
        else:
            have = {a["id"] for a, _e, _h in items}
            more = [(a, e) for a, e, hit in found[0] if a["id"] not in have and hit >= found[2]["seen"]][:5]
    cat_map = {c["id"]: c for c in M.categories()}
    values = {}
    for cid, n in facets["cat"]:
        f = cat_map[cid]["facet"]
        values.setdefault(_title(next(x for x in M.facets() if x["id"] == f), lang), {})[_title(cat_map[cid], lang)] = n
    out = {"count": len(items), "shown": 0, "assets": []}
    room = MAX_ANSWER - len(json.dumps(values, ensure_ascii=False)) - (2500 if more else 0)
    for a, e, hit in items[:MAX_HITS]:
        x = _short(p, a, e, lang)
        if words:
            x["match"] = "all" if hit >= words["seen"] else "some"
        room -= len(json.dumps(x, ensure_ascii=False)) + 2
        if room < 0 and out["assets"]:
            break
        out["assets"].append(x)
    out["shown"] = len(out["assets"])
    out["merkmale"] = values
    said = []
    if words:
        gone = [w for w in words["all"] if w not in words["seen"]]
        if gone:
            out["not_found"] = gone
            said.append("Zu den Wörtern in not_found gibt es nichts; sag das.")
        if any(x["match"] == "some" for x in out["assets"]):
            said.append("Treffer mit match=some enthalten nur einige davon; nenne sie nur, wenn sie wirklich passen.")
    if loose:
        out["without_merkmale"] = True
        said.append("Mit " + " und ".join(_title(cat_map[c], lang) for c in cats) + " gibt es dazu nichts. Das hier sind die "
                    "Treffer ohne diese Merkmale; hat die Person die Einschränkung verlangt, sag ihr das.")
    if more:
        out["excluded_by_merkmale"] = [{k: x[k] for k in ("id", "title", "merkmale", "url") if k in x}
                                       for x in (_short(p, a, e, lang) for a, e in more)]
        said.append("excluded_by_merkmale passt genauso zu den Suchworten und fehlt nur wegen der Merkmale; hat die Person "
                    "diese Einschränkung nicht verlangt, gehört es zur Antwort.")
    if unknown:
        out["unknown"] = unknown
        said.append("Die Werte in unknown gibt es nicht; danach wurde nicht gefiltert.")
    if unclear:
        out["ambiguous"] = unclear
        said.append("Die Werte in ambiguous gibt es mehrfach; danach wurde nicht gefiltert, nimm eine Kennung.")
    if len(items) > out["shown"]:
        said.append(f"Es gibt {len(items) - out['shown']} weitere; enger suchen.")
    if said:
        out["hinweis"] = " ".join(said)
    return out


def _seen(p, aid):
    """(Asset, Berechtigungen) oder (None, []) -- verborgen heißt: gibt es nicht."""
    a = M.asset(aid) if aid else None
    ents = M.entitlements(aid) if a else []
    return (a, ents) if a and access.can_see(p, a, ents) else (None, [])


def _picture(p, a):
    """(Prüfsumme, Typ) des Bildes für die Karte, wenn es durch den Chat passt, sonst (None, None)."""
    for sha in (a.get("screenshots_list") or [])[:1]:
        row, size = M.image_row(a["id"], sha), B.stat(sha)
        if row and size and size <= entries.MAX_CHAT_IMAGE:
            return sha, row["media_type"]
    return None, None


@DOOR.view_tool("marketplace_show", "Einträge als Karten zeigen",
                "Zeigt der Person ausgewählte Einträge als Karten mit Bild, Merkmalen und Knöpfen zum Öffnen. Ruf es "
                "nach marketplace_search einmal mit den Kennungen auf, die wirklich passen (höchstens "
                f"{MAX_SHOW}, das Beste zuerst).",
                {"ids": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SHOW,
                         "description": "Kennungen (id) aus marketplace_search"},
                 "sprache": {"type": "string", "description": "Sprache der Texte, z. B. de oder en"}},
                required=("ids",), uri=chatview.CARDS)
def _mcp_show(args, who):
    p, lang = _principal(who), _lang(args)
    ids = args.get("ids")
    ids = [str(x) for x in ids] if isinstance(ids, list) else str(ids or "").split(",")
    ids = list(dict.fromkeys(x.strip() for x in ids if x.strip()))
    if not ids:
        raise mcpdoor.Refused("ids fehlt: die Kennungen nennt marketplace_search.")
    shown, gone = [], []
    for aid in ids[:MAX_SHOW]:
        a, ents = _seen(p, aid)
        if not a:
            gone.append(aid[:80])
            continue
        x = _short(p, a, ents, lang)
        shown.append(dict({k: x[k] for k in ("id", "title", "summary", "merkmale", "publisher", "contacts", "url", "try_url") if k in x},
                          picture=bool(_picture(p, a)[0])))
    if not shown:
        raise mcpdoor.Refused("Keinen dieser Einträge gibt es für dich. Die Kennungen nennt marketplace_search.")
    out = {"shown": shown, "hinweis": "Nenne jetzt je Eintrag den Titel als Link (url), den Reifegrad und in "
                                      "einem Halbsatz, warum er passt. Beschreibungen nicht wiederholen: Zeigt der Chat "
                                      "Karten, stehen sie dort."}
    if gone:
        out["unknown"] = gone
    if len(ids) > MAX_SHOW:
        out["left_out"] = ids[MAX_SHOW:MAX_SHOW + 20]
    return out


@DOOR.view_tool("marketplace_picture", "Bild einer Karte",
                "Das erste Bild eines Eintrags für die Karten im Chat. Nur für die Ansicht, nicht für das Modell.",
                {"id": {"type": "string", "description": "Kennung des Eintrags"}},
                required=("id",), uri=chatview.CARDS, visibility=["app"])
def _mcp_picture(args, who):
    p = _principal(who)
    a, _ents = _seen(p, str(args.get("id") or "").strip())
    sha, media = _picture(p, a) if a else (None, None)
    if not sha:
        raise mcpdoor.Refused("Dazu gibt es kein Bild für dich.")
    with B.open(sha) as f:
        return chatview.Content([{"type": "image", "data": base64.b64encode(f.read()).decode("ascii"), "mimeType": media}])


_mcp_picture.content = True


@DOOR.tool("marketplace_read", "Asset lesen",
           "Liest ein Asset mit Beschreibung, Fakten und Versionsverlauf -- nur, wenn die fragende "
           "Person es im Katalog sehen darf.",
           {"id": {"type": "string", "description": "Kennung des Assets"},
            "sprache": {"type": "string", "description": "Sprache der Texte, z. B. de oder en"}},
           required=("id",))
def _mcp_read(args, who):
    p = _principal(who)
    aid = str(args.get("id") or "").strip()
    a, ents = _seen(p, aid)
    if not a:
        raise mcpdoor.Refused(f"Ein Asset „{aid[:80]}“ gibt es für dich nicht.")
    v = asset_view(p, a, ents, detail=True, lang=_lang(args), origin=own_address())
    if "contacts" in v:                        # Name und Rolle; der Weg zur Person steht auf der Seite
        v["contacts"] = [{"name": x["name"], "role": x["role"]} for x in v["contacts"]]
    v.pop("texts", None)                       # alle Sprachen: zu viel; die gewählte steht oben
    return v


@DOOR.tool("marketplace_requests", "Offene Anfragen",
           "Listet offene Freischalt-Anfragen: dem Betreiber alle, wer in Assets einstellen darf, "
           "die Anfragen zu diesen Assets. Entschieden wird auf der Seite, nicht hier.",
           {"asset": {"type": "string", "description": "Nur die Anfragen zu diesem Asset (Kennung)"}})
def _mcp_requests(args, who):
    p = _principal(who)
    if p["anon"]:
        raise mcpdoor.Refused("Anfragen sieht nur, wer angemeldet ist.")
    admin = access.is_admin(p)
    pubs = M.publishers()
    only = str(args.get("asset") or "").strip()
    out = []
    for r in M.requests("open", only or None):
        if admin or access.can_manage(p, r["asset"], pubs):
            try:
                chans = json.loads(r["channels"] or "[]")
            except ValueError:
                chans = []
            out.append({"id": r["id"], "asset": r["asset"], "principal": r["principal"],
                        "channels": chans, "note": r.get("note") or "", "since": _date(r["at"])})
    if not out and not admin and not any(access.can_manage(p, a["id"], pubs) for a in M.assets()):
        raise mcpdoor.Refused("Anfragen sehen der Betreiber und wer in ein Asset einstellen darf.")
    return {"count": len(out), "requests": out}


DOOR.prompt("marketplace_find", "Asset finden",
            "Sucht im Marktplatz nach Assets zu einer Frage.",
            "Suche im Marktplatz mit marketplace_search nach Assets zu: {frage}. Nenne zu jedem Treffer "
            "Titel, Inhaltstyp, aktuelle Version und ob ich es laden darf. Lies bei Bedarf Details mit "
            "marketplace_read.", arguments=("frage",))
DOOR.prompt("ideen", "Ideen finden",
            "Sucht Ideen und Entwürfe zu einem Thema und zeigt die passenden als Karten.",
            "Gibt es Ideen zu: {thema}? Suche mit marketplace_search nach diesen Worten, wähle aus, was wirklich "
            "passt, und zeige es einmal mit marketplace_show. Sag dazu in ein bis drei Sätzen, warum es passt und "
            "wie weit die Ideen sind. Findest du nichts, sag das.", arguments=("thema",))
DOOR.prompt("marketplace_requests_review", "Offene Anfragen durchgehen",
            "Fasst die offenen Freischalt-Anfragen zusammen.",
            "Hole mit marketplace_requests die offenen Freischalt-Anfragen und fasse sie zusammen: wer, "
            "für welches Asset, welche Kanäle, welche Nachricht, seit wann. Lies zu jedem Asset mit "
            "marketplace_read nach, ob es frei, gesperrt oder in Prüfung ist. Entscheide nichts selbst -- "
            "freigeschaltet oder abgelehnt wird in der Verwaltung.")


def make_server(data_dir=None, port=PORT):
    global M, B
    d = data_dir or DATA_DIR
    os.makedirs(d, exist_ok=True)
    M = db.Market(os.path.join(d, "market.db"), CHANNELS)
    B = blobs.BlobStore(os.path.join(d, "blobs"))
    views.PACKAGE_CONTENTS = lambda sha: contentinfo.contents(B._path(sha))
    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def main():
    srv = make_server()
    print(f"marketplace {VERSION} on :{PORT}, data {DATA_DIR}, review {'on' if REVIEW else 'off'}",
          flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
