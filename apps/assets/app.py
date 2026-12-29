#!/usr/bin/env python3
"""Assets (RFC-0167 Stufen 1 und 2): Dinge, ihre Etiketten für Wand und Boden, und was sich beim Scannen öffnet.

    /e/<kennung>   ein gescanntes Etikett: ein Ziel sofort, mehrere als Seite. Groß oder klein ist egal.
                   Am Boden immer als Seite, dort gibt es „Im Raum ansehen“ (static/raum/).
    /  /a/<id>     jeder angemeldete Nutzer liest; Rolle keyuser oder admin bearbeitet und druckt
    /blatt         die Bögen

Nur Standardbibliothek; Daten in SQLite auf /data.
"""
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import appframe as af
import etikett
import views as v
from httpbody import BodyGuard
from sameorigin import OriginGuard
from store import MAX_PICTURE, Problem, Site, Store

VERSION = "0.6.0"
APP = "Assets"
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_FORM, MAX_FILE, MAX_PRINT = 512 * 1024, 64 << 20, 200
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
# Der Leser rechnet mit WebAssembly. Ein Worker folgt der Regel seiner eigenen Antwort, also darf es nur er.
READER_CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
JS = "text/javascript; charset=utf-8"
STATIC = {"page.js": JS, "raum/ansehen.js": JS, "raum/raum.js": JS, "raum/geometrie.mjs": JS, "raum/boden.mjs": JS, "raum/figur.mjs": JS,
          "raum/fein.js": JS, "raum/persona.js": JS, "raum/interview.mjs": JS, "raum/stimme.js": JS, "raum/werte.mjs": JS, "raum/quelle.js": JS, "raum/ton.js": JS, "raum/leser.js": JS, "raum/zxing.js": JS, "raum/zxing_reader.wasm": "application/wasm"}
IMAGE_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
BLANK = {"id": "", "title": "", "kind": "", "plate": [], "actions": [], "crop": 0, "state": "active", "picture": ""}


class Misses:
    """Wer viele unbekannte Kennungen probiert, wartet. Gültige Scans zählen nicht."""

    MOST, WINDOW = 30, 600

    def __init__(self):
        self.lock, self.all = threading.Lock(), {}

    def full(self, uid):
        with self.lock:
            self.all[uid] = [t for t in self.all.get(uid, []) if t > time.time() - self.WINDOW]
            return len(self.all[uid]) >= self.MOST

    def add(self, uid):
        with self.lock:
            if len(self.all) > 5000:
                self.all = {}
            self.all.setdefault(uid, []).append(time.time())


class Handler(OriginGuard, BodyGuard, BaseHTTPRequestHandler):
    server_version = "assets"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60
    who = None
    store = property(lambda self: self.server.store)

    def log_message(self, fmt, *a):
        # Nur Methode und Weg, nie die Abfrage, nie eine Person und nie die Kennung eines Etiketts.
        path = re.sub(r"(?i)^/(e|etikett)/.*", r"/\1/…", urlparse(self.path).path)[:200]
        sys.stdout.write(f"{self.command} {path!r} {a[1] if len(a) > 1 else ''}\n")

    # ------------------------------------------------------------- Helfer
    def send(self, status, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        for k, x in {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "Content-Security-Policy": CSP, "Referrer-Policy": "same-origin", "Content-Length": str(len(data)),
                     "Permissions-Policy": "camera=(self), xr-spatial-tracking=(self), microphone=(), geolocation=()", **(extra or {})}.items():
            self.send_header(k, x)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def page(self, title, body, status=200, active="", tabs=True, scripts="", extra=None):
        items = [("/", "Assets"), ("/drucken", "Drucken"), ("/einlesen", "Einlesen"), ("/einstellungen", "Einstellungen")]
        self.send(status, af.page(title, body, app=APP, version=VERSION, product="assets", style=v.STYLE,
                                  tabs=items if tabs and self.who and self.who["editor"] else [], active=active, home="/",
                                  scripts='<script src="/static/page.js"></script>' + scripts), extra=extra)

    def sorry(self, status, title, text):
        self.page(title, af.pagehead(title) + f"<p>{af.esc(text)}</p>", status)

    def redirect(self, where):
        self.send(303, b"", extra={"Location": where})

    def json(self, status, doc):
        self.send(status, json.dumps(doc, ensure_ascii=False), "application/json; charset=utf-8")

    def person(self):
        uid = (self.headers.get("X-OAAP-User-Id") or "").strip()
        user = (self.headers.get("X-OAAP-User") or "").strip()
        if not uid or not user or user.startswith("api:"):
            return None
        roles = {r.strip() for r in (self.headers.get("X-OAAP-Roles") or "").split(",")}
        admin = bool({"admin", "tenant_admin"} & roles)
        return {"uid": uid, "user": user, "admin": admin, "editor": admin or "keyuser" in roles}

    def body(self, limit):
        if self.headers.get("Transfer-Encoding"):
            raise Problem(413, "Diese Eingabe nennt ihre Länge nicht.")
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise Problem(413, "Diese Eingabe ist zu groß.")
        return self.rfile.read(n)

    def label_url(self, lb):
        """Was auf dem Etikett steht: der erste Name der App, ohne Plattform die Adresse der Anfrage."""
        base = self.store.site.base
        if not base:
            host = self.headers.get("Host") or ""
            base = "http://" + (host if re.fullmatch(r"[A-Za-z0-9.:\[\]-]{1,255}", host) else "localhost")
        url = f"{base}/e/{lb['code']}"
        return url.upper() if self.server.capitals else url

    # -------------------------------------------------------------- Wege
    def handle_any(self):
        u = urlparse(self.path)
        try:
            if u.path == "/healthz":
                return self.json(200, {"status": "ok", "version": VERSION})
            self.who = self.person()
            if not self.who:
                return self.sorry(401, "Nicht angemeldet", "Bitte über die Plattform anmelden.")
            seg = [unquote(s) for s in u.path.strip("/").split("/")]
            if self.command in ("GET", "HEAD"):
                return self.get(seg, parse_qs(u.query, max_num_fields=50))
            if self.command != "POST":
                return self.sorry(405, "Geht nicht", "Diese Methode gibt es hier nicht.")
            self.need_editor()
            if seg[0] == "zurueckholen" or len(seg) == 3 and seg[0] == "a" and seg[2] == "bild":
                try:
                    return self.json(200, {"go": self.upload(seg)})
                except Problem as e:
                    return self.json(e.code, {"error": e.text})
            return self.post(seg, parse_qs(self.body(MAX_FORM).decode("utf-8", "replace"), max_num_fields=5000))
        except Problem as e:
            return self.sorry(e.code, "Das ging nicht", e.text)
        except (BrokenPipeError, ConnectionError, TimeoutError):
            self.close_connection = True
        except sqlite3.Error as e:
            print(f"Datenbank: {type(e).__name__}: {e}", flush=True)
            return self.sorry(503, "Gerade nicht möglich", "Bitte versuchen Sie es gleich noch einmal.")
        except Exception:  # noqa: BLE001 -- eine Antwort statt einer abgerissenen Verbindung
            traceback.print_exc()
            return self.sorry(500, "Fehler", "Da ist etwas schiefgegangen. Der Betreiber findet es im Protokoll der App.")

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = handle_any

    def need_editor(self, admin=False):
        if not self.who["admin" if admin else "editor"]:
            raise Problem(403, "Das dürfen nur Administratoren." if admin else "Das dürfen nur Bearbeiter (Rolle keyuser oder admin).")

    def get(self, seg, q):
        s, who = self.store, self.who
        one = lambda k: q.get(k, [""])[0].strip()       # noqa: E731
        if len(seg) == 2 and seg[0].lower() == "e":
            return self.target(seg[1].upper()) if "ziel" in q else self.scanned(seg[1].upper())
        if seg == [""]:
            return self.page("Assets", v.listing(s, who, q), active="/")
        name = "/".join(seg[1:])
        if seg[0] == "static" and name in STATIC:
            with open(os.path.join(HERE, "static", *seg[1:]), "rb") as f:
                return self.send(200, f.read(), STATIC[name], {"Cache-Control": "private, max-age=86400" if name.endswith(".wasm") else "no-cache",
                                                               **({"Content-Security-Policy": READER_CSP} if name == "raum/leser.js" else {})})
        if seg[0] == "a" and len(seg) in (2, 3):
            a = s.need(seg[1])
            if a["state"] != "active" and not who["editor"]:
                raise Problem(404, "Dieses Asset gibt es nicht (mehr).")
            if len(seg) == 2:
                return self.page(a["title"], v.asset_page(s, who, a, message="Gespeichert." if one("ok") else ""), active="/")
            if seg[2] == "bild":
                p = s.picture(a["id"])
                if not p:
                    raise Problem(404, "Dieses Asset hat kein Bild.")
                return self.send(200, p["data"], p["type"], {"Content-Security-Policy": IMAGE_CSP, "Cache-Control": "private, max-age=3600"})
            if seg[2] == "aendern":
                self.need_editor()
                return self.page("Ändern", v.form(s, a), active="/")
        self.need_editor()
        if seg == ["neu"]:
            return self.page("Neues Asset", v.form(s, BLANK), active="/")
        if seg == ["drucken"]:
            return self.page("Drucken", v.print_form(s, set(q.get("a", [])), one("art")), active="/drucken")
        if seg == ["blatt"]:
            return self.sheet(q.get("code", []))
        if seg == ["einlesen"]:
            n = one("n")
            return self.page("Einlesen", v.import_page(message=f"{n} Assets übernommen." if n.isdigit() else ""), active="/einlesen")
        if seg == ["einstellungen"]:
            return self.page("Einstellungen", v.settings(s, who, message="Eingelesen." if one("ok") else ""), active="/einstellungen")
        if seg == ["ausgabe.json"]:
            self.need_editor(admin=True)
            return self.send(200, json.dumps(s.export(), ensure_ascii=False, indent=1), "application/json; charset=utf-8",
                             {"Content-Disposition": 'attachment; filename="assets.json"'})
        raise Problem(404, "Diese Seite gibt es nicht.")

    def scanned(self, code):
        uid = self.who["uid"]
        if self.server.misses.full(uid):
            raise Problem(429, "Zu viele unbekannte Etiketten. Bitte warten Sie zehn Minuten.")
        try:
            lb, a = self.store.scan(code, self.command == "GET")
        except Problem:
            self.server.misses.add(uid)
            raise
        if etikett.SHEETS[lb["sheet"]][0] == "floor":
            # Spricht dort eine Persona oder kennt der Chat die Werte der Maschine, darf diese Seite auch bei dieser einen App lesen
            goes = [x for x in a["actions"] if self.store.usable(x[1])]
            machine = a["kind"].lower() == "maschine"
            p = urlparse((v.values_at if machine else v.persona_at)(self.store, goes))
            extra = {"Content-Security-Policy": f"{CSP}; connect-src 'self' {p.scheme}://{p.netloc}"} if p.netloc else {}
            if p.netloc and not machine:        # nur hier darf die Seite nach dem Mikrofon fragen; der Browser fragt dann die Person
                extra["Permissions-Policy"] = "camera=(self), xr-spatial-tracking=(self), microphone=(self), geolocation=()"
            return self.page(a["title"], v.floor_page(self.store, a, lb), tabs=False, scripts=v.ROOM_SCRIPT, extra=extra)
        if len(a["actions"]) == 1 and self.store.usable(a["actions"][0][1]):
            return self.redirect(a["actions"][0][1])
        return self.page(a["title"], v.asset_page(self.store, self.who, a, editing=False), tabs=False)

    def target(self, code):
        """Eine App des Mandanten, deren Kamera ein Etikett sieht, fragt mit der Anmeldung der Person: Führt es zu mir?
        Dann bekommt sie die Adresse, sonst das, was jeder Angemeldete auf der Seite des Assets sieht (0.3.0).
        Fremden Namen klingt jede Absage gleich, auch für den Browser der fragenden Seite."""
        asks, uid = (self.headers.get("Origin") or "").strip().lower(), self.who["uid"]
        no = (404, {"error": "Dieses Etikett führt nicht hierher."})
        if self.server.misses.full(uid):
            return self.json(*no)
        try:
            a = self.store.scan(code, False)[1]
        except Problem:
            self.server.misses.add(uid)
            return self.json(*no)
        said = {"Access-Control-Allow-Origin": asks, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
        for _, url in a["actions"]:
            p = urlparse(url)
            if asks == f"{p.scheme}://{p.netloc}".lower() and self.store.site.allowed(p.netloc.lower()) and self.store.usable(url):
                self.store.scan(code, self.command == "GET")
                return self.send(200, json.dumps({"go": url}), "application/json; charset=utf-8", said)
        if self.store.site.beside(asks):
            self.store.scan(code, self.command == "GET")
            shown = {"title": a["title"], "kind": a["kind"], "plate": a["plate"], "goes": [[t, u] for t, u in a["actions"] if self.store.usable(u)],
                     "picture": f"/a/{a['id']}/bild?v={a['picture']}" if a["picture"] else ""}
            return self.send(200, json.dumps({"asset": shown}), "application/json; charset=utf-8", said)
        return self.json(*no)

    def sheet(self, codes, plate=True):
        s, items = self.store, []
        for code in codes[:MAX_PRINT]:
            lb = s.label(code)
            a = s.asset(lb["asset"]) if lb and lb["state"] == "active" else None
            if a:
                items.append((lb, a, s.strip_of(code)))
        if not items:
            raise Problem(404, "Dieses Etikett gibt es nicht, oder es ist zurückgezogen.")
        none = [a["title"] for _, a, _ in items if not a["actions"]]
        self.send(200, etikett.document(etikett.sheets(items, self.label_url, plate), f"{len(items)} Etikett{'en' if len(items) > 1 else ''}",
                                        "Noch ohne Ziel: " + ", ".join(dict.fromkeys(none)) if none else ""))

    # -------------------------------------------------------------- POST
    def upload(self, seg):
        if seg[0] == "a":
            self.store.set_picture(self.store.need(seg[1])["id"], self.body(MAX_PICTURE), self.who["user"])
            return f"/a/{seg[1]}/aendern"
        self.need_editor(admin=True)
        try:
            doc = json.loads(self.body(MAX_FILE))
        except (ValueError, RecursionError):
            raise Problem(422, "Das ist keine Ausgabe dieser App.") from None
        n, notes = self.store.restore(doc, self.who["user"])
        if notes:
            raise Problem(200, f"{n} Assets eingelesen. " + " ".join(notes[:20]))
        return "/einstellungen?ok=1"

    def post(self, seg, q):
        s, user = self.store, self.who["user"]
        f = {k: x[0].strip() for k, x in q.items()}
        if seg == ["neu"] or len(seg) == 3 and seg[0] == "a" and seg[2] == "aendern":
            old = s.need(seg[1]) if seg[0] == "a" else BLANK
            pairs = [(f.get(f"at{i}", ""), f.get(f"au{i}", "")) for i in range(5)]
            doc = {"title": f.get("title", ""), "kind": f.get("kind", ""), "plate": f.get("plate", ""), "actions": pairs,
                   "crop": f.get("crop") == "1", "state": "inactive" if f.get("off") == "1" else "active"}
            try:
                aid = s.save(old["id"], doc, user)
            except Problem as e:                # die Eingabe bleibt stehen
                shown = [["", x] for x in doc["plate"].splitlines()]
                return self.page("Ändern", v.form(s, {**old, **doc, "plate": shown, "actions": [p for p in pairs if any(p)]}, e.text),
                                 e.code, active="/")
            return self.redirect(f"/a/{aid}?ok=1")
        if len(seg) == 3 and seg[0] == "a" and seg[2] in ("loeschen", "bildweg"):
            if seg[2] == "loeschen":
                s.delete(seg[1], user)
                return self.redirect("/")
            s.set_picture(seg[1], b"", user)
            return self.redirect(f"/a/{seg[1]}/aendern")
        if seg == ["blatt"]:
            want, kinds = [a for a in dict.fromkeys(q.get("a", [])) if s.asset(a)], [k for k in etikett.SHEETS if k in q.get("s", []) and k != "abschnitt"]
            error = ("Bitte mindestens ein Asset und einen Bogen wählen." if not want or not kinds else
                     f"Höchstens {MAX_PRINT} Etiketten auf einmal. Wählen Sie weniger aus." if len(want) * len(kinds) > MAX_PRINT else "")
            if error:
                return self.page("Drucken", v.print_form(s, set(want), "", error), 422, active="/drucken")
            codes = s.for_print(want, kinds, f.get("middle", "auto"), f.get("place", ""), f.get("strip") == "1", f.get("fresh") == "1", user)
            if f.get("fresh") == "1":           # Neuladen darf nicht noch einmal neue Kennungen anlegen
                return self.redirect("/blatt?" + "&".join("code=" + c for c in codes[:50])) if len(codes) <= 50 else self.sheet(codes, f.get("plate") == "1")
            return self.sheet(codes, f.get("plate") == "1")
        if len(seg) == 2 and seg[0] == "etikett":
            lb = s.change_label(seg[1], user, f.get("place", "") if "place" in q or f.get("do") != "weg" else None, f.get("line"), f.get("do") == "weg")
            return self.redirect(f"/a/{lb['asset']}?ok=1")
        if seg == ["einlesen"]:
            text, prefix = q.get("text", [""])[0], f.get("prefix", "")
            rows = s.read_table(text, prefix)
            if f.get("do") == "ja" and rows and not any(r["error"] for r in rows):
                return self.redirect(f"/einlesen?n={len(s.take_table(rows, user))}")
            return self.page("Einlesen", v.import_page(text, prefix, rows, "" if rows else "Die Tabelle ist leer."), active="/einlesen")
        if seg == ["einstellungen"]:
            self.need_editor(admin=True)
            try:
                (s.drop_host if f.get("do") == "weg" else s.add_host)(f.get("host", ""), user)
            except Problem as e:
                return self.page("Einstellungen", v.settings(s, self.who, error=e.text), e.code, active="/einstellungen")
            return self.redirect("/einstellungen")
        raise Problem(404, "Diese Seite gibt es nicht.")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def make_server(path, port, names=None, capitals=None, host="0.0.0.0"):
    srv = Server((host, port), Handler)
    srv.store = Store(path, Site(os.environ.get("OAAP_INSTANCE_NAMES") or "" if names is None else names))
    srv.capitals = (os.environ.get("ASSETS_CAPITALS") or "1").strip() != "0" if capitals is None else capitals
    srv.misses = Misses()
    return srv


def main():
    srv = make_server(os.path.join(os.environ.get("ASSETS_DATA_DIR") or "/data", "assets.db"), int(os.environ.get("PORT") or 8000))
    print(f"{APP} {VERSION}: Adresse {srv.store.site.base or 'der Anfrage'}, Großbuchstaben {'ja' if srv.capitals else 'nein'}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
