"""Die Teamrunde an der Tafel (RFC-0163 Teil 1, 0.41.0): meeting_read, card_change, card_finish über die MCP-Tür.

    python3 apps/vorgaenge/test_runde.py

Der Server wählt die Karten und zählt. Gegenproben: test_anzeige_gegenprobe.py
"""
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = tempfile.mkdtemp(prefix="vorgaenge-runde-")
os.environ["VORGAENGE_DATA_DIR"] = DATA
os.environ["OAAP_IDENTITY_HEADERS"] = "X-OAAP-User-Id,X-OAAP-Terminal"

import app  # noqa: E402
import store  # noqa: E402

app.Handler.log_message = lambda *a: None
fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond and detail != "":
        print(f"      {str(detail)[:600]}")


class FakeAuthz:
    """Otto liest den Bereich team-a, bearbeitet ihn aber nicht."""
    url = "x"

    def grants(self, uid):
        return [{"object": "case", "activities": ["read", "comment"], "fields": {"queue": ["team-a"]}}] if uid == "u-otto" else []


S = store.Store(os.path.join(DATA, "v.db"))
srv = app.Server(("127.0.0.1", 0), app.Handler)
srv.store, srv.authz = S, FakeAuthz()
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"
n = 0


def tool(uid, name, **args):
    """(Fehler?, Antwort)"""
    global n
    n += 1
    h = {"X-OAAP-User-Id": uid, "X-OAAP-User": uid[2:], "X-OAAP-Display-Name": uid[2:].title(), "X-OAAP-Roles": "user",
         "Content-Type": "application/json"}
    body = json.dumps({"jsonrpc": "2.0", "id": n, "method": "tools/call", "params": {"name": name, "arguments": args}}).encode()
    with urllib.request.urlopen(urllib.request.Request(BASE + "/mcp", data=body, headers=h), timeout=8) as r:
        res = json.loads(r.read())["result"]
    t = res["content"][0]["text"]
    return res["isError"], (t if res["isError"] else json.loads(t))


for u, name in (("hanna", "Hanna"), ("otto", "Otto"), ("emil", "Emil"), ("ida", "Ida"), ("lars", "Lars Meier"), ("lars2", "Lars Kühn"),
                ("mia", "Mia Vogt"), ("mia2", "Mia Vogt"), ("jo", "Jo"), ("jo2", "Jo Brandt")):
    S.see_person("u-" + u, name, u)
for q in ("team-a", "team-b"):
    S.add_queue(q, q)
for q, us in (("team-a", ("hanna", "lars", "mia", "mia2", "jo", "jo2")), ("team-b", ("emil", "lars2"))):
    for u in us:
        S.set_member(q, "u-" + u, "handler", "x")
S.boards.add("Übungsteam", "team-a", "Halle 1", "x")
A = S.boards.all()[0]


def karte(title, phase="plan", screened=True, b=None, **f):
    return S.boards.create(b or A, phase, title, "KOEDER-TEXT", f, "u-hanna", "Hanna", {}, screened=screened)


def alt(nr, tage, **f):
    """Die Karte liegt seit so vielen Tagen in ihrer Spalte."""
    f["phase_since"] = store._iso(time.time() - tage * 86400)
    S.db.execute(f"UPDATE cases SET {', '.join(k + '=?' for k in f)} WHERE number=?", (*f.values(), nr))
    S.db.commit()


def verlauf(nr):
    return [(e["type"], e["data"]) for e in S.get(nr)["entries"] if e["type"] in ("card", "role", "phase", "status")]


def tag(n):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + n * 86400))


def lies(uid="u-hanna", **a):
    err, d = tool(uid, "meeting_read", **a)
    assert not err, d
    return d


def titel(d):
    return [k["title"] for k in d["agenda"]]


# --- Die Tagesordnung
err, d = tool("u-hanna", "meeting_read")
ok("leere Tafel: leere Tagesordnung", not err and d["agenda"] == [] and d["agenda_count"] == 0, d)
OHNE = karte("Regal wackelt", "plan")
NEU = karte("Wasserspender", "suggestion")
CHECK = karte("Etiketten drucken", "check", responsible="")
LANG = karte("Tor klemmt", "do")
SPAET = karte("Ölspur an der Presse", "plan", due=tag(-3), priority="high")
SPAET2 = karte("Kran prüfen", "act", due=tag(-9))
RUHIG = karte("Läuft alles", "do")
for x in (LANG, SPAET, RUHIG):
    S.set_role(S.get(x), "responsible", "u-lars", "u-hanna", "Hanna")
alt(LANG, 20)
B1 = karte("Beleuchtung", "check")
S.boards.move(S.get(B1), "plan", "u-hanna", "Hanna", "zu schwach")
S.set_role(S.get(B1), "responsible", "u-lars", "u-hanna", "Hanna")
d = lies()
ok("Reihenfolge: überfällig (das Älteste zuerst), zu lange, aus Check zurück, in Check, Vorschlag, ohne Verantwortliche",
   titel(d) == ["Kran prüfen", "Ölspur an der Presse", "Tor klemmt", "Beleuchtung", "Etiketten drucken", "Wasserspender", "Regal wackelt"], titel(d))
ok("eine Karte, an der nichts zu reden ist, fehlt", "Läuft alles" not in titel(d))
k = {x["title"]: x for x in d["agenda"]}
ok("jede mit Nummer, Stelle, Spalte und Grund in Worten", k["Tor klemmt"]["why"] == ["seit 20 Tagen in Do"], k["Tor klemmt"])
ok("überfällig in Tagen, der Termin mit Wochentag", k["Ölspur an der Presse"]["why"] == ["überfällig seit 3 Tagen"]
   and tag(-3)[:4] in k["Ölspur an der Presse"]["due"] and ", " in k["Ölspur an der Presse"]["due"], k["Ölspur an der Presse"])
ok("verantwortlich steht der Name", k["Tor klemmt"]["responsible"] == "Lars Meier" and "responsible" not in k["Regal wackelt"])
ok("fertig melden nur in Act", [x["title"] for x in d["agenda"] if x.get("may_finish")] == ["Kran prüfen"])
alt(CHECK, 40, due=tag(-1))
x = lies()["agenda"]
x = [y for y in x if y["number"] == CHECK]
ok("mehrere Gründe: einmal in der Liste, mit allen", len(x) == 1 and x[0]["why"] == ["überfällig seit einem Tag", "seit 40 Tagen in Check", "in Check, die Wirkung ist zu beurteilen"], x)
ok("die Beschreibung steht nicht darin", "KOEDER" not in json.dumps(d))
ok("der Kalender: 14 Tage, heute zuerst, jeder Wochentag zweimal", len(d["dates"]) == 14 and list(d["dates"].values())[0] == tag(0)
   and sorted(x.split(",")[0] for x in d["dates"]).count("Freitag") == 2, d["dates"])
vorher = S.boards.stamp(), len(S.get(OHNE)["entries"])
lies()
ok("Lesen hinterlässt keine Spur", vorher == (S.boards.stamp(), len(S.get(OHNE)["entries"])))

# --- Was geschah
F = karte("Schon fertig", "act")
S.boards.done(S.get(F), "u-hanna", "Hanna")
F2 = karte("Lange fertig", "act")
S.boards.done(S.get(F2), "u-hanna", "Hanna")
S.db.execute("UPDATE cases SET ended=? WHERE number=?", (store._iso(time.time() - 9 * 86400), F2))
for x in (LANG, B1):       # vor der Zeit aufgelegt
    S.db.execute("UPDATE entries SET at=? WHERE type='board' AND case_id=(SELECT id FROM cases WHERE number=?)", (store._iso(time.time() - 30 * 86400), x))
S.db.commit()
h = lies()["happened"]
ok("fertig: nur seit sieben Tagen", h["finished"] == {"count": 1, "titles": ["Schon fertig"]}, h)
ok("jede Karte zählt einmal: aufgelegt ist neu, sonst bewegt", h["moved"] == {"count": 1, "titles": ["Beleuchtung"]}
   and h["new"]["count"] == 6 and len(h["new"]["titles"]) == 5, h)
ok("keine Zahlen je Person", "Lars" not in json.dumps(h, ensure_ascii=False))
S.db.execute("UPDATE entries SET at=? WHERE type='phase' AND case_id=(SELECT id FROM cases WHERE number=?)", (store._iso(time.time() - 8 * 86400), B1))
S.db.commit()
ok("vor mehr als sieben Tagen aus Check zurück: kein Grund mehr", "Beleuchtung" not in titel(lies()))

# --- Ausgeblendete Felder, Prozess, Grenze
f = A["settings"]["fields"]
S.boards.save(A["id"], A["title"], A["unit"], dict(A["settings"], fields=dict(f, due="hidden", age="hidden", responsible="hidden")))
d = lies()
ok("ausgeblendet ist auch kein Grund: kein Termin, keine Verweildauer, keine fehlenden Verantwortlichen",
   sorted(titel(d)) == ["Etiketten drucken", "Wasserspender"] and "überfällig" not in json.dumps(d, ensure_ascii=False), d["agenda"])
S.boards.save(A["id"], A["title"], A["unit"], A["settings"])
S.db.execute("UPDATE cases SET tech=? WHERE number=?", (json.dumps({"process": {"key": "x"}}), LANG))
S.db.commit()
ok("eine Karte in einem Prozess kommt nicht dran", "Tor klemmt" not in titel(lies()))
S.db.execute("UPDATE cases SET tech='{}' WHERE number=?", (LANG,))
S.db.commit()
viele = [karte(f"Vorschlag {i}", "suggestion") for i in range(9)]
d = lies()
ok("höchstens zwölf, der Rest als Zahl", d["agenda_count"] == 12 == len(d["agenda"]) and d["not_listed"] == 3 and [x["position"] for x in d["agenda"]] == list(range(1, 13)), d)
ok("die Antwort passt in die Grenze des Chats", len(json.dumps(d, ensure_ascii=False)) < 9000, len(json.dumps(d, ensure_ascii=False)))
for x in viele:
    S.boards.take_off(S.get(x), "u-hanna", "Hanna")

# --- Wer liest
FREMD = karte("Fremder Vorgang", "suggestion")
S.db.execute("UPDATE cases SET queue='team-b', reporter='x' WHERE number=?", (FREMD,))
S.db.commit()
d = lies()
ok("ein Vorgang aus fremdem Bereich: nur als Zahl", d.get("hidden_cards") == 1 and "Fremder" not in json.dumps(d), d)
err, d = tool("u-emil", "meeting_read", board="uebungsteam")
ok("eine fremde Tafel gibt es nicht", err and "Ölspur" not in str(d), d)
ok("ohne Bereich: keine Tafel", lies("u-ida")["boards"] == [])
d = lies("u-otto")
ok("wer nur liest, bekommt die Tagesordnung und weiß, dass er nichts ändern darf", d["agenda"] and not any(x["may_change"] or x.get("may_finish") for x in d["agenda"]), d["agenda"][:2])


# --- Karte ändern
def aend(nr, uid="u-hanna", t=None, **a):
    return tool(uid, "card_change", number=nr, title=t or S.get(nr)["title"], **a)


def stand(nr):
    c = S.get(nr)
    return c["responsible"], c["due"], c["priority"]


stamp = S.boards.stamp()
err, d = aend(OHNE, responsible="Lars", due=tag(2), priority="high")
ok("Verantwortlich, Termin und Priorität in einem Aufruf", not err and stand(OHNE) == ("u-lars", tag(2), "high") and d["responsible"] == "Lars Meier"
   and d["priority"] == "hoch" and ", " in d["due"], (d, stand(OHNE)))
ok("der Lars eines anderen Bereichs zählt nicht mit, die Tafel erfährt es", S.boards.changes(A["id"], stamp)[0] == [OHNE])
e = [x for x in S.get(OHNE)["entries"] if x["type"] in ("card", "role")]
ok("im Verlauf wie von der Seite, unter dem Namen der Person", [(x["type"], x["actor_name"]) for x in e] == [("card", "Hanna"), ("role", "Hanna")]
   and e[0]["data"]["changes"]["due"] == ["", tag(2)] and e[1]["data"]["to"] == "u-lars", e)
ok("Lars ist beteiligt und liest den Vorgang", "u-lars" in S.get(OHNE)["involved"])
ok("noch einmal dasselbe: abgelehnt, kein Eintrag", aend(OHNE, responsible="Lars Meier", due=tag(2))[0] and len(verlauf(OHNE)) == len([x for x in S.get(OHNE)["entries"] if x["type"] in ("card", "role", "phase", "status")]) )
v0, s0 = verlauf(NEU), stand(NEU)
for name, a, wort in (("falscher Titel", dict(t="Regal wackelt", due=tag(1)), "heißt „Wasserspender“"), ("nichts genannt", dict(responsible="", due=""), "Nichts zu ändern"),
                      ("Termin vorbei", dict(due=tag(-1), responsible="Lars"), "Vergangenheit"), ("kein Datum", dict(due="Freitag", responsible="Lars"), "Datum"),
                      ("unbekannte Priorität", dict(priority="dringend", responsible="Lars"), "Priorität"),
                      ("niemand heißt so", dict(responsible="Larsson", due=tag(1)), "heißt niemand"), ("Person ohne Bereich", dict(responsible="Emil", due=tag(1)), "heißt niemand"),
                      ("ähnlich reicht nicht", dict(responsible="Lar", due=tag(1)), "heißt niemand"), ("„ich“ ist kein Name", dict(responsible="ich", due=tag(1)), "heißt niemand"),
                      ("zwei gleichen Namens", dict(responsible="Mia", due=tag(1)), "Mehrere passen: Mia Vogt (mia), Mia Vogt (mia2)"),
                      ("Vorname zweier Personen", dict(responsible="Jo", due=tag(1)), "Mehrere passen")):
    err, d = aend(NEU, **a)
    ok(f"{name}: abgelehnt, nichts geschrieben", err and wort in d and (verlauf(NEU), stand(NEU)) == (v0, s0), (d, stand(NEU)))
ok("die Ablehnung nennt, wer zuständig ist, und niemanden aus anderen Bereichen", "Lars Meier" in aend(NEU, responsible="Emil")[1] and "Kühn" not in aend(NEU, responsible="Emil")[1])
ok("der Eintrag mit Klammer trifft genau eine Person", not aend(NEU, responsible="Mia Vogt (mia2)")[0] and stand(NEU)[0] == "u-mia2")
ok("auch wenn ein Name im anderen steckt", not aend(NEU, responsible="Jo (jo)")[0] and stand(NEU)[0] == "u-jo")
ok("heute ist noch kein vergangener Termin", not aend(NEU, due=tag(0))[0])
real = S._role


def bruch(*a):
    raise store.Refused("Der Vorgang wurde inzwischen geändert.")


v0, s0 = verlauf(NEU), stand(NEU)
S._role = bruch
err, d = aend(NEU, responsible="Lars", due=tag(5))
S._role = real
ok("scheitert die Person im letzten Moment, bleibt auch der Termin", err and (verlauf(NEU), stand(NEU)) == (v0, s0), (d, stand(NEU), s0))
S.db.execute("UPDATE cases SET assignee='u-otto' WHERE number=?", (OHNE,))
S.db.commit()
v0 = stand(OHNE)
err, d = aend(OHNE, "u-otto", responsible="Hanna", due=tag(6))
ok("zugewiesen, aber nicht zuständig: setzt niemanden ein, auch der Termin bleibt", err and "Zuständigen" in d and stand(OHNE) == v0, d)
ok("den Termin allein darf sie", not aend(OHNE, "u-otto", due=tag(6))[0] and stand(OHNE)[1] == tag(6))
ok("wer nur liest, ändert nichts", aend(SPAET, "u-otto", due=tag(6))[0] and stand(SPAET)[1] == tag(-3))
err, d = aend(SPAET, "u-emil", t="x", due=tag(6))
ok("wer den Vorgang nicht sieht, erfährt den Titel nicht", err and "Ölspur" not in d, d)
s = json.loads(json.dumps(A["settings"]))
s["display"]["on"] = True
S.boards.save(A["id"], A["title"], A["unit"], s)
U = karte("Ungesichtet", "plan", screened=False)
G = karte("Gesichtet", "plan")
aend(U, due=tag(3), responsible="Lars"), aend(G, due=tag(3), responsible="Lars")
ok("Ändern gibt nichts für die Halle frei und nimmt nichts weg", not S.get(U)["screened"] and bool(S.get(G)["screened"]))


# --- Fertig melden
def fertig(nr, uid="u-hanna", t=None):
    return tool(uid, "card_finish", number=nr, title=t or S.get(nr)["title"])


ok("fertig nur in Act", fertig(LANG)[0] and S.get(LANG)["status"] != "closed")
ok("falscher Titel: nichts passiert", fertig(SPAET2, t="Tor klemmt")[0] and S.get(SPAET2)["status"] != "closed")
S.db.execute("UPDATE cases SET assignee='u-otto' WHERE number=?", (SPAET2,))
S.db.commit()
err, d = fertig(SPAET2, "u-otto")
ok("zugewiesen, aber nicht zuständig: meldet nicht fertig", err and "Zuständigen" in d and S.get(SPAET2)["status"] != "closed", d)
err, d = fertig(SPAET2)
ok("in Act: der Vorgang ist geschlossen", not err and d["finished"] and S.get(SPAET2)["status"] == "closed", d)
ok("und nicht mehr in der Tagesordnung", "Kran prüfen" not in titel(lies()) and "Kran prüfen" in lies()["happened"]["finished"]["titles"])
ok("ein zweites Mal geht nicht", fertig(SPAET2)[0] and aend(SPAET2, due=tag(3))[0])
print("\nALLES GRÜN" if not fails else f"\n{fails} FEHLER")
srv.shutdown()
sys.exit(bool(fails))
