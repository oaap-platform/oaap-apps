"""CS 1363 (0.45.2): was ein Dienst oder ein Partner antwortet, hält nur ihn selbst an.

    python3 apps/vorgaenge/test_takt.py

Echte HTTP-Gegenstellen im Test. Köder: tief verschachteltes JSON, ein halbes
Ersatzzeichen, eine Liste statt eines Objekts, ein Fehler mitten im Eintragen,
Dauern jenseits von zehn Jahren.
"""
import http.server
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["VORGAENGE_DATA_DIR"] = tempfile.mkdtemp(prefix="vorgaenge-takt-")

import app  # noqa: E402
import prozess  # noqa: E402
import store  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:700]}")


ANS = {}


class Peer(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        st, body = ANS[self.path.split("/")[1]]
        self.send_response(st)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Peer)
threading.Thread(target=srv.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{srv.server_port}"
NS = 'xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" xmlns:oaap="urn:oaap:bpmn:1"'


def model(pid, body, ext=""):
    return (f'<definitions {NS}><process id="{pid}">{ext}<startEvent id="s"/>{body}<endEvent id="e"/>'
            "</process></definitions>").encode()


def service(pid, path):
    return model(pid, '<sequenceFlow id="f1" sourceRef="s" targetRef="d"/>'
                 f'<serviceTask id="d" oaap:destination="dienst" oaap:path="{path}" oaap:writes="x"/>'
                 '<sequenceFlow id="f2" sourceRef="d" targetRef="e"/>',
                 '<extensionElements><oaap:field name="x" type="text"/></extensionElements>')


def wait(pid, dur):
    return model(pid, '<sequenceFlow id="f1" sourceRef="s" targetRef="w"/><intermediateCatchEvent id="w">'
                 f"<timerEventDefinition><timeDuration>{dur}</timeDuration></timerEventDefinition>"
                 '</intermediateCatchEvent><sequenceFlow id="f2" sourceRef="w" targetRef="e"/>')


def fresh():
    st = store.Store(os.path.join(tempfile.mkdtemp(), "v.db"))
    st.destination_url = lambda name: U
    return st


def case(st, process="", title="t"):
    return st.create(kind="internal", title=title, body="", reporter="u1", reporter_name="U",
                     **({"process": process} if process else {}))["number"]


def two_services(answer):
    """Ein Vorgang mit der kaputten Antwort, danach einer mit guter, dazu eine Wiedervorlage."""
    ANS["a"], ANS["b"] = answer, (200, b'{"fields":{"x":"gut"}}')
    st = fresh()
    st.publish_process("eins", service("eins", "/a"), "a", "A")
    st.publish_process("zwei", service("zwei", "/b"), "a", "A")
    a, b, n = case(st, "eins"), case(st, "zwei"), case(st)
    st.set_resubmit(st.get(n), "2027-01-05", "dran", "u1", "U")
    return st, a, b


DEEP = b"[" * 30000 + b"]" * 30000
NOW = time.time() + 30 * 86400
print("-- Antworten eines Dienstes")
for label, ans in (("tief verschachtelt", (200, b'{"a":' + DEEP + b"}")), ("eine Liste", (200, b"[]")),
                   ("kein JSON", (200, b"<html>"))):
    st, a, b = two_services(ans)
    did = dict(st.process_tick(NOW))
    sv = st.get(a)["tech"]["process"]["active"]["d"]["service"]
    ok(f"KÖDER {label}: zählt als Fehlversuch, mit Satz und nächster Zeit", sv["tries"] == 1 and sv.get("next")
       and "JSON" in sv["error"], (did, sv))
    ok(f"… der andere Vorgang geht weiter, die Wiedervorlage kommt", did.get(b) == "service ok"
       and "resubmit" in did.values(), did)
st, a, b = two_services((200, b'{"fields":{"x":"A\\ud800B"}}'))
did = dict(st.process_tick(NOW))
ok("KÖDER ein halbes Ersatzzeichen wird zu „?“ und gespeichert", did.get(a) == "service ok"
   and st.get(a)["tech"]["context"]["x"] == "A?B", (did, st.get(a)["tech"]))
st, a, b = two_services((200, b'{"fields":{"x":"\\ud83d\\ude00"}}'))
st.process_tick(NOW)
ok("ein ganzes Emoji bleibt", st.get(a)["tech"]["context"]["x"] == "\U0001f600", st.get(a)["tech"])

st, a, b = two_services((200, b'{"fields":{"x":"gut"}}'))
write = st._write_context
st._write_context = lambda cid, *r: 1 / 0 if cid == st.get(a)["id"] else write(cid, *r)
did = dict(st.process_tick(NOW))
ok("KÖDER ein Fehler beim Eintragen zählt als Fehlversuch, der andere geht weiter",
   did.get(a) == "service retry" and did.get(b) == "service ok", did)
st, a, b = two_services((200, b"{}"))
result = st._service_result
st._service_result = lambda j, *r: 1 / 0 if j["number"] == a else result(j, *r)
did = dict(st.process_tick(NOW))
ok("KÖDER auch wenn nicht einmal der Fehlversuch gespeichert werden kann", "ZeroDivision" in did.get(a, "")
   and did.get(b) == "service ok", did)
st = fresh()
st.publish_process("w", wait("w", "PT1M"), "a", "A")
a, b = case(st, "w"), case(st, "w")
tick = st._tick_case
st._tick_case = lambda r, *x: 1 / 0 if r["number"] == a else tick(r, *x)
did = st.process_tick(time.time() + 120)
ok("KÖDER ein Fehler im Takt eines Vorgangs: der nächste geht weiter", any(n == a and "failed" in w for n, w in did)
   and any(n == b and "failed" not in w for n, w in did), did)

print("-- Dauer")
for dur in ("P11Y", "P3000000D", "P99999999999999D", "P" + "9" * 5000 + "D"):
    try:
        fresh().publish_process("w", wait("w", dur), "a", "A")
        ok(f"KÖDER {dur[:20]} wird beim Veröffentlichen abgelehnt", False, "angenommen")
    except store.Refused as e:
        ok(f"KÖDER {dur[:20]} wird beim Veröffentlichen abgelehnt", "zehn Jahre" in str(e), e)
ok("zehn Jahre gehen", fresh().publish_process("w", wait("w", "P10Y"), "a", "A"))
ok("ein älteres Modell mit mehr zählt als zehn Jahre", prozess.seconds("P99999999999999D") == prozess.DURATION_MAX
   == prozess.seconds("P" + "9" * 5000 + "D") and prozess.seconds("P" + "0" * 30 + "2D") == 172800)
st = fresh()
good, prozess.good_duration = prozess.good_duration, lambda iso: True
st.publish_process("w", wait("w", "P99999999999999D"), "a", "A")
prozess.good_duration = good
a = case(st, "w")
ok("… und wird nicht sofort fällig", st.process_tick() == []
   and st.get(a)["tech"]["process"]["active"]["w"]["until"][:2] == "20", st.get(a)["tech"])
for nxt, every, now in ((100, 60, 100), (100, 60, 159.9), (100, 60, 160), (100, 60, 99), (0, 3600, 1e9)):
    want = nxt
    while want <= now:
        want += every
    ok(f"der nächste Lauf nach {now}", store._next_run(nxt, every, now) == want, store._next_run(nxt, every, now))

print("-- Ausgang an Partner")


def outbox(answer):
    st = fresh()
    ANS["a"], ANS["b"] = answer, (200, b'{"ok":true}')
    with st.lock, st.db:
        for table, rows in (("partners", [{"id": p, "name": p, "url": f"{U}/{p}", "out_key": "k", "active": 1}
                                          for p in "ab"]),
                            ("outbox", [{"handover_id": "h" + p, "partner_id": p, "doc": "{}", "tries": 0, "next_try": 0,
                                         "attempts": 0, "case_id": "c"} for p in "ab"])):
            cols = [r[1] for r in st.db.execute(f"PRAGMA table_info({table})") if r[1] != "seq"]
            for row in rows:
                st.db.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                              [row.get(c, "") for c in cols])
    return st


def acked(st):
    return [r[0] for r in st.db.execute("SELECT partner_id FROM outbox WHERE acked<>'' ORDER BY seq")]


for label, ans in (("Liste", (200, b"[]")), ("tief verschachtelt", (200, DEEP)), ("500 mit Liste", (500, b"[]")),
                   ("500 mit halbem Ersatzzeichen", (500, b'{"error":"\\ud800"}'))):
    st = outbox(ans)
    app.flush_outbox(st)
    ok(f"KÖDER {label}: der andere Partner bekommt seine Übergabe, diese wartet",
       acked(st) == ["b"] and not st.outbox_due(), (acked(st), [dict(r) for r in st.db.execute("SELECT * FROM outbox")]))
st = outbox((200, b'{"ok":true}'))
app.flush_outbox(st)
ok("beide gut: beide quittiert", acked(st) == ["a", "b"], acked(st))
st = outbox((200, b'{"ok":true}'))
send, app.send_doc = app.send_doc, lambda url, *a: 1 / 0 if url.endswith("/a") else send(url, *a)
app.flush_outbox(st)
app.send_doc = send
ok("KÖDER ein unerwarteter Fehler bei einem Partner hält den anderen nicht an", acked(st) == ["b"], acked(st))

print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
