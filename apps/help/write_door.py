"""Die Schreibtür /pflege/v1 (RFC-0156 §5): Hilfeseiten von außen anlegen und ändern.

Die Plattform prüft den Schlüssel des Abos und seine Grenze; hier zählt nur, WER
kommt: `X-OAAP-User = api:<instanz>.<abo>`. Der Administrator trägt den Namen des
Abos an genau einer Quelle ein, und nur diese eine kann es beschreiben. Eine
Person kommt hier nie durch, auch kein Administrator.

Der Schlüssel selbst kommt in `Authorization` mit an (RFC-0156 F6). Er wird hier
nicht gelesen, nicht protokolliert und nicht weitergegeben.

Ein Schlüssel ändert Seiten, sonst nichts: keine Reichweite, keinen
Rollenfilter, keine Priorität, keine andere Quelle.
"""
import io
import json
import re
import socket
import time
from urllib.parse import parse_qs, unquote

import sources as src
import written

PREFIX = "/pflege/v1"
PRINCIPAL = re.compile(r"^api:[a-z0-9-]+\.([a-z0-9][a-z0-9-]{1,30})$")
MAX_PACKAGE = 50 * 1024 * 1024
SANDBOX = {"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'"}


def writer_of(headers):
    m = PRINCIPAL.match((headers.get("X-OAAP-User") or "").strip())
    return m.group(1) if m else ""


def source_of(lib, headers):
    """Die eine Quelle dieses Abos, oder None."""
    w = writer_of(headers)
    return next((e for e in lib.list.all() if w and e.get("writer") == w), None)


def limit_of(path):
    """So viel darf der Rumpf dieses Aufrufs haben."""
    return MAX_PACKAGE if path == PREFIX + "/package" else src.MAX_IMAGE


def log(entry, principal, what, paths):
    """Zeit setzt das Containerprotokoll; Pfade und Anzahl, nie der Text."""
    shown = ", ".join(paths[:10]) + (f" … ({len(paths)})" if len(paths) > 10 else "")
    print(f"geschrieben quelle={entry['id']} von={principal} was={what} anzahl={len(paths)} pfade={shown}", flush=True)


def handle(lib, method, path, query, headers, body):
    """(Code, Rumpf als dict oder bytes, Typ, Kopfzeilen)."""
    def out(code, doc, **h):
        return code, doc, "application/json; charset=utf-8", h

    principal = (headers.get("X-OAAP-User") or "").strip()
    entry = source_of(lib, headers)
    if not entry:
        return out(403, {"error": "Kein Zugang: hier schreibt nur ein Abo (Schlüssel aus dem Portal), dessen Name an "
                                  "einer Quelle dieser Hilfe eingetragen ist."})
    rest = path[len(PREFIX):] or "/"
    one = lambda k: (query.get(k) or [""])[0]  # noqa: E731
    git = entry["kind"] == "git"
    store = written.Store(lib.data_dir, entry["id"])
    try:
        if rest == "/source" and method == "GET":
            doc = {"id": entry["id"], "title": entry["title"], "kind": entry["kind"], "enabled": entry["enabled"],
                   "reach": entry["reach"], "role_filter": entry["role_filter"]}
            if git:
                st = (lib.state().get("git") or {}).get(entry["id"]) or {}
                doc.update(writable=False, fetched={k: st.get(k) for k in ("at", "ok", "error", "files")})
            else:
                cur = store.current()
                doc.update(writable=True, state=cur["n"], changed_at=cur["at"], pages=len(cur["pages"]),
                           bytes=sum(v[1] for v in cur["pages"].values()),
                           limits={"bytes": written.MAX_BYTES, "pages": written.MAX_FILES, "page_bytes": src.MAX_DOC,
                                   "image_bytes": src.MAX_IMAGE, "package_bytes": MAX_PACKAGE})
            return out(200, doc)
        if rest == "/fetch" and method == "POST":
            if not git:
                return out(409, {"error": "Diese Quelle wird geschrieben, nicht geholt."})
            if not entry["enabled"]:
                return out(409, {"error": "Diese Quelle ist ausgeschaltet."})
            st = (lib.refresh(entry["id"]).get("git") or {}).get(entry["id"]) or {}
            log(entry, principal, "holen", [])
            return out(200 if st.get("ok") else 502, {k: st.get(k) for k in ("ok", "at", "error", "files", "sha256")})
        if git and (rest == "/pages" or rest == "/package" or rest.startswith("/pages/")):
            return out(409, {"error": "Diese Quelle kommt aus Git: Seiten ändern Sie im Repository. "
                                      "POST /pflege/v1/fetch holt den neuen Stand."})
        if rest == "/pages" and method == "GET":
            cur = store.current()
            return out(200, {"state": cur["n"], "pages": [
                {"path": p, "digest": v[0], "bytes": v[1]} for p, v in sorted(cur["pages"].items())]})
        if rest == "/package" and method == "PUT":
            files, ignored = written.read_zip(io.BytesIO(body), strip=one("strip") == "true")
            dry = one("dry") == "true"
            if dry:
                d, n = store.diff(store.listing(files)), store.current()["n"]
            else:
                d, n = store.replace(files, principal)
                log(entry, principal, "paket", d["added"] + d["changed"] + d["removed"])
                lib.touch()
            return out(200, dict(d, dry=dry, state=n, ignored=ignored))
        if rest.startswith("/pages/") and len(rest) > len("/pages/"):
            page = unquote(rest[len("/pages/"):])
            if method == "GET":
                raw, sha = store.page(page)
                return 200, raw, src.image_type(raw) or "text/plain; charset=utf-8", dict(SANDBOX, ETag=f'"{sha}"')
            match, none = headers.get("If-Match"), headers.get("If-None-Match")
            if method == "PUT":
                new, sha, n = store.put(page, body, principal, match, none)
                log(entry, principal, "seite", [written.page_path(page)])
                lib.touch()
                return out(201 if new else 200, {"path": written.page_path(page), "digest": sha, "state": n},
                           ETag=f'"{sha}"')
            if method == "DELETE":
                n = store.delete(page, principal, match)
                log(entry, principal, "entfernt", [page])
                lib.touch()
                return out(200, {"path": page, "deleted": True, "state": n})
    except written.Missing:
        return out(404, {"error": "not found"})
    except written.Conflict:
        return out(412, {"error": "Die Seite ist inzwischen eine andere (oder es gibt sie schon). Neu lesen und noch einmal."})
    except src.Refused as e:
        return out(422, {"error": str(e)})
    known = {"/source": "GET", "/pages": "GET", "/package": "PUT", "/fetch": "POST"}
    if rest in known or rest.startswith("/pages/"):
        return out(405, {"error": "method not allowed"}, Allow=known.get(rest, "GET, PUT, DELETE"))
    return out(404, {"error": "not found"})


def discard(handler, limit=80 * 1024 * 1024, seconds=20):
    """Nach einer Ablehnung: die Antwort ist raus, der Rest des Rumpfs wird
    begrenzt gelesen und verworfen. Schlösse die App gleich, risse die Verbindung
    ab, und der Aufrufer (oder das Gateway) sähe den Grund nie."""
    handler.close_connection = True
    try:
        n = min(int(handler.headers.get("Content-Length") or 0), limit)
        handler.wfile.flush()
        handler.connection.shutdown(socket.SHUT_WR)
        handler.connection.settimeout(3)
        end = time.monotonic() + seconds
        while n > 0 and time.monotonic() < end:
            got = handler.rfile.read1(min(n, 1 << 16))
            if not got:
                break
            n -= len(got)
    except (OSError, ValueError):
        pass


def answer(handler, method, path, raw_query):
    """Von app.py gerufen: erst der Zugang, dann der Rumpf -- wer nicht darf, bringt nichts herein."""
    lib = handler.lib
    if not source_of(lib, handler.headers):
        code, doc, ctype, h = handle(lib, method, path, {}, handler.headers, b"")
        handler.send(code, json.dumps(doc, ensure_ascii=False), ctype, h)
        return discard(handler)
    body = b""
    if method in ("PUT", "POST"):
        if handler.headers.get("Content-Length") is None and method == "PUT":
            handler.close_connection = True
            return handler.json(411, {"error": "Content-Length fehlt (kein gestückelter Rumpf)."})
        try:
            n = int(handler.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= limit_of(path):
            handler.json(413, {"error": f"Rumpf größer als {limit_of(path) // (1024 * 1024)} MB."})
            return discard(handler)
        body = handler.rfile.read(n)
        if len(body) != n:
            return handler.json(400, {"error": "Der Rumpf kam nicht vollständig an."})
    code, doc, ctype, h = handle(lib, method, path, parse_qs(raw_query), handler.headers, body)
    return handler.send(code, doc if isinstance(doc, bytes) else json.dumps(doc, ensure_ascii=False), ctype, h)
