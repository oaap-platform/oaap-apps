"""Konversationen 0.5 (RFC-0153 Stufe 4): Zwischenstand, Antwortarten, Nachprüfung, Übersicht, Löschen.

    py -3 -W ignore apps/konversationen/test_stufe4.py
"""
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import app  # noqa: E402
import mailbox  # noqa: E402
import store as store_mod  # noqa: E402
import watch  # noqa: E402
import worker as worker_mod  # noqa: E402
from testfakes import ME, FakeCases, FakeImap, FakeSmtp, World, incoming, with_seen  # noqa: E402

fails = 0


def ok(label, cond, detail=""):
    global fails
    fails += not cond
    print(f"{'PASS' if cond else 'FAIL'}  {label}")
    if not cond:
        print(f"      {str(detail)[:600]}")


CATS = json.dumps([{"name": "Bestellung", "queue": "vertrieb", "description": "kaufen"},
                   {"name": "Newsletter", "queue": "", "description": "Werbung", "answer": False}])
RULES = json.dumps([{"automatic": True, "category": "Newsletter"}, {"from_domain": "kunde.test", "category": "Bestellung"}])
DAY = 86400


def setup(**cfg):
    st = store_mod.Store(tempfile.mkdtemp())
    w, cases = World(), FakeCases()
    cases.queues |= {"vertrieb"}
    smtp = FakeSmtp(w)
    conf = worker_mod.Config(addresses=[ME], from_addr=ME, from_name="Betrieb", categories=CATS, rules=RULES, **cfg)
    return st, w, smtp, cases, worker_mod.Worker(st, FakeImap(w), smtp, cases, conf)


def run(wk):
    wk.cycle()
    wk.follow()


def order(w, subject="Bestellung", mid="<a@kunde.test>", **kw):
    w.deliver(incoming(subject, "20 Stück bitte", mid=mid, **kw))


def kid(st, cid):
    return st.children(cid)[0]["number"]


def age(st, cid, days):
    """Als wären alle Mails `days` Tage älter."""
    with st.lock, st.db:
        st.db.execute("UPDATE messages SET at=at-? WHERE conv_id=?", (days * DAY, cid))


# ------------------------------------------------------------------ Zusage: reine Funktionen
def ts(*a):
    return datetime(*a).timestamp()


ok("3 Werktage ab Mittwoch = Montag", watch.deadline(ts(2026, 12, 16, 9), 3) == ts(2026, 12, 21, 9))
ok("ab Samstag zählt Montag als erster", watch.deadline(ts(2026, 12, 19, 9), 1) == ts(2026, 12, 21, 9))
M = lambda d, at, kind="mail", auto="": {"direction": d, "at": at, "kind": kind, "automatic": auto}  # noqa: E731
ok("Zusage läuft ab der ersten unbeantworteten Mail", watch.owed_since([M("in", 1), M("out", 2, "ack"), M("in", 3)]) == 1)
ok("Antwort und Rückfrage beenden sie, die nächste Mail startet neu",
   watch.owed_since([M("in", 1), M("out", 2, "answer")]) is None
   and watch.owed_since([M("in", 1), M("out", 2, "question"), M("in", 3)]) == 3)
ok("ein Zwischenstand verlängert, eine automatische Mail startet nichts",
   watch.owed_since([M("in", 1), M("out", 5, "interim")]) == 5 and watch.owed_since([M("in", 1, auto="x")]) is None)

# ------------------------------------------------------------------ Zwischenstand
st, w, smtp, cases, wk = setup()
order(w)
run(wk)
cid = st.conversations()[0]["id"]
wk.follow()
ok("innerhalb der Zusage: nichts", st.draft(cid) is None)
age(st, cid, 7)
wk.follow()
d = st.draft(cid)
ok("Zusage überschritten → Entwurf Zwischenstand, nichts gesendet", d and d["kind"] == "zwischenstand"
   and "in Bearbeitung" in d["text"] and smtp.out == [], d)
wk.send_draft(cid, "Jörg")
ok("gesendet als Zwischenstand, mit Eintrag, Vorgang bleibt offen", st.messages(cid)[-1]["kind"] == "interim"
   and any("**Zwischenstand an den Absender** gesendet von Jörg" in t for _, t, _ in cases.notes)
   and cases.cases[st.conversation(cid)["number"]]["status"] != "closed")
wk.follow()
ok("höchstens einer je Frist", st.draft(cid) is None)
age(st, cid, 7)
wk.follow()
ok("nach der nächsten Frist wieder einer", st.draft(cid)["kind"] == "zwischenstand")
cases.finish(kid(st, cid), "Lieferung am 14.01.")
wk.follow()
ok("das Ergebnis löst den Zwischenstand ab", st.draft(cid)["kind"] == "antwort" and "14.01." in st.draft(cid)["text"])

st, w, smtp, cases, wk = setup()
order(w)
run(wk)
cid = st.conversations()[0]["id"]
cases.ask(kid(st, cid), "Welche Farbe?")
wk.follow()
wk.send_draft(cid, "Jörg", {st.questions(cid)[0]["id"]})
age(st, cid, 30)
wk.follow()
ok("wartet der Absender nicht auf uns, kein Zwischenstand", st.draft(cid) is None)
st, w, smtp, cases, wk = setup(promise_days=0)
order(w)
run(wk)
cid = st.conversations()[0]["id"]
age(st, cid, 90)
wk.follow()
ok("Zusage 0: nie", st.draft(cid) is None)
st, w, smtp, cases, wk = setup()
order(w)
run(wk)
cid = st.conversations()[0]["id"]
st.save_draft(cid, "Mein Text", "Jörg")
age(st, cid, 30)
wk.follow()
ok("ein Entwurf eines Menschen bleibt", st.draft(cid)["text"] == "Mein Text")

# ------------------------------------------------------------------ automatisch
st, w, smtp, cases, wk = setup()
order(w)
run(wk)
cid = st.conversations()[0]["id"]
cases.finish(kid(st, cid), "Lieferung am 14.01.")
wk.follow()
ok("Vorgabe: ein Mensch sendet", smtp.out == [] and st.draft(cid) is not None)
ok("ein unbekannter Wert heißt: ein Mensch sendet", not worker_mod.Config(addresses=[], from_addr="", answer="auto").auto)

st, w, smtp, cases, wk = setup(answer="automatisch", review=0)
order(w)
run(wk)
cid = st.conversations()[0]["id"]
num = st.conversation(cid)["number"]
cases.finish(kid(st, cid), "Lieferung am 14.01.")
wk.follow()
m = st.messages(cid)[-1]
ok("automatisch gesendet, als automatisch gekennzeichnet, Vorgang zu", len(smtp.out) == 1
   and smtp.out[0]["Auto-Submitted"] == "auto-replied" and "Lieferung am 14.01." in smtp.out[0].get_content()
   and cases.cases[num]["status"] == "closed" and st.draft(cid) is None, st.conversation(cid))
ok("im Vorgang steht: automatisch", any("**Antwort an den Absender** automatisch gesendet" in t for _, t, _ in cases.notes))
ok("die ersten prüft immer ein Mensch, auch bei 0 %", m["auto"] == 1 and m["review"] == "offen", m)
for _ in range(3):
    wk.follow()
ok("nur einmal gesendet", len(smtp.out) == 1)
w.deliver(incoming("Re: Bestellung", "Danke!", reply_to=smtp.out[0]["Message-ID"]))
run(wk)
ok("eine Antwort darauf löst keine weitere Mail aus", len(smtp.out) == 1)

order(w, "Zweite", "<b@kunde.test>")
run(wk)
c2 = next(c["id"] for c in st.conversations() if c["subject"] == "Zweite")
cases.ask(kid(st, c2), "Welche Farbe?")
wk.follow()
ok("Rückfrage automatisch gesendet", len(smtp.out) == 2 and st.questions(c2)[0]["state"] == "gesendet")
w.deliver(incoming("Re: Zweite", "Blau", reply_to=smtp.out[1]["Message-ID"]))
run(wk)
cases.finish(kid(st, c2), "Blau, am 15.01.")
wk.follow()
ok("höchstens eine je Vorgang und Tag: die Antwort wartet auf einen Menschen", len(smtp.out) == 2
   and st.draft(c2)["kind"] == "antwort" and "heute ging" in st.conversation(c2)["draft_hint"], st.conversation(c2)["draft_hint"])

try:
    wk.judge(m["id"], False, " ", "Jörg")
    ok("Beanstandung ohne Text abgelehnt", False)
except ValueError:
    ok("Beanstandung ohne Text abgelehnt", True)
wk.judge(m["id"], False, "Falscher Termin", "Jörg")
ok("Beanstandung: Eintrag im Vorgang, Automatik angehalten", "Falscher Termin" in st.get_state("auto_paused")
   and any("beanstandet" in t and "Falscher Termin" in t for n, t, _ in cases.notes if n == num))
order(w, "Dritte", "<c@kunde.test>")
run(wk)
c3 = next(c["id"] for c in st.conversations() if c["subject"] == "Dritte")
cases.finish(kid(st, c3), "Ja.")
wk.follow()
ok("angehalten: es bleibt ein Entwurf", len(smtp.out) == 2 and "angehalten" in st.conversation(c3)["draft_hint"])

st, w, smtp, cases, wk = setup(answer="automatisch")
order(w, frm=f"Wir <{ME}>")
order(w, "Intern", "<d@kunde.test>")
order(w, "Kaputt", "<e@kunde.test>")
run(wk)
ids = {c["subject"]: c["id"] for c in st.conversations()}
wk.resort(ids["Bestellung"], ["Bestellung"], "Jörg")
wk.follow()
cases.finish(kid(st, ids["Bestellung"]), "Ja.")
cases.finish(kid(st, ids["Intern"]), "Siehe V-2026-9999.")
wk.follow()
ok("an die eigene Adresse nie automatisch", smtp.out == [] and "eigene Adresse" in st.conversation(ids["Bestellung"])["draft_hint"])
ok("mit einem Hinweis nie automatisch", "Interne Vorgangsnummer" in st.conversation(ids["Intern"])["draft_hint"]
   and "Nicht automatisch" in st.conversation(ids["Intern"])["draft_hint"])


def broken(msg):
    raise OSError("weg")


good, smtp.send = smtp.send, broken
cases.finish(kid(st, ids["Kaputt"]), "Ja.")
wk.follow()
smtp.send = good
wk.follow()
ok("Senden schlug fehl: Entwurf bleibt, kein zweiter Versuch", smtp.out == [] and st.draft(ids["Kaputt"])
   and "schlug fehl" in st.conversation(ids["Kaputt"])["draft_hint"])
age(st, ids["Intern"], 0)
picked = []
with st.lock, st.db:
    for i in range(10):
        st.db.execute("INSERT INTO messages (conv_id, direction, auto, at, kind) VALUES ('x','out',1,0,'answer')")
wk.cfg.review = 0
ok("nach den ersten zehn gilt der Anteil", wk.draw() is False)
wk.cfg.review = 100
ok("100 heißt alle", wk.draw() is True)

# ------------------------------------------------------------------ Löschen nach einer Sicherung
def backup_at(st, t):
    with open(os.path.join(st.dir, ".oaap-backup.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": "0.1", "covered_until": datetime.fromtimestamp(t, timezone.utc).isoformat()}, f)


st, w, smtp, cases, wk = setup()
order(w, "Vorher", "<v@kunde.test>")
run(wk)
wk.cfg.after = "delete"
order(w, "Eins", "<1@kunde.test>")
order(w, "Zwei", "<2@kunde.test>")
order(w, "Drei", "<3@kunde.test>")
order(w, "Fremd", "<4@kunde.test>", to="andere@betrieb.test")
run(wk)
ok("ohne Sicherung bleibt alles im Archiv", len(w.archive) == 4)
backup_at(st, time.time() - 3600)
run(wk)
ok("eine ältere Sicherung löscht nichts", len(w.archive) == 4)
backup_at(st, time.time() + 3600)
run(wk)
ok("eine Zeit in der Zukunft gilt nicht", len(w.archive) == 4)
with open(os.path.join(st.dir, ".oaap-backup.json"), "w") as f:
    f.write('{"covered_until": "kaputt"}')
run(wk)
ok("eine unlesbare Angabe auch nicht", len(w.archive) == 4)
ms = {st.conversation(m["conv_id"])["subject"]: m for m in st.select_messages("direction='in'")}
os.remove(os.path.join(st.dir, "raw", ms["Eins"]["sha256"] + ".eml"))
uid3 = next(u for u, r in w.archive.items() if b"<3@kunde.test>" in r)
w.archive[uid3] += b"\r\nanders"
backup_at(st, time.time())
time.sleep(0.01)
run(wk)
left = b"".join(w.archive.values())
ok("gesichert → gelöscht, nur die eine", b"<2@kunde.test>" not in left and len(w.archive) == 3)
ok("fehlt die Rohmail hier, bleibt die Mail dort", b"<1@kunde.test>" in left)
ok("eine andere Fassung bleibt", b"<3@kunde.test>" in left)
ok("vor dem Einschalten Abgeholtes bleibt", b"<v@kunde.test>" in left)
ok("nicht an uns gerichtete bleiben im Posteingang", any(b"<4@kunde.test>" in r for r in w.inbox.values()))
state = {k: m["server"] for k, m in ((st.conversation(m["conv_id"])["subject"], m) for m in st.select_messages("direction='in'"))}
ok("der Stand steht an der Mail", state == {"Vorher": "", "Eins": "bleibt", "Zwei": "geloescht", "Drei": "bleibt"}, state)
ok("die gelöschte Mail liegt weiter in der App", st.raw_ok(ms["Zwei"]["sha256"]))


class FakeServer:
    """imaplib, so weit `delete_archived` es braucht."""

    def __init__(self, mails):
        self.mails, self.log, self.flagged = mails, [], set()

    def select(self, name):
        self.log.append(("select", name))
        return "OK", [b"1"]

    def uid(self, cmd, *a):
        self.log.append((cmd, *a))
        if cmd == "SEARCH":
            return "OK", [" ".join(self.mails).encode()]
        if cmd == "FETCH":
            return "OK", [(b"x", self.mails[a[0]]), b")"]
        if cmd == "STORE":
            self.flagged.add(a[0])
        if cmd == "EXPUNGE":
            assert a[0] in self.flagged
            del self.mails[a[0]]
        return "OK", [None]

    def getquotaroot(self, box):
        return "OK", [[b'INBOX "ROOT"'], [b'"ROOT" (STORAGE 512 131072 MESSAGE 4 5000)']]


conn = mailbox.Conn(mailbox.Imap("h", 993, "u", "p"))
conn.caps, conn.folders = {"UIDPLUS", "QUOTA"}, {"\\Archive": '"Archive"'}
conn.m = FakeServer({"7": b"andere", "9": b"meine"})
sha = hashlib.sha256(b"meine").hexdigest()
ok("IMAP: von zwei Treffern nur die gleiche Mail, einzeln per UID", conn.delete_archived("<m@x>", sha) == "geloescht"
   and list(conn.m.mails) == ["7"], conn.m.log)
ok("IMAP: keine gleiche → nichts gelöscht", conn.delete_archived("<m@x>", sha) == "im Archiv liegt eine andere Fassung"
   and list(conn.m.mails) == ["7"])
ok("IMAP: unbrauchbare Message-ID → nicht gesucht", all(conn.delete_archived(i, sha).startswith("keine")
   for i in ("", '<a"b@x>', "<a b>", "<a\r\nX>", "a@x")))
ok("Füllstand gelesen", conn.quota() == (512, 131072))
conn.caps = set()
ok("ohne UIDPLUS nie löschen", "UIDPLUS" in conn.delete_archived("<m@x>", sha) and conn.quota() is None)

# ------------------------------------------------------------------ Seiten
st, w, smtp, cases, wk = setup(answer="automatisch", after="delete")
order(w, "Bereich", "<p1@kunde.test>")
order(w, "Fertig", "<p2@kunde.test>")
w.deliver(incoming("Angebote", "20 %", headers={"List-Id": "<x.y>"}, mid="<p3@kunde.test>"))
w.quota = (120000, 131072)
run(wk)
ids = {c["subject"]: c["id"] for c in st.conversations()}
cases.finish(kid(st, ids["Fertig"]), "Ja <b>.")
wk.follow()
age(st, ids["Bereich"], 10)
srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
srv.store, srv.worker = st, wk
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
H = {"X-OAAP-User-Id": "1", "X-OAAP-Roles": "tenant_admin,user", "X-OAAP-Display-Name": "J%C3%B6rg"}


def call(path, data=None, headers=None):
    req = urllib.request.Request(BASE + path, data=urlencode(with_seen(srv.worker, path, data)).encode() if data else None,
                                 headers=headers or (dict(H, Origin=BASE) if data else H))
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


s, h = call("/")
ok("Übersicht: Stände mit Zahl, Zusage überschritten", s == 200 and "in den Bereichen (1)" in h and "abgeschlossen (1)" in h
   and "keine Antwort nötig (1)" in h and "Zusage überschritten (1)" in h, h[-3000:])
s, h = call("/?stand=ueberfaellig")
ok("Filter zeigt nur diese", ">Bereich<" in h and ">Fertig<" not in h)
s, h = call("/?stand=%3Cscript%3E")
ok("unbekannter Filter: leer, nichts eingeschleust", s == 200 and "<script>" not in h and "Nichts mit diesem Stand" in h)
s, h = call("/auswertung")
ok("Auswertung: Anteile, Tage, Zeit bis zur Antwort", s == 200 and "3 (100 %)" in h and "Mails je Tag" in h
   and "(1 beantwortet)" in h, h[-3000:])
s, h = call("/nachpruefung")
ok("Nachprüfung: die automatische Mail wartet", s == 200 and "bitte prüfen" in h and ">Fertig<" in h)
s, h = call("/postfach")
ok("Postfach: voll, noch nie gesichert, Zahl wartender", "zu 92 % voll" in h and "noch nie" in h
   and "wird nichts" in h and "automatisch, höchstens eine" in h, h[-3000:])
mid = next(m["id"] for m in st.messages(ids["Fertig"]) if m["auto"])
s, h = call(f"/k/{ids['Fertig']}")
ok("Konversation: Nachprüfen angeboten, Text entschärft", "bitte nachprüfen" in h and "Ja &lt;b&gt;." in h)
ok("ohne Origin 403, ohne Rolle 403", call(f"/k/{ids['Fertig']}/pruefen", {"m": mid, "do": "ok"}, H)[0] == 403
   and call("/nachpruefung", headers={"X-OAAP-User-Id": "2", "X-OAAP-Roles": "user"})[0] == 403)
ok("fremde Mail: 404", call(f"/k/{ids['Bereich']}/pruefen", {"m": mid, "do": "ok"})[0] == 404)
s, h = call(f"/k/{ids['Fertig']}/pruefen", {"m": mid, "do": "bad", "text": "Unhöflich"})
ok("beanstandet: angehalten, überall zu sehen", "angehalten" in h and "Unhöflich" in call("/")[1]
   and "Wieder" not in call("/auswertung")[1])
ok("Knopf zum Wiedereinschalten", "value=resume" in call("/postfach")[1])
s, h = call("/postfach", {"do": "resume"})
ok("wieder eingeschaltet", "wieder eingeschaltet" in h and st.get_state("auto_paused") == "")
wk.cfg.auto = False
wk.follow()
s, h = call(f"/k/{ids['Bereich']}")
ok("Seite: Zwischenstand mit eigenem Knopf, zugesagt bis", "Zwischenstand senden" in h and "überschritten" in h
   and "value='zwischenstand'" in h and "Vorgang schließen" not in h, h[-3500:])
s, h = call(f"/k/{ids['Bereich']}/entwurf", {"text": "Dauert noch.", "do": "send", "kind": "zwischenstand"})
ok("gesendet als Zwischenstand", "Gesendet." in h and st.messages(ids["Bereich"])[-1]["kind"] == "interim")
sent = next(m["message_id"] for m in st.messages(ids["Fertig"]) if m["auto"])
w.deliver(incoming("Returned Mail", "unzustellbar", headers={"Auto-Submitted": "auto-replied"}, reply_to=sent,
                   mid="<bounce@kunde.test>"))
n = len(smtp.out)
run(wk)
s, h = call("/?stand=meldung")
ok("kommt unsere Antwort zurück, ist das zu sehen und löst nichts aus", ">Fertig<" in h
   and "automatische Mail auf unsere Antwort" in h and len(smtp.out) == n, h[-2500:])
srv.shutdown()

print("\nALLE PASS" if not fails else f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
