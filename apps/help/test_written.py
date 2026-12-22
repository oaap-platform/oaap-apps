#!/usr/bin/env python3
"""Hilfe von außen schreiben (RFC-0156 Stufe 2): Schreibtür, ZIP, Stände, Upload.

    python3 test_written.py
"""
import contextlib
import io
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from html import unescape
from http.server import ThreadingHTTPServer
from urllib.parse import quote, urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import app  # noqa: E402
import source_list as sl  # noqa: E402
import sources as src  # noqa: E402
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


def pack(files, **kw):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    return buf.getvalue()


DATA = tempfile.mkdtemp(prefix="help-wr-")
env = {"HELP_DOCS_DIR": os.path.join(DATA, "none"), "HELP_SEED_FILE": os.path.join(DATA, "none.tgz"),
       "HELP_PUBLIC": "on", "OAAP_DESTINATION_BUCH_URL": "http://127.0.0.1:9/"}
lib = Library(DATA, env)
lib.rebuild()
app.Handler.log_message = lambda *a: None
web = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
web.lib = lib
threading.Thread(target=web.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{web.server_port}"
LOG = io.StringIO()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def raw(method, path, data=None, **h):
    h = {k.replace("_", "-"): v for k, v in h.items()}
    try:
        with contextlib.redirect_stdout(LOG):
            r = urllib.request.build_opener(NoRedirect).open(
                urllib.request.Request(BASE + path, data=data, headers=h, method=method), timeout=20)
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


KEY = "geheimer-schluessel-4711"


def api(method, path, data=None, who="api:help.pipeline", **h):
    c, b, hd = raw(method, "/pflege/v1" + path, data, X_OAAP_User=who, X_OAAP_Roles="user",
                   Authorization="Bearer " + KEY, **h)
    try:
        return c, json.loads(b), hd
    except ValueError:
        return c, b, hd


def admin(path, f=None, **h):
    d = urlencode(f).encode() if f is not None else None
    c, b, hd = raw("POST" if d is not None else "GET", path, d,
                   **dict({"X_OAAP_Roles": "admin", "X_OAAP_User": "chefin", "Origin": BASE}, **h))
    return c, unescape(b.decode("utf-8", "replace")), hd


def upload(sid, data, strip=True, **h):
    b = "XyZ"
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="id"\r\n\r\n{sid}\r\n'.encode()]
    if strip:
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="strip"\r\n\r\non\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="d.zip"\r\n'
                 "Content-Type: application/zip\r\n\r\n".encode() + data + f"\r\n--{b}--\r\n".encode())
    h = dict({"X_OAAP_Roles": "admin", "X_OAAP_User": "chefin", "Origin": BASE,
              "Content_Type": "multipart/form-data; boundary=" + b}, **h)
    c, t, _ = raw("POST", "/admin/paket", b"".join(parts), **h)
    return c, unescape(t.decode("utf-8", "replace"))


def hidden(html_text, action):
    form = re.search(rf'<form[^>]*action="{re.escape(action)}".*?</form>', html_text, re.S)
    return dict(re.findall(r'name="?(\w+)"? value="([^"]*)"', form.group(0))) if form else None


def settle():
    for _ in range(200):
        if not lib._touch["running"]:
            return
        time.sleep(0.05)


def seen(ref, role="user", public=False):
    settle()
    pre = "/public" if public else ""
    return raw("GET", f"{pre}/api/v1/docs/{quote(ref)}", **({} if public else {"X_OAAP_Roles": role}))[0]


FORM = {"new": "1", "kind": "written", "id": "team", "title": "Teamhandbuch", "lang": "de", "aud_user": "on",
        "enabled": "on", "role_filter": "on", "priority": "40", "writer": "pipeline", "product": ""}

# --- anlegen
c, t, _ = admin("/admin/quelle/neu-geschrieben")
ok("Formular für eine geschriebene Quelle", c == 200 and 'name="writer"' in t and 'name="destination"' not in t, t)
c, t, h = admin("/admin/quelle", FORM)
ok("geschriebene Quelle angelegt", c == 303 and lib.list.get("team")["kind"] == "written", t)
ok("... beginnt angemeldet", lib.list.get("team")["reach"] == "signed-in")
c, t, _ = admin("/admin/quelle", dict(FORM, id="zwei", title="Zwei"))
ok("ein Abo gehört zu genau einer Quelle", c == 400 and "schreibt schon in „Teamhandbuch“" in t, t)
c, t, _ = admin("/admin/quelle", dict(FORM, id="zwei", title="Zwei", writer="Böse Zeichen"))
ok("falscher Name eines Abos", c == 400 and "Abo:" in t)
admin("/admin/quelle", dict(FORM, id="zwei", title="Zwei", writer="andere"))
c, t, _ = admin("/admin/quelle", dict(FORM, id="buch", title="Buch", kind="git", writer="gitlauf", destination="buch",
                                       archive_path="/a.tar.gz", every_hours="6"))
ok("Git-Quelle mit Abo", lib.list.get("buch")["writer"] == "gitlauf", t)
c, t, _ = admin("/admin/quelle", dict(FORM, new="0", kind="git", id="team", reach="signed-in", destination="buch",
                                       archive_path="/a.tar.gz", every_hours="6"))
ok("die Art bleibt, was das Formular auch sagt", lib.list.get("team")["kind"] == "written")
try:
    lib.list.save(dict(lib.list.get("team"), kind="git", git={"destination": "buch", "archive_path": "/a"}))
    ok("Art ändern: abgelehnt", False)
except src.Refused as e:
    ok("Art ändern: abgelehnt", "Art einer Quelle" in str(e))
ok("Liste übersteht das Neuladen", Library(DATA, env).list.get("team")["writer"] == "pipeline")

# --- wer darf
PAGE = "# Start\n\nTeamwort eins. ![Bild](bilder/a.png)\n".encode()
for who, label in (("", "ohne Kopf"), ("anna", "eine Person"), ("chefin", "eine Administratorin"),
                   ("api:help.fremd", "ein Abo, das nirgends steht"), ("api:help.", "ein leeres Abo"),
                   ("client:help.pipeline", "eine andere Art Client"), ("api:help.pipeline.x", "ein längerer Name"),
                   ("API:help.pipeline", "andere Schreibweise")):
    res = {api(m, p, d, who=who)[0] for m, p, d in (
        ("GET", "/source", None), ("GET", "/pages", None), ("PUT", "/pages/x.md", PAGE), ("DELETE", "/pages/x.md", None),
        ("PUT", "/package", b"x"), ("POST", "/fetch", b""), ("GET", "/quatsch", None))}
    ok(f"403 auf jedem Weg: {label}", res == {403}, res)
ok("... auch mit Rolle admin", raw("PUT", "/pflege/v1/pages/x.md", PAGE, X_OAAP_User="chefin", X_OAAP_Roles="admin")[0] == 403)
ok("... und nichts geschrieben", not written.Store(DATA, "team").states())
for p in ("/public/pflege/v1/source", "/public/pflege/v1/pages"):
    ok(f"nie unter {p}", raw("GET", p, X_OAAP_User="api:help.pipeline")[0] == 404)
ok("PUT außerhalb der Tür", raw("PUT", "/api/v1/docs/x", b"x", X_OAAP_Roles="admin")[0] == 405)
ok("DELETE außerhalb der Tür", raw("DELETE", "/admin/quelle/team", X_OAAP_Roles="admin")[0] == 405)

# --- einzelne Seiten
c, d, _ = api("GET", "/source")
ok("source: nur die eigene, mit Grenzen", c == 200 and d["id"] == "team" and d["writable"] and d["pages"] == 0
   and d["limits"]["pages"] == 5000, d)
c, d, h = api("PUT", "/pages/start.md", PAGE)
E1 = h.get("ETag")
ok("Seite angelegt: 201 mit Prüfsumme", c == 201 and E1 == f'"{src.sha256(PAGE)}"' and d["state"] == 1, (c, d))
ok("... nach Sekunden für den Leserkreis zu lesen", seen("team:start") == 200)
ok("... und nicht für andere Rollen", seen("team:start", "support") in (200, 404) and seen("team:start", public=True) == 404)
c, d, _ = api("PUT", "/pages/start.md", PAGE)
ok("derselbe Inhalt: 200, kein neuer Stand", c == 200 and d["state"] == 1, d)
c, b, h = api("GET", "/pages/start.md")
ok("zurückgelesen, als Text und eingesperrt", c == 200 and b == PAGE and h["Content-Type"].startswith("text/plain")
   and "sandbox" in h["Content-Security-Policy"], h)
c, d, _ = api("PUT", "/pages/start.md", PAGE + b"zwei", If_Match='"falsch"')
ok("If-Match mit alter Fassung: 412", c == 412, d)
ok("... Inhalt unverändert", api("GET", "/pages/start.md")[1] == PAGE)
c, d, h = api("PUT", "/pages/start.md", PAGE + b"zwei\n", If_Match=E1)
ok("If-Match mit richtiger Fassung: 200", c == 200 and h["ETag"] != E1, d)
ok("If-None-Match * ersetzt nie", api("PUT", "/pages/start.md", b"# X\n", If_None_Match="*")[0] == 412)
ok("If-None-Match * legt an", api("PUT", "/pages/neu%20eins.md", b"# Neu\n", If_None_Match="*")[0] == 201)
ok("If-Match auf eine fehlende Seite: 412", api("PUT", "/pages/fehlt.md", b"# X\n", If_Match="*")[0] == 412)
ok("Bild geschrieben", api("PUT", "/pages/bilder/a.png", PNG)[0] == 201)
settle()
ok("Bild über die Seite zu sehen", raw("GET", "/media/team/bilder/a.png", X_OAAP_Roles="user")[0] == 200)
ok("Bild ohne Anmeldung nicht", raw("GET", "/public/media/team/bilder/a.png")[0] == 404)
c, d, _ = api("GET", "/pages")
ok("Liste der Seiten", [p["path"] for p in d["pages"]] == ["bilder/a.png", "neu eins.md", "start.md"], d)
ok("löschen mit falscher Fassung: 412", api("DELETE", "/pages/start.md", If_Match='"x"')[0] == 412)
ok("löschen", api("DELETE", "/pages/neu%20eins.md")[0] == 200 and api("GET", "/pages/neu%20eins.md")[0] == 404)
ok("... noch einmal: 404", api("DELETE", "/pages/neu%20eins.md")[0] == 404)
ok("viele Seiten in Folge sind EIN Stand", len(written.Store(DATA, "team").states()) == 1)
ok("die andere Quelle hat davon nichts", api("GET", "/pages", who="api:help.andere")[1]["pages"] == [])

# --- was abgelehnt wird
for path in ("../x.md", "a/../../x.md", "/x.md", "a//b.md", ".versteckt.md", "a/.git/x.md", "x.html", "x.md.exe", "x.js",
             "a\\b.md", "x\n.md", "x\0.md", "AGENTS.md", "unter/CLAUDE.md", "unter/help.yaml", "a" * 201 + ".md",
             "/".join("abcdefghijk") + ".md", "x .md/ y.md", "C:/x.md"):
    c, d, _ = api("PUT", "/pages/" + quote(path, safe=""), b"# X\n")
    ok(f"Pfad abgelehnt: {path[:24]!r}", c == 422, (c, d))
for path, data, label in (("a.png", b"kein bild", "Bild ohne Bild"), ("a.md", b"\xff\xfe", "kein UTF-8"),
                          ("a.md", b"x\0y", "Nullzeichen"), ("a.md", b"x" * (src.MAX_DOC + 1), "Seite über 2 MB"),
                          ("a.svg", b"<html><script>1</script></html>", "HTML als SVG")):
    c, d, _ = api("PUT", "/pages/" + path, data)
    ok(f"Inhalt abgelehnt: {label}", c == 422, (c, d))
with socket.create_connection(("127.0.0.1", web.server_port), 10) as s:
    s.sendall(b"PUT /pflege/v1/pages/a.md HTTP/1.1\r\nHost: x\r\nX-OAAP-User: api:help.pipeline\r\n"
              b"Content-Length: 999999999\r\n\r\n")
    ok("zu großer Rumpf: 413, bevor er kommt", b" 413 " in s.recv(400))
with socket.create_connection(("127.0.0.1", web.server_port), 10) as s:
    s.sendall(b"PUT /pflege/v1/package HTTP/1.1\r\nHost: x\r\nX-OAAP-User: anna\r\nContent-Length: 40000000\r\n\r\n")
    ok("fremder Rumpf: 403, bevor er kommt", b" 403 " in s.recv(400))
with socket.create_connection(("127.0.0.1", web.server_port), 10) as s:
    s.sendall(b"PUT /pflege/v1/pages/a.md HTTP/1.1\r\nHost: x\r\nX-OAAP-User: api:help.pipeline\r\n"
              b"Transfer-Encoding: chunked\r\n\r\n")
    ok("gestückelter Rumpf: 411", b" 411 " in s.recv(400))
big = b"x" * (12 << 20)
ok("großer Rumpf eines Fremden: der Grund kommt an", api("PUT", "/package", big, who="anna")[0] == 403)
ok("... ebenso bei zu großer Seite", api("PUT", "/pages/a.md", big)[0] == 413)
ok("falsche Methode: 405", api("POST", "/pages/start.md", b"")[0] == 405 and api("PUT", "/source", b"")[0] == 405)
ok("unbekannter Weg: 404", api("GET", "/quatsch")[0] == 404)

# --- Pakete
BOOK = {"start.md": PAGE + b"drei\n", "admin/regel.md": "---\naudience: [admin]\n---\n# Regel\n\nTeamwort intern\n",
        "bilder/a.png": PNG, "help.yaml": "docs:\n  - title: \"Aus dem Paket\"\n    reach: public\n    priority: 99\n"}
before = api("GET", "/pages")[1]
c, d, _ = api("PUT", "/package?dry=true", pack(BOOK))
ok("dry: sagt, was sich ändern würde", c == 200 and d["added"] == ["admin/regel.md", "help.yaml"] and d["changed"] == ["start.md"]
   and d["removed"] == [] and d["unchanged"] == 1 and d["dry"], d)
ok("... und ändert nichts", api("GET", "/pages")[1] == before)
c, d, _ = api("PUT", "/package", pack(BOOK))
ok("Paket übernommen", c == 200 and d["state"] == before["state"] + 1, d)
ok("Seite für admin da, für user nicht", seen("team:admin/regel", "admin") == 200 and seen("team:admin/regel") == 404)
e = lib.list.get("team")
ok("help.yaml ändert weder Reichweite noch Priorität", e["reach"] == "signed-in" and e["priority"] == 40)
ok("... aber den Titel", any(p["title"] == "Aus dem Paket" for p in lib.products(roles={"user"})))
c, d, _ = api("PUT", "/package", pack({"nur.md": "# Nur\n\nTeamwort nur\n"}))
ok("ein Paket ersetzt alles", d["removed"] == ["admin/regel.md", "bilder/a.png", "help.yaml", "start.md"], d)
ok("... auch im Index", seen("team:start") == 404 and seen("team:nur") == 200)
c, d, _ = api("PUT", "/package", pack({"nur.md": "# Nur\n\nTeamwort nur\n"}))
ok("dasselbe Paket noch einmal: kein neuer Stand", len(written.Store(DATA, "team").states()) == 3, d)
c, d, _ = api("PUT", "/package?dry=true&strip=true", pack({"doku/a.md": "# A\n", "doku/b/c.md": "# C\n", "__MACOSX/doku/._a.md": "x",
                                                            "doku/.DS_Store": "x"}))
ok("strip: oberster Ordner fällt weg, Beifang übergangen", d["added"] == ["a.md", "b/c.md"] and len(d["ignored"]) == 2, d)


def info(name, mode=None):
    z = zipfile.ZipInfo(name)
    if mode:
        z.external_attr = mode << 16
    return z


def bad(files, patch=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("gut.md", "# Gut\n")
        for n, d in files:
            z.writestr(n, d)
    b = buf.getvalue()
    return patch(b) if patch else b


def encrypted(b):
    b = bytearray(b)
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = b.find(sig)
        b[i + off] |= 1
    return bytes(b)


def liar(b):
    """Das Verzeichnis nennt die große Datei klein."""
    b = bytearray(b)
    i = b.rfind(b"PK\x01\x02")
    b[i + 24:i + 28] = struct.pack("<I", 10)
    return bytes(b)


import warnings  # noqa: E402
warnings.simplefilter("ignore")
state = api("GET", "/pages")[1]
for label, data in (
        ("Pfad nach oben", bad([("../x.md", "x")])), ("Pfad nach oben, tief", bad([("a/../../x.md", "x")])),
        ("absoluter Pfad", bad([("/etc/x.md", "x")])), ("Laufwerk", bad([("C:/x.md", "x")])),
        ("umgekehrter Schrägstrich", bad([("abb.md", "x")], lambda b: b.replace(b"abb.md", b"a\\b.md"))),
        ("Link", bad([(info("l.md", 0o120777), "/etc/passwd")])), ("Gerät", bad([(info("g.md", 0o020666), "x")])),
        ("verschlüsselt", bad([], encrypted)), ("fremder Dateityp", bad([("x.exe", "x")])),
        ("HTML", bad([("x.html", "x")])), ("doppelter Eintrag", bad([("d.md", "1"), ("d.md", "2")])),
        ("Bild ohne Bild", bad([("x.png", "x")])), ("Seite über 2 MB", bad([("x.md", b"x" * (src.MAX_DOC + 1))])),
        ("gelogene Größe", bad([("x.md", b"x" * (src.MAX_DOC + 9))], liar)),
        ("kein ZIP", b"hallo"), ("leer", b""), ("abgeschnitten", pack(BOOK)[:-30]),
        ("beschädigt", bad([], lambda b: b[:40] + b"\xff\xff\xff" + b[43:])),
        ("ohne eine Seite", pack({"a.png": PNG})), ("zu viele Einträge", pack({f"{i}.md": "x" for i in range(5001)}))):
    c, d, _ = api("PUT", "/package", data)
    ok(f"Paket abgelehnt: {label}", c == 422 and "error" in d, (c, d))
keep, written.MAX_BYTES = written.MAX_BYTES, 1 << 20
c, d, _ = api("PUT", "/package", pack({f"{i}.md": b"y" * 300000 for i in range(5)}))
ok("Paket abgelehnt: ausgepackt zu groß (kleine Datei, viel Inhalt)", c == 422 and "Ausgepackt" in d["error"], d)
written.MAX_BYTES = keep
ok("nach allen Ablehnungen: Inhalt unverändert", api("GET", "/pages")[1] == state)

# --- Git-Quelle
for m, p in (("GET", "/pages"), ("PUT", "/pages/x.md"), ("PUT", "/package"), ("DELETE", "/pages/x.md")):
    c, d, _ = api(m, p, b"# X\n" if m == "PUT" else None, who="api:help.gitlauf")
    ok(f"Git-Quelle: {m} {p} → 409 mit Rat", c == 409 and "Repository" in d["error"], (c, d))
c, d, _ = api("POST", "/fetch", b"", who="api:help.gitlauf")
ok("Git-Quelle: fetch meldet das Scheitern", c == 502 and not d["ok"] and d["error"], (c, d))
ok("fetch auf geschriebener Quelle: 409", api("POST", "/fetch", b"")[0] == 409)

# --- Upload im Browser
c, t = upload("team", pack({"dok/start.md": PAGE, "dok/nur.md": "# Nur\n\nTeamwort nur\n"}))
f = hidden(t, "/admin/paket/ja")
ok("Upload zeigt erst die Vorschau", c == 200 and "Neu (1)" in t and "start.md" in t and f, t[-900:])
ok("... und übernimmt noch nichts", api("GET", "/pages")[1] == state)
api("PUT", "/pages/dazwischen.md", b"# Dazwischen\n")
c, t2, _ = admin("/admin/paket/ja", f)
ok("inzwischen schrieb die Pipeline: 409, nichts übernommen", c == 409 and api("GET", "/pages/dazwischen.md")[0] == 200, (c, t2[-300:]))
c, t = upload("team", pack({"dok/start.md": PAGE}))
f = hidden(t, "/admin/paket/ja")
c, t2, _ = admin("/admin/paket/ja", dict(f, digest="0" * 64))
ok("anderes Paket als das gezeigte: abgelehnt", c == 400, t2[-300:])
c, _t, h = admin("/admin/paket/ja", f)
ok("Übernehmen", c == 303 and [p["path"] for p in api("GET", "/pages")[1]["pages"]] == ["start.md"], h)
ok("... und das Paket liegt nicht mehr herum", not os.path.exists(written.Store(DATA, "team").pending))
ok("... im Stand steht, wer es war", written.Store(DATA, "team").current()["by"] == "chefin")
c, t = upload("team", pack({"b.md": "# B\n"}))
admin("/admin/paket/nein", {"id": "team"})
ok("Abbrechen räumt auf", not os.path.exists(written.Store(DATA, "team").pending))
ok("Upload abgelehnt mit Grund", "keine ZIP-Datei" in upload("team", b"quatsch")[1])
ok("Upload nur für admin", upload("team", pack({"b.md": "# B\n"}), X_OAAP_Roles="user")[0] == 403)
ok("Upload nur von dieser Seite", upload("team", pack({"b.md": "# B\n"}), Origin="https://boese.example")[0] == 403)
ok("Upload in eine Git-Quelle: abgelehnt", upload("buch", pack({"b.md": "# B\n"}))[0] == 400)
ok("Upload in eine feste Quelle: abgelehnt", upload("apps", pack({"b.md": "# B\n"}))[0] == 400)
for p in ("/admin/paket/ja", "/admin/stand"):
    ok(f"{p} nur für admin", admin(p, {"id": "team"}, X_OAAP_Roles="user")[0] == 403)

# --- Stände
c, t, _ = admin("/admin/quelle/team")
ok("Seite zeigt die Stände", c == 200 and "Zurück zu diesem Stand" in t and "(jetzt)" in t, t[-600:])
store = written.Store(DATA, "team")
want = next(s for s in store.states() if "admin/regel.md" in s["pages"])
base = store.current()["n"]
c, t, _ = admin("/admin/stand", {"id": "team", "n": want["n"], "base": base})
f = hidden(t, "/admin/stand")
ok("Zurück fragt erst und zeigt die Änderung", c == 200 and "admin/regel.md" in t and store.current()["n"] == base and f, t[-600:])
c, _t, _ = admin("/admin/stand", f)
ok("alter Stand ist wieder da, als neuer", c == 303 and store.current()["pages"] == want["pages"] and store.current()["n"] == base + 1)
ok("... auch im Index", seen("team:admin/regel", "admin") == 200)
ok("veraltete Bestätigung: 409", admin("/admin/stand", f)[0] == 409)
ok("Stand, den es nicht gibt", admin("/admin/stand", {"id": "team", "n": "999", "base": "1"})[0] == 400)
for i in range(14):
    api("PUT", "/package", pack({"start.md": f"# Start {i}\n\nTeamwort\n"}))
st = store.states()
ok("zehn Stände bleiben", len(st) == 10 and st[-1]["n"] == base + 15, [s["n"] for s in st])
used = {v[0] for s in st for v in s["pages"].values()}
ok("Inhalte ohne Stand sind weggeräumt", set(os.listdir(os.path.join(store.dir, "blobs"))) == used)
keep, written.MAX_KEPT = written.MAX_KEPT, 60
api("PUT", "/package", pack({"start.md": "# Start voll\n\nTeamwort Teamwort Teamwort\n"}))
ok("Platzgrenze: ältere Stände weichen, der neue bleibt", len(store.states()) < 10 and
   api("GET", "/pages/start.md")[1].startswith(b"# Start voll"))
written.MAX_KEPT = keep
# ein Abbruch zwischen Inhalt und Liste
real = os.replace


def broken(a, b):
    if str(b).endswith("states.json"):
        raise OSError("Strom weg")
    return real(a, b)


cur = store.current()
os.replace = broken
try:
    store.put("start.md", b"# Halb\n", "x")
except OSError:
    pass
os.replace = real
ok("Abbruch beim Schreiben: der alte Stand antwortet", store.current() == cur and store.page("start.md")[0].startswith(b"# Start voll"))

# --- gleichzeitig
res = []
with contextlib.redirect_stdout(LOG):
    ts = [threading.Thread(target=lambda i=i: res.append(api("PUT", f"/pages/p{i}.md", f"# P{i}\n\nTeamwort\n".encode())[0]))
          for i in range(20)]
    [x.start() for x in ts]
    [x.join() for x in ts]
ok("zwanzig Schreiber gleichzeitig: keine Seite verloren", res == [201] * 20 and len(api("GET", "/pages")[1]["pages"]) == 21, res)
ok("... und alle im Index", all(seen(f"team:p{i}") == 200 for i in range(20)))

# --- öffentlich
FO = dict(FORM, new="0", reach="public")
FO.pop("role_filter")
c, t, _ = admin("/admin/quelle", FO)
f = hidden(t, "/admin/quelle")
ok("öffentlich stellen fragt mit den Titeln", c == 200 and "21 Dokumente" in t and f, t[-500:])
admin("/admin/quelle", f)
ok("danach ohne Anmeldung zu lesen", seen("team:p1", public=True) == 200)
api("PUT", "/pages/spaeter.md", b"# Spaeter\n\nTeamwort\n")
ok("eine später geschriebene Seite ist es auch", seen("team:spaeter", public=True) == 200)
api("DELETE", "/pages/spaeter.md")
ok("gelöscht heißt auch öffentlich gelöscht", seen("team:spaeter", public=True) == 404)
ok("Vorschau warnt bei öffentlicher Quelle", "Diese Quelle ist öffentlich" in upload("team", pack({"b.md": "# B\n"}))[1])
c, b, _ = raw("GET", "/public/api/v1/status")
ok("öffentlicher Status nennt weder Abo noch Schreiber", b"pipeline" not in b and b"chefin" not in b and b"writer" not in b, b)
ok("keine Seite nennt das Abo ohne Anmeldung", all(b"pipeline" not in raw("GET", p)[1] for p in ("/public/", "/public/doc/team/p1",
                                                                                                 "/public/api/v1/products")))

# --- Abo austragen, Quelle entfernen
admin("/admin/quelle", dict(FO, writer=""))
ok("Abo ausgetragen: sofort 403", api("GET", "/source")[0] == 403)
c, t, _ = admin("/admin/quelle/entfernen", {"id": "zwei"})
ok("Entfernen sagt, dass es endgültig ist", c == 200 and "nicht zurücknehmen" in t and lib.list.get("zwei"))
admin("/admin/quelle/entfernen", {"id": "team", "confirm": "ja"})
ok("entfernt: Quelle, Ablage und Index", not lib.list.get("team") and not os.path.exists(store.dir) and seen("team:p1") == 404)

# --- Schaden an der Liste: die Ablage bleibt und findet zurück
api("PUT", "/pages/a.md", b"# A\n\nTeamwort\n", who="api:help.andere")
settle()
with open(lib.list.path, "w") as f:
    f.write("kaputt")
lib2 = Library(DATA, env)
ok("unlesbare Liste: niemand schreibt", not any(e.get("writer") for e in lib2.list.all()))
web.lib = lib2
c, t, _ = admin("/admin")
ok("... die Verwaltung nennt die Ablage ohne Quelle", "Ablagen ohne Quelle: zwei" in t)
lib = lib2
admin("/admin/quelle", dict(FORM, id="zwei", title="Zwei", writer="andere"))
ok("... gleiche Kennung bringt den Inhalt zurück", seen("zwei:a") == 200)

# --- Protokoll und Paket der App
log = LOG.getvalue()
ok("jedes Schreiben steht im Protokoll", "geschrieben quelle=team von=api:help.pipeline was=seite anzahl=1 pfade=start.md" in log, log[:500])
ok("nie der Schlüssel, nie der Text", KEY not in log and "Teamwort" not in log)
ok("der Schlüssel liegt nirgends in /data", not any(KEY.encode() in open(os.path.join(r, x), "rb").read()
                                                    for r, _d, fs in os.walk(DATA) for x in fs))
ok("eine Zeile je Schreiben (keine Zeilenumbrüche aus Pfaden)", all(
    x.startswith(("geschrieben ", "Abruf", "Index")) for x in log.splitlines()), [x for x in log.splitlines()][:5])
spec = json.load(open(os.path.join(HERE, "api", "pflege-openapi.json"), encoding="utf-8"))
ok("Beschreibung: OpenAPI 3.1 mit allen Wegen", spec["openapi"].startswith("3.") and
   set(spec["paths"]) == {"/source", "/pages", "/pages/{path}", "/package", "/fetch"} and spec["info"]["version"] == app.VERSION)
man = open(os.path.join(HERE, "oaap-app.yaml"), encoding="utf-8").read()
ok("Manifest: schreibendes Angebot unter eigenem Pfad", "path: /pflege/v1" in man and "writes: true" in man)
dock = open(os.path.join(HERE, "Dockerfile"), encoding="utf-8").read()
ok("Dockerfile nimmt jedes Modul mit", all(f in dock for f in os.listdir(HERE) if f.endswith(".py") and not f.startswith("test_") and f != "make_seed.py"))

print("ALLE PRUEFUNGEN BESTANDEN" if not fails else f"{fails} FEHLGESCHLAGEN")
sys.exit(1 if fails else 0)
