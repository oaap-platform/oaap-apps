"""Nachbildungen von Postfach, SMTP und Vorgängen für die Tests der Konversationen."""
import hashlib
from email.message import EmailMessage

ME = "service@betrieb.test"


# ------------------------------------------------------------------ Nachbildungen
class Box:
    def __init__(self, world):
        self.w = world
        self.caps = {"IDLE", "MOVE", "UIDPLUS"}

    def __enter__(self):
        self.w.opened += 1
        return self

    def __exit__(self, *a):
        pass

    def new_messages(self, last):
        return self.w.validity, [(u, r) for u, r in sorted(self.w.inbox.items()) if u > last]

    def has_new(self, last):
        return any(u > last for u in self.w.inbox)

    def archive(self, uid):
        self.w.archive[uid] = self.w.inbox.pop(uid)
        return True

    def delete_archived(self, message_id, sha256):
        for uid, raw in self.w.archive.items():
            if message_id.encode() in raw:
                if hashlib.sha256(raw).hexdigest() != sha256:
                    return "im Archiv liegt eine andere Fassung"
                del self.w.archive[uid]
                return "geloescht"
        return "fehlt"

    def quota(self):
        return self.w.quota

    def mark_seen(self, uid):
        self.w.seen.add(uid)
        return True

    def append_sent(self, raw):
        self.w.sent_folder.append(raw)
        return True

    def idle(self, s):
        return False


class World:
    def __init__(self):
        self.inbox, self.archive, self.seen, self.sent_folder = {}, {}, set(), []
        self.validity, self.next_uid, self.opened = "1", 1, 0
        self.quota = (1000, 131072)

    def deliver(self, msg):
        self.inbox[self.next_uid] = bytes(msg)
        self.next_uid += 1


class FakeImap:
    _pw = "geheim"
    user = ME

    def __init__(self, w):
        self.w = w

    def open(self):
        return Box(self.w)


class FakeSmtp:
    def __init__(self, w):
        self.w, self.out = w, []

    def configured(self):
        return True

    def send(self, msg):
        self.out.append(msg)


class FakeCases:
    def __init__(self):
        self.cases, self.notes, self.n, self.queues = {}, [], 0, {"eingang", "posteingang"}

    def configured(self):
        return True

    def submit(self, doc):
        self.n += 1
        num = f"V-2026-{self.n:04d}"
        q = doc.get("queue") if doc.get("queue") in self.queues else "eingang"
        self.cases[num] = dict(doc, status="new", queue=q)
        out = {"ok": True, "number": num, "queue": q}
        if q != doc.get("queue"):
            out.update(queue_fallback=True, queue_asked=doc.get("queue"))
        return 201, out

    def access(self, uid, number=""):
        """`self.rights`: {uid: {Nummer oder '*': [Tätigkeiten]}}"""
        self.asked = getattr(self, "asked", 0) + 1
        if self.down:
            return 0, {}
        r = getattr(self, "rights", {}).get(uid, {})
        out = {n: r.get(n, r.get("*")) for n in self.cases if n in r or "*" in r}
        return 200, {"ok": True, "access": {n: a for n, a in out.items() if not number or n == number}}

    def note(self, number, body, name, reopen=False):
        if number not in self.cases or self.down:
            return (0 if self.down else 404), {}
        self.notes.append((number, body, name))
        c = self.cases[number]
        if c.get("parent") and c["status"] == "waiting_reporter":
            c["status"] = "in_progress"
        if reopen and c["status"] == "closed":
            c["status"] = "reopened"
        return 200, {"number": number, "status": c["status"] if c["status"] != "new" else "in_progress"}

    # Stufe 3: die Tür von Vorgänge 0.36.0
    down = False

    def child(self, number, doc):
        if self.down:
            return 0, {"error": "Vorgänge nicht erreichbar"}
        if doc["queue"] not in self.queues:
            return 400, {"error": f"Den Bereich „{doc['queue']}“ gibt es nicht."}
        for n, c in self.cases.items():
            if c.get("parent") == number and c["ref"] == doc["ref"]:
                return 200, {"number": n, "queue": c["queue"], "existing": True}
        self.n += 1
        num = f"V-2026-{self.n:04d}"
        self.cases[num] = dict(doc, status="new", parent=number, questions=[], result=None)
        return 201, {"number": num, "queue": doc["queue"], "existing": False}

    def ask(self, num, text):
        c = self.cases[num]
        c["status"] = "waiting_reporter"
        c["questions"].append({"id": 100 + self.n + len(c["questions"]), "at": "", "text": text})

    def finish(self, num, text, outcome="answered"):
        self.cases[num].update(status="rejected" if outcome == "rejected" else "closed",
                               result={"at": "", "outcome": outcome, "text": text})

    def read(self, number):
        if self.down:
            return 0, {"error": "Vorgänge nicht erreichbar"}
        kids = [{"number": n, "ref": c["ref"], "queue": c["queue"], "status": c["status"], "status_label": c["status"],
                 "ended": c["status"] in ("closed", "rejected"), "questions": list(c["questions"]),
                 "result": c["result"] if c["status"] in ("closed", "rejected") else None}
                for n, c in self.cases.items() if c.get("parent") == number]
        return 200, {"number": number, "status": self.cases[number]["status"], "children": kids}

    def close(self, number, body, name):
        still = [n for n, c in self.cases.items() if c.get("parent") == number and c["status"] not in ("closed", "rejected")]
        if still:
            return 400, {"error": "Noch offen: " + ", ".join(still) + "."}
        self.cases[number]["status"] = "closed"
        return 200, {"number": number, "status": "closed"}


def incoming(subject, text, *, frm="Max Kunde <max@kunde.test>", to=ME, mid=None, reply_to=None,
             headers=None, attach=None):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = frm, to, subject
    m["Message-ID"] = mid or f"<{abs(hash((subject, text, frm)))}@kunde.test>"
    m["Date"] = "Mon, 21 Dec 2026 10:00:00 +0100"
    if reply_to:
        m["In-Reply-To"] = reply_to
        m["References"] = reply_to
    for k, v in (headers or {}).items():
        m[k] = v
    m.set_content(text)
    if attach:
        m.add_attachment(b"%PDF-1.4 x", maintype="application", subtype="pdf", filename=attach)
    return m


def with_seen(worker, path, form):
    """Das Formular der Seite trägt die letzte gesendete Mail (0.6.4); hier trägt es der Test ein."""
    if form and path.endswith("/entwurf") and str(form.get("do", "")).startswith("send") and "seen" not in form:
        last = worker.last_sent(path.split("/")[2])
        return dict(form, seen=str(last["id"] if last else 0))
    return form
