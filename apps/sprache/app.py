#!/usr/bin/env python3
"""Spracherkennung für die Apps eines Mandanten (RFC-0167 D13): Eine App schickt eine kurze Aufnahme, zurück kommt Text.

    POST /dienst/erkennen   Rumpf: die Aufnahme. Nur für Apps, über eine Destination `app:<instanz>`
    GET  /                  Zustand für Administratoren: läuft es, wie viel, wie schnell

Nichts wird gespeichert: keine Aufnahme, kein Text, keine Person. Gezählt wird nur im Speicher, bis zum Neustart.
"""
import json
import os
import re
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import appframe as af
from engine import Bad, Busy, Engine
from httpbody import BodyGuard

VERSION = "0.1.0"
APP = "Spracherkennung"
MAX_BODY, LONGEST = 2 << 20, 20      # Bytes, Sekunden
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'self'")


def number(key, default, low, high):
    try:
        return min(high, max(low, int(os.environ.get(key) or default)))
    except ValueError:
        print(f"{key} ist keine Zahl, es gilt {default}", flush=True)
        return default


class Tally:
    """Zahlen seit dem Start, ohne Inhalt."""

    def __init__(self):
        self.lock, self.since = threading.Lock(), time.time()
        self.done = self.empty = self.refused = 0
        self.sound = self.work = 0.0

    def add(self, text, sound, work):
        with self.lock:
            self.done, self.sound, self.work = self.done + 1, self.sound + sound, self.work + work
            self.empty += not text

    def no(self):
        with self.lock:
            self.refused += 1


class Handler(BodyGuard, BaseHTTPRequestHandler):
    server_version = "sprache"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, fmt, *a):
        sys.stdout.write(f"{self.command} {urlparse(self.path).path[:100]!r} {a[1] if len(a) > 1 else ''}\n")

    def send(self, status, body, ctype="application/json; charset=utf-8"):
        data = (json.dumps(body, ensure_ascii=False) if isinstance(body, dict) else body).encode()
        self.send_response(status)
        for k, x in {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                     "Content-Security-Policy": CSP, "Content-Length": str(len(data))}.items():
            self.send_header(k, x)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def handle_any(self):
        u = urlparse(self.path)
        try:
            if u.path == "/healthz" and self.command in ("GET", "HEAD"):
                up = self.server.engine.ready()
                return self.send(200 if up else 503, {"status": "ok" if up else "starting", "version": VERSION})
            if u.path == "/dienst/erkennen":
                return self.hear(parse_qs(u.query))
            if u.path == "/" and self.command in ("GET", "HEAD"):
                return self.state()
            return self.send(404, {"error": "Das gibt es hier nicht."})
        except (BrokenPipeError, ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:  # noqa: BLE001 -- eine Antwort statt einer abgerissenen Verbindung
            traceback.print_exc()
            return self.send(500, {"error": "Da ist etwas schiefgegangen."})

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = handle_any

    def hear(self, q):
        # Die Plattform setzt diese Kopfzeile nur, wenn eine App ruft; einem Browser nimmt sie sie weg.
        if not (self.headers.get("X-OAAP-Source-Instance") or "").strip():
            return self.send(403, {"error": "Diese Tür ist nur für Apps des Mandanten."})
        if self.command != "POST":
            return self.send(405, {"error": "Hier geht nur POST."})
        length = self.headers.get("Content-Length") or ""
        if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"\d{1,9}", length) or int(length) > MAX_BODY:
            return self.send(413, {"error": f"Eine Aufnahme hat höchstens {MAX_BODY >> 20} MB."})
        language = (q.get("sprache") or ["de"])[0]
        if not re.fullmatch(r"[a-z]{2}", language):
            return self.send(422, {"error": "Diese Sprache kenne ich nicht."})
        s = self.server
        try:
            text, sound, work = s.engine.hear(self.rfile.read(int(length)), language, LONGEST)
        except Bad as e:
            s.tally.no()
            return self.send(422, {"error": str(e)})
        except Busy as e:
            s.tally.no()
            return self.send(503, {"error": str(e)})
        except ValueError:                      # eine Sprache, die das Modell nicht kennt
            s.tally.no()
            return self.send(422, {"error": "Damit kann die Spracherkennung nichts anfangen."})
        s.tally.add(text, sound, work)
        return self.send(200, {"text": text, "seconds": round(sound, 1), "took": round(work, 1)})

    def state(self):
        roles = {r.strip() for r in (self.headers.get("X-OAAP-Roles") or "").split(",")}
        if not {"admin", "tenant_admin"} & roles:
            return self.send(403, {"error": "Diese Seite ist für Administratoren."})
        t = self.server.tally
        each = f"{t.work / t.done:.1f} Sekunden".replace(".", ",") if t.done else "noch keine Aufnahme"
        rows = [("Zustand", "bereit" if self.server.engine.ready() else "startet noch"), ("Modell", "Whisper small, läuft auf diesem Server"),
                ("Seit dem Start", f"{int((time.time() - t.since) // 3600)} Stunden"), ("Erkannt", str(t.done)), ("davon ohne Sprache", str(t.empty)),
                ("Abgelehnt", str(t.refused)), ("Arbeit je Aufnahme", each)]
        body = (af.pagehead(APP) + af.card("Zustand", af.table("<th>Was</th><th>Wert</th>", [f"<tr><td>{k}</td><td>{af.esc(x)}</td></tr>" for k, x in rows], ""))
                + af.card("Was mit Aufnahmen geschieht", "<p>Eine App schickt eine Aufnahme, zurück kommt der Text. Danach ist die Aufnahme weg. "
                          "Weder Ton noch Text noch Person werden gespeichert oder protokolliert.</p>"))
        return self.send(200, af.page(APP, body, app=APP, version=VERSION, product="sprache", style="", tabs=[], active="", home="/", scripts=""),
                         "text/html; charset=utf-8")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def make_server(port, engine, host="0.0.0.0"):
    srv = Server((host, port), Handler)
    srv.engine, srv.tally = engine, Tally()
    return srv


def main():
    engine = Engine(os.environ.get("SPRACHE_MODEL_DIR") or "/srv/model", number("SPRACHE_THREADS", 4, 1, 32))
    srv = make_server(int(os.environ.get("PORT") or 8000), engine)

    def load():
        began = time.monotonic()
        try:
            engine.load()
        except Exception:  # noqa: BLE001 -- ohne Modell ist die App nutzlos: beenden, die Plattform startet sie neu
            traceback.print_exc()
            os._exit(1)
        print(f"{APP} {VERSION}: Modell geladen in {time.monotonic() - began:.1f} s", flush=True)
    threading.Thread(target=load, daemon=True, name="laden").start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
