"""Tafeln im Chat (RFC-0159 §10, 0.40.0): board_read und card_move über die MCP-Tür, mit echtem Server.

    python3 apps/vorgaenge/test_tafel_chat.py

Die Tür gibt niemandem mehr als die Seite der Tafel. Gegenproben: test_anzeige_gegenprobe.py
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
DATA = tempfile.mkdtemp(prefix="vorgaenge-tafelchat-")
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


for u in ("hanna", "otto", "emil", "ida"):
    S.see_person("u-" + u, u.title(), u)
for q, u in (("team-a", "u-hanna"), ("team-b", "u-emil")):
    S.add_queue(q, q)
    S.set_member(q, u, "handler", "x")
S.boards.add("Übungsteam", "team-a", "Halle 1", "x")
A = S.boards.all()[0]


def karte(title, phase="plan", screened=True, b=None, **f):
    return S.boards.create(b or A, phase, title, "KOEDER-TEXT", f, "u-hanna", "Hanna", {}, screened=screened)


def lage(nr):
    c = S.get(nr)
    return c["phase"], c["status"], c["round"], bool(c["screened"])


# --- Lesen
P = karte("Ölspur an der  Presse", priority="high", due="2020-01-01", asset="Presse 2", public_text="Für die Halle")
Q = karte("Etiketten drucken", "check")
S.db.execute("UPDATE cases SET phase_since=? WHERE number=?", (store._iso(time.time() - 60 * 86400), Q))
S.db.commit()
err, d = tool("u-hanna", "board_read")
cols = {c["column"]: c for c in d.get("columns", [])}
ok("ohne Angabe die einzige Tafel, fünf Spalten in ihrer Reihenfolge", not err and d["board"]["title"] == "Übungsteam"
   and list(cols) == ["suggestion", "plan", "do", "check", "act"], d)
k = cols["plan"]["cards"][0]
ok("die Karte mit ihren Feldern, überfällig gerechnet", k["number"] == P and k["priority"] == "hoch" and k["asset"] == "Presse 2"
   and k["overdue"] and k["may_move"] and cols["plan"]["overdue"] == 1, k)
ok("zu lange in der Spalte", cols["check"]["cards"][0]["days_in_column"] == 60 and cols["check"]["too_long"] == 1, cols["check"])
ok("die Beschreibung steht nicht darin", "KOEDER" not in json.dumps(d))
err, d = tool("u-hanna", "board_read", board="übungsteam", column="check")
ok("nach Titel und Spalte: Karten nur dort, Zahlen für alle", not err and [("cards" in c, c["open"]) for c in d["columns"]]
   == [(False, 0), (False, 1), (False, 0), (True, 1), (False, 0)], d)
ok("eine unbekannte Spalte wird abgelehnt", tool("u-hanna", "board_read", column="done")[0])
s = dict(A["settings"], fields=dict(A["settings"]["fields"], priority="hidden", age="hidden"))
S.boards.save(A["id"], A["title"], A["unit"], s)
d = json.dumps(tool("u-hanna", "board_read")[1])
ok("was die Tafel ausblendet, fehlt auch hier", '"priority"' not in d and "days_in_column" not in d)
S.boards.save(A["id"], A["title"], A["unit"], A["settings"])

# --- Wer
err, d = tool("u-emil", "board_read", board="uebungsteam")
ok("eine fremde Tafel gibt es nicht", err and "Ölspur" not in str(d), d)
ok("ohne Bereich: keine Tafel", tool("u-ida", "board_read")[1]["boards"] == [])
F = karte("Fremder Vorgang")
S.db.execute("UPDATE cases SET queue='team-b', reporter='x' WHERE number=?", (F,))
S.db.commit()
err, d = tool("u-hanna", "board_read")
ok("ein Vorgang aus fremdem Bereich: nur als Zahl", d.get("hidden_cards") == 1 and "Fremder" not in json.dumps(d), d)
B = S.boards.get(S.boards.add("Zweite", "team-a", "", "x"))
err, d = tool("u-hanna", "board_read")
ok("mehrere Tafeln: die Liste", not err and {b["title"] for b in d["boards"]} == {"Übungsteam", "Zweite"}, d)


def mv(uid, nr, title, von, nach, **x):
    return tool(uid, "card_move", number=nr, title=title, **{"from": von}, to=nach, **x)


# --- Verschieben
vorher = S.boards.stamp()
err, d = mv("u-hanna", P, "Ölspur an der Presse", "plan", "do")
ok("verschoben, der Status geht mit", not err and d["column"] == "do" and lage(P)[:2] == ("do", "in_progress"), d)
nrs, _ = S.boards.changes(A["id"], vorher)
ok("die Tafel erfährt es über ihren Strom", nrs == [P], nrs)
e = [x for x in S.get(P)["entries"] if x["type"] == "phase"][-1]
ok("im Verlauf unter dem Namen der Person", (e["actor_name"], e["data"]["to"]) == ("Hanna", "do"), e)
err, d = mv("u-hanna", P, "Etiketten drucken", "do", "check")
ok("falscher Titel: nichts passiert, die Antwort nennt den richtigen", err and "Ölspur" in d and lage(P)[0] == "do", d)
err, d = mv("u-hanna", P, "Ölspur an der Presse", "plan", "check")
ok("inzwischen bewegt: nichts passiert", err and "inzwischen in „Do“" in d and lage(P)[0] == "do", d)
ok("ohne from geht es nicht", mv("u-hanna", P, "Ölspur an der Presse", "", "check")[0] and lage(P)[0] == "do")
err, d = mv("u-hanna", Q, "Etiketten drucken", "check", "plan")
ok("zurück nach Plan nur mit Begründung", err and "nicht gewirkt" in d and lage(Q)[0] == "check", d)
err, d = mv("u-hanna", Q, "Etiketten drucken", "check", "plan", reason="Der Drucker war es nicht.")
ok("mit Begründung: Runde 2", not err and d["round"] == 2 and lage(Q)[0] == "plan", d)
ok("in die Vorschläge zurück geht nichts", mv("u-hanna", Q, "Etiketten drucken", "plan", "suggestion")[0])
err, d = mv("u-otto", Q, "Etiketten drucken", "plan", "do")
ok("wer nur liest, verschiebt nicht", err and "Zuständigen" in d and lage(Q)[0] == "plan", d)
k = next(k for c in tool("u-otto", "board_read", board="uebungsteam")[1]["columns"] for k in c["cards"] if k["number"] == Q)
ok("und board_read sagt ihm das vorher", k["may_move"] is False, k)
err, d = mv("u-emil", Q, "Etiketten drucken", "plan", "do")
ok("wer den Vorgang nicht sieht, erfährt den Titel nicht", err and "Etiketten" not in d, d)
S.db.execute("UPDATE cases SET reporter='u-ida', assignee='u-ida' WHERE number=?", (Q,))
S.db.commit()
err, d = mv("u-ida", Q, "Etiketten drucken", "plan", "do")
ok("zugewiesen, aber ohne Blick auf die Tafel: wie auf der Seite nicht", err and lage(Q)[0] == "plan", d)
X = S.create(kind="idea", title="Ohne Tafel", body="", reporter="u-hanna", reporter_name="Hanna", queue="team-a", attested={})["number"]
ok("ein Vorgang ohne Tafel ist keine Karte", mv("u-hanna", X, "Ohne Tafel", "plan", "do")[0])

# --- Der Bildschirm in der Halle
s = json.loads(json.dumps(A["settings"]))
s["display"]["on"] = True
S.boards.save(A["id"], A["title"], A["unit"], s)
V = karte("Wasserspender", "suggestion", screened=False)
k = next(k for c in tool("u-hanna", "board_read", board="uebungsteam")[1]["columns"] for k in c["cards"] if k["number"] == V)
ok("ungesichtet steht dabei", k.get("not_screened") is True, k)
err, d = mv("u-hanna", V, "Wasserspender", "suggestion", "plan")
ok("Verschieben im Chat gibt den Titel nicht für die Halle frei, und die Antwort sagt es",
   not err and lage(V) == ("plan", "triage", 1, False) and "zählt" in d.get("note", ""), (d, lage(V)))
print("\nALLES GRÜN" if not fails else f"\n{fails} FEHLER")
srv.shutdown()
sys.exit(bool(fails))
