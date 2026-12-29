"""Tafeln (RFC-0159 Stufe 1, 0.38.0): Phase neben dem Status, Rechte, Echtzeit.

    python3 apps/vorgaenge/test_tafel.py

Eine Tafel gibt kein Leserecht; der Strom trägt nur Nummern; jede Änderung zählt, egal auf
welchem Weg sie kommt. Mit echtem Server, ohne Netz.
"""
import http.client
import json
import os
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
DATA = tempfile.mkdtemp(prefix="vorgaenge-tafel-")
os.environ["VORGAENGE_DATA_DIR"] = DATA

import app  # noqa: E402
import authz_client  # noqa: E402
import store  # noqa: E402
import tafel  # noqa: E402
import tafel_web  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:500]}")


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except store.Refused as e:
        return str(e)
    return ""


S = store.Store(os.path.join(DATA, "v.db"))
srv = app.Server(("127.0.0.1", 0), app.Handler)
srv.store, srv.authz = S, authz_client.Authz(app=None)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"


def user(uid, roles="user"):
    return {"X-OAAP-User-Id": uid, "X-OAAP-User": uid, "X-OAAP-Roles": roles, "X-OAAP-Display-Name": uid}


ADMIN, HANNA, OTTO, EMIL = user("u-admin", "user,tenant_admin"), user("u-hanna"), user("u-otto"), user("u-emil")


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


def board(who, bid="team-a", nr=""):
    st, b, _ = call("GET", f"/tafel/{bid}/karten" + (f"?nr={nr}" if nr else ""), who)
    return json.loads(b) if st == 200 else st


for w in (ADMIN, HANNA, OTTO, EMIL):
    call("GET", "/", w)
S.add_queue("team-a", "Team A")
S.add_queue("team-b", "Team B")
S.set_member("team-a", "u-hanna", "handler", "u-admin")
S.set_member("team-b", "u-emil", "handler", "u-admin")

# --- 1. Anlegen und Sehen
ok("anlegen darf nur der Mandanten-Administrator",
   call("POST", "/tafeln", HANNA, {"title": "X", "queue": "team-a"})[0] == 400 and not S.boards.all())
st, _, h = call("POST", "/tafeln", ADMIN, {"title": "Team A", "queue": "team-a", "unit": "Halle 1"})
ok("angelegt, weiter zum Einrichten", st == 303 and h["Location"] == "/tafel/team-a/einrichten", (st, h))
S.boards.add("Team B", "team-b", "", "u-admin")
ok("gleicher Titel: eigene Kennung", S.boards.add("Team A", "team-a", "", "u-admin") == "team-a-2")
S.boards.remove("team-a-2")
st, b, h = call("GET", "/tafel/team-a", HANNA)
ok("die Zuständige sieht die Tafel, mit den Skripten dieser Herkunft",
   st == 200 and "id=tafel" in b and "/static/tafel.js" in b and "'self'" in h.get("Content-Security-Policy", ""), st)
ok("kein Skript im Text der Seite außer dem einen bekannten", b.count("<script>") == 1)
ok("wer den Bereich nicht liest, bekommt 404 auf Seite, Karten und Strom",
   [call("GET", "/tafel/team-a" + p, OTTO)[0] for p in ("", "/karten", "/strom", "/karte/x")] == [404] * 4)
ok("Liste und Reiter: nur eigene Tafeln", "/tafel/team-a'" in call("GET", "/tafeln", HANNA)[1]
   and "/tafel/team-b'" not in call("GET", "/tafeln", HANNA)[1] and "href=\"/tafeln\"" not in call("GET", "/", OTTO)[1])
ok("einrichten sieht nur der Administrator", call("GET", "/tafel/team-a/einrichten", HANNA)[0] == 404
   and call("GET", "/tafel/team-a/einrichten", ADMIN)[0] == 200)
ok("Dateien der Tafel", all(call("GET", p, HANNA)[0] == 200 for p in tafel_web.STATIC))

# --- 2. Karten und Phase neben dem Status (§4.1)
st, d = act("neu", HANNA, title="Ölspur <b>an</b> der Presse", body="KOEDER-TEXT", phase="suggestion", category="Sicherheit",
            priority="high", due="2026-12-01", asset="Presse 2")
N = d.get("nr", "")
c = S.get(N)
ok("neue Karte ist ein Vorgang im Bereich der Tafel", st == 200 and c and c["queue"] == "team-a" and c["status"] == "new"
   and c["phase"] == "suggestion" and c["unit"] == "Halle 1", d)
k = board(HANNA)["karten"][0]
ok("die Karte trägt ihre Felder", (k["category"], k["priority"], k["due"], k["asset"]) == ("Sicherheit", "high", "2026-12-01", "Presse 2"), k)
ok("die Beschreibung steht nicht in der Tafel, nur in den Details", "KOEDER" not in json.dumps(board(HANNA))
   and "KOEDER-TEXT" in call("GET", f"/tafel/team-a/karte/{N}", HANNA)[1])
ok("Vorschlag → Plan: Klärung", act("schieben", HANNA, number=N, **{"from": "suggestion"}, to="plan")[0] == 200
   and S.get(N)["status"] == "triage")
act("schieben", HANNA, number=N, to="do")
ok("→ Do: in Arbeit", S.get(N)["status"] == "in_progress")
act("schieben", HANNA, number=N, to="check")
ok("→ Check ändert den Status nicht (nie „beantwortet“)", S.get(N)["status"] == "in_progress" and S.get(N)["phase"] == "check")
st, d = act("schieben", HANNA, number=N, to="plan")
ok("Check → Plan ohne Grund: nein", st == 400 and "gewirkt" in d["fehler"] and S.get(N)["round"] == 1, d)
act("schieben", HANNA, number=N, to="plan", reason="Leckt weiter")
c = S.get(N)
ok("Check → Plan mit Grund: Runde 2, Status bleibt", c["round"] == 2 and c["phase"] == "plan" and c["status"] == "in_progress")
e = [x for x in c["entries"] if x["type"] == "phase"][-1]
ok("im Verlauf, intern, mit Grund und Runde", e["internal"] and e["text"] == "Leckt weiter" and e["data"]["round"] == 2, e)
st, d = act("schieben", HANNA, number=N, **{"from": "do"}, to="check")
ok("wer einen alten Stand sah, überschreibt nichts", st == 400 and "inzwischen" in d["fehler"], d)
ok("zurück zu den Vorschlägen geht nicht", act("schieben", HANNA, number=N, to="suggestion")[0] == 400)
ok("unbekannte Spalte", act("schieben", HANNA, number=N, to="x")[0] == 400)
ok("Fertig nur in Act", act("fertig", HANNA, number=N)[0] == 400)
act("schieben", HANNA, number=N, to="act")
ok("Fertig in Act schließt den Vorgang", act("fertig", HANNA, number=N)[0] == 200 and S.get(N)["status"] == "closed" and S.get(N)["ended"])
k = board(HANNA)["karten"][0]
ok("fertige Karte bleibt sichtbar und lässt sich nicht bewegen", k["fertig"] and not k["darf"]
   and act("schieben", HANNA, number=N, to="plan", reason="x")[0] == 400)
ok("nach 14 Tagen verlässt sie die Tafel, der Vorgang bleibt",
   not S.boards.cards("team-a", now=time.time() + 15 * 86400) and S.boards.cards("team-a", now=time.time() + 13 * 86400) and S.get(N))

J = act("neu", HANNA, title="Gleich in Check", phase="check")[1]["nr"]
ok("wer Do überspringt, ist trotzdem in Arbeit, nicht „neu“", S.get(J)["status"] == "in_progress")

# --- 3. Vorschlag ablehnen, Felder, Wiedervorlage, Verantwortlich
V = act("neu", HANNA, title="Vorschlag", phase="suggestion")[1]["nr"]
ok("ablehnen braucht eine Begründung", act("ablehnen", HANNA, number=V)[0] == 400
   and act("ablehnen", HANNA, number=V, reason="zu teuer")[0] == 200 and S.get(V)["status"] == "rejected")
P = act("neu", HANNA, title="Karte P", phase="plan")[1]["nr"]
ok("in Plan angelegt: gleich in Klärung", S.get(P)["status"] == "triage")
st, d = act("karte", HANNA, number=P, priority="low", category="Ablauf", due="2027-01-31", asset="", responsible="u-hanna", resubmit="2027-01-15")
c = S.get(P)
ok("Karte ändern: Felder, Verantwortliche, Wiedervorlage", st == 200 and (c["priority"], c["category"], c["due"], c["responsible"],
   c["resubmit"]) == ("low", "Ablauf", "2027-01-31", "u-hanna", "2027-01-15"), d)
n = len(c["entries"])
act("karte", HANNA, number=P, priority="low", category="Ablauf")
ok("ohne Änderung kein Eintrag", len(S.get(P)["entries"]) == n)
ok("falsche Werte: nein", all(act("karte", HANNA, number=P, **x)[0] == 400 for x in
   ({"priority": "x"}, {"category": "Erfunden"}, {"due": "morgen"}, {"responsible": "u-otto"})))
st, b, _ = call("GET", f"/v/{P}", HANNA)
ok("der Vorgang zeigt Tafel, Spalte und Verlauf", st == 200 and "/tafel/team-a'" in b and "Karte geändert: " in b
   and "Priorität normal → niedrig" in b and "Kategorie – → Ablauf" in b, st)
S.set_status(S.get(P), "u-hanna", "Hanna", "in_progress")

# --- 4. Rechte
ok("fremde Herkunft: 403", call("POST", "/tafel/team-a/schieben", HANNA, {"number": P, "to": "do"}, origin="https://boese.example")[0] == 403)
ok("wer die Tafel nicht sieht, ändert nichts", act("schieben", OTTO, number=P, to="do")[0] == 404 and S.get(P)["phase"] == "plan")
ok("eine Karte nur über ihre Tafel", act("schieben", EMIL, board="team-b", number=P, to="do")[0] == 400 and S.get(P)["phase"] == "plan")
X = S.create(kind="internal", title="GEHEIM aus Team B", body="", reporter="u-emil", reporter_name="Emil", queue="team-b", attested={})["number"]
S.boards.put(S.get(X), S.boards.get("team-a"), "plan", "u-admin", "Admin")
d = board(HANNA)
ok("die Tafel gibt kein Leserecht: fremde Karte fehlt, nur die Zahl steht da", "GEHEIM" not in json.dumps(d) and d["verdeckt"] == 1, d["verdeckt"])
ok("auch nicht über Nummer, Details oder Aktion", board(HANNA, nr=X)["karten"] == []
   and call("GET", f"/tafel/team-a/karte/{X}", HANNA)[0] == 404 and act("schieben", HANNA, number=X, to="do")[0] == 400)
ok("auflegen aus dem Vorgang: nur wer beide Bereiche bearbeitet",
   call("POST", f"/v/{X}/tafel", EMIL, {"board": "team-a", "phase": "plan"})[0] == 400
   and call("POST", f"/v/{X}/tafel", HANNA, {"board": "team-b"})[0] == 404)
ok("Emil legt seinen Vorgang auf seine Tafel um; er liegt nur noch dort",
   call("POST", f"/v/{X}/tafel", EMIL, {"board": "team-b", "phase": "do"})[0] == 303
   and S.get(X)["board"] == "team-b" and S.get(X)["status"] == "in_progress")
M = S.create(kind="idea", title="Idee von Otto", body="", reporter="u-otto", reporter_name="Otto", queue="team-a", attested={})["number"]
ok("nichts kommt von selbst auf die Tafel (D5)", M not in json.dumps(board(HANNA)))
call("POST", f"/v/{M}/tafel", HANNA, {"board": "team-a", "phase": "check"})
act("schieben", HANNA, number=M, to="plan", reason="INTERNER GRUND")
b = call("GET", f"/v/{M}", OTTO)[1]
ok("die meldende Person sieht die Gründe der Tafel nicht", "INTERNER GRUND" not in b and "Tafel:" not in b)
S.set_role(S.get(M), "assignee", "u-emil", "u-hanna", "Hanna")
ok("Zugewiesene ohne den Bereich: Tafel bleibt zu", board(EMIL) == 404)

# --- 5. Ein Vorgang mit Prozess lässt sich nicht verschieben
with S.lock, S.db:
    S.db.execute("UPDATE cases SET tech=? WHERE number=?", (json.dumps({"process": {"key": "x", "version": 1}}), M))
st, d = act("schieben", HANNA, number=M, to="do")
ok("Prozess: die Phase gehört dem Prozess", st == 400 and "Prozess" in d["fehler"], d)
with S.lock, S.db:
    S.db.execute("UPDATE cases SET tech='{}' WHERE number=?", (M,))

# --- 6. Einrichten
form = {"title": "Team A", "unit": "Halle 2", "layout": "fields", "design": "large", "w_do": "3", "w_plan": "-5", "w_act": "viel",
        "f_responsible": "hidden", "f_category": "card", "c_name_0": "Sicherheit", "c_color_0": "err", "c_symbol_0": "▲",
        "c_name_1": "<img src=x onerror=1>", "c_color_1": "javascript", "c_symbol_1": ""}
st, _, h = call("POST", "/tafel/team-a/einrichten", ADMIN, form)
s = S.boards.get("team-a")["settings"]
ok("Einstellungen gespeichert und geprüft", st == 303 and s["layout"] == "fields" and s["design"] == "large"
   and (s["warn"]["do"], s["warn"]["plan"], s["warn"]["act"]) == (3, 0, 7) and s["categories"][1]["color"] == "neutral", s)
ok("ausgeblendet heißt: geht nicht hinaus", all("responsible" not in k for k in board(HANNA)["karten"]))
ok("Name einer Kategorie ist Text, kein HTML", "<img" not in call("GET", "/tafel/team-a", HANNA)[1])
ok("Team der Karten folgt der Tafel", S.get(P)["unit"] == "Halle 2")
ok("löschen nur ohne offene Karten", call("POST", "/tafel/team-a/loeschen", ADMIN, {})[0] == 400 and S.boards.get("team-a")
   and call("POST", "/tafel/team-a/loeschen", HANNA, {})[0] == 400)


# --- 7. Echtzeit
class Strom(threading.Thread):
    def __init__(self, who, stand, bid="team-a"):
        super().__init__(daemon=True)
        self.who, self.stand, self.bid, self.ev, self.roh, self.status, self.c = who, stand, bid, [], b"", 0, None
        self.start()

    def run(self):
        self.c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
        try:
            self.c.request("GET", f"/tafel/{self.bid}/strom?ab={self.stand}", headers=self.who)
            self.sock = self.c.sock          # „Connection: close“: http.client vergisst ihn nach der Antwort
            r = self.c.getresponse()
            self.status, ev = r.status, {}
            while r.status == 200:
                z = r.readline()
                if not z:
                    break
                self.roh += z
                z = z.decode().strip()
                if z:
                    a, _, b = z.partition(": ")
                    ev[a] = b
                elif ev:
                    self.ev.append((time.perf_counter(), ev["event"], json.loads(ev["data"])))
                    ev = {}
        except (OSError, ValueError, AttributeError):
            pass

    def nrs(self):
        return [n for _, a, d in self.ev if a == "karten" for n in d["nr"]]


def warte(f, sek=3):
    t = time.time() + sek
    while time.time() < t:
        if f():
            return True
        time.sleep(.01)
    return bool(f())


stand = board(HANNA)["stand"]
A, B = Strom(HANNA, stand), Strom(EMIL, stand, "team-b")
warte(lambda: A.ev and B.ev)
t0 = time.perf_counter()
act("schieben", HANNA, number=P, to="do")
ok("eine Änderung kommt an", warte(lambda: P in A.nrs()), A.ev)
dt = next((t for t, a, d in A.ev if a == "karten"), t0 + 99) - t0
ok("unter 2 Sekunden", dt < 2, f"{dt:.3f}")
print(f"      nach {dt * 1000:.0f} ms")
ok("nur bei der eigenen Tafel", P not in B.nrs())
for label, fn in (
        ("über den Vorgang (Status)", lambda: S.set_status(S.get(P), "u-hanna", "Hanna", "clarify_internal")),
        ("über eine Rolle", lambda: S.set_role(S.get(P), "responsible", "", "u-hanna", "Hanna")),
        ("über die Wiedervorlage", lambda: S.set_resubmit(S.get(P), "2027-02-01", "", "u-hanna", "Hanna")),
        ("über ein Verschieben in einen anderen Bereich", lambda: S.move(S.get(P), "u-admin", "Admin", "team-b")),
        ("beim Abnehmen", lambda: S.boards.take_off(S.get(P), "u-admin", "Admin"))):
    n = len(A.nrs())
    fn()
    ok(f"zählt auch {label}", warte(lambda: len(A.nrs()) > n), A.ev[-2:])
n = len(A.ev)
S.comment(S.get(M), "u-hanna", "Hanna", "nur ein Kommentar", internal=True)
time.sleep(.5)
ok("ein Kommentar bewegt die Tafel nicht", len(A.ev) == n)
S.boards.save("team-a", "Team A", "Halle 2", {"design": "compact"})
ok("neue Einstellungen: „alles“", warte(lambda: any(a == "alles" for _, a, _ in A.ev)))
ok("im Strom steht kein Inhalt", b"titel" not in A.roh and b"Karte P" not in A.roh and b"GEHEIM" not in A.roh and A.roh)
for alt in ("", "anders-3", "x", stand.split("-")[0] + "-999999"):
    C = Strom(HANNA, alt)
    ok(f"unbekannter Stand {alt[:12]!r}: alles laden", warte(lambda: C.ev) and C.ev[0][1] == "alles", C.ev)
    C.sock.shutdown(2)
nach = Strom(HANNA, stand)
ok("ein alter Stand holt alles Verpasste nach", warte(lambda: nach.ev) and (P in nach.nrs() or nach.ev[0][1] == "alles"), nach.ev)

tafel_web.STROM_SEK = 1
D = Strom(HANNA, board(HANNA)["stand"])
ok("ein Strom endet planmäßig und sagt es", warte(lambda: D.ev and D.ev[-1][1] == "ende", 4) and not D.join(2) and not D.is_alive(), D.ev)
tafel_web.STROM_SEK = 300
hub = S.boards.hub
tafel.Hub.MAX_PERSON = hub.by.get("u-hanna", 0) + 1
E, = [Strom(HANNA, board(HANNA)["stand"])]
warte(lambda: E.ev)
ok("mehr Ströme als erlaubt: 503, die Seite antwortet weiter", call("GET", "/tafel/team-a/strom", HANNA)[0] == 503 and board(HANNA) != 503)
tafel.Hub.MAX_PERSON = 10
tafel_web.HERZ = 0.3                       # ein geschlossener Betrachter fällt beim nächsten Lebenszeichen auf
F = Strom(HANNA, board(HANNA)["stand"])
warte(lambda: len(F.ev) > 2)
vor = hub.open
F.sock.shutdown(2)
ok("ein verlassener Strom gibt seinen Platz frei", warte(lambda: hub.open < vor, 4), (vor, hub.open))

# --- 8. Eine Ablage aus 0.37 bekommt die Spalten; zweimal öffnen schadet nicht
old = os.path.join(DATA, "alt.db")
S2 = store.Store(old)
n0 = S2.create(kind="internal", title="alt", body="", reporter="u", reporter_name="U", attested={})["number"]
S2.db.close()
db = sqlite3.connect(old)
for t in ("board_card_new", "board_card_set", "board_card_off", "board_card_moved", "board_set"):
    db.execute(f"DROP TRIGGER {t}")
db.execute("DROP INDEX cases_board")
for col in ("board", "phase", "phase_since", "round", "unit", "priority", "category", "due", "asset", "public_text", "screened"):
    db.execute(f"ALTER TABLE cases DROP COLUMN {col}")
db.executescript("DROP TABLE boards; DROP TABLE board_log; DROP TABLE boards_gone;")
db.commit()
db.close()
S3 = store.Store(old)
c = S3.get(n0)
ok("Ablage aus 0.37: Vorgang bleibt, ohne Tafel, Priorität normal", c["title"] == "alt" and c["board"] == "" and c["priority"] == "normal")
S3.boards.put(c, S3.boards.get(S3.boards.add("T", "eingang", "", "u")), "plan", "u", "U")
ok("und kommt auf eine Tafel", store.Store(old).get(n0)["phase"] == "plan")

print("\nALLES GRÜN" if not fails else f"\n{fails} FEHLER")
sys.stdout.flush()
os._exit(1 if fails else 0)
