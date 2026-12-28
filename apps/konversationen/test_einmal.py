"""CS 1379 (0.6.4): jeder Text geht genau einmal hinaus -- Doppelklick, zweite Person, alte Seite.

    python3 apps/konversationen/test_einmal.py
"""
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
import store as store_mod  # noqa: E402
import worker as worker_mod  # noqa: E402
from testfakes import ME, FakeCases, FakeImap, FakeSmtp, World, incoming  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:600]}")


w = World()
st = store_mod.Store(tempfile.mkdtemp(prefix="konv-einmal-"))
smtp = FakeSmtp(w)
wk = worker_mod.Worker(st, FakeImap(w), smtp, FakeCases(), worker_mod.Config(
    addresses=[ME], from_addr=ME, from_name="Service"))
w.deliver(incoming("Frage", "Hallo"))
wk.cycle()
cid = st.conversations()[0]["id"]
real = smtp.send
smtp.send = lambda msg: (time.sleep(0.3), real(msg))[1]        # ein Mailserver, der sich Zeit lässt

srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
srv.store, srv.worker = st, wk
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}"
H = {"X-OAAP-User-Id": "a", "X-OAAP-Display-Name": "Anna", "X-OAAP-Roles": "admin", "Origin": URL}


def call(path, form=None):
    r = urllib.request.Request(URL + path, data=urlencode(form).encode() if form else None, headers=H)
    try:
        with urllib.request.urlopen(r) as x:
            return x.read().decode()
    except urllib.error.HTTPError as e:
        return f"{e.code} " + e.read().decode()


def seen():
    return re.search(r"name=seen value=(\d+)", call(f"/k/{cid}")).group(1)


def zugleich(*forms):
    out = [None] * len(forms)
    ts = [threading.Thread(target=lambda i=i, f=f: out.__setitem__(i, call(f"/k/{cid}/entwurf", f))) for i, f in enumerate(forms)]
    for t in ts:
        t.start()
        time.sleep(0.05)
    for t in ts:
        t.join()
    return out


s = seen()
form = {"do": "send", "kind": "antwort", "text": "Guten Tag,\r\n\r\nja.", "seen": s}
a = zugleich(form, form, form)
ok("drei schnelle Klicks: eine Mail", len(smtp.out) == 1, len(smtp.out))
ok("die anderen lesen: schon gesendet; kein Entwurf bleibt", sum("schon gesendet" in x for x in a) == 2
   and sum("Gesendet." in x for x in a) == 1 and st.draft(cid) is None, a[1][-400:])
s2 = seen()
ok("die neue Seite trägt die neue Mail", s2 != s)
a = zugleich({"do": "send", "kind": "antwort", "text": "Von Anna", "seen": s2},
             {"do": "send", "kind": "antwort", "text": "Von Ben", "seen": s2})
ok("zwei Personen zugleich: die erste geht hinaus, der andere Text bleibt als Entwurf", len(smtp.out) == 2
   and st.draft(cid)["text"] == "Von Ben" and "liegt als Entwurf" in a[1], a[1][-400:])
call(f"/k/{cid}/entwurf", {"do": "send", "kind": "antwort", "text": "Von Ben", "seen": seen()})
ok("noch einmal von der neuen Seite: geht hinaus", len(smtp.out) == 3 and st.draft(cid) is None)
x = call(f"/k/{cid}/entwurf", {"do": "send", "kind": "antwort", "text": "Alte Seite"})
ok("eine Seite von vor 0.6.4: nicht gesendet, Text bleibt", len(smtp.out) == 3 and st.draft(cid)["text"] == "Alte Seite", x[-300:])

print("")
print("ALLE PASS" if not fails else f"{fails} FAIL")
sys.exit(1 if fails else 0)
