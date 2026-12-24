"""Tafel auf einem Bildschirm ohne Anmeldung (RFC-0159 §14.6 und §14.8, 0.39.0).

    python3 apps/vorgaenge/test_anzeige.py

Der Bildschirm ist kein Mensch: Er erreicht nur die Wege unter /anzeige/<Tafel>, bekommt nur
Felder aus einer festen Liste und nie einen Vorschlag, den niemand gesichtet hat. Mit echtem
Server, ohne Netz. Gegenproben (Regel aus, Test muss fallen): test_anzeige_gegenprobe.py
"""
import http.client
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = tempfile.mkdtemp(prefix="vorgaenge-anzeige-")
os.environ["VORGAENGE_DATA_DIR"] = DATA
os.environ["OAAP_IDENTITY_HEADERS"] = "X-OAAP-User,X-OAAP-User-Id,X-OAAP-Roles,X-OAAP-Terminal"
os.environ["OAAP_PORTAL_URL"] = "https://portal.example/i/vorgaenge"

import app  # noqa: E402
import store  # noqa: E402
import tafel  # noqa: E402
import tafel_web  # noqa: E402

app.Handler.log_message = lambda *a: None
tafel_web.STROM_SEK = 1        # fehlt eine Regel, endet auch ein falscher Strom gleich
fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:600]}")


class FakeAuthz:
    """„Rollen & Rechte“: Otto liest und kommentiert den Bereich, bearbeitet ihn aber nicht."""
    url = "x"

    def grants(self, uid):
        return [{"object": "case", "activities": ["read", "comment"], "fields": {"queue": ["team-a"]}}] if uid == "u-otto" else []


S = store.Store(os.path.join(DATA, "v.db"))
srv = app.Server(("127.0.0.1", 0), app.Handler)
srv.store, srv.authz = S, FakeAuthz()
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"


def user(uid, roles="user", name=""):
    return {"X-OAAP-User-Id": uid, "X-OAAP-User": uid, "X-OAAP-Roles": roles, "X-OAAP-Display-Name": name or uid}


ADMIN, HANNA, OTTO = user("u-admin", "user,tenant_admin"), user("u-hanna", name="NAME-HANNA"), user("u-otto")


def screen(kid="k1"):
    return dict(user(f"display:vorgaenge.{kid}", name="Halle%202%20Tor"), **{"X-OAAP-Terminal": f"display:{kid}"})


D = screen()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(method, path, who, body=None, origin=BASE):
    h = dict(who, **({"Origin": origin} if origin and method == "POST" else {}))
    data = urllib.parse.urlencode(body).encode() if body is not None else (b"" if method == "POST" else None)
    try:
        with urllib.request.build_opener(NoRedirect).open(
                urllib.request.Request(BASE + path, data=data, method=method, headers=h), timeout=8) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def act(action, who, board="team-a", **f):
    st, b, _ = call("POST", f"/tafel/{board}/{action}", who, f)
    return st, json.loads(b or "{}")


def sees(who=D, bid="team-a"):
    st, b, _ = call("GET", f"/anzeige/{bid}/karten", who)
    return json.loads(b) if st == 200 else st


def titles(who=D):
    return sorted(k["titel"] for k in sees(who)["karten"])


def setup(**d):
    s = S.boards.get("team-a")["settings"]
    s["display"].update(d)
    S.boards.save("team-a", "Team A", "Halle 2", s)


def suggest(who=D, bid="team-a", origin=BASE, **f):
    st, b, _ = call("POST", f"/anzeige/{bid}/vorschlag", who, dict({"title": "Idee"}, **f), origin)
    return st, json.loads(b or "{}")


for w in (ADMIN, HANNA, OTTO):
    call("GET", "/", w)
S.add_queue("team-a", "Team A")
S.add_queue("team-b", "Team B")
S.set_member("team-a", "u-hanna", "handler", "u-admin")
S.boards.add("Team A", "team-a", "Halle 2", "u-admin")
S.boards.add("Team B", "team-b", "", "u-admin")
A1 = act("neu", HANNA, title="Karte eins", phase="plan")[1]["nr"]

# --- 1. Aus ist die Vorgabe
ok("Vorgabe: Bildschirm aus, 404 auf jedem Weg", [call("GET", "/anzeige/team-a" + p, D)[0] for p in
   ("", "/karten", "/strom", "/static/anzeige.js")] == [404] * 4 and suggest()[0] == 404)
st, b, _ = call("GET", "/anzeige/team-a", D)
ok("die Seite sagt nichts über die Tafel und versucht es wieder", "http-equiv=refresh" in b and "Team A" not in b)
ok("dieselbe Antwort für eine Tafel, die es nicht gibt", call("GET", "/anzeige/gibtsnicht", D)[:2] == (st, b))
setup(on=True)
ok("eingeschaltet: Seite, Karten, Dateien", all(call("GET", "/anzeige/team-a" + p, D)[0] == 200 for p in
   ("", "/karten", "/static/karte.js", "/static/anzeige.js", "/static/tafel.css", "/static/anzeige.css")))

# --- 2. Die Sperre vor allem anderen
WEGE = ["/", "/neu", "/tafeln", "/tafeln/bildschirm", "/tafel/team-a", "/tafel/team-a/karten", "/tafel/team-a/strom", "/tafel/team-a/karte/" + A1,
        "/tafel/team-a/einrichten", f"/v/{A1}", "/bereiche", "/bereich/team-a", "/partner", "/prozesse", "/rollen", "/healthz", "/mcp",
        "/static/tafel.js", "/static/md/markdown.js", "/platform/feedback/session", "/platform/feedback/mine", "/platform/cases/desk",
        "/platform/cases/gate", "/platform/cases/submit", "/api/spez/turn", "/anzeige/team-b", "/anzeige/team-b/karten", "/anzeige/",
        "/anzeige", "/anzeige/team-a/", "/anzeige/team-a/v/1", "/anzeige/team-a/static/tafel.js", "/anzeige/team-a/static/../../app.py",
        "/anzeige/team-a/static/md/markdown.js", "/anzeige/team-a%2f..%2f..%2fv%2f1", "/anzeige/team-a/../../v/" + A1, "/anzeige/team-a/vorschlag"]
antw = {p: call("GET", p, D) for p in WEGE if p != "/anzeige/team-a/"}
ok("GET: kein anderer Weg antwortet", all(a[0] == 404 for a in antw.values()), {p: a[0] for p, a in antw.items() if a[0] != 404})
ok("und keine Antwort nennt etwas", not any(x in a[1] for a in antw.values() for x in ("Karte eins", "Team A", A1)))
POSTS = ["/", "/neu", "/tafeln", "/tafel/team-a/neu", "/tafel/team-a/schieben", "/tafel/team-a/einrichten", f"/v/{A1}/comment", "/bereiche",
         "/mcp", "/handover", "/platform/feedback", "/platform/cases/desk/x", "/platform/cases/submit", "/platform/cases/node",
         "/platform/cases/gate/x", "/api/spez/x", "/anzeige/team-a", "/anzeige/team-a/karten", "/anzeige/team-b/vorschlag"]
antw = {p: call("POST", p, D, {"title": "x", "number": A1, "to": "do"})[0] for p in POSTS}
ok("POST: kein anderer Weg antwortet", set(antw.values()) == {404}, antw)
ok("andere Schreibweise der Kopfzeile hilft nicht", call("GET", "/", dict(D, **{"X-OAAP-Terminal": " DISPLAY:k1"}))[0] == 404)
ok("der Bildschirm erscheint nie unter den Personen", not any("display" in p["uid"] for p in S.people()), S.people())
ok("ein Arbeitsplatz-Terminal ist kein Bildschirm", call("GET", "/", dict(HANNA, **{"X-OAAP-Terminal": "workplace:k9"}))[0] == 200)
os.environ["OAAP_IDENTITY_HEADERS"] = "X-OAAP-User"
ok("Kopfzeile nicht von der Plattform: gar kein Zugang", call("GET", "/anzeige/team-a/karten", D)[0] == 404
   and call("GET", "/", D)[0] == 404 and suggest()[0] == 404)
b = call("GET", "/tafel/team-a/einrichten", ADMIN)[1]
ok("ältere Plattform: Einrichten sagt es und behält die Einstellungen", "neuere Plattform" in b and "name=d_on value='1'" in b
   and "neuere Plattform" in call("GET", "/tafeln/bildschirm?c=AB", ADMIN)[1])
os.environ["OAAP_IDENTITY_HEADERS"] = "X-OAAP-User, x-oaap-terminal"

# --- 3. Die gekürzte Karte: eine Markierung in jedem anderen Feld (§14.8 Punkt 7)
LISTE = {"k", "titel", "text", "phase", "fertig", "seit", "category", "priority", "due", "asset", "unit", "round", "responsible", "nr"}
N = act("neu", HANNA, title="Sichtbarer Titel", body="GEHEIM-body", phase="plan", category="Sicherheit", priority="high",
        due="2027-01-01", asset="Presse 2", public_text="Sichtbarer Text")[1]["nr"]
S.comment(S.get(N), "u-hanna", "GEHEIM-actor", "GEHEIM-kommentar", internal=False)
S.set_role(S.get(N), "responsible", "u-hanna", "u-admin", "GEHEIM-admin")
S.set_resubmit(S.get(N), "2027-01-02", "GEHEIM-notiz", "u-hanna", "Hanna")
offen = {"title", "public_text", "phase", "phase_since", "status", "category", "priority", "due", "asset", "unit", "round", "board",
         "screened", "id", "queue", "responsible", "ended", "resubmit", "spec_stop", "number"}
alle = [r[1] for r in S.db.execute("PRAGMA table_info(cases)")]
gesetzt = []
with S.lock, S.db:
    for col in alle:
        if col in offen:
            continue
        wert = json.dumps({"attested": {"x": "GEHEIM-tech"}, "browser": {"url": "GEHEIM-url"}}) if col == "tech" else f"GEHEIM-{col}"
        try:
            S.db.execute(f"UPDATE cases SET {col}=? WHERE number=?", (wert, N))
            gesetzt.append(col)
        except sqlite3.Error as e:
            print("      nicht markiert:", col, e)
ok("Markierung sitzt in allen übrigen Spalten", {"body", "reporter", "reporter_name", "assignee", "resubmit_note", "tech"} <= set(gesetzt), gesetzt)
st, roh, _ = call("GET", "/anzeige/team-a/karten", D)
k = next(x for x in json.loads(roh)["karten"] if x["titel"] == "Sichtbarer Titel")
ok("nur Felder aus der Liste", set(k) <= LISTE, set(k) - LISTE)
ok("und sie sind da", (k["text"], k["category"], k["priority"], k["due"], k["asset"], k["unit"], k["phase"]) ==
   ("Sichtbarer Text", "Sicherheit", "high", "2027-01-01", "Presse 2", "Halle 2", "plan"), k)
ok("ohne Erlaubnis fehlt das Feld mit dem Namen ganz", "responsible" not in k)
seite = call("GET", "/anzeige/team-a", D)[1]
VERBOTEN = ("GEHEIM", "NAME-HANNA", "u-hanna", "2027-01-02", N, A1, S.get(N)["id"], "u-admin")
ok("keine Markierung, kein Name, keine Nummer, keine Kennung in Karten und Seite", not [v for v in VERBOTEN if v in roh + seite],
   [v for v in VERBOTEN if v in roh + seite])
s = S.boards.get("team-a")["settings"]
for feld, taste in (("category", "category"), ("priority", "priority"), ("due", "due"), ("asset", "asset"), ("unit", "unit"), ("age", "seit")):
    t = json.loads(json.dumps(s))
    t["fields"][feld] = "hidden"
    S.boards.save("team-a", "Team A", "Halle 2", t)
    ok(f"auf der Tafel ausgeblendet, fehlt auch hier: {feld}", all(taste not in x for x in sees()["karten"]) and feld not in sees()["cfg"]["felder"])
S.boards.save("team-a", "Team A", "Halle 2", s)
setup(names=True)
ok("Name nur, wenn die Tafel ihn erlaubt", next(x for x in sees()["karten"] if x["titel"] == "Sichtbarer Titel").get("responsible") == "NAME-HANNA")
t = S.boards.get("team-a")["settings"]
t["fields"].update(responsible="hidden", number="card")
S.boards.save("team-a", "Team A", "Halle 2", t)
k = next(x for x in sees()["karten"] if x["titel"] == "Sichtbarer Titel")
ok("ausgeblendet schlägt erlaubt; die Nummer steht da, wenn die Tafel sie auf der Karte zeigt", "responsible" not in k and k["nr"] == N, k)
S.boards.save("team-a", "Team A", "Halle 2", s)
h = call("GET", "/anzeige/team-a", D)[2]["Content-Security-Policy"]
ok("die Seite darf nur Eigenes laden", "default-src 'none'" in h and "unsafe" not in h, h)
ok("sie lädt nur unter ihrer Adresse", all(x.startswith(("/anzeige/team-a/static/", "data:")) for x in re.findall(r"(?:src|href)='?([^'> ]+)", seite)),
   re.findall(r"(?:src|href)='?([^'> ]+)", seite))
with S.lock, S.db:
    S.db.execute("UPDATE cases SET status='closed', ended=? WHERE number=?", (store._now(), N))
ok("fertig bleibt zu sehen", next(x for x in sees()["karten"] if x["titel"] == "Sichtbarer Titel")["fertig"])
with S.lock, S.db:
    S.db.execute("UPDATE cases SET status='rejected' WHERE number=?", (N,))
ok("abgelehnt nicht", "Sichtbarer Titel" not in titles())

# --- 4. Gesichtet
O = act("neu", HANNA, title="Von Hanna", phase="suggestion")[1]["nr"]
ok("was eine Zuständige anlegt, gilt als gesichtet", "Von Hanna" in titles())
X = act("neu", OTTO, title="Von Otto")[1]["nr"]
n = sees()["offen"]
ok("ein Vorschlag eines Angemeldeten zählt nur", "Von Otto" not in json.dumps(sees()) and n == 1, n)
k = next(x for x in json.loads(call("GET", "/tafel/team-a/karten", HANNA)[1])["karten"] if x["nr"] == X)
ok("die Tafel der Angemeldeten markiert ihn", k.get("ungesichtet") is True)
act("karte", HANNA, number=X, title="Von Otto, ohne Namen", public_text="Kurz")
ok("Titel ändern sichtet nicht", sees()["offen"] == 1)
ok("wer einen alten Titel las, gibt den neuen nicht frei", act("freigeben", HANNA, number=X, title="Von Otto", text="Kurz")[0] == 400
   and act("freigeben", HANNA, number=X, title="Von Otto, ohne Namen", text="")[0] == 400 and sees()["offen"] == 1)
ok("Freigeben nur mit Bereich", act("freigeben", OTTO, number=X, title="Von Otto, ohne Namen", text="Kurz")[0] == 400)
ok("Auf die Tafel", act("freigeben", HANNA, number=X, title="Von Otto, ohne Namen", text="Kurz")[0] == 200
   and "Von Otto, ohne Namen" in titles() and sees()["offen"] == 0)
Y = S.boards.create(S.boards.get("team-a"), "suggestion", "Wird verschoben", "", {}, "u-otto", "Otto", {})
act("schieben", HANNA, number=Y, to="plan")
ok("verschieben sichtet", "Wird verschoben" in titles())
Z = S.boards.create(S.boards.get("team-a"), "suggestion", "Von der Zugewiesenen", "", {}, "u-otto", "Otto", {})
S.set_role(S.get(Z), "assignee", "u-otto", "u-hanna", "Hanna")
act("schieben", OTTO, number=Z, to="plan")
ok("eine Zugewiesene ohne den Bereich verschiebt, sichtet aber nicht", S.get(Z)["phase"] == "plan" and "Von der Zugewiesenen" not in titles())
act("freigeben", HANNA, number=Z, title="Von der Zugewiesenen", text="")
act("karte", OTTO, number=Z, priority="high", due="2027-02-01")
ok("Priorität und Termin ändert sie, die Karte bleibt stehen", "Von der Zugewiesenen" in titles())
for feld, wert in (("title", "Neu von Otto"), ("public_text", "UNGESICHTET-text"), ("asset", "UNGESICHTET-objekt")):
    act("karte", OTTO, number=Z, **{feld: wert})
    ok(f"ändert sie {feld}, verschwindet die Karte bis zur Sichtung", not S.get(Z)["screened"] and "Neu von Otto" not in titles()
       and "UNGESICHTET" not in json.dumps(sees()))
    act("freigeben", HANNA, number=Z, title=S.get(Z)["title"], text=S.get(Z)["public_text"])
ok("nach der Sichtung ist sie wieder da", "Neu von Otto" in titles())
act("karte", HANNA, number=Z, title="Von der Zugewiesenen")
ok("ändert es eine Zuständige, bleibt sie stehen", "Von der Zugewiesenen" in titles())
S.move(S.get(Y), "u-admin", "Admin", "team-b")
ok("in einen anderen Bereich gegeben: vom Bildschirm weg", "Wird verschoben" not in titles() and S.get(Y)["board"] == "team-a")
C = S.create(kind="internal", title="Frau Meier war zu spät", body="", reporter="u-otto", reporter_name="O", queue="team-a", attested={})["number"]
b = call("GET", f"/v/{C}", HANNA)[1]
ok("Auflegen sagt, dass der Titel zu lesen ist, und lässt ihn ändern", "auf dem Bildschirm in der Halle zu lesen: Team A" in b.replace("\n", " ") and "name=title" in b)
st = call("POST", f"/v/{C}/tafel", HANNA, {"board": "team-a", "phase": "plan", "title": "Schichtübergabe"})[0]
ok("mit neuem Titel aufgelegt", st == 303 and "Schichtübergabe" in titles() and "Meier" not in json.dumps(sees()))
ok("der alte Titel steht im Verlauf", "Titel Frau Meier war zu spät → Schichtübergabe" in call("GET", f"/v/{C}", HANNA)[1])
ok("zu lang oder leer: nein", act("karte", HANNA, number=C, public_text="x" * 501)[0] == 400 and act("karte", HANNA, number=C, title=" ")[0] == 400)

# --- 5. Vorschläge ohne Namen (§14.8 Punkt 8)
ok("nicht eingeschaltet: 404", suggest(title="x")[0] == 404)
setup(suggest=True)
ok("fremde Herkunft und fehlende Herkunft: nein", suggest(origin="https://boese.example")[0] == 403 and suggest(origin="")[0] == 403)
vor = sees()["offen"]
st, d = suggest(title="KOEDER-Titel", text="KOEDER-Text", category="Idee")
ok("angenommen; die Antwort nennt keine Nummer", (st, d) == (200, {"ok": True}), (st, d))
nr = S.db.execute("SELECT number FROM cases WHERE title='KOEDER-Titel'").fetchone()[0]
c = S.get(nr)
ok("ein Vorgang im Bereich der Tafel, als Vorschlag, ohne Person", (c["queue"], c["board"], c["phase"], c["reporter"], c["reporter_name"],
   c["category"], c["tech"]["attested"]["display"], c["screened"]) ==
   ("team-a", "team-a", "suggestion", "board:team-a", "Ohne Namen (Halle 2 Tor)", "Idee", "k1", ""), c)
D2 = screen("k2")
alles = "".join(call("GET", "/anzeige/team-a" + p, w)[1] for p in ("", "/karten") for w in (D, D2, HANNA))
ok("vor der Sichtung nirgends lesbar, nur die Zahl steigt", "KOEDER" not in alles and sees()["offen"] == vor + 1)
act("freigeben", HANNA, number=nr, title="KOEDER-Titel", text="")
alles = "".join(call("GET", "/anzeige/team-a" + p, D)[1] for p in ("", "/karten"))
ok("danach der Titel, nie der Text, nie ein Melder", "KOEDER-Titel" in alles and "KOEDER-Text" not in alles and "Ohne Namen" not in alles and "board:" not in alles)
ok("niemand kann gefragt werden: keine Rückfrage an die Meldende", "value='waiting_reporter'" not in call("GET", f"/v/{nr}", HANNA)[1]
   and call("POST", f"/v/{nr}/status", HANNA, {"status": "waiting_reporter", "text": "Wer?"})[0] == 400)
ok("falsche Eingaben: 400 mit Text", all(suggest(**x)[0] == 400 for x in ({"title": " "}, {"title": "x" * 121}, {"text": "x" * 2001}, {"category": "Erfunden"})))
ok("als Mensch in der Vorschau: nein", suggest(who=HANNA)[0] == 403)
with S.lock, S.db:
    S.db.execute("UPDATE cases SET screened='x' WHERE board='team-a' AND screened=''")
n = S.db.execute("SELECT COUNT(*) FROM cases WHERE reporter='board:team-a'").fetchone()[0]
got = []
ts = [threading.Thread(target=lambda: got.append(suggest()[0])) for _ in range(14)]
[t.start() for t in ts]
[t.join() for t in ts]
ok("höchstens 10 je Bildschirm und Stunde, auch gleichzeitig", got.count(200) == 10 - n and got.count(429) == 14 - got.count(200), got)
ok("der Text sagt, was zu tun ist", suggest()[1]["fehler"] == "Es liegen schon viele Vorschläge vor. Bitte sprich das Team an.")
ok("ein anderer Bildschirm darf noch", suggest(who=D2)[0] == 200)
with S.lock, S.db:
    S.db.execute("UPDATE cases SET created='2020-01-01T00:00:00Z' WHERE reporter='board:team-a'")
ok("nach einer Stunde wieder", suggest()[0] == 200)
i = 0
while S.boards.unscreened("team-a") < tafel.SUG_OPEN:
    S.boards.create(S.boards.get("team-a"), "suggestion", f"Voll {i}", "", {}, "u-otto", "Otto", {})
    i += 1
ok("30 ungesichtete je Tafel, dann Schluss für jeden Bildschirm", suggest(who=screen("k3"))[0] == 429)

# --- 6. Der Strom: nur Zähler
class Strom(threading.Thread):
    def __init__(self, who, stand):
        super().__init__(daemon=True)
        self.who, self.stand, self.roh, self.status = who, stand, b"", 0
        self.start()

    def run(self):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
        c.request("GET", f"/anzeige/team-a/strom?ab={self.stand}", headers=self.who)
        r = c.getresponse()
        self.status = r.status
        try:
            while z := r.readline():
                self.roh += z
        except OSError:
            pass


def warte(f, sek=4):
    t = time.time() + sek
    while time.time() < t and not f():
        time.sleep(.01)
    return bool(f())


tafel_web.STROM_SEK = 3
sd, sp = Strom(D, sees()["stand"]), Strom(HANNA, sees()["stand"])
warte(lambda: b"herz" in sd.roh and b"herz" in sp.roh)
act("karte", HANNA, number=C, title="STROM-Titel", public_text="STROM-Text")
ok("eine Änderung kommt als Zähler an", warte(lambda: b"event: neu" in sd.roh and b"event: neu" in sp.roh), sd.roh)
setup(design="large")
ok("neue Einstellungen ebenso", warte(lambda: sd.roh.count(b"event: neu") >= 2), sd.roh)
sd.join(6)
ok("der Strom endet planmäßig", not sd.is_alive() and b"event: ende" in sd.roh, sd.roh[-200:])
ok("er trägt nichts als Zähler und Version", {re.sub(rb"^id: [0-9a-f]{8}-\d+$", b"id", z) for z in sd.roh.split(b"\n")} ==
   {b"id", b"event: neu", b"event: herz", b"event: ende", b"data: {}", b"data: " + json.dumps({"v": app.VERSION}).encode(), b""}, sd.roh)
tafel_web.STROM_SEK = 300
ok("auch die Tafel der Angemeldeten nennt ihre Version", json.loads(call("GET", "/tafel/team-a/karten", HANNA)[1])["v"] == app.VERSION)

# --- 7. Vorschau, Auswahl, Einrichten
b = call("GET", "/anzeige/team-a", HANNA)[1]
ok("angemeldet: dieselbe Seite mit Hinweis", "Vorschau" in b and "id=anzeige" in b and "Vorschau:" not in seite)
FREMD = user("u-fremd")
ok("wer die Tafel nicht sieht, sieht auch die Vorschau nicht", [call("GET", "/anzeige/team-a" + p, FREMD)[0] for p in ("", "/karten", "/strom")] == [404] * 3)
F = S.create(kind="internal", title="FREMDER BEREICH", body="", reporter="u-x", reporter_name="X", queue="team-b", attested={})["number"]
S.boards.put(S.get(F), S.boards.get("team-a"), "plan", "u-admin", "A")
d = sees(HANNA)
ok("die Vorschau gibt kein Leserecht, sie nennt die Zahl", "FREMDER" not in json.dumps(d) and d["verdeckt"] == 1 and "FREMDER" in json.dumps(sees()), d["verdeckt"])
b = call("GET", "/tafeln/bildschirm?c=AB12-CD%22%3E%3Cscript%3E", ADMIN)[1]
ok("Auswahl: führt mit Weg, Titel und Code ins Portal", "https://portal.example/i/vorgaenge/bildschirm?pfad=%2Fanzeige%2Fteam-a&amp;titel=Team%20A&amp;c=AB12-CDscript'" in b, b[-900:])
ok("nur eingeschaltete Tafeln", "team-b" not in b)
ok("wer nicht Administrator ist, erfährt, wer es darf", "koppelt der Mandanten-Administrator" in call("GET", "/tafeln/bildschirm?c=A", HANNA)[1])
b = call("GET", "/tafel/team-a/einrichten", ADMIN)[1]
ok("Einrichten zählt, was zu lesen ist", re.search(r"Zurzeit zeigt er <b>\d+ Karten</b> mit Titel und \d+ noch nicht gesichtete", b) is not None)
form = {"title": "Team A", "d_on": "1", "d_layout": "hall", "d_design": "compact", "d_suggest": "1", "d_names": "ja"}
call("POST", "/tafel/team-a/einrichten", ADMIN, form)
x = S.boards.get("team-a")["settings"]["display"]
ok("gespeichert; nur „1“ schaltet ein", x == {"on": True, "layout": "hall", "design": "compact", "suggest": True, "names": False}, x)
call("POST", "/tafel/team-a/einrichten", ADMIN, {"title": "Team A"})
ok("ausschalten wirkt sofort", call("GET", "/anzeige/team-a/karten", D)[0] == 404 and suggest()[0] == 404)
ok("die Vorschau geht auch vorher", "noch ausgeschaltet" in call("GET", "/anzeige/team-a", ADMIN)[1])
S.boards.add("Alt", "team-b", "", "u-admin")
S.boards.remove("alt")
ok("die Kennung einer gelöschten Tafel kommt nie wieder", S.boards.add("Alt", "team-b", "", "u-admin") == "alt-2")

# --- 8. Eine Ablage aus 0.38: Bewegtes ist gesichtet, Vorschläge nicht
p = os.path.join(DATA, "alt.db")
S2 = store.Store(p)
bid = S2.boards.add("T", "eingang", "", "u")
nrs = [S2.boards.create(S2.boards.get(bid), ph, ph, "", {}, "u", "U", {}) for ph in ("suggestion", "do")]
S2.db.close()
db = sqlite3.connect(p)
for t in ("board_card_new", "board_card_set", "board_card_off", "board_card_moved", "board_set"):
    db.execute(f"DROP TRIGGER {t}")
for col in ("public_text", "screened"):
    db.execute(f"ALTER TABLE cases DROP COLUMN {col}")
db.execute("DROP TABLE boards_gone")
db.commit()
db.close()
S3 = store.Store(p)
ok("Ablage aus 0.38", [bool(S3.get(n)["screened"]) for n in nrs] == [False, True] and not S3.boards.get(bid)["settings"]["display"]["on"])

print("\nALLES GRÜN" if not fails else f"\n{fails} FEHLER")
sys.stdout.flush()
os._exit(1 if fails else 0)
