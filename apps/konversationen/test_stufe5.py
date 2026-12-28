"""Konversationen 0.6 (RFC-0153 §8): wer darf was -- die Zuständigen des Posteingangs.

    py -3 -W ignore apps/konversationen/test_stufe5.py
"""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import app  # noqa: E402
import store as store_mod  # noqa: E402
import worker as worker_mod  # noqa: E402
from testfakes import ME, FakeCases, FakeImap, FakeSmtp, World, incoming, with_seen  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:600]}")


CATS = json.dumps([{"name": "Bestellung", "queue": "vertrieb"}, {"name": "Newsletter", "queue": "", "answer": False}])
RULES = json.dumps([{"from_domain": "kunde.test", "category": "Bestellung"}])
st, w, cases = store_mod.Store(tempfile.mkdtemp()), World(), FakeCases()
cases.queues |= {"vertrieb"}
smtp = FakeSmtp(w)
wk = worker_mod.Worker(st, FakeImap(w), smtp, cases, worker_mod.Config(
    addresses=[ME], from_addr=ME, categories=CATS, rules=RULES, answer="automatisch"))
for n, s in enumerate(("Eins", "Zwei", "Drei")):
    w.deliver(incoming(s, f"Geheimtext {s}", mid=f"<{n}@kunde.test>"))
wk.cycle()
wk.follow()
C = {c["subject"]: c for c in st.conversations()}
for s in ("Eins", "Zwei"):
    cases.finish(st.children(C[s]["id"])[0]["number"], f"Ergebnis {s}.")
wk.follow()                    # Eins und Zwei automatisch beantwortet
C = {c["subject"]: c for c in st.conversations()}
ALL = ["read", "comment", "triage", "move", "close", "work"]
cases.rights = {"zust": {C["Eins"]["number"]: ALL, C["Drei"]["number"]: ALL}, "zugew": {C["Drei"]["number"]: ["read", "work"]},
                "leser": {C["Eins"]["number"]: ["read"], C["Drei"]["number"]: ["read"]}}

srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
srv.store, srv.worker = st, wk
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def call(uid, path, data=None, roles="user"):
    h = {"X-OAAP-User-Id": uid, "X-OAAP-Roles": roles, "X-OAAP-Display-Name": uid.title()}
    req = urllib.request.Request(BASE + path, data=urlencode(with_seen(srv.worker, path, data)).encode() if data else None,
                                 headers=dict(h, Origin=BASE) if data else h)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


K = {s: f"/k/{c['id']}" for s, c in C.items()}
# ---------------------------------------------------------------- niemand
for p in ("/", "/auswertung", "/nachpruefung", "/postfach"):
    s, h = call("fremd", p)
    ok(f"ohne Zuständigkeit: {p} 403, nichts zu lesen", s == 403 and "Eins" not in h and "kunde.test" not in h, (s, h[-500:]))
a, b = call("fremd", K["Eins"]), call("fremd", "/k/gibtesnicht")
ok("eine fremde Konversation sieht aus wie eine unbekannte", a[0] == b[0] == 404 and a[1] == b[1], (a[0], b[0]))
ok("ohne Zuständigkeit kein Senden", call("fremd", K["Drei"] + "/entwurf", {"do": "send", "text": "x"})[0] == 404)

# ---------------------------------------------------------------- zuständig
n = len(smtp.out)
s, h = call("zust", "/")
ok("Zuständige sehen ihre Konversationen, nicht die anderen", s == 200 and ">Eins<" in h and ">Drei<" in h
   and ">Zwei<" not in h and "Alle (2)" in h, h[-1500:])
ok("Reiter: ohne Postfach", "auswertung" in h and "nachpruefung" in h and "postfach" not in h)
ok("Postfach bleibt der Administration", call("zust", "/postfach")[0] == 403
   and call("zust", "/postfach", {"do": "resume"})[0] == 403)
s, h = call("zust", "/nachpruefung")
ok("Nachprüfung nur aus eigenen Vorgängen", s == 200 and ">Eins<" in h and ">Zwei<" not in h)
ok("Auswertung für Zuständige", call("zust", "/auswertung")[0] == 200)
s, h = call("zust", K["Drei"])
ok("Konversation mit allen Knöpfen", s == 200 and "Umsortieren" in h and "value=save" in h and "Geheimtext Drei" in h)
s, h = call("zust", K["Drei"] + "/sortieren", {"cat": "Newsletter"})
ok("umsortieren, unter eigenem Namen", s == 200 and st.sortings(C["Drei"]["id"])[-1]["by_name"] == "Zust")
wk.resort(C["Drei"]["id"], ["Bestellung"], "x")
wk.follow()
s, h = call("zust", K["Drei"] + "/entwurf", {"do": "send", "kind": "antwort", "text": "Guten Tag"})
ok("senden, unter eigenem Namen", s == 200 and len(smtp.out) == n + 1 and st.messages(C["Drei"]["id"])[-1]["by_name"] == "Zust", h[-800:])
ok("fremde Konversation 404, auch beim Senden", call("zust", K["Zwei"])[0] == 404
   and call("zust", K["Zwei"] + "/entwurf", {"do": "send", "text": "x"})[0] == 404 and len(smtp.out) == n + 1)

# ---------------------------------------------------------------- zugewiesen, lesend
s, h = call("zugew", K["Drei"])
ok("zugewiesen: antworten ja, umsortieren und schließen nein", s == 200 and "value=send" in h and "Umsortieren" not in h
   and "value=sendclose" not in h)
ok("… auch nicht am Knopf vorbei", call("zugew", K["Drei"] + "/sortieren", {"cat": "Newsletter"})[0] == 403
   and call("zugew", K["Drei"] + "/entwurf", {"do": "sendclose", "text": "x"})[0] == 403)
ok("zugewiesen: keine Zahlen über das ganze Postfach", call("zugew", "/auswertung")[0] == 403
   and "Einsortiert:" not in call("zugew", "/")[1])
s, h = call("leser", K["Drei"])
ok("lesend: Text ja, kein Formular", s == 200 and "Geheimtext Drei" in h and "<form" not in h, h[-1500:])
mid = next(m["id"] for m in st.messages(C["Eins"]["id"]) if m["auto"])
ok("lesend: nichts zu ändern", all(call("leser", K["Eins"] + x, d)[0] == (404 if x == "/unsinn" else 403) for x, d in (
    ("/entwurf", {"do": "save", "text": "x"}), ("/sortieren", {"cat": "Newsletter"}), ("/rueckfrage", {"q": "1", "text": "x"}),
    ("/pruefen", {"m": mid, "do": "ok"}), ("/unsinn", {"x": "1"}))) and len(smtp.out) == n + 1)

# ---------------------------------------------------------------- Beanstandung, Grund bleibt im Vorgang
s, h = call("zust", K["Eins"] + "/pruefen", {"m": mid, "do": "bad", "text": "Geheimer Grund"})
ok("Zuständige beanstanden", s == 200 and "Geheimer Grund" in st.get_state("auto_paused"))
h = call("leser", "/")[1]
ok("der Grund steht nicht auf den Seiten der anderen", "angehalten" in h and "Geheimer Grund" not in h)
ok("die Administration sieht ihn, und alle Konversationen", "Geheimer Grund" in call("chef", "/", roles="tenant_admin")[1]
   and "Alle (3)" in call("chef", "/", roles="admin")[1])

# ---------------------------------------------------------------- Vorgänge weg, Rechte entzogen
asked = cases.asked
call("chef", "/", roles="tenant_admin")
ok("für die Administration wird nicht gefragt", cases.asked == asked)
cases.down = True
ok("Vorgänge antwortet nicht: niemand herein außer der Administration", call("zust", "/")[0] == 503
   and call("zust", K["Eins"])[0] == 503 and call("chef", "/", roles="tenant_admin")[0] == 200)
cases.down = False
st.update(C["Zwei"]["id"], number="")
cases.rights["zust"]["*"] = ALL
ok("Konversation ohne Vorgang: nur die Administration", call("zust", K["Zwei"])[0] == 404
   and call("chef", K["Zwei"], roles="tenant_admin")[0] == 200)
cases.rights["zust"] = {}
ok("entzogen: sofort zu", call("zust", "/")[0] == 403 and call("zust", K["Eins"])[0] == 404)
srv.shutdown()

print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
