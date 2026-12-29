"""Vorgänge 0.43.0: Anlagen (RFC-0102 Stufe 4) gegen einen echten Server im Test.

    python3 apps/vorgaenge/test_anlagen.py
"""
import hashlib
import json
import os
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import ThreadingHTTPServer
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = tempfile.mkdtemp(prefix="anlagen-test-")
os.environ["VORGAENGE_DATA_DIR"] = DATA
import anlagen  # noqa: E402
import app  # noqa: E402
import store  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}" + ("" if cond else f"\n      {str(detail)[:500]}"))


class NoGrants:
    url = "http://fake"

    def grants(self, uid):
        return []


app.STORE = store.Store(os.path.join(DATA, "t.db"))
app.AUTHZ = NoGrants()
app.Handler.log_message = lambda *a: None
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
HOST = f"127.0.0.1:{srv.server_port}"
ORIGIN = {"Origin": f"http://{HOST}"}
SOURCE = {"X-OAAP-Source-Instance": "chat-1", "X-OAAP-Source-App": "chat", "X-OAAP-Source-Version": "0.43.0",
          "X-OAAP-Source-Tenant": "t"}


def user(uid, roles="user"):
    return {"X-OAAP-User-Id": uid, "X-OAAP-User": uid, "X-OAAP-Roles": roles, "X-OAAP-Display-Name": uid}


def call(method, path, headers, body=None):
    if isinstance(body, dict):
        headers, body = {**headers, "Content-Type": "application/json"}, json.dumps(body).encode()
    req = urllib.request.Request(f"http://{HOST}{path}", data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(w=2, extra=b""):
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, 1, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(b"\0" + b"\x10\x20\x30" * w)) + chunk(b"IEND", b""))


sha = lambda b: hashlib.sha256(b).hexdigest()
ANNA, BERT, CHEF = user("anna"), user("bert"), user("chef", "user,admin")
PIC, PIC2, TEXT = png(), png(3), "Türen;3\nMontage;6".encode()
ann = lambda b, name, typ: {"name": name, "type": typ, "size": len(b), "sha256": sha(b)}


def report(files=None, uid=ANNA):
    doc = {"kind": "question", "title": "Nicht zufrieden", "body": "Frage"}
    if files is not None:
        doc["attachments"] = files
    st, r, _ = call("POST", "/platform/feedback", {**SOURCE, **uid, **ORIGIN}, doc)
    return st, json.loads(r)


def bring(token, body, uid=ANNA, extra=ORIGIN):
    st, r, _ = call("POST", "/platform/feedback/attachments/" + token, {**SOURCE, **uid, **extra}, body)
    return st, r.decode()


def add(number, name, body, uid=ANNA, intern=False, extra=ORIGIN):
    st, r, _ = call("POST", f"/v/{number}/anlage", {**uid, **extra, "X-Anlage-Name": quote(name),
                                                 **({"X-Anlage-Intern": "1"} if intern else {})}, body)
    return st, r.decode()


def files(number):
    c = app.STORE.get(number)
    return [c["attachments"][e["seq"]] for e in c["entries"] if e["seq"] in c["attachments"]]


# --- aus einer App: ankündigen, bringen
st, r, _ = call("GET", "/platform/feedback/session", {**SOURCE, **ANNA})
ok("die App sagt der Seite, dass sie Anlagen nimmt", json.loads(r).get("attachments") is True, r)
st, r = report()
ok("ohne Anlagen bleibt die Antwort, wie sie war", st == 201 and "attachments" not in r, r)
st, r = report([ann(PIC, "bild.png", "image/png"), ann(TEXT, "angebot.pdf (Text)", "text/plain"),
                ann(PIC2, "kommt nie.png", "image/png")])
N, T = r["number"], {a["sha256"]: a["token"] for a in r.get("attachments", [])}
ok("Schritt 1: je Anlage ein Schlüssel", st == 201 and set(T) == {sha(PIC), sha(TEXT), sha(PIC2)}, r)
raw = b"".join(open(os.path.join(DATA, n), "rb").read() for n in os.listdir(DATA) if n.startswith("t.db"))
ok("in der Ablage steht nur die Prüfsumme des Schlüssels", T[sha(PIC)].encode() not in raw)
st, r = bring(T[sha(PIC)], PIC, BERT)
ok("KÖDER 5: Bert mit Annas Schlüssel: 403", st == 403, (st, r))
st, r = bring(T[sha(PIC)], PIC2)
ok("KÖDER 4: andere Bytes als angekündigt: abgelehnt, nichts liegt da", st == 400 and files(N)[0]["state"] == "announced", (st, r))
ok("ohne Origin oder ohne Gateway kommt nichts an", bring(T[sha(PIC)], PIC, extra={})[0] == 403
   and call("POST", "/platform/feedback/attachments/" + T[sha(PIC)], {**ANNA, **ORIGIN}, PIC)[0] == 404)
st, r = bring(T[sha(PIC)], PIC)
st2, r2 = bring(T[sha(PIC)], PIC)
ok("Schritt 2: angekommen; KÖDER 5: ein zweites Mal 410", st == 200 and st2 == 410, (st, r, st2, r2))
ok("der Text kommt an", bring(T[sha(TEXT)], TEXT)[0] == 200)
f = files(N)
ok("das Bild liegt mit derselben Prüfsumme da", f[0]["state"] == "here" and app.STORE.files.bytes_of(f[0]) == PIC, f)
ok("unbekannter Schlüssel: 404", bring("x" * 43, PIC)[0] == 404)
page = lambda uid, n=N: call("GET", f"/v/{n}", uid)[1].decode()
ok("noch in der Frist: „wird übertragen“", "wird übertragen" in page(ANNA))
row = app.STORE.files.ticket(T[sha(PIC2)])
app.STORE.db.execute("UPDATE attachments SET until=? WHERE id=?", (time.time() - 1, row["id"]))
app.STORE.db.commit()
ok("nach 15 Minuten: 410, und der Vorgang sagt es", bring(T[sha(PIC2)], PIC2)[0] == 410
   and "angekündigt, nicht angekommen" in page(ANNA))
for name, bad in (("kein Array", {}), ("elf", [ann(png(i + 1), "x", "image/png") for i in range(11)]),
                  ("fremder Typ", [ann(PIC, "x", "text/html")]), ("zu groß", [dict(ann(PIC, "x", "image/png"), size=10 ** 8)]),
                  ("Größe true", [dict(ann(PIC, "x", "image/png"), size=True)]), ("Prüfsumme", [dict(ann(PIC, "x", "image/png"), sha256="../x")]),
                  ("doppelt", [ann(PIC, "x", "image/png")] * 2)):
    before = app.STORE.db.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    st, r = report(bad)
    ok(f"Ankündigung unbrauchbar ({name}): 400, kein Vorgang", st == 400
       and app.STORE.db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == before, (st, r))

# --- von der Seite des Vorgangs
st, r = add(N, "Köder <b>.html", b"<script>alert(1)</script>")
aid = files(N)[-1]["id"]
st2, got, h = call("GET", f"/v/{N}/anlage/{aid}", ANNA)
ok("KÖDER 2: HTML ist Text, wird heruntergeladen und heißt .txt", st == 201 and h["Content-Type"].startswith("text/plain")
   and h["Content-Disposition"].startswith("attachment") and h["Content-Disposition"].endswith(".html.txt")
   and "sandbox" in h["Content-Security-Policy"] and h["X-Content-Type-Options"] == "nosniff", (st, r, h))
ok("KÖDER 2: Name und Inhalt stehen nur als Text in der Seite", "<script>alert(1)" not in page(ANNA) and "Köder <b>" not in page(ANNA)
   and "&lt;script&gt;alert(1)" in page(ANNA))
st, got, h = call("GET", f"/v/{N}/anlage/{f[0]['id']}", ANNA)
ok("ein Bild zeigt der Browser, mit laden=1 lädt er es", got == PIC and h["Content-Disposition"].startswith("inline")
   and call("GET", f"/v/{N}/anlage/{f[0]['id']}?laden=1", ANNA)[2]["Content-Disposition"].startswith("attachment"), h)
for name, body, word in (("bild.png", b"\x89PNG\r\n\x1a\n<html><script>", "beschädigt"), ("a.pdf", b"%PDF-1.7 abgeschnitten", "unvollständig"),
                         ("a.docx", b"PK\x03\x04\0\0", "geht hier nicht"), ("leer.txt", b"  ", "leer")):
    st, r = add(N, name, body)
    ok(f"KÖDER 1: {name}: 400 mit einem Satz", st == 400 and word in r, (st, r))
st, r = add(N, "ort.png", png(extra=chunk(b"tEXt", b"GPS\x0054.7")))
ok("KÖDER 10: Beiwerk eines Bildes fällt weg", st == 201 and app.STORE.files.bytes_of(files(N)[-1]) == PIC, (st, r))
st, r = add(N, "plan.pdf", b"%PDF-1.4\nx\n%%EOF\n")
ok("eine PDF bleibt, wie sie ist, und geht nur zum Herunterladen", st == 201 and call("GET", f"/v/{N}/anlage/{files(N)[-1]['id']}", ANNA)[2]
   ["Content-Disposition"].startswith("attachment"), (st, r))
st, r = add(N, "zu gross.png", b"x" * (anlagen.MAX_BYTES + 1)) if False else call(
    "POST", f"/v/{N}/anlage", {**ANNA, **ORIGIN, "Content-Length": str(anlagen.MAX_BYTES + 1)}, b"")[:2]
ok("KÖDER 8: über der Grenze: 413, ohne den Rumpf zu lesen", st == 413, (st, r))
ok("KÖDER 3: Bert sieht den Vorgang nicht: weder lesen noch hinzufügen", call("GET", f"/v/{N}/anlage/{f[0]['id']}", BERT)[0] == 404
   and add(N, "x.txt", b"x", BERT)[0] == 404)
ok("ohne Origin nimmt die Seite nichts an", add(N, "x.txt", b"x", extra={})[0] == 403)
st, r = report(uid=BERT)
NB = r["number"]
ok("KÖDER 3: dieselbe Kennung unter einem anderen Vorgang gibt nichts her", call("GET", f"/v/{NB}/anlage/{f[0]['id']}", BERT)[0] == 404)

# --- intern
ok("die Meldende kann nichts intern hinzufügen", add(N, "x.txt", b"x", intern=True)[0] == 403)
st, r = add(N, "nur-intern.txt", b"geheim", CHEF, intern=True)
iid = files(N)[-1]["id"]
ok("KÖDER: eine interne Anlage sieht die Meldende nicht, der Bereich schon", st == 201 and "nur-intern" not in page(ANNA)
   and call("GET", f"/v/{N}/anlage/{iid}", ANNA)[0] == 404 and "nur-intern" in page(CHEF)
   and call("GET", f"/v/{N}/anlage/{iid}", CHEF)[1] == b"geheim", (st, r))

# --- 0.44.0: aus einer KI-Antwort, Ansicht als Daten (RFC-0102 Stufe 5)
VT = anlagen.VIEW
enc = lambda d: json.dumps(d, sort_keys=True).encode()  # noqa: E731
V1 = enc({"tool": "zeige<b>", "view": "ui://x/y", "result": {"structuredContent": {"rows": [{"Teil": "<script>x()</script>", "Preis": 5}, {"Teil": "Tür"}]}},
          "arguments": {"nr": "Köder-Arg"}})
V2 = enc({"tool": "t", "view": "ui://x/y", "result": {"content": [{"type": "text", "text": "kein JSON"}]}})
FALSCH = enc({"tool": "t", "view": "https://x", "result": {}})
CSVT = "Teil;Preis\nTür;5".encode()
row = lambda n, t, b, **k: dict({"name": n, "type": t, "size": len(b), "sha256": sha(b)}, **k)  # noqa: E731
st, r = report([row("Ansicht zeige.json", VT, V1), row("Ansicht t.json", VT, V2), row("f.json", VT, FALSCH),
                row("Tabelle.csv", "text/csv", CSVT, origin="ai", by="codes@3<i>")])
NV, tok = r["number"], {a["sha256"]: a["token"] for a in r["attachments"]}
got = [bring(tok[sha(b)], b)[0] for b in (V1, V2, CSVT)]
ok("Ansichten und eine KI-Datei kommen an", got == [200] * 3, got)
ok("was keine Ansicht ist, geht nicht als eine durch", bring(tok[sha(FALSCH)], FALSCH)[0] == 400)
pv = call("GET", f"/v/{NV}", ANNA)[1].decode()
ok("KÖDER: Daten der Ansicht erscheinen als Tabelle, nie als HTML", "<th>Teil</th>" in pv and "&lt;script&gt;x()" in pv and "<script>x()" not in pv
   and "zeige&lt;b&gt;" in pv and "Köder-Arg" in pv, pv[-1500:])
ok("ohne Tabelle steht das Ergebnis als JSON da", "kein JSON" in pv)
ok("die Herkunft aus einer KI-Antwort steht dabei, als Angabe der Meldung", "laut Meldung aus einer KI-Antwort (codes@3&lt;i&gt;)" in pv)
fv = {x["name"]: x for x in files(NV)}
ok("eine Ansicht lässt sich nur herunterladen", call("GET", f"/v/{NV}/anlage/{fv['Ansicht zeige.json']['id']}", ANNA)[1] == V1
   and anlagen.download_name("Ansicht zeige.json", VT) == "Ansicht zeige.json")
ok("lange und krumme Listen: gekürzt oder als JSON", anlagen.view_table({"structuredContent": [{"a": i} for i in range(101)]})[2] == 101
   and len(anlagen.view_table({"structuredContent": [{"a": i} for i in range(101)]})[1]) == 100
   and all(anlagen.view_table(x) is None for x in ({}, {"structuredContent": [1]}, {"structuredContent": {"a": [{}], "b": [{}]}}, {"content": "x"},
           {"content": [1]}, {"content": [{"type": "text"}]}, {"structuredContent": [{str(i): 1 for i in range(13)}]})))

# --- Rückfrage, Mengen, Löschfrist
c = app.STORE.get(N)
app.STORE.db.execute("UPDATE cases SET status='waiting_reporter' WHERE id=?", (c["id"],))
app.STORE.db.commit()
add(N, "antwort.txt", b"Hier.")
ok("eine Anlage der Meldenden beantwortet die Rückfrage", app.STORE.get(N)["status"] == "in_progress")
old, anlagen.MAX_COUNT = anlagen.MAX_COUNT, len(files(N))
st, r = add(N, "eine-mehr.txt", b"x")
anlagen.MAX_COUNT = old
old, anlagen.CASE_BYTES = anlagen.CASE_BYTES, 10
st2, r2 = add(N, "eine-mehr.txt", b"x")
anlagen.CASE_BYTES = old
ok("Anzahl und Platz je Vorgang haben eine Grenze", st == 400 and "höchstens" in r and st2 == 400 and "zusammen" in r2, (r, r2))
add(N, "vom-chef.png", PIC, CHEF)
app.STORE.db.execute("UPDATE cases SET status='closed', ended='2020-01-01T00:00:00Z' WHERE id=?", (c["id"],))
app.STORE.db.commit()
done = app.STORE.remove_person_data(12)
f, raw = files(N), app.STORE.get(N)
mine = [x for x in f if x["state"] == "removed"]
left = sorted(os.listdir(os.path.join(DATA, "files", c["id"])))
ok("Löschfrist (D8): Anlagen der Meldenden sind weg, Prüfsumme, Art und Größe bleiben", done == [N] and len(mine) >= 6
   and all(x["name"] == "" and x["actor"] == "" and x["sha256"] and x["size"] for x in mine), f)
ok("die des Bereichs bleiben, auch wenn dieselben Bytes von der Meldenden kamen", left == sorted({sha(PIC), sha(b"geheim")})
   and app.STORE.files.bytes_of(f[-1]) == PIC, left)
ok("kein Name der entfernten Anlagen steht mehr im Vorgang", not any(w in json.dumps(raw, ensure_ascii=False, default=str)
   for w in ("bild.png", "angebot.pdf", "Köder", "ort.png", "antwort.txt")))
ok("die Seite zeigt sie als entfernt", "mit der Löschfrist entfernt" in page(CHEF))
js = open(os.path.join(HERE, "static", "anlage.js"), encoding="utf-8").read()
ok("das Skript der Seite setzt nichts als HTML ein", "innerHTML" not in js and "/static/anlage.js" in page(CHEF)
   and call("GET", "/static/anlage.js", ANNA)[0] == 200)

# --- 0.45.1 (CS 1350): tief verschachtelte Daten blähen die Seite nicht auf
def nested(depth, n):
    return ("[" * depth + ",".join(["1"] * n) + "]" * depth).encode()


st, r = report()
deep = r["number"]
for depth in (900, 19000):
    ok(f"JSON mit {depth} Ebenen kommt als Anlage an", add(deep, f"tief{depth}.json", nested(depth, 30000))[0] == 201)
st, html, _ = call("GET", "/v/" + deep, ANNA)
ok("die Seite bleibt klein", st == 200 and len(html) < 1_000_000, (st, len(html)))
view = lambda inner: b'{"tool": "t", "view": "ui://x/y", "result": {"a": ' + inner + b'}, "arguments": {"b": ' + inner + b'}}'
for depth in (900, 5000):
    page_ = app.Handler.view_card(view(nested(depth, 9000)))
    ok(f"eine Ansicht mit {depth} Ebenen ebenso", len(page_) < 200_000, len(page_))
tab = b'{"tool": "t", "view": "ui://x/y", "result": {"structuredContent": [{"a": ' + nested(5000, 9) + b'}]}}'
ok("und in einer Tabelle", len(app.Handler.view_card(tab)) < 200_000)
ok("flache Daten stehen weiter eingerückt da", anlagen.readable({"a": [1, {"b": 2}]}) == json.dumps({"a": [1, {"b": 2}]}, indent=1)
   and "\n" in anlagen.readable(json.loads(nested(19, 2))) and "\n" not in anlagen.readable(json.loads(nested(40, 2))))
srv.shutdown()
print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
