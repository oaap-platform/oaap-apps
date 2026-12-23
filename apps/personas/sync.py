"""Die Schnittstelle /sync/v1 (RFC-0157 §6): Personas von außen pflegen und abgleichen.

Hier kommt nur ein Abo durch (`X-OAAP-User = api:<instanz>.<name>`); die Plattform hat
seinen Schlüssel und seine Grenze schon geprüft. Eine Person kommt nie durch, auch kein
Administrator. Der Schlüssel selbst steht in `Authorization`; er wird hier nicht gelesen.
"""
import json
import os
import re
from urllib.parse import parse_qs, unquote

import qr
import svgcheck
from store import EMOTION, Problem, valid_id

PREFIX = "/sync/v1"
PRINCIPAL = re.compile(r"^api:[a-z0-9-]+\.([a-z0-9][a-z0-9-]{0,40})$")
MAX_BODY = 4 * 1024 * 1024
BATCH = 200
JSON = "application/json; charset=utf-8"
OPENAPI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "api", "sync-openapi.json")
DAY = re.compile(r"\d{4}-\d\d-\d\d\Z")


def client_of(headers):
    m = PRINCIPAL.match((headers.get("X-OAAP-User") or "").strip())
    return m.group(1) if m else ""


ORIGIN = re.compile(r"(https?)://(\*\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)*)(:\d{1,5}|:\*)?")
EXTENSION = re.compile(r"chrome-extension://(\*|[a-p]{32})")
LABEL = r"[a-z0-9-]+"


def origins(entries):
    """→ (Muster, Einträge ohne Sinn). `https://*.firma.de` meint jeden Namen darunter, nicht die Domain
    selbst; `chrome-extension://*` jede Erweiterung, denn deren Kennung wechselt je Installation.
    `http://localhost:*` jeden Port des eigenen Rechners, für Entwickler.
    Ein Muster für das ganze Netz gibt es nicht, auch nicht als `https://*.de`."""
    out, bad = [], set()
    for e in entries:
        x = e.lower()
        ext, m = EXTENSION.fullmatch(x), ORIGIN.fullmatch(x)
        if ext:
            out.append(re.compile("chrome-extension://" + ("[a-p]{32}" if ext[1] == "*" else ext[1])))
        elif m and m[4] == ":*":
            if m[2] or m[3] not in ("localhost", "127.0.0.1"):
                bad.add(e)
            else:
                out.append(re.compile(rf"{m[1]}://{re.escape(m[3])}(?::\d{{1,5}})?"))
        elif m and (not m[2] or m[1] == "https" and "." in m[3]):
            star = rf"{LABEL}(?:\.{LABEL})*\." if m[2] else ""
            out.append(re.compile(rf"{m[1]}://{star}{re.escape(m[3] + (m[4] or ''))}"))
        else:
            bad.add(e)
    return out, bad


def cors(origin, allowed):
    """Kopfzeilen für einen Browser, dessen Herkunft der Administrator eingetragen hat."""
    if not origin or not any(p.fullmatch(origin) for p in allowed):
        return {"Vary": "Origin"}
    return {"Access-Control-Allow-Origin": origin, "Vary": "Origin",
            "Access-Control-Expose-Headers": "ETag, Retry-After"}


def preflight(origin, allowed):
    h = cors(origin, allowed)
    if "Access-Control-Allow-Origin" not in h:
        return 403, h
    h.update({"Access-Control-Allow-Methods": "GET, PUT, POST, DELETE, OPTIONS",
              "Access-Control-Allow-Headers": "Authorization, Content-Type, If-Match, If-None-Match",
              "Access-Control-Max-Age": "600"})
    return 204, h


def handle(store, method, path, query, headers, body, base_url, conversation_clients):
    """→ (Code, Rumpf als dict oder bytes, Typ, Kopfzeilen)"""
    try:
        return route(store, method, path, parse_qs(query, keep_blank_values=True), headers, body, base_url,
                     conversation_clients)
    except Problem as e:
        doc = {"error": e.text}
        if e.current is not None:
            doc["current"] = e.current
        return e.code, doc, JSON, etag(e.current) if e.current else {}


def etag(doc):
    return {"ETag": f'"{doc["revision"]}"'}


def parse(body):
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise Problem(400, "Der Rumpf ist kein gültiges JSON.") from None


def route(store, method, path, q, headers, body, base_url, conversation_clients):
    client = client_of(headers)
    if not client:
        raise Problem(403, "Kein Zugang: hier schreibt nur ein Abo mit seinem Schlüssel aus dem Portal.")
    who = "client:" + client
    one = lambda k: (q.get(k) or [""])[0].strip()  # noqa: E731
    match, none = headers.get("If-Match"), headers.get("If-None-Match")
    seg = [unquote(s) for s in path[len(PREFIX):].strip("/").split("/")]

    def ok(doc, code=200, **extra):
        return code, {**doc, **extra}, JSON, etag(doc) if "revision" in doc else {}

    def written(new, doc, ignored=()):
        return ok(doc, 201 if new else 200, **({"ignored": list(ignored)} if ignored else {}))

    def found(doc, what):
        if doc is None:
            raise Problem(404, what + " gibt es nicht.")
        return doc

    def wrong():
        raise Problem(405, "Diese Methode gibt es hier nicht.")

    if seg == ["openapi.json"]:
        if method != "GET":
            wrong()
        with open(OPENAPI, encoding="utf-8") as f:
            return 200, {**json.load(f), "servers": [{"url": base_url + PREFIX}]}, JSON, {}

    if seg == ["changes"]:
        if method != "GET":
            wrong()
        since = one("since") or "0"
        if since == "latest":
            return ok(store.changes(None))
        if not re.fullmatch(r"\d{1,15}", since):
            raise Problem(400, "since muss der Cursor aus einer früheren Antwort sein, oder latest.")
        return ok(store.changes(int(since), persona=one("persona")))

    if seg[0] == "personas":
        if len(seg) == 1:
            if method != "GET":
                wrong()
            return ok({"personas": [{k: p[k] for k in ("id", "name", "description", "revision", "changedAt")}
                                    for p in store.personas()]})
        pid = seg[1]
        if len(seg) == 2:
            if method == "GET":
                return ok(found(store.persona(pid), "Diese Persona"))
            if method == "PUT":
                return written(*store.put_persona(pid, parse(body), who, match, none))
            if method == "DELETE":
                store.delete_persona(pid, who, match)
                return 204, b"", JSON, {}
            wrong()
        found(store.persona(pid), "Diese Persona")
        if seg[2] == "figures" and len(seg) == 4:
            emotion = seg[3]
            if not EMOTION.match(emotion):
                raise Problem(422, "Der Name der Emotion ist ungültig: Kleinbuchstaben, Ziffern und -.")
            if method == "GET":
                f = found(store.figure(pid, emotion), "Diese Figur")
                return 200, f["data"], f["type"], {"ETag": f'"{f["rev"]}"'}
            if method == "PUT":
                try:
                    kind = svgcheck.check(body)
                except svgcheck.Refused as e:
                    raise Problem(422, str(e)) from None
                return written(*store.put_figure(pid, emotion, kind, body, who, match, none))
            if method == "DELETE":
                store.delete_figure(pid, emotion, who, match)
                return 204, b"", JSON, {}
            wrong()
        if seg[2] == "entries" and len(seg) == 3:
            if method != "GET":
                wrong()
            return ok({"entries": store.entries(pid, one("status") or None)})
        if seg[2] == "entries" and len(seg) == 4:
            eid = seg[3]
            if method == "GET":
                return ok(found(store.entry(pid, eid), "Diesen Eintrag"))
            if method == "PUT":
                return written(*store.put_entry(pid, eid, parse(body), who, match, none))
            if method == "DELETE":
                store.delete_entry(pid, eid, who, match)
                return 204, b"", JSON, {}
            wrong()
        if seg[2:] == ["entries:batch"]:
            if method != "POST":
                wrong()
            return ok(batch(store, pid, parse(body), who, one("dry") == "true"))

    if seg[0] == "places":
        if len(seg) == 1 and method == "GET":
            return ok({"places": store.places()})
        if len(seg) == 2 and method == "GET":
            return ok(found(store.place(seg[1]), "Diesen Standort"))
        if len(seg) == 2 and method == "PUT":
            return written(*store.put_place(seg[1], parse(body), who, match, none))
        wrong()
    if seg[0] == "codes":
        if len(seg) == 1 and method == "GET":
            return ok({"codes": [with_url(c, base_url) for c in store.codes()]})
        if len(seg) == 3 and seg[2] in ("qr.png", "qr.svg") and method == "GET":
            c = found(store.code(seg[1]), "Diesen Code")
            return (*qr_image(code_url(c, base_url), seg[2][3:]), {})
        if len(seg) == 2 and method == "GET":
            return ok(with_url(found(store.code(seg[1]), "Diesen Code"), base_url))
        if len(seg) == 2 and method == "PUT":
            doc = parse(body)
            if isinstance(doc, dict):
                doc.pop("url", None)
            new, c = store.put_code(seg[1], doc, who, match, none)
            return written(new, with_url(c, base_url))
        wrong()
    if seg == ["conversations"]:
        if method != "GET":
            wrong()
        if client not in conversation_clients:
            raise Problem(403, "Dieses Abo darf keine Gespräche lesen. Das schaltet die Administration je Abo frei.")
        for k in ("from", "to"):
            if one(k) and not DAY.match(one(k)):
                raise Problem(400, f"{k} muss ein Tag wie 2027-01-15 sein.")
        docs = store.conversations(one("place"), one("from"), one("to"), one("persona"))
        store.log(who, f"Gespräche gelesen: {len(docs)}")
        return ok({"conversations": docs})
    raise Problem(404, "Diesen Weg gibt es nicht. Die Beschreibung liegt im Portal an dieser App.")


def code_url(c, base_url):
    return f"{base_url}/c/{c['id']}"


def with_url(c, base_url):
    return {**c, "url": code_url(c, base_url)}


def qr_image(url, kind):
    m = qr.encode(url)
    return (200, qr.png(m, 12), "image/png") if kind == "png" else (200, qr.svg(m, 8).encode(), "image/svg+xml")


def batch(store, pid, doc, who, dry):
    """Bis 200 Schreibaufrufe, je Eintrag ein Ergebnis. Einer, der nicht geht, hält die
    anderen nicht auf. `dry`: dieselbe Prüfung in derselben Reihenfolge, nichts bleibt."""
    items = doc.get("items") if isinstance(doc, dict) else None
    if not isinstance(items, list) or not 1 <= len(items) <= BATCH:
        raise Problem(422, f"items muss eine Liste mit 1 bis {BATCH} Einträgen sein.")
    out = []
    with store.tx(dry=dry):
        for it in items:
            r = {"id": it.get("id") if isinstance(it, dict) else None}
            try:
                if not isinstance(it, dict):
                    raise Problem(422, "Jeder Eintrag der Liste muss ein Objekt sein.")
                eid = valid_id(it.get("id"), "Die Kennung des Eintrags")
                m, n = it.get("ifMatch"), it.get("ifNoneMatch")
                m, n = (None if m is None else str(m)), (None if n is None else str(n))
                if it.get("delete") is True:
                    store.delete_entry(pid, eid, who, m)
                    r["status"] = 204
                else:
                    new, e, ignored = store.put_entry(pid, eid, it.get("entry"), who, m, n)
                    r.update(status=201 if new else 200, revision=e["revision"], entryStatus=e["status"])
                    if ignored:
                        r["ignored"] = ignored
                    if dry:
                        del r["revision"]
            except Problem as e:
                r.update(status=e.code, error=e.text, **({"current": e.current} if e.current else {}))
            out.append(r)
    return {"dry": dry, "results": out, "failed": sum(r["status"] >= 400 for r in out)}
