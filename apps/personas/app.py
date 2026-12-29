#!/usr/bin/env python3
"""Personas (RFC-0157 Stufen 1 und 2): erfundene Figuren, die man per QR-Code fragen kann.

    /c/<code>      Besucher: Figur, Steckbrief, Gespräch
    /  /p/<id>     Experten und Gastgeber (Rolle keyuser oder admin)
    /c/<code>/raum die Persona für eine Raumansicht daneben (room.py)
    /p/<id>/wiki   Wissen aus dem Wiki und ins Wiki, als die Person (knowledge.py, wiki.py)
    /sync/v1       die Schnittstelle für BDT (sync.py), nur mit Abo-Schlüssel

Nur Standardbibliothek; Daten in SQLite auf /data.
"""
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import answer as ans
import appframe as af
import export
import knowledge as kn
import listen
import room
import sync
import views as v
import views_room as vr
import views_wiki as vw
from httpbody import BodyGuard
from store import Problem, Store, new_code_id, now
from wiki import Way, WikiError

VERSION = "0.5.0"
APP = "Personas"
MAX_FORM = 200 * 1024
ROOM_HOUR = 600         # Meldungen aus dem Raum je Person und Stunde; dort kostet eine Frage kein Modell
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
       "base-uri 'none'; frame-ancestors 'self'")
# Eine Figur ist auch direkt aufgerufen nur ein Bild.
IMAGE_CSP = "sandbox; default-src 'none'; style-src 'unsafe-inline'"
SCRIPT = """(function(){
document.querySelectorAll('form.p-slow').forEach(function(x){x.addEventListener('submit',function(){
var k=x.querySelector('button');setTimeout(function(){k.disabled=true;k.textContent='einen Moment …';},0);});});
window.addEventListener('pageshow',function(e){if(e.persisted&&document.querySelector('form.p-slow'))location.reload();});
document.querySelectorAll('input[data-ton]').forEach(function(x){x.addEventListener('change',async function(){
var t=document.getElementById('ton-text');if(!x.files[0])return;t.textContent='wird übertragen …';
try{var r=await fetch(x.dataset.ton,{method:'POST',body:x.files[0],headers:{'Content-Type':'application/json'}}),d=await r.json();
if(d.go)location.href=d.go;else t.textContent=d.error;}catch(e){t.textContent='Das ging nicht. Bitte noch einmal versuchen.';}x.value='';});});
var f=document.getElementById('frage'),turns=document.querySelectorAll('.p-turn');
if(turns.length)turns[turns.length-1].scrollIntoView({block:'start'});
if(!f)return;
var q=f.querySelector('textarea'),b=f.querySelector('button');
q.addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();f.requestSubmit();}});
f.addEventListener('submit',function(){setTimeout(function(){b.disabled=true;b.textContent='überlegt …';},0);});
window.addEventListener('pageshow',function(){b.disabled=false;b.textContent='Fragen';});
})();"""


def env(key, default=""):
    return (os.environ.get(key) or "").strip() or default


def number(key, default):
    try:
        return max(0, int(env(key, str(default))))
    except ValueError:
        print(f"{key} ist keine Zahl, es gilt {default}", flush=True)
        return default


def names(key):
    return {x.strip().rstrip("/") for x in re.split(r"[,;\s]+", env(key)) if x.strip()}


class Config:
    def __init__(self):
        self.origins, bad = sync.origins(names("PERSONAS_ORIGINS"))
        if bad:
            print("PERSONAS_ORIGINS, nicht verstanden und übergangen: " + ", ".join(sorted(bad)), flush=True)
        self.names = env("OAAP_INSTANCE_NAMES")
        self.conversation_clients = names("PERSONAS_CONVERSATION_CLIENTS")
        self.code_day = number("PERSONAS_CODE_DAY", 1000)
        self.person_hour = number("PERSONAS_PERSON_HOUR", 60)
        self.talk_max = number("PERSONAS_CONVERSATION_MAX", 40)
        self.context = max(4000, number("PERSONAS_CONTEXT", 24000))


def model_from_env():
    extra = env("PERSONAS_MODEL_EXTRA")
    try:
        extra = json.loads(extra) if extra else {}
        if not isinstance(extra, dict):
            raise ValueError
    except ValueError:
        print("PERSONAS_MODEL_EXTRA ist kein JSON-Objekt und wird übergangen", flush=True)
        extra = {}
    return ans.Model(env("OAAP_DESTINATION_KI_URL"), env("PERSONAS_MODEL", "standard"), env("PERSONAS_LIGHT"), extra,
                     timeout=number("PERSONAS_TIMEOUT", 45) or 45)


def way_from_env():
    """Der Weg zum MCP-Gateway; Adresse und Schlüssel gibt die Plattform (mcp_client im Manifest)."""
    return Way(env("OAAP_MCP_CLIENT_URL"), env("OAAP_MCP_CLIENT_KEY"), env("PERSONAS_MCP_VIEW", "personas"),
               env("PERSONAS_MCP_GATEWAY"))


class Talks:
    """Laufende Gespräche, nur im Speicher: worauf sich „dabei“ bezieht und was die Person
    gerade sieht. Hier steht, wem ein Gespräch gehört; gespeichert wird das nie (D8)."""

    IDLE, MOST = 2 * 3600, 5000

    def __init__(self):
        self.lock, self.all, self.asked = threading.Lock(), {}, {}

    def get(self, token, uid, code):
        with self.lock:
            t = self.all.get(token)
            return t if t and t["uid"] == uid and t["code"] == code and time.time() - t["at"] < self.IDLE else None

    def new(self, uid, code):
        with self.lock:
            limit = time.time() - self.IDLE
            if len(self.all) >= self.MOST:
                self.all = {k: t for k, t in self.all.items() if t["at"] > limit}
            while len(self.all) >= self.MOST:
                del self.all[min(self.all, key=lambda k: self.all[k]["at"])]
            token = secrets.token_urlsafe(12)
            self.all[token] = {"uid": uid, "code": code, "at": time.time(), "last": "", "turns": [],
                               "mark": secrets.token_hex(8)}
            return token, self.all[token]

    def allow(self, uid, per_hour):
        """Fragen je Person und Stunde. 0 heißt ohne Grenze."""
        with self.lock:
            t = time.time()
            if len(self.asked) > 5000:
                self.asked = {k: x for k, x in self.asked.items() if x and x[-1] > t - 3600}
            mine = [x for x in self.asked.get(uid, []) if x > t - 3600]
            ok = not per_hour or len(mine) < per_hour
            self.asked[uid] = mine + [t] if ok else mine
            return ok


class Handler(BodyGuard, BaseHTTPRequestHandler):
    server_version = "personas"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 60

    store = property(lambda self: self.server.store)
    cfg = property(lambda self: self.server.cfg)
    talks = property(lambda self: self.server.talks)

    def log_message(self, fmt, *a):
        # Nur Methode und Weg, nie die Abfrage und nie eine Person.
        sys.stdout.write(f"{self.command} {urlparse(self.path).path[:200]!r} {a[1] if len(a) > 1 else ''}\n")

    # ------------------------------------------------------------- Helfer
    def send(self, status, body, ctype="text/html; charset=utf-8", extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        h = {"Content-Type": ctype, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
             "Content-Security-Policy": CSP, "Referrer-Policy": "same-origin", **(extra or {})}
        if status != 204:
            h["Content-Length"] = str(len(data))
        for k, val in h.items():
            self.send_header(k, val)
        self.end_headers()
        if self.command != "HEAD" and status != 204:
            self.wfile.write(data)

    def page(self, title, body, status=200, active=""):
        who = self.who
        tabs = [("/", "Personas"), ("/standorte", "Standorte"), ("/codes", "QR-Codes"),
                ("/auswertung", "Auswertung")] if who and who["host"] and not self.path.startswith("/c/") else []
        self.send(status, af.page(title, body, app=APP, version=VERSION, product="personas", style=v.STYLE, tabs=tabs,
                                  active=active, home="/", scripts='<script src="/static/page.js"></script>'))

    def sorry(self, status, title, text):
        self.page(title, af.pagehead(title) + f"<p>{af.esc(text)}</p>", status)

    def redirect(self, where):
        self.send(303, b"", extra={"Location": where})

    def person(self):
        uid = (self.headers.get("X-OAAP-User-Id") or "").strip()
        user = (self.headers.get("X-OAAP-User") or "").strip()
        if not uid or not user or user.startswith("api:"):
            return None
        roles = {r.strip() for r in (self.headers.get("X-OAAP-Roles") or "").split(",") if r.strip()}
        admin = bool({"admin", "tenant_admin"} & roles)
        return {"uid": uid, "user": user, "name": unquote(self.headers.get("X-OAAP-Display-Name") or "").strip() or user,
                "admin": admin, "host": admin or "keyuser" in roles}

    def host_name(self):
        return self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""

    def base_url(self):
        proto = "https" if (self.headers.get("X-Forwarded-Proto") or "").strip() == "https" else "http"
        host = self.host_name()
        return f"{proto}://{host}" if re.fullmatch(r"[A-Za-z0-9.:\[\]-]{1,255}", host) else ""

    def same_origin(self):
        o = self.headers.get("Origin") or ""
        return bool(o) and urlparse(o).netloc == self.host_name()

    def read(self, limit):
        """Der Rumpf, oder None, wenn er zu groß ist oder seine Länge nicht nennt."""
        if self.headers.get("Transfer-Encoding"):
            return None
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n <= limit else None

    # -------------------------------------------------------------- Wege
    who = None

    def handle_any(self):
        path = urlparse(self.path).path
        query = urlparse(self.path).query
        self.who = None
        try:
            if path == "/healthz":
                return self.send(200, json.dumps({"status": "ok", "version": VERSION}), sync.JSON)
            if path == sync.PREFIX or path.startswith(sync.PREFIX + "/"):
                return self.api(path, query)
            self.who = self.person()
            if not self.who:
                return self.sorry(401, "Nicht angemeldet", "Bitte über die Plattform anmelden.")
            seg = [unquote(s) for s in path.strip("/").split("/")]
            q = {k: x[0].strip() for k, x in parse_qs(query).items()}
            if self.command in ("GET", "HEAD"):
                return self.get(seg, q)
            if self.command != "POST":
                return self.sorry(405, "Geht nicht", "Diese Methode gibt es hier nicht.")
            if len(seg) == 4 and seg[0] == "c" and seg[2] == "raum" and seg[3] in ("frage", "hoeren"):
                return self.room_post(seg)
            if not self.same_origin():
                return self.sorry(403, "Nicht erlaubt", "Diese Eingabe kam nicht von dieser Seite.")
            if len(seg) == 4 and seg[0] == "p" and seg[2:] == ["raum", "ton"]:
                return self.load_sounds(seg[1])
            body = self.read(MAX_FORM)
            if body is None:
                return self.sorry(413, "Zu groß", "Diese Eingabe ist zu groß.")
            return self.post(seg, {k: x[0].strip() for k, x in parse_qs(body.decode("utf-8", "replace")).items()})
        except Problem as e:
            return self.sorry(e.code, "Das ging nicht", e.text)
        except WikiError as e:
            return self.sorry(502, "Das Wiki geht gerade nicht", str(e))
        except (BrokenPipeError, ConnectionError, TimeoutError):
            self.close_connection = True
        except sqlite3.Error as e:
            print(f"Datenbank: {type(e).__name__}: {e}", flush=True)
            return self.sorry(503, "Gerade nicht möglich", "Bitte versuchen Sie es gleich noch einmal.")
        except Exception:  # noqa: BLE001 -- eine Antwort statt einer abgerissenen Verbindung
            traceback.print_exc()
            return self.sorry(500, "Fehler", "Da ist etwas schiefgegangen. Der Betreiber findet es im Protokoll der App.")

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = handle_any

    def api(self, path, query):
        origin = self.headers.get("Origin") or ""
        if self.command == "OPTIONS":
            code, h = sync.preflight(origin, self.cfg.origins)
            return self.send(code, b"", extra=h)
        h = sync.cors(origin, self.cfg.origins)
        if not sync.client_of(self.headers):
            body = b""      # wer hier nicht schreiben darf, dessen Rumpf liest niemand
        else:
            body = self.read(sync.MAX_BODY)
        if body is None:
            code, doc, ctype, eh = 413, {"error": f"Höchstens {sync.MAX_BODY >> 20} MB, mit Content-Length."}, sync.JSON, {}
        else:
            code, doc, ctype, eh = sync.handle(self.store, "GET" if self.command == "HEAD" else self.command, path, query,
                                               self.headers, body, self.base_url(), self.cfg.conversation_clients)
        if isinstance(doc, dict):
            doc = json.dumps(doc, ensure_ascii=False).encode()
        self.send(code, doc, ctype, {**h, **eh, "Content-Security-Policy": IMAGE_CSP})

    def need_host(self):
        if not self.who["host"]:
            raise Problem(403, "Das dürfen nur Gastgeber (Rolle keyuser oder admin).")

    def persona(self, pid, need_expert=False):
        """→ (Persona, ist Experte). Zugang haben Gastgeber und die Experten dieser Persona."""
        p = self.store.persona(pid)
        expert = pid in self.store.expert_of(self.who)
        if not p or not (self.who["host"] or expert):
            raise Problem(404, "Diese Persona gibt es nicht, oder Sie sind nicht als Experte eingetragen.")
        if need_expert and not expert:
            raise Problem(403, "Das dürfen nur die Experten dieser Persona.")
        return p, expert

    def entry(self, pid, eid):
        e = self.store.entry(pid, eid)
        if not e:
            raise Problem(404, "Diesen Eintrag gibt es nicht (mehr).")
        return e

    def mine(self, pid, eid):
        r = self.store.entry_row(pid, eid)
        return bool(r) and r["origin"] in ("expert", "wiki") and r["author"] == "person:" + self.who["uid"]

    def code(self, cid):
        """Ein Code, der gerade gilt, mit Persona und Standort."""
        c = self.store.code(cid)
        if not c:
            raise Problem(404, "Diesen QR-Code gibt es nicht.")
        shut = self.store.code_closed(c)
        if shut:
            raise Problem(403, shut)
        return c, self.store.persona(c["persona"]), self.store.place(c["place"])

    def filters(self, q):
        f = {k: q.get(k, "") for k in ("persona", "place", "from", "to")}
        for k in ("from", "to"):
            if not sync.DAY.match(f[k]):
                f[k] = ""
        return f

    # -------------------------------------------------------------- Raum
    def beside(self, seg):
        """→ (Kopfzeilen, Code, Persona). Eine Raumansicht des Mandanten fragt mit der Anmeldung der Person (RFC-0167 D9).
        Andere Seiten bekommen nichts, was ihr Browser lesen dürfte."""
        asks = (self.headers.get("Origin") or "").strip()
        cors = {"Access-Control-Allow-Origin": asks, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"} if asks else {}
        if asks and not self.same_origin() and not room.beside(self.cfg.names, asks):
            raise Problem(404, "Diese Seite gibt es nicht.")
        c, p, _ = self.code(seg[1])
        if c["kind"] != "visitor":
            raise Problem(404, "Dieser QR-Code ist nicht für Besucher.")
        return cors, c, p

    def room_post(self, seg):
        """Aus dem Raum gemeldet, gefragt oder gesprochen. Der Rumpf ist text/plain: Eine Vorabfrage des Browsers käme ohne
        Anmeldung nicht durchs Gateway. Dafür zählt hier die Herkunft, die ein Browser bei jedem POST nennt."""
        if not self.headers.get("Origin"):
            raise Problem(403, "Diese Eingabe kam nicht aus einer Raumansicht.")
        cors, c, p = self.beside(seg)
        try:
            code, doc = 200, self.room_hear(p) if seg[3] == "hoeren" else self.room_ask(c, p)
        except Problem as e:
            code, doc = e.code, {"error": e.text}       # der Raum zeigt den Satz
        return self.send(code, json.dumps(doc, ensure_ascii=False), sync.JSON, cors)

    def room_hear(self, p):
        """Eine Aufnahme → Text. Gefragt ist damit noch nichts."""
        if not (self.server.ear.url and room.stored(self.store, p)["mic"]):
            raise Problem(403, "Diese Persona hört nicht zu.")
        if parse_qs(urlparse(self.path).query).get("ja") != ["1"]:
            raise Problem(403, "Ohne Zustimmung wird nichts erkannt.")
        if not self.talks.allow("hoeren:" + self.who["uid"], self.cfg.person_hour):
            raise Problem(429, "Das waren viele Fragen in kurzer Zeit. Bitte später weiter.")
        data = self.read(listen.MAX_AUDIO)
        if not data:
            raise Problem(413 if data is None else 422, "Diese Aufnahme ist zu groß." if data is None else "Die Aufnahme ist leer.")
        text = self.server.ear.hear(data)
        rows = self.store.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", p["id"])
        return {"text": text, "near": listen.near(rows, text)}

    def room_ask(self, c, p):
        """{"e": Eintrag, "how": "list"|"voice"|"interview", "g": Gespräch}: gewählt oder gehört.
        {"q": Text, "how": "voice", "g": …}: frei gefragt, nachdem der Besucher den Text bestätigt hat."""
        try:
            d = json.loads(self.read(MAX_FORM) or b"")
            eid, how, token, text = (d.get(k) or "" for k in ("e", "how", "g", "q"))
        except (ValueError, AttributeError, RecursionError):
            raise Problem(422, "Das ist keine Frage.") from None
        if not all(isinstance(x, str) for x in (eid, how, token, text)) or how not in ("list", "interview", "voice") or bool(eid) == bool(text):
            raise Problem(422, "Das ist keine Frage.")
        s, uid = self.store, self.who["uid"]
        e = s.entry_row(p["id"], eid) if eid else None
        if eid and (not e or e["status"] != "confirmed"):
            raise Problem(404, "Diese Antwort wurde inzwischen zurückgezogen.")
        if eid and not self.talks.allow("raum:" + uid, ROOM_HOUR):
            raise Problem(429, "Das waren sehr viele Fragen. Sie werden gerade nicht mehr gezählt.")
        if how == "interview" and eid:
            s.count_ask(c, eid, how)
            return {"g": token}
        text = " ".join(text.split())[:500]
        if not eid and (how != "voice" or not text or not room.stored(s, p)["mic"]):
            raise Problem(422, "Das ist keine Frage.")
        if not eid and not self.talks.allow(uid, self.cfg.person_hour):
            raise Problem(429, "Das waren viele Fragen in kurzer Zeit. Bitte später weiter.")
        talk = self.talks.get(token, uid, c["id"])
        if not talk or self.cfg.talk_max and len(talk["turns"]) >= self.cfg.talk_max:
            token, talk = self.talks.new(uid, c["id"])
        if eid:
            text, a = e["question"], {"kind": "entry", "answer": e["answer"], "entry": e, "basis": e["question"], "model": False}
        else:
            a = self.find(c, p, text, talk)
        t = self.note(c, p, talk, text, a, how)
        if t["kind"] == "entry":
            return {"g": token, "id": a["entry"]["id"], "text": t["a"]}
        said = {"wiki": f"Aus dem Wiki: {t['basis']}", "profile": "Aus dem Steckbrief, von einer KI formuliert",
                "unknown": "Die Frage ist notiert. Ein Experte kann sie beantworten."}
        return {"g": token, "text": t["a"], "kind": t["kind"], "basis": said.get(t["kind"], "")}

    def in_room(self, seg):
        s = self.store
        cors, c, p = self.beside(seg)
        if seg[2:] == ["raum"]:
            return self.send(200, json.dumps({**room.shown(s, p, bool(self.server.ear.url)), "note": v.kept(c)}, ensure_ascii=False), sync.JSON, cors)
        x = None
        if len(seg) == 4 and seg[2] == "figur":
            x = s.figure(p["id"], seg[3])
        elif len(seg) == 4 and seg[2] == "ton":
            x = s.one("SELECT data, 'audio/mpeg' type FROM sounds WHERE persona=? AND id=?", p["id"], seg[3])
        if not x:
            raise Problem(404, "Das gibt es nicht (mehr).")
        return self.send(200, x["data"], x["type"], {"Content-Security-Policy": IMAGE_CSP, "Cache-Control": "private, max-age=86400", **cors})

    def load_sounds(self, pid):
        answer = lambda code, doc: self.send(code, json.dumps(doc, ensure_ascii=False), sync.JSON)       # noqa: E731
        try:
            self.need_host()
            p, _ = self.persona(pid)
            data = self.read(room.MAX_PACK)
            if data is None:
                raise Problem(413, f"Die Datei ist zu groß (höchstens {room.MAX_PACK >> 20} MB).")
            n = room.add_sounds(self.store, p, data, "person:" + self.who["uid"])
        except Problem as e:
            return answer(e.code, {"error": e.text})
        return answer(200, {"go": f"/p/{v.u(p['id'])}/raum?n={n}"})

    # --------------------------------------------------------------- GET
    def get(self, seg, q):
        s, who = self.store, self.who
        ort = q.get("ort", "")
        if seg == [""]:
            return self.page("Personas", v.persona_list(s, who, s.expert_of(who)), active="/")
        if seg == ["static", "page.js"]:
            return self.send(200, SCRIPT, "text/javascript; charset=utf-8", {"Cache-Control": "max-age=300"})
        if seg[0] == "figur" and len(seg) == 3:
            f = s.figure(seg[1], seg[2])
            if not f:
                raise Problem(404, "Diese Figur gibt es nicht.")
            return self.send(200, f["data"], f["type"], {"Content-Security-Policy": IMAGE_CSP,
                                                         "Cache-Control": "private, max-age=86400"})
        if seg[0] == "c" and len(seg) in (3, 4):
            return self.in_room(seg)
        if seg[0] == "c" and len(seg) == 2:
            c, p, place = self.code(seg[1])
            if c["kind"] == "expert":
                if p["id"] in s.expert_of(who):
                    return self.redirect(f"/p/{v.u(p['id'])}?ort={v.u(place['key'])}")
                e = s.one("SELECT 1 FROM experts WHERE persona=? AND uid=?", p["id"], who["uid"])
                return self.page(p["name"], v.who_card(s, p, "") + (
                    "<p>Ihre Meldung ist da. Ein Gastgeber muss sie noch freigeben.</p>" if e else
                    "<p>Dieser Code ist für Experten. Sie sind noch nicht eingetragen. Wenn Sie sich melden, sehen die "
                    "Gastgeber und die anderen Experten Ihren Namen.</p>"
                    + v.button(f"/c/{v.u(c['id'])}/experte", "Als Experte melden", "primary")))
            token = q.get("g", "")
            talk = self.talks.get(token, who["uid"], c["id"])
            note = {"viele": "Sie haben in der letzten Stunde sehr viele Fragen gestellt. Bitte später weiter.",
                    "lang": "Dieses Gespräch ist zu lang geworden. Bitte beginnen Sie ein neues."}.get(q.get("m"), "")
            return self.page(p["name"], v.visit(s, p, c, place, talk, token if talk else "", note,
                                                bool(talk) and p["id"] in s.expert_of(who)))
        if seg[0] == "p" and len(seg) >= 2:
            p, expert = self.persona(seg[1])
            if len(seg) == 2:
                return self.page(p["name"], v.persona_page(s, p, who, expert, ort, q.get("ok", "")[:200]), active="/")
            if seg[2:] == ["neu"]:
                self.persona(seg[1], True)
                return self.page("Neuer Eintrag", v.new_entry(p, ort, self.passage(p["id"], q.get("aus")),
                                                              q.get("frage", "")[:500]), active="/")
            if seg[2:] == ["raum"]:
                self.need_host()
                n = q.get("n", "")
                return self.page(p["name"], vr.page(s, p, "Gespeichert." if "ok" in q else f"{n} gesprochene Texte geladen." if n.isdigit() else "", bool(self.server.ear.url)),
                                 active="/")
            if seg[2] == "wiki":
                return self.wiki_get(p, seg[3:], q)
            if seg[2:] == ["loeschen"] and who["admin"]:
                return self.page("Löschen", af.back(f"/p/{v.u(p['id'])}", p["name"]) + af.pagehead(f"{p['name']} löschen?")
                                 + "<p>Gelöscht werden Steckbrief, Figuren, alle Einträge, QR-Codes, Experten und "
                                 "Gespräche dieser Persona. Seiten im Wiki bleiben dort stehen. Das lässt sich nicht rückgängig machen. In BDT bleibt sie "
                                 "erhalten.</p>" + v.button(f"/p/{v.u(p['id'])}/loeschen", "Endgültig löschen", "danger"),
                                 active="/")
            if seg[2] == "e" and len(seg) == 4:
                e = self.entry(p["id"], seg[3])
                return self.page(e["question"], v.entry_page(s, p, e, who, expert, expert and self.mine(p["id"], e["id"]),
                                                             ort), active="/")
        if seg[0] in ("standorte", "codes", "auswertung"):
            self.need_host()
            if seg == ["standorte"]:
                return self.page("Standorte", v.places_page(s), active="/standorte")
            if seg == ["auswertung"]:
                return self.page("Auswertung", v.report(s, self.filters(q)), active="/auswertung")
            if seg == ["codes"]:
                return self.page("QR-Codes", v.codes_page(s), active="/codes")
            c = s.code(seg[1])
            if c:
                url = sync.code_url(c, self.base_url())
                if len(seg) == 2:
                    return self.page("QR-Code", v.code_page(s, c, url), active="/codes")
                if seg[2:] == ["druck"]:
                    return self.send(200, v.print_page(s, c, s.persona(c["persona"]), s.place(c["place"]), url))
                if seg[2:] in (["qr.png"], ["qr.svg"]):
                    return self.send(*sync.qr_image(url, seg[2][3:]))
        raise Problem(404, "Diese Seite gibt es nicht.")

    # -------------------------------------------------------------- POST
    def post(self, seg, f):
        s, who, me = self.store, self.who, "person:" + self.who["uid"]
        do = f.get("do", "")
        if seg[0] == "c" and len(seg) == 3:
            c, p, place = self.code(seg[1])
            if seg[2] == "experte" and c["kind"] == "expert":
                s.ask_expert(p["id"], who)
                return self.redirect(f"/c/{v.u(c['id'])}")
            if seg[2] == "frage" and c["kind"] == "visitor":
                return self.ask(c, p, f)
        if seg[0] == "p" and len(seg) >= 3:
            p, expert = self.persona(seg[1])
            pid, base = p["id"], f"/p/{v.u(p['id'])}"
            ort = f.get("ort", "")
            ort = ort if s.place(ort) else ""
            tail = f"?ort={v.u(ort)}" if ort else ""
            if seg[2:] == ["loeschen"]:
                if not who["admin"]:
                    raise Problem(403, "Das darf nur die Administration.")
                s.delete_persona(pid, me, force=True)
                s.log(me, f"Persona gelöscht: {p['name']}")
                return self.redirect("/")
            if seg[2:] == ["experten"]:
                self.need_host()
                if do == "neu":
                    s.add_experts(pid, re.split(r"[\s,;]+", f.get("users", "")), me)
                elif do in ("ok", "weg"):
                    s.set_expert(pid, f.get("user", ""), do == "ok", me)
                elif do == "vergessen":
                    s.forget_person(f.get("uid", ""))
                return self.redirect(base)
            if seg[2:] == ["name"]:
                self.persona(pid, True)
                with s.tx():
                    s.db.execute("UPDATE people SET show_name=? WHERE uid=?", (int(f.get("show") == "1"), who["uid"]))
                return self.redirect(base)
            if seg[2:] == ["neu"]:
                self.persona(pid, True)
                question, answer = self.both(f)
                src = self.passage(pid, f.get("aus"))
                eid = "x-" + secrets.token_hex(8)
                with s.tx():
                    s.write_entry(pid, eid, {"question": question, "answer": answer, "status": "confirmed",
                                             "origin": "wiki" if src else "expert", "author": me, "place": ort,
                                             "wiki": json.dumps({k: src[k] for k in (
                                                 "system", "store", "path", "title", "url", "revision")},
                                                 ensure_ascii=False) if src else ""}, me)
                return self.redirect(f"{base}/e/{eid}{tail}")
            if seg[2] == "raum":
                self.need_host()
                if len(seg) == 3:
                    room.save(s, p, f, me)
                elif seg[3:] == ["still"]:
                    room.drop_sounds(s, p, me)
                else:
                    raise Problem(404, "Diese Seite gibt es nicht.")
                return self.redirect(base + "/raum?ok=1")
            if seg[2] == "wiki":
                return self.wiki_post(p, seg[3:], do, f, me, base + "/wiki")
            if seg[2] == "e" and len(seg) == 4:
                return self.edit(p, expert, seg[3], do, f, me, base, tail)
        if seg == ["standorte"]:
            self.need_host()
            if do == "weg":
                s.delete_place(f.get("key", ""), me)
            else:
                label = f.get("label", "")
                key = re.sub(r"[^a-z0-9]+", "-", label.lower().translate(str.maketrans(
                    {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))).strip("-")[:40] or "ort"
                if s.place(key):
                    key += "-" + secrets.token_hex(2)
                s.put_place(key, {"label": label}, me, none_match="*")
            return self.redirect("/standorte")
        if seg[0] == "codes":
            self.need_host()
            if seg == ["codes"]:
                cid = new_code_id()
                s.put_code(cid, self.code_doc(f), me, none_match="*")
                return self.redirect(f"/codes/{cid}")
            if len(seg) == 2:
                doc = {"locked": f.get("locked") == "1"} if do == "sperre" else self.code_doc(f)
                s.put_code(seg[1], doc, me, match=f.get("rev", ""))
                return self.redirect(f"/codes/{v.u(seg[1])}")
        if seg == ["export"]:
            self.need_host()
            what, fmt = f.get("what", ""), f.get("format", "")
            if what not in export.HEAD or fmt not in ("csv", "json"):
                raise Problem(400, "Diese Ausgabe gibt es nicht.")
            data, ctype, name, n = export.make(s, what, fmt, self.filters(f))
            s.log(me, f"Ausgabe {what} als {fmt}: {n} Zeilen")
            return self.send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
        raise Problem(404, "Diese Seite gibt es nicht.")

    @staticmethod
    def both(f):
        question, answer = f.get("question", ""), f.get("answer", "").replace("\r\n", "\n")
        if not question or not answer:
            raise Problem(422, "Frage und Antwort dürfen nicht leer sein.")
        if len(question) > 4000 or len(answer) > 4000:
            raise Problem(422, "Frage und Antwort haben höchstens 4000 Zeichen.")
        return question, answer

    @staticmethod
    def code_doc(f):
        try:
            return {"persona": f.get("persona"), "place": f.get("place"), "kind": f.get("kind"),
                    "validFrom": v.from_local(f.get("from")), "validUntil": v.from_local(f.get("until")),
                    "history": f.get("history") == "1", "historyDays": int(f.get("days") or 30)}
        except ValueError:
            raise Problem(422, "Eine Zeit oder Zahl ist ungültig.") from None

    def edit(self, p, expert, eid, do, f, me, base, tail):
        s, pid = self.store, p["id"]
        e, mine, rev = self.entry(pid, eid), expert and self.mine(pid, eid), f.get("rev", "")
        if do == "antwort" and expert and (e["status"] == "open" or mine or str(e["revision"]) != rev):
            question, answer = self.both(f)
            try:
                s.edit(pid, eid, rev, me, question=question, answer=answer, status="confirmed", author=me,
                       origin="wiki" if e["serverOrigin"] == "wiki" else "expert")
            except Problem as x:
                if x.code != 412:
                    raise
                # Zwei Experten zugleich: der eigene Text bleibt lesbar, der andere steht darüber.
                e = self.entry(pid, eid)
                body = v.entry_page(s, p, e, self.who, expert, self.mine(pid, eid), f.get("ort", ""), x.text,
                                    (question, answer))
                if e["status"] != "open":
                    body += af.card("Ihr Text, nicht gespeichert", f'<p class="p-text">{af.esc(answer)}</p>')
                return self.page(e["question"], body, 409, active="/")
            return self.redirect(f"{base}/e/{v.u(eid)}{tail}")
        if do == "alias" and expert and e["status"] == "open":
            with s.tx():
                t = s.entry_row(pid, f.get("target", ""))
                if not t or t["status"] != "confirmed":
                    raise Problem(422, "Der gewählte Eintrag ist nicht bestätigt.")
                al = json.loads(t["aliases"])
                if len(al) >= 50 or len(e["question"]) > 500:
                    raise Problem(422, "Dort passt keine weitere Formulierung hinein.")
                s.edit(pid, t["id"], t["rev"], me, aliases=json.dumps(al + [e["question"]], ensure_ascii=False))
                s.delete_entry(pid, eid, me, match=rev)
            return self.redirect(f"{base}/e/{v.u(t['id'])}{tail}")
        if do == "ok" and self.who["host"] and e["answer"]:
            s.edit(pid, eid, rev, me, status="confirmed")
        elif do == "weg" and (self.who["host"] or mine) and e["status"] in ("proposed", "confirmed"):
            s.edit(pid, eid, rev, me, status="withdrawn")
        elif do == "loeschen" and self.who["host"] and e["serverOrigin"] == "page" and e["status"] == "open":
            s.delete_entry(pid, eid, me, match=rev)
            return self.redirect(base + tail)
        else:
            raise Problem(403, "Das dürfen Sie an diesem Eintrag nicht.")
        return self.redirect(f"{base}/e/{v.u(eid)}{tail}")

    # --------------------------------------------------------------- Wiki
    def passage(self, pid, n):
        """Der Ausschnitt, aus dem ein Eintrag werden soll, oder None."""
        if not n:
            return None
        x = next((x for x in kn.passages(self.store, pid) if str(x["id"]) == n), None)
        if not x:
            raise Problem(404, "Diesen Ausschnitt gibt es nicht mehr. Die Quelle wurde inzwischen neu gelesen oder entfernt.")
        return x

    def wiki_way(self):
        """→ (Weg, Zusicherung der Person dieser Anfrage). Sie lebt nur so lange wie die Anfrage."""
        return self.server.way, (self.headers.get("X-OAAP-User-Assertion") or "").strip()

    def wiki_base(self):
        base = self.base_url()
        if not base:
            raise Problem(400, "Die eigene Adresse dieser App ist unbekannt.")
        return base

    def wiki_get(self, p, seg, q):
        s, who = self.store, self.who
        way, me = self.wiki_way()
        if not seg:
            return self.page("Wiki", vw.overview(s, p, who, way.ready(), q.get("ok", "")[:300]), active="/")
        if seg[0] == "quelle" and len(seg) == 2:
            return self.page("Quelle", vw.source(s, p, who, kn.link(s, p["id"], seg[1]),
                                                 p["id"] in s.expert_of(who), q.get("ok", "")[:300]), active="/")
        if seg in (["neu"], ["ziel"]):
            aim = seg[0]
            if aim == "ziel":
                self.need_host()
            systems = way.systems(me)
            system = q.get("system") or (systems[0][0] if len(systems) == 1 else "")
            if system not in dict(systems):
                return self.page("Wiki wählen", vw.pick_system(p, aim, systems), active="/")
            store = q.get("store", "")
            if aim == "ziel" or not store:
                n = q.get("offset", "")
                books, more = way.books(me, system, int(n) if re.fullmatch(r"\d{1,6}", n) else 0)
                return self.page("Buch wählen", vw.pick_book(p, aim, system, books, more), active="/")
            with way.open(me, system, store) as b:
                if q.get("path"):
                    return self.page("Freigeben", vw.consent(p, system, store, q.get("book", "")[:200], q["path"],
                                                             b.pages(q["path"])), active="/")
                return self.page("Seiten wählen", vw.pick_page(p, system, store, q.get("book", "")[:200], b.items(),
                                                               q.get("kapitel", ""), b.items("/" + q["kapitel"])
                                                               if q.get("kapitel") else None), active="/")
        raise Problem(404, "Diese Seite gibt es nicht.")

    def wiki_post(self, p, seg, do, f, me, here):
        s, who, pid = self.store, self.who, p["id"]
        way, act = self.wiki_way()
        if seg == ["neu"]:
            if f.get("ja") != "1":
                raise Problem(422, "Ohne Ihre Zustimmung wird nichts freigegeben.")
            lid = kn.add_link(s, way, act, pid, f.get("system", ""), f.get("store", ""), f.get("book", ""),
                              f.get("path") or "/", who["uid"], self.wiki_base())
            s.log(me, f"Wiki-Quelle freigegeben: {kn.link(s, pid, lid)['title']} für {p['name']}")
            return self.redirect(f"{here}/quelle/{lid}")
        if len(seg) == 2 and seg[0] == "quelle":
            x = kn.link(s, pid, seg[1])
            if do == "neu" and x["uid"] == who["uid"]:
                said = kn.refresh(s, way, act, pid, x["id"], self.wiki_base())
                return self.redirect(f"{here}/quelle/{x['id']}?ok={v.u(said)}")
            if do == "weg" and (who["host"] or x["uid"] == who["uid"]):
                kn.drop_link(s, pid, x["id"])
                s.log(me, f"Wiki-Quelle entfernt: {x['title']} bei {p['name']}")
                return self.redirect(here)
            raise Problem(403, "Neu lesen kann nur, wer die Quelle verknüpft hat; entfernen auch ein Gastgeber.")
        self.need_host()
        if seg == ["ziel"]:
            if do == "weg":
                kn.drop_target(s, pid)
            elif do == "offen":
                t = kn.target(s, pid)
                if t:
                    kn.set_target(s, pid, t["system"], t["store"], t["book"], t["uid"], f.get("open") == "1")
            else:
                system, store, book = f.get("system", ""), f.get("store", ""), f.get("book", "")
                if do == "neu":
                    title = f.get("title", "")[:100]
                    if not title:
                        raise Problem(422, "Wie soll das Buch heißen?")
                    store, book = way.new_book(act, system, title)
                kn.set_target(s, pid, system, store, book, who["uid"], False)
            return self.redirect(here)
        if seg == ["abgleich"]:
            plan = kn.reconcile(s, way, act, p, self.wiki_base())
            return self.page("Abgleich", vw.plan_page(s, p, plan), active="/")
        if seg == ["schreiben"]:
            chosen = {k[2:]: f.get("r:" + k[2:], "") for k, x in f.items() if k.startswith("s:") and x == "1"}
            done = kn.write_pages(s, way, act, p, self.wiki_base(), chosen)
            n = sum(not why for _, why in done)
            if n:
                s.log(me, f"Ins Wiki geschrieben: {n} Seiten von {p['name']}")
            return self.page("Geschrieben", vw.written(p, done), active="/")
        if len(seg) == 2 and seg[0] == "vorschlag" and do in ("ok", "nein"):
            kn.decide(s, pid, seg[1], do == "ok", f.get("rev", ""), me)
            return self.redirect(here + "#vorschlaege")
        raise Problem(404, "Diese Seite gibt es nicht.")

    # ------------------------------------------------------------- Fragen
    def ask(self, c, p, f):
        """Eine Frage eines Besuchers (§4), dann zurück zur Seite mit dem Gespräch."""
        s, uid, here = self.store, self.who["uid"], f"/c/{v.u(c['id'])}"
        text = " ".join(f.get("q", "").split())[:500]
        token = f.get("g", "")
        talk = self.talks.get(token, uid, c["id"])
        back = f"{here}?g={token}" if talk else f"{here}?"
        if not text and not f.get("e"):
            return self.redirect(back.rstrip("?"))
        if self.cfg.talk_max and talk and len(talk["turns"]) >= self.cfg.talk_max:
            return self.redirect(back + "&m=lang")
        if not self.talks.allow(uid, self.cfg.person_hour):
            return self.redirect(back + "&m=viele")
        if not talk:
            token, talk = self.talks.new(uid, c["id"])
        rows = s.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", p["id"])
        chosen = next((r for r in rows if r["id"] == f.get("e") and r["status"] == "confirmed"), None)
        if chosen:
            text = chosen["question"]
            a = {"kind": "entry", "answer": chosen["answer"], "entry": chosen, "basis": text, "model": False}
        elif not text:
            raise Problem(404, "Diese Antwort wurde inzwischen zurückgezogen.")
        else:
            a = self.find(c, p, text, talk)
        self.note(c, p, talk, text, a, "web")
        return self.redirect(f"{here}?g={token}")

    def find(self, c, p, text, talk):
        """Die Antwort auf eine frei gestellte Frage, auf jedem Weg nach denselben Regeln (§4)."""
        s = self.store
        rows = s.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", p["id"])
        try:
            free = not self.cfg.code_day or s.counted_today(c, "model") < self.cfg.code_day
            return ans.answer(p, rows, text, talk["last"], [(t["q"], t["a"]) for t in talk["turns"] if t["kind"] != "away"],
                              self.server.model if free else None, self.cfg.context, kn.passages(s, p["id"]))
        except ans.Unreachable as e:
            print(f"Modell nicht nutzbar: {e}", flush=True)
            return {"kind": "away", "entry": None, "basis": "", "model": False,
                    "answer": "Diese Frage kann ich gerade nicht beantworten, weil das KI-Modell nicht verfügbar ist. Die "
                              "Fragen, die schon beantwortet sind, gehen weiterhin."}

    def note(self, c, p, talk, text, a, how):
        """Eine beantwortete Frage zählen, merken und, wenn der Code es so will, speichern. Gilt für jeden Weg."""
        s, page = self.store, None
        if a["model"]:
            s.count(c, "model")
        kind = "unknown" if a["kind"] == "open" else a["kind"]
        author = ""
        if a["kind"] == "open":
            s.count_asked(p["id"], a["entry"]["id"], c["place"])
        elif a["kind"] == "unknown":
            s.open_question(p["id"], text, c["place"], talk["last"])
        elif a["kind"] == "entry":
            author = s.visible_author(a["entry"])
        elif a["kind"] == "wiki":
            page = {k: a["passage"][k] for k in ("id", "url", "at")}
        reply = v.UNKNOWN if kind == "unknown" else a["answer"]
        s.count(c, kind)
        s.count_ask(c, a["entry"]["id"] if kind == "entry" else "", how)
        talk["last"] = a["entry"]["id"] if kind == "entry" else ""
        talk["at"] = time.time()
        talk["turns"].append({"q": text, "a": reply, "kind": kind, "basis": a["basis"], "author": author, "wiki": page})
        if c["history"]:
            s.turn(talk["mark"], c, text, reply, kind, a["basis"] if kind in ("entry", "wiki", "profile") else "")
        return talk["turns"][-1]


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128


def make_server(path, port, cfg=None, model=None, host="0.0.0.0", way=None, ear=None):
    srv = Server((host, port), Handler)
    srv.store, srv.cfg, srv.talks = Store(path), cfg or Config(), Talks()
    srv.model, srv.way = model or model_from_env(), way or way_from_env()
    srv.ear = ear or listen.Ear(env("OAAP_DESTINATION_SPRACHE_URL"))
    return srv


def cleaner(store):
    while True:
        try:
            n = store.clean()
            if n:
                print(f"{now()} abgelaufene Gespräche gelöscht: {n}", flush=True)
        except sqlite3.Error as e:
            print(f"Löschlauf: {type(e).__name__}: {e}", flush=True)
        time.sleep(3600)


def main():
    srv = make_server(os.path.join(env("PERSONAS_DATA_DIR", "/data"), "personas.db"), int(env("PORT", "8000")))
    threading.Thread(target=cleaner, args=(srv.store,), daemon=True, name="loeschlauf").start()
    print(f"{APP} {VERSION}: Modell {'ja' if srv.model.url else 'nein'}, erlaubte Herkünfte {len(srv.cfg.origins)}, "
          f"MCP-Gateway {'ja' if srv.way.ready() else 'nein'}, Spracherkennung {'ja' if srv.ear.url else 'nein'}",
          flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
