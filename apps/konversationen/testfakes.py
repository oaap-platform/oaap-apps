"""Nachbildungen von Postfach, SMTP und Vorgängen für die Tests der Konversationen."""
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

    def note(self, number, body, name):
        if number not in self.cases:
            return 404, {}
        self.notes.append((number, body, name))
        return 200, {"number": number, "status": "in_progress"}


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
