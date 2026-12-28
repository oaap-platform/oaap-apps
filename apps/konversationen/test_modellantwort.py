"""CS 1363 (0.6.3): was das Modell schreibt, hält nur diese eine Mail an.

    python3 apps/konversationen/test_modellantwort.py

Den Text der Mail schreibt der Absender, die Antwort des Modells also zum Teil auch.
Köder: ein halbes Emoji, tiefe Verschachtelung, ein unerwarteter Fehler beim Sortieren.
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import answering  # noqa: E402
import sorting  # noqa: E402
import store as store_mod  # noqa: E402
import worker as worker_mod  # noqa: E402
from testfakes import ME, FakeCases, FakeImap, FakeSmtp, World, incoming  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print("      ", str(detail)[:600])


GOOD = '{"categories":["Sonstiges"],"confidence":0.9,"reason":"passt"}'
HALF = '{"categories":["Sonstiges"],"confidence":0.9,"reason":"passt \\ud83d"}'
DEEP = '{"categories":' + "[" * 30000 + "]" * 30000 + "}"


def make(evil):
    def post(url, body, headers, timeout):
        text = evil if "BOESE" in json.dumps(body) else GOOD
        return 200, {"choices": [{"message": {"content": text}}]}
    st, w = store_mod.Store(tempfile.mkdtemp()), World()
    return st, w, worker_mod.Worker(st, FakeImap(w), FakeSmtp(w), FakeCases(), worker_mod.Config(
        addresses=[ME], from_addr=ME), sorting.Agent("http://gw", post=post))


def rows(st):
    return {c["subject"]: c for c in st.conversations()}


for label, evil in (("ein halbes Emoji", HALF), ("tiefe Verschachtelung", DEEP)):
    st, w, wk = make(evil)
    w.deliver(incoming("BOESE", "BOESE", mid="<1@x.test>"))
    w.deliver(incoming("Frage", "Bitte Termin", mid="<2@x.test>"))
    wk.cycle()
    ok(f"KÖDER {label}: beide Mails haben eine Entscheidung", all(c["sort_state"] for c in rows(st).values())
       and len(rows(st)) == 2, rows(st))

st, w, wk = make(GOOD)
real = wk.sort_one
wk.sort_one = lambda conv, m: 1 / 0 if conv["subject"] == "BOESE" else real(conv, m)
w.deliver(incoming("BOESE", "BOESE", mid="<1@x.test>"))
w.deliver(incoming("Frage", "Bitte Termin", mid="<2@x.test>"))
wk.cycle()
ok("KÖDER ein unerwarteter Fehler: die andere Mail ist sortiert, der Versuch zählt",
   rows(st)["Frage"]["sort_state"] and rows(st)["BOESE"]["sort_tries"] == 1, rows(st))
wk.cycle()
wk.cycle()
b = rows(st)["BOESE"]
ok("nach drei Versuchen entscheidet ein Mensch", b["sort_state"] == "wartet" and b["sort_tries"] == 3, b)

st, w, wk = make(GOOD)
w.deliver(incoming("Eins", "a", mid="<1@x.test>"))
w.deliver(incoming("Zwei", "b", mid="<2@x.test>"))
wk.cycle()
seen = []
st.select = lambda where: [{"id": "1"}, {"id": "2"}]


def step(conv):
    seen.append(conv["id"])
    if conv["id"] == "1":
        raise RuntimeError("kaputt")


wk.start_children = wk.forward = wk.poll = wk.make_draft = step
wk.remind = lambda: seen.append("remind")
try:
    wk.follow()
    ok("KÖDER eine kaputte Konversation im Nachlauf wird gemeldet", False, seen)
except RuntimeError:
    ok("KÖDER eine kaputte Konversation im Nachlauf wird gemeldet, alle anderen kommen dran",
       seen == ["1", "2"] * 3 + ["remind", "1", "2"], seen)

ok("ein ganzes Emoji bleibt", answering.loads('{"a":"\\ud83d\\ude00"}') == {"a": "\U0001f600"})
ok("die Zusammenfassung verträgt beides", answering._obj('{"a":"x\\ud83d"}') == {"a": "x?"}
   and answering._obj(DEEP) is None)

print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
