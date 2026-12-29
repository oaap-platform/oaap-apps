"""Vorgänge 0.45.4 (CS 1390): Ein Vorgang gehört der Instanz, die ihn einreichte, nicht ihrem Namen.

    python3 apps/vorgaenge/test_app_id.py

Der Name einer Instanz wird nach dem Entfernen neu vergeben. Gehalten wird: eine andere App unter
dem alten Namen liest, schreibt und schließt nichts der alten, auch nicht über `op: access`, und
bekommt keine Ereignisse; dieselbe Instanz behält alles, auch nach dem Umbenennen und bei
Vorgängen von früher ohne Kennung."""
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = tempfile.mkdtemp(prefix="vorgaenge-appid-")
os.environ["VORGAENGE_DATA_DIR"] = DATA

import app  # noqa: E402
import store  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}" + ("" if cond else f"\n      {str(detail)[:500]}"))


class FakeAuthz:
    url = "http://fake"

    def grants(self, uid):
        return []


ST = store.Store(os.path.join(DATA, "t.db"), events=True)
SRV = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
SRV.store, SRV.authz, SRV.kick = ST, FakeAuthz(), threading.Event()
threading.Thread(target=SRV.serve_forever, daemon=True).start()


def door(iid, body, name="portal", app_id="bewerbungen"):
    h = {"X-OAAP-Source-Instance": name, "X-OAAP-Source-App": app_id, "X-OAAP-Source-Version": "1",
         "X-OAAP-Source-Tenant": "t", "X-OAAP-User": f"instance:{name}", "Content-Type": "application/json"}
    if iid:
        h["X-OAAP-Source-Id"] = iid
    req = urllib.request.Request(f"http://127.0.0.1:{SRV.server_port}/platform/cases/submit",
                                 data=json.dumps(body).encode(), method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


NEW = {"title": "Bewerbung", "body": "vertraulich"}
OPS = [{"op": "read"}, {"op": "note", "body": "x"}, {"op": "child", "title": "K", "body": "x", "queue": "eingang", "ref": "r"},
       {"op": "close"}]
num = door("alt", NEW)[1]["number"]
kid = door("alt", dict(OPS[2], number=num))[1]["number"]

for who, iid, app_id in (("eine andere App", "neu", "fremd"), ("dieselbe App, neu angelegt", "neu", "bewerbungen"),
                         ("eine andere App ohne Kennung (alte Plattform)", "", "fremd")):
    got = [door(iid, dict(o, number=n), app_id=app_id)[0] for o in OPS for n in (num, kid)]
    ok(f"KÖDER: {who} unter dem alten Namen: 404 für lesen, schreiben, Kind, schließen", set(got) == {404}, got)
ok("… der Vorgang ist unberührt", ST.get(num)["status"] == "in_progress" and "x" not in
   [e["text"] for e in ST.get(num)["entries"]])
src = {"instance": "portal", "app": "bewerbungen", "instance_id": "alt"}
ok("op access: die alte Instanz findet ihren Vorgang", [c["number"] for c in ST.app_cases(src)] == [num])
ok("KÖDER: op access: die neue findet nichts", ST.app_cases(dict(src, instance_id="neu", app="fremd")) == []
   and ST.app_cases(dict(src, instance_id="neu"), num) == [])

st, r = door("alt", dict(OPS[0], number=num), name="karriere")
ok("nach dem Umbenennen: dieselbe Instanz liest weiter, mit Kind", st == 200 and [k["number"] for k in r["children"]] == [kid], r)
st, r = door("alt", dict(OPS[1], number=kid), name="karriere")
ok("… und schreibt an das Kind", st == 200, r)


def addressee(n):
    c = ST.get(n)
    ST.db.execute("DELETE FROM event_outbox")
    with ST.lock, ST.db:
        ST._entry(c["id"], "x", "X", "status", "", {"from": "new", "to": "triage"})
    return [(r["addressee"], json.loads(r["doc"])["oaapto"]) for r in ST.db.execute("SELECT * FROM event_outbox WHERE addressee != ''")]


ok("Ereignis geht an den heutigen Namen", addressee(num) == [("karriere", "instance:karriere")], addressee(num))
gone = door("weg", NEW, name="tafel")[1]["number"]
ok("Ereignis an die Instanz", addressee(gone) == [("tafel", "instance:tafel")])
door("nachfolger", NEW, name="tafel", app_id="fremd")
ok("KÖDER: reicht eine andere unter dem Namen ein, bekommt sie es nicht", addressee(gone) == [], addressee(gone))

old = door("", NEW, name="altfall")[1]["number"]
ok("Vorgang von früher (ohne Kennung): dieselbe App liest ihn auch mit Kennung",
   door("k", dict(OPS[0], number=old), name="altfall")[0] == 200
   and [c["number"] for c in ST.app_cases({"instance": "altfall", "app": "bewerbungen", "instance_id": "k"})] == [old])
ok("KÖDER: eine andere App nicht", door("k", dict(OPS[0], number=old), name="altfall", app_id="fremd")[0] == 404
   and ST.app_cases({"instance": "altfall", "app": "fremd", "instance_id": "k"}) == [])
print(f"\n{fails} Fehler")
sys.exit(1 if fails else 0)
