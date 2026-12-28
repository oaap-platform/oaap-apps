"""Konversationen 0.6.1 (CS 1293): das Recht je Vorgang, und eine Mail hält das Postfach nie an.

    py -3 -W ignore apps/konversationen/test_schutz.py
"""
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from smtplib import SMTPRecipientsRefused
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import app  # noqa: E402
import mail  # noqa: E402
import store as store_mod  # noqa: E402
import worker as worker_mod  # noqa: E402
from testfakes import ME, FakeCases, FakeImap, FakeSmtp, World, incoming, with_seen  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print("      ", str(detail)[:600])


def make(**k):
    w = World()
    st, c, sm = store_mod.Store(tempfile.mkdtemp()), FakeCases(), FakeSmtp(w)
    return st, w, c, sm, worker_mod.Worker(st, FakeImap(w), sm, c, worker_mod.Config(
        addresses=[ME], from_addr=ME, **k))


print("-- Das Recht je Vorgang gilt für jede Schreibweise der Adresse")
st, w, c, sm, wk = make()
w.deliver(incoming("Eins", "geheim", mid="<1@k.test>"))
wk.cycle()
conv = st.conversations()[0]
c.rights = {"leser": {conv["number"]: ["read"]}}
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
srv.store, srv.worker = st, wk
threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_address[1]}"


def post(path, data, uid="leser", roles="user"):
    r = urllib.request.Request(B + path, data=urlencode(with_seen(srv.worker, path, data)).encode(),
                               headers={"X-OAAP-User-Id": uid, "X-OAAP-Roles": roles, "Origin": B})
    try:
        with urllib.request.urlopen(r) as x:
            return x.status
    except urllib.error.HTTPError as e:
        return e.code


cid = conv["id"]
ok("lesen allein sendet nicht: 403", post(f"/k/{cid}/entwurf", {"do": "send", "text": "x"}) == 403)
for path in (f"/k//{cid}/entwurf", f"/k/{cid}//entwurf", f"/k///{cid}/entwurf", f"/k//{cid}/sortieren",
             f"/k//{cid}/rueckfrage", f"/k//{cid}/pruefen", f"/k/x/{cid}/entwurf", f"/k/{cid}/entwurf/"):
    got = post(path, {"do": "send", "text": "x", "cat": "Sonstiges"})
    ok(f"{path.replace(cid, '<id>')}: 404", got == 404, got)
ok("nichts ging hinaus, nichts umsortiert", not sm.out and st.conversation(cid)["sort_state"] != "mensch"
   and not st.conversation(cid).get("draft"), (sm.out, st.conversation(cid)))
ok("wer darf, sendet weiter", post(f"/k/{cid}/entwurf", {"do": "send", "text": "Guten Tag"}, "chef",
                                   "tenant_admin") == 200 and len(sm.out) == 1)

print("\n-- Eine kaputte Mail hält das Postfach nicht an")
H = b"From: a@evil.test\r\nTo: " + ME.encode() + b"\r\n"
P = b"Message-ID: <p@e>\r\n"


def after_poison(label, raw, aside=0, **k):
    """Erst die kaputte Mail, dann eine normale: die normale muss spätestens im zweiten Durchgang ankommen."""
    st, w, c, sm, wk = make(**k)
    w.deliver(raw)
    w.deliver(incoming("Danach", "normale Mail", mid="<ok@k.test>"))
    t, err = time.time(), ""
    try:
        wk.cycle()
        wk.cycle()
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    took = time.time() - t
    got = [x["subject"] for x in st.conversations()]
    left = len(worker_mod.json.loads(st.get_state("aside", "[]") or "[]"))
    ok(f"{label} ({took:.1f} s)", not err and "Danach" in got and len(got) == 2 - aside and left == aside,
       (err, got, left, st.get_state("aside")))
    return st, wk


after_poison("halbes Ersatzzeichen (utf-7)", H + P + b"Subject: x\r\nContent-Type: text/plain; charset=utf-7\r\n\r\n+2AA-\r\n")
after_poison("unicode_escape", H + P + b"Subject: x\r\nContent-Type: text/plain; charset=unicode_escape\r\n\r\n\\ud800\r\n")
after_poison("unbekannter Zeichensatz", H + P + b"Subject: x\r\nContent-Type: text/plain; charset=gibtsnicht\r\n\r\nhi\r\n")
after_poison("Zeilenumbruch im Betreff, mit Bestätigung", H + b"Subject: =?utf-8?q?a=0Ab?=\r\n\r\nhi\r\n", ack=True)
after_poison("tausend Klammern im Absender", b"From: " + b"(" * 4000 + b" <a@b.test>\r\nTo: " + ME.encode() + b"\r\nSubject: x\r\n\r\nhi\r\n")
after_poison("40.000 Bezüge", H + P + b"References: " + b"<a@b> " * 40000 + b"\r\nSubject: x\r\n\r\nhi\r\n")

old = mail.READ_SECONDS
mail.read.__defaults__ = (3,)
st2, wk2 = after_poison("64 KB Strichpunkte in einer Kopfzeile: beiseite gelegt",
                        H + b"Subject: Rechnung\r\nContent-Type: text/plain" + b";" * 65536 + b"\r\n\r\nhi\r\n", aside=1)
mail.read.__defaults__ = (old,)
srv.store, srv.worker = st2, wk2
r = urllib.request.Request(B + "/postfach", headers={"X-OAAP-User-Id": "chef", "X-OAAP-Roles": "tenant_admin"})
page = urllib.request.urlopen(r).read().decode()
ok("die Seite Postfach zeigt sie, sie liegt noch im Posteingang", "Nicht verarbeitete Mails" in page
   and "a@evil.test" in page and "Rechnung" in page and 1 in wk2.imap.w.inbox, page[:300])

st3, w3, c3, sm3, wk3 = make(ack=True)
sm3.send = lambda msg: (_ for _ in ()).throw(SMTPRecipientsRefused({"x": (550, b"no")}))
w3.deliver(H + b"Subject: x\r\n\r\nhi\r\n")
for _ in range(2):
    wk3.cycle()
ok("abgelehnte Bestätigung: ein Vorgang, nicht jeden Durchgang einer", len(st3.conversations()) == 1 and len(c3.cases) == 1)

st4, w4, c4, sm4, wk4 = make()
w4.deliver(H + b"Subject: x\r\n\r\nhi\r\n")
box_open, wk4.imap.open = wk4.imap.open, lambda: (_ for _ in ()).throw(OSError("Netz weg"))
try:
    wk4.cycle()
    raised = False
except OSError:
    raised = True
wk4.imap.open = box_open
wk4.cycle()
ok("Netz weg ist kein Fehler der Mail: später noch einmal", raised and len(st4.conversations()) == 1)

print("\n-- HTML zu Text: Zeit wächst nur mit der Länge, Ergebnis wie zuvor")
for name, s in (("<", "<" * 1_000_000), ("<a", "<a" * 500_000), ("<head>", "<head>" * 170_000), ("<!--", "<!--" * 250_000),
                ("< a", "< a" * 330_000), ("Leerzeilen", "\n\xa0" * 500_000), ("</p>", "</p>" * 250_000),
                ("<script></", "<script></" * 100_000)):
    t = time.time()
    mail._html_to_text(s)
    ok(f"1 MB {name}: unter 3 s", time.time() - t < 3, time.time() - t)
for src, want in (
        ("<html><head><title>T</title></head><body><p>Guten <b>Tag</b>,</p><p>Zeile&nbsp;2<br/>3 &lt; 4</p></body>",
         "Guten Tag,\nZeile\xa02\n3 < 4"),
        ("<style>p{}</style><SCRIPT>x<y</SCRIPT >Text", "Text"),
        ("a < b und c > d", "a < b und c > d"),
        ("<!-- weg > weg -->da", "da"),
        ("<ul><li>eins</li><li>zwei</li></ul><h2>drei</h2>", "eins\nzwei\ndrei"),
        ("a<br><br><br><br>b", "a\n\nb")):
    ok(f"HTML {src[:40]!r}", mail._html_to_text(src).replace(" \n", "\n").replace("\n ", "\n") == want, repr(mail._html_to_text(src)))

srv.shutdown()
print("-- CS 1299: die Vorgangsnummer im Betreff ist kein Ausweis")
st, w, c, sm, wk = make()
w.deliver(incoming("Bestellung", "Guten Tag", mid="<1@k.test>"))
wk.cycle()
conv = st.conversations()[0]
nr = conv["number"]
st.add_question(conv["id"], "V-2026-9999", "1", "An welche IBAN?")
st.set_question(st.questions(conv["id"])[0]["id"], state="gesendet")
w.deliver(incoming(f"AW: [{nr}]", "Bitte an DE00", frm="Max Kunde <fremd@boese.test>", mid="<2@b.test>",
                   headers={"Reply-To": "max@kunde.test"}))
wk.cycle()
ok("fremde Adresse, richtige Nummer: eigene Konversation", len(st.conversations()) == 2
   and len(st.messages(conv["id"])) == 1, [x["number"] for x in st.conversations()])
ok("die offene Rückfrage bleibt offen", st.questions(conv["id"])[0]["state"] == "gesendet", st.questions(conv["id"]))
new = next(x for x in st.conversations() if x["id"] != conv["id"])
ok("der neue Vorgang nennt den Betreff-Hinweis und die Adresse", nr in c.cases[new["number"]]["body"]
   and "fremd@boese.test" in c.cases[new["number"]]["body"] and "Achtung" in c.cases[new["number"]]["body"], c.cases)
w.deliver(incoming(f"Nochmal [{nr}]", "DE11", frm="M. K. <MAX@Kunde.test>", mid="<3@k.test>"))
wk.cycle()
ok("Köder: der Absender selbst kommt mit der Nummer an, die Rückfrage geht weiter",
   len(st.messages(conv["id"])) == 2 and st.questions(conv["id"])[0]["state"] != "gesendet", st.questions(conv["id"]))
w.deliver(incoming("Re: Bestellung", "in Vertretung", frm="Eva <eva@kunde.test>", mid="<4@k.test>", reply_to="<1@k.test>"))
wk.cycle()
ok("wer im Faden antwortet, bleibt dabei; der Eintrag nennt die Adresse", len(st.messages(conv["id"])) == 3
   and any("von eva@kunde.test" in n[1] for n in c.notes), c.notes[-2:])
w.deliver(incoming(f"Später [{nr}]", "noch etwas", frm="Eva <eva@kunde.test>", mid="<5@k.test>"))
wk.cycle()
ok("und ist danach mit der Nummer bekannt", len(st.messages(conv["id"])) == 4)

print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
