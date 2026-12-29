#!/usr/bin/env python3
"""Die App ohne Modell: Türen, Grenzen, Zahlen, und dass nichts vom Inhalt im Protokoll landet."""
import contextlib
import http.client
import io
import json
import threading

import app
from engine import Bad, Busy, Engine

good = bad = 0


def ok(what, right, seen=""):
    global good, bad
    good, bad = good + bool(right), bad + (not right)
    print(("  PASS  " if right else "  FAIL  ") + what, "" if right else repr(seen)[:300])


class Fake:
    up, answer = True, ("Ein geheimer Satz", 2.0, 0.5)
    got = None

    def ready(self):
        return self.up

    def hear(self, data, language, longest):
        self.got = (data, language, longest)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


fake = Fake()
srv = app.make_server(0, fake, "127.0.0.1")
threading.Thread(target=srv.serve_forever, daemon=True).start()
FROM = {"X-OAAP-Source-Instance": "kix-personas"}


def call(method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    c.request(method, path, body, headers or {})
    r = c.getresponse()
    out = r.status, r.read().decode()
    c.close()
    return out


said = io.StringIO()
with contextlib.redirect_stdout(said):
    r1 = call("POST", "/dienst/erkennen?sprache=de", b"TON-BYTES", FROM)
ok("eine App bekommt Text", r1[0] == 200 and json.loads(r1[1]) == {"text": "Ein geheimer Satz", "seconds": 2.0, "took": 0.5}, r1)
ok("die Aufnahme kommt ganz an, mit Sprache und Grenze", fake.got == (b"TON-BYTES", "de", 20), fake.got)
ok("im Protokoll steht kein Inhalt", "geheim" not in said.getvalue() and "TON" not in said.getvalue() and "sprache=" not in said.getvalue(), said.getvalue())
fake.got = None
with contextlib.redirect_stdout(io.StringIO()):
    for what, got, want in (
            ("ein Browser", call("POST", "/dienst/erkennen", b"x", {"X-OAAP-User": "a", "X-OAAP-Roles": "admin"}), 403),
            ("leere Kennung", call("POST", "/dienst/erkennen", b"x", {"X-OAAP-Source-Instance": " "}), 403),
            ("GET", call("GET", "/dienst/erkennen", None, FROM), 405),
            ("zu groß", call("POST", "/dienst/erkennen", None, {**FROM, "Content-Length": str(app.MAX_BODY + 1)}), 413),
            ("Länge fehlt", call("POST", "/dienst/erkennen", iter([b"x"]), {**FROM, "Transfer-Encoding": "chunked"}), 413),
            ("Sprache Unsinn", call("POST", "/dienst/erkennen?sprache=../x", b"x", FROM), 422),
            ("anderer Weg", call("GET", "/dienst/geheim", None, FROM), 404),
            ("Startseite ohne Verwaltung", call("GET", "/", None, {"X-OAAP-Roles": "user"}), 403)):
        ok("abgelehnt: " + what, got[0] == want, got)
    ok("nichts davon kam zum Modell", fake.got is None)
    for e, want in ((Bad("Zu lang."), 422), (Busy("Zu viele."), 503), (ValueError("intern"), 422), (RuntimeError("intern"), 500)):
        fake.answer = e
        with contextlib.redirect_stderr(io.StringIO()):
            got = call("POST", "/dienst/erkennen", b"x", FROM)
        ok(f"{type(e).__name__} → {want}, ohne Innereien", got[0] == want and "intern" not in got[1], got)
    fake.answer = ("", 1.0, 0.1)
    ok("keine Sprache: leerer Text", json.loads(call("POST", "/dienst/erkennen", b"x", FROM)[1])["text"] == "")
    page = call("GET", "/", None, {"X-OAAP-Roles": "admin"})
    ok("Zustandsseite: Zahlen, kein Inhalt", page[0] == 200 and "Arbeit je Aufnahme" in page[1] and "geheim" not in page[1], page[1][-600:])
    ok("gezählt", (srv.tally.done, srv.tally.empty, srv.tally.refused) == (2, 1, 3), vars(srv.tally))
    ok("gesund", call("GET", "/healthz")[0] == 200)
    fake.up = False
    ok("noch nicht geladen: nicht gesund", call("GET", "/healthz")[0] == 503)

try:
    Engine("nirgends").hear(b"x", "de", 20)
    ok("ohne Modell: beschäftigt", False)
except Busy:
    ok("ohne Modell: beschäftigt", True)
e = Engine("nirgends", most=0)
e.model = object()
try:
    e.hear(b"x", "de", 20)
    ok("Warteschlange hat ein Ende", False)
except Busy:
    ok("Warteschlange hat ein Ende", e.waiting == 0)
print(f"{good} von {good + bad} in Ordnung")
raise SystemExit(bool(bad))
