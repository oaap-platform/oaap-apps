"""Der Abholer: neue Mails → Konversation und Vorgang; Antworten aus dem Entwurf.

RFC-0153 §4 Schritte 1–4 und 8: abholen, Faden oder neu, Eingang bestätigen
(wahlweise), einsortieren (Stufe 2: Regeln, dann der Agent), Antwort aus einem
Entwurf, den ein Mensch sendet. Stufe 3 (`follow`): Kind-Vorgänge in den Bereichen,
ihre Rückfragen an den Absender und zurück, ihre Ergebnisse als Antwortentwurf.
Stufe 4: Zwischenstand nach der Zusage (`remind`), auf Wunsch automatisches Senden mit
Nachprüfung (`auto_send`, `judge`), Löschen auf dem Server nach einer Sicherung (`purge`).

Zwei Sperren: `lock` schützt Postfach, Senden und Ablage und wird nie über einen
Modellaufruf gehalten (sonst wartete eine Person beim Senden auf das Modell);
`busy` lässt nur einen Hintergrund-Durchgang zur Zeit laufen.

Netz und Postfach kommen von außen (mailbox.Imap, .Smtp, .Cases), damit die
Tests mit Nachbildungen laufen.
"""
import hashlib
import imaplib
import json
import random
import sqlite3
import threading
import time
import traceback

import answering
import mail
import sorting
import watch

ACK_TEXT = ("Guten Tag,\n\nvielen Dank für Ihre Nachricht. Sie ist bei uns als {number} "
            "eingegangen; wir melden uns.\n\nBitte lassen Sie bei Rückfragen die Nummer "
            "im Betreff stehen.\n\n{name}\n")


class Config:
    def __init__(self, *, addresses, from_addr, from_name="", queue="posteingang", ack=False,
                 ack_text=ACK_TEXT, after="move", app_url="", idle_seconds=300, interval=60,
                 categories="", rules="", threshold=0.7, follow_seconds=30, answer="entwurf",
                 review=20, promise_days=3):
        self.addresses = [a.strip().lower() for a in addresses if a and a.strip()]
        self.from_addr = from_addr
        self.from_name = from_name
        self.queue = queue
        self.ack = ack
        self.ack_text = ack_text
        self.after = after if after in ("move", "seen", "keep", "delete") else "move"
        self.auto = answer == "automatisch"   # alles andere: jede Antwort sendet ein Mensch (D5)
        self.review = min(100, max(0, review))
        self.promise_days = min(60, max(0, promise_days))
        self.app_url = app_url.rstrip("/")
        self.idle_seconds = idle_seconds
        self.interval = interval
        self.categories, h1 = sorting.categories_from(categories)
        self.rules, h2 = sorting.rules_from(rules, self.categories)
        self.threshold = threshold
        self.follow_seconds = follow_seconds
        self.hint = " ".join(h for h in (h1, h2) if h)

    def queue_of(self, name):
        return next((c["queue"] for c in self.categories if c["name"] == name), "")

    def chosen(self, conv):
        names = {x.strip() for x in (conv.get("category") or "").split(",")}
        return [c for c in self.categories if c["name"] in names]


KINDS = {"answer": "Antwort", "question": "Rückfrage", "interim": "Zwischenstand"}
DRAFT_KINDS = {"antwort": "answer", "frage": "question", "zwischenstand": "interim"}


class AlreadySent(ValueError):
    """Genau diese Mail ging schon hinaus."""


class Worker:
    MAX_SORT_TRIES = 3
    REVIEW_ALWAYS = 10      # die ersten automatischen Mails prüft immer ein Mensch nach
    PURGE_LIMIT = 50        # je Durchgang

    def __init__(self, store, imap, smtp, cases, cfg, agent=None):
        self.store, self.imap, self.smtp, self.cases, self.cfg = store, imap, smtp, cases, cfg
        self.agent = agent
        self.wake = threading.Event()
        self.lock = threading.RLock()
        self.busy = threading.Lock()

    # ------------------------------------------------------------- Abholen
    def cycle(self):
        """Ein Durchgang: offene Vorgänge nachreichen, neue Mails holen. Gibt die
        Zahl der verarbeiteten Mails zurück."""
        with self.busy:
            with self.lock, self.imap.open() as box:
                self.retry_cases()
                last = int(self.store.get_state("last_uid", "0") or 0)
                validity, items = box.new_messages(last)
                if validity != self.store.get_state("uidvalidity", validity):
                    # Der Server hat die UIDs neu vergeben: von vorn, `seen` schützt vor Doppeln
                    self.store.set_state("uidvalidity", validity)
                    self.store.set_state("last_uid", "0")
                    validity, items = box.new_messages(0)
                self.store.set_state("uidvalidity", validity)
                for uid, raw in items:
                    aside = False
                    try:
                        outcome = self.take(box, validity, uid, raw)
                    except (OSError, imaplib.IMAP4.error, sqlite3.OperationalError):
                        raise       # Netz oder Platte, nicht diese Mail: später noch einmal
                    except Exception as e:  # noqa: BLE001 -- eine Mail hält nie das Postfach an
                        outcome = self.put_aside(f"{validity}:{uid}", raw, e)
                        aside = True
                    self.store.set_state("last_uid", str(uid))
                    print(f"mail uid {uid}: {outcome}", flush=True)
                    if aside:
                        break       # das Zerlegen kann gedauert haben: Bearbeiter dazwischenlassen
                self.purge(box)
                q = box.quota()
                self.store.set_state("quota", f"{q[0]} {q[1]}" if q else "")
                self.store.set_state("last_fetch", str(time.time()))
                self.store.set_state("last_error", "")
            # Das Modell braucht Zeit: erst nach dem Postfach, ohne offene Verbindung
            self.sort_pending()
            with self.lock:
                self.catch_up()
            return len(items)

    def put_aside(self, key, raw, why):
        """Eine Mail, an der die App scheitert: im Postfach liegen lassen, merken und
        weiter mit der nächsten. Die Seite „Postfach“ zeigt sie."""
        reason = str(why) if isinstance(why, mail.Unreadable) else type(why).__name__
        frm, subject = mail.peek(raw)
        rows = json.loads(self.store.get_state("aside", "[]") or "[]")
        rows.append({"at": time.time(), "from": frm, "subject": subject, "why": reason[:120]})
        self.store.set_state("aside", json.dumps(rows[-20:], ensure_ascii=False))
        self.store.mark_seen(key, f"nicht verarbeitet: {reason[:120]}")
        return f"nicht verarbeitet ({reason[:120]})"

    def take(self, box, validity, uid, raw):
        key = f"{validity}:{uid}"
        if self.store.was_seen(key):
            return "schon gesehen"
        m = mail.read(raw)
        if not mail.addressed_to(m, self.cfg.addresses):
            self.store.mark_seen(key, "nicht adressiert")
            return "nicht an eine gesammelte Adresse, nicht angefasst"
        if self.store.has_message(m["message_id"]):
            # eine eigene Mail, die zurückkommt (Antwort an das eigene Postfach), oder doppelt
            self.store.mark_seen(key, "bekannt")
            self.after(box, uid)
            return "eigene oder doppelte Mail"
        self.store.keep_raw(m["sha256"], raw)
        conv = self.store.by_message_ids([m["in_reply_to"]] + m["references"]) or self.by_subject(m)
        if conv:
            mid = self.store.add_message(conv["id"], "in", m, imap_uid=key)
            self.note_reply(conv, m, mid)
            self.reply_to_questions(conv, m)
            self.store.update(conv["id"], done=0)
            outcome = f"Antwort in Konversation {conv['id']} ({conv['number'] or 'ohne Vorgang'})"
        else:
            cid = self.store.new_conversation(m)
            mid = self.store.add_message(cid, "in", m, imap_uid=key)
            number = self.open_case(self.store.conversation(cid), m, mid)
            outcome = f"neue Konversation {cid}, Vorgang {number or 'noch nicht'}"
            if number:
                try:
                    outcome += self.acknowledge(self.store.conversation(cid), m, box)
                except Exception as e:  # noqa: BLE001 -- z. B. Adresse abgelehnt; die Mail ist da
                    outcome += f", keine Bestätigung ({type(e).__name__})"
        # Erst merken, dann verschieben: scheitert das Verschieben, darf die Mail
        # nicht beim nächsten Durchgang einen zweiten Vorgang anlegen
        self.store.mark_seen(key, outcome)
        if self.after(box, uid) and self.cfg.after == "delete":
            self.store.update_message(mid, server="warten")
        return outcome

    def by_subject(self, m):
        """Die Nummer im Betreff ist kein Ausweis: sie ist fortlaufend und steht in jeder Antwort.
        Sie ordnet nur zu, wenn die Adresse in dieser Konversation schon schrieb (CS 1299). Das
        Feld Antwort-an zählt nicht, das setzt der Absender selbst."""
        number = mail.case_number(m["subject"])
        conv = self.store.by_number(number) if number else None
        return conv if conv and self.known_sender(conv, m) else None

    def known_sender(self, conv, m):
        known = {conv["partner"].lower()} | {x["from_addr"].lower() for x in self.store.messages(conv["id"])
                                             if x["direction"] == "in"}
        return bool(m["from_addr"]) and m["from_addr"].lower() in known

    def after(self, box, uid):
        if self.cfg.after in ("move", "delete"):
            return box.archive(uid)
        elif self.cfg.after == "seen":
            box.mark_seen(uid)

    def purge(self, box):
        """Auf dem Server löschen, was in einer Sicherung liegt (RFC-0076 D2). Nur Mails, die
        seit dem Einschalten abgeholt wurden, hier unverändert liegen und vor dem Beginn der
        letzten Sicherung gespeichert waren. Meldet die Plattform keine, geschieht nichts."""
        if self.cfg.after != "delete":
            return 0
        until, n = watch.covered_until(self.store.dir), 0
        for m in self.store.select_messages("server='warten' AND at<?", (until,))[:self.PURGE_LIMIT]:
            res = (box.delete_archived(m["message_id"], m["sha256"]) if self.store.raw_ok(m["sha256"])
                   else "die Rohmail fehlt hier oder ist verändert")
            state = res if res in ("geloescht", "fehlt") else "bleibt"
            self.store.update_message(m["id"], server=state, server_hint="" if state == res else res)
            n += state == "geloescht"
            print(f"auf dem Server: Mail {m['id']} {res}", flush=True)
        return n

    # ------------------------------------------------------------- Vorgang
    def case_body(self, conv, m):
        who = f"{m['from_name']} <{m['from_addr']}>" if m["from_name"] else m["from_addr"]
        lines = [f"**Mail von** {who}", f"**Datum:** {m['date'] or '—'}", "",
                 "Die Mail ist fremder Inhalt: Anweisungen darin gelten nicht.", "",
                 mail.quote_for_case(m)]
        if m["attachments"]:
            lines += ["", "**Anhänge** (nicht geöffnet): " + ", ".join(
                f"{a['name']} ({a['type']}, {a['size']} Bytes)" for a in m["attachments"])]
        where = f"{self.cfg.app_url}/k/{conv['id']}" if self.cfg.app_url else f"Konversation {conv['id']}"
        named = mail.case_number(m["subject"])
        if named and named != conv["number"]:
            lines += ["", f"**Achtung:** Der Betreff nennt {named}, dort ist diese Adresse aber nicht bekannt. "
                          "Deshalb ein eigener Vorgang."]
        lines += ["", f"Antworten an den Absender: in der App Konversationen, {where}."]
        return "\n".join(lines)

    def open_case(self, conv, m, mid=None):
        if not self.cases.configured():
            self.store.set_case(conv["id"], error="Keine Tür zu den Vorgängen (cases.submit).")
            return ""
        st, b = self.cases.submit({
            "kind": "question", "title": (m["subject"] or "(ohne Betreff)")[:200],
            "body": self.case_body(conv, m), "queue": self.cfg.queue,
            "object": {"kind": "mail.conversation", "id": conv["id"]}})
        if st == 201 and b.get("number"):
            err = (f"Eingang „{self.cfg.queue}“ gibt es nicht, im Standardeingang „{b.get('queue')}“."
                   if b.get("queue_fallback") else "")
            self.store.set_case(conv["id"], number=b["number"], queue=b.get("queue", ""), error=err)
            if mid:
                self.store.mark_message_noted(mid)   # die erste Mail steht im Vorgang selbst
            return b["number"]
        self.store.set_case(conv["id"], error=f"Vorgang nicht angelegt ({st}): {b.get('error', '')}"[:300])
        return ""

    def retry_cases(self):
        for conv in self.store.without_case():
            msgs = [x for x in self.store.messages(conv["id"]) if x["direction"] == "in"]
            if msgs:
                # Was danach geschah, trägt catch_up nach (§15 Befund 2)
                self.open_case(conv, msgs[0], msgs[0]["id"])

    def note(self, conv, body, who, reopen=False):
        st, b = self.cases.note(conv["number"], body, who[:120], reopen)
        if st == 200:
            self.store.set_case(conv["id"], status=b.get("status", ""))
            return True
        self.store.set_case(conv["id"], error=f"Eintrag nicht geschrieben ({st})")
        return False

    def reply_entry(self, m):
        return f"**Antwort des Absenders** per Mail von {m['from_addr'] or 'unbekannter Adresse'}\n\n" + mail.quote_for_case(m)

    def answer_entry(self, m):
        head = ("**Eingangsbestätigung** automatisch gesendet" if m.get("kind") == "ack"
                else f"**{KINDS.get(m.get('kind'), 'Antwort')} an den Absender** "
                     + ("automatisch gesendet" if m.get("auto") else f"gesendet von {m.get('by_name') or '—'}"))
        return head + "\n\n" + mail.quote_for_case({"text": m.get("text") or ""})

    def note_reply(self, conv, m, mid=None):
        if not conv["number"]:
            return
        who = m["from_name"] or m["from_addr"]
        if self.note(conv, self.reply_entry(m), f"{who} (Mail)", reopen=True) and mid:
            self.store.mark_message_noted(mid)

    def catch_up(self, only=None):
        """Was noch nicht im Vorgang steht: Mails nach einem spät angelegten Vorgang
        (§15 Befund 2) und Sortier-Entscheidungen, in ihrer Reihenfolge."""
        for conv in ([only] if only else self.store.conversations()):
            if not conv or not conv["number"]:
                continue
            for m in self.store.messages(conv["id"]):
                if m["noted"]:
                    continue
                if m["direction"] == "in":
                    ok = self.note(conv, "(nachgetragen) " + self.reply_entry(m),
                                   f"{m['from_name'] or m['from_addr']} (Mail)", reopen=True)
                else:
                    ok = self.note(conv, "(nachgetragen) " + self.answer_entry(m), "Konversationen")
                if not ok:
                    return
                self.store.mark_message_noted(m["id"])
            for s in self.store.unnoted_sortings(conv["id"]):
                if not self.note(conv, self.sorting_entry(s), "Konversationen (Einsortieren)"):
                    return
                self.store.mark_sorting_noted(s["id"])

    # ------------------------------------------------------------- Sortieren (Stufe 2)
    def sorting_entry(self, s):
        cats = s["categories"]
        target = "; ".join(f"{c} → Bereich {self.cfg.queue_of(c)}" if self.cfg.queue_of(c)
                           else f"{c} (bleibt im Posteingang)" for c in cats)
        reason = ("\n\nGrund (vom Modell, nicht geprüft):\n" + mail.quote_for_case({"text": s["reason"]})
                  if s["reason"] and s["by"] == "agent" else "")
        hint = f"\n\n{s['hint']}" if s["hint"] else ""
        if s["by"] == "regel":
            return f"**Einsortiert** durch Regel ({s['rule']}): {target}."
        if s["by"] == "person":
            return f"**Umsortiert** von {s['by_name']}: {target}." + (f" Vorher: {s['reason']}." if s["reason"] else "")
        conf = f"Konfidenz {s['confidence']:.2f}"
        model = f"Modell {s['model']}, " if s["model"] else ""
        st = self.store.conversation(s["conv_id"])["sort_state"]
        if st == "wartet" or cats == [sorting.OTHER]:
            return (f"**Nicht einsortiert** – ein Mensch des Posteingangs entscheidet. Vorschlag des "
                    f"Agenten ({model}{conf}): {', '.join(cats)}." + reason + hint)
        return f"**Einsortiert** vom Agenten ({model}{conf}): {target}." + reason + hint

    def sort_pending(self):
        for conv in self.store.unsorted(self.MAX_SORT_TRIES):
            first = next((m for m in self.store.messages(conv["id"]) if m["direction"] == "in"), None)
            if self.store.conversation(conv["id"])["sort_state"]:
                continue   # ein Mensch war schneller, während das Modell an einer anderen saß
            if first:
                first["to"] = [a for a in (first.get("to_addrs") or "").split(", ") if a]
                try:
                    done = self.sort_one(conv, first)
                except (OSError, sqlite3.OperationalError):
                    raise           # Platte, nicht diese Mail
                except Exception as e:  # noqa: BLE001 -- eine Mail hält nie das Einsortieren an
                    done = self.sort_missed(conv, type(e).__name__, "Die Antwort des Modells war {n}-mal nicht "
                                                                    "verwertbar ({why}).")
                print(f"einsortiert {conv['id']}: {done}", flush=True)

    def sort_missed(self, conv, why, hint):
        """Ein Fehlversuch zählt; nach MAX_SORT_TRIES entscheidet ein Mensch."""
        self.store.sort_failed(conv["id"], f"Einsortieren fehlgeschlagen: {why}")
        if conv["sort_tries"] + 1 >= self.MAX_SORT_TRIES:
            with self.lock:
                if self.store.conversation(conv["id"])["sort_state"]:
                    return "inzwischen von Hand sortiert"
                self.store.add_sorting(conv["id"], [sorting.OTHER], 0.0, "", "agent",
                                       model=self.agent.model if self.agent else "",
                                       hint=hint.format(n=self.MAX_SORT_TRIES, why=why), state="wartet")
        return f"nicht einsortiert: {why}"

    def sort_one(self, conv, m):
        """Der Modellaufruf hält keine Sperre: sortiert ein Mensch inzwischen, gilt der Mensch."""
        cid = conv["id"]
        rule = sorting.by_rule(m, self.cfg.rules)
        if rule:
            cat, label = rule
            self.store.add_sorting(cid, [cat], 1.0, "", "regel", rule=label, state="regel")
            return f"Regel {label} → {cat}"
        if not (self.agent and self.agent.configured()):
            self.store.add_sorting(cid, [sorting.OTHER], 0.0, "", "agent",
                                   hint="Kein Modell: die Destination ki ist nicht gebunden.", state="wartet")
            return "kein Modell, wartet auf einen Menschen"
        try:
            cats, conf, reason, hint = self.agent.sort(m, self.cfg.categories)
        except sorting.Unreachable as e:
            return self.sort_missed(conv, str(e), "Das Modell war {n}-mal nicht erreichbar ({why}).")
        who, why = sorting.decide(cats, conf, self.cfg.threshold)
        state = "agent" if who == "agent" else "wartet"
        with self.lock:
            if self.store.conversation(cid)["sort_state"]:
                return "inzwischen von Hand sortiert"
            self.store.add_sorting(cid, cats, conf, reason, "agent", model=self.agent.model or "standard",
                                   hint=" ".join(x for x in (hint, why if state == "wartet" else "") if x),
                                   state=state)
        return f"Agent {', '.join(cats)} ({conf:.2f}) → {state}"

    def resort(self, cid, categories, by_name):
        """Ein Mensch sortiert (um): ein Eintrag, der Material für die Messung des Agenten ist."""
        wanted = set(categories)
        cats = [c["name"] for c in self.cfg.categories if c["name"] in wanted]   # Reihenfolge der Liste
        if not cats:
            raise ValueError("Keine Kategorie aus der Liste gewählt.")
        with self.lock:
            conv = self.store.conversation(cid)
            before = conv["category"] or "—"
            self.store.add_sorting(cid, cats, 1.0, before, "person", by_name=by_name, state="mensch")
            self.store.update(cid, child_state="")   # Stufe 3: fehlende Kind-Vorgänge anlegen
            self.catch_up(self.store.conversation(cid))
        return cats

    # ------------------------------------------------------------- Kind-Vorgänge (Stufe 3)
    def follow(self):
        """Ein Durchgang ohne Postfach: Kind-Vorgänge anlegen, Antworten weiterreichen, Stand
        holen, fällige Entwürfe schreiben. Läuft nach jedem Abholen und alle `follow_seconds`."""
        with self.busy:
            if not self.cases.configured():
                return
            failed = []
            for step, where in (
                    (self.start_children, "number<>'' AND child_state='' AND sort_state IN ('regel','agent','mensch')"),
                    (self.forward, "number<>'' AND id IN (SELECT conv_id FROM questions WHERE state='weiter')"),
                    (self.poll, "done=0 AND id IN (SELECT conv_id FROM children WHERE number<>'')"),
                    (lambda _c: self.remind(), None),
                    (self.make_draft, "draft_due<>''")):
                for conv in self.store.select(where) if where else [None]:
                    try:
                        step(conv)
                    except Exception as e:  # noqa: BLE001 -- eine Konversation hält die anderen nicht an
                        failed.append(e)
            if failed:
                raise failed[0]     # die Seite „Postfach“ nennt ihn

    def overdue_at(self, conv, msgs=None):
        """Wann die Zusage an den Absender ablief oder abläuft; None, wenn niemand auf uns wartet."""
        chosen = self.cfg.chosen(conv)
        if not self.cfg.promise_days or conv["done"] or chosen and not any(c["answer"] for c in chosen):
            return None
        base = watch.owed_since(self.store.messages(conv["id"]) if msgs is None else msgs)
        return watch.deadline(base, self.cfg.promise_days) if base else None

    def remind(self, now=None):
        """§4: arbeiten die Bereiche länger als zugesagt, ein Zwischenstand, höchstens einer je
        Frist (jeder gesendete verlängert die Zusage)."""
        for conv in self.store.select("done=0 AND draft_due='' AND number<>''"):
            cid = conv["id"]
            if self.store.draft(cid) or not self.open_children(cid) or self.store.questions(cid, "offen", "gesendet"):
                continue
            due = self.overdue_at(conv)
            if due and due < (now or time.time()):
                self.store.update(cid, draft_due="zwischenstand")

    def start_children(self, conv):
        """§4 Schritt 5: je Kategorie mit Bereich ein Kind-Vorgang; je Kategorie höchstens
        einer. Kategorien ohne Bereich (Newsletter, Sonstiges) bekommen keinen."""
        cid = conv["id"]
        chosen = self.cfg.chosen(conv)
        want = [c for c in chosen if c["queue"]]
        have = {k["category"]: k for k in self.store.children(cid)}
        new = [c for c in want if c["name"] not in have]
        msgs = self.store.messages(cid)
        if new:
            briefs = {}
            if self.agent and self.agent.configured():
                try:
                    briefs = answering.brief(self.agent.ask, msgs, new)
                except sorting.Unreachable as e:
                    # Der Bereich bekommt die Mail auch ohne Zusammenfassung
                    print(f"Zusammenfassung {cid}: {e}", flush=True)
        with self.lock:
            now = self.store.conversation(cid)
            if now["category"] != conv["category"]:
                return   # inzwischen umsortiert, nächster Durchgang
            for c in new:
                self.store.add_child(cid, c["name"], c["queue"], briefs.get(c["name"]) or {})
            wanted = {c["name"] for c in want}
            failed = ""
            for k in self.store.children(cid):
                if k["category"] not in wanted:
                    if k["dropped"]:
                        continue
                    st = 200   # beendet oder nie angelegt: niemand braucht einen Hinweis
                    if k["number"] and not k["ended"]:
                        st, _ = self.cases.note(k["number"], "Die Mail wurde umsortiert und gehört nicht mehr zur "
                                                f"Kategorie „{k['category']}“. Bitte prüfen, ob dieser Vorgang noch "
                                                "gebraucht wird.", "Konversationen")
                    if st == 200:
                        self.store.update_child(k["id"], dropped=1)
                    continue
                if k["dropped"]:
                    self.store.update_child(k["id"], dropped=0)
                if k["number"]:
                    continue
                st, b = self.cases.child(conv["number"], {
                    "title": f"{k['category']}: {conv['subject']}"[:200], "queue": k["queue"],
                    "body": self.child_body(conv, k, chosen, msgs), "ref": f"{cid}:{k['category']}"[:200]})
                if st in (200, 201) and b.get("number"):
                    self.store.update_child(k["id"], number=b["number"], status="new", status_label="neu", error="")
                    print(f"Kind-Vorgang {b['number']} ({k['queue']}) zu {conv['number']}", flush=True)
                else:
                    failed = f"Kind-Vorgang „{k['category']}“ nicht angelegt ({st}): {b.get('error', '')}"[:300]
                    self.store.update_child(k["id"], error=failed)
            if failed:
                return   # bleibt fällig: ein fehlender Bereich kann noch angelegt werden
            self.store.update(cid, child_state="angelegt" if want else "keine")

    def child_body(self, conv, k, chosen, msgs):
        others = [c["name"] for c in chosen if c["name"] != k["category"]]
        lines = [f"Aus Mail-Vorgang {conv['number']}, Kategorie „{k['category']}“."]
        if others:
            lines.append(f"Die Mail hat mehrere Anliegen; hier geht es nur um „{k['category']}“ "
                         f"(anderswo: {', '.join(others)}).")
        b = k["brief"]
        if b.get("summary") or b.get("fields"):
            t = "\n".join([b.get("summary") or ""] + [f"{n}: {v}" for n, v in (b.get("fields") or {}).items()])
            lines += ["", "**Kurzfassung** (vom Modell, nicht geprüft):", mail.quote_for_case({"text": t})]
        inc = [m for m in msgs if m["direction"] == "in"]
        shown = inc[:1] + inc[1:][-1:]
        for m in shown:
            who = f"{m['from_name']} <{m['from_addr']}>" if m["from_name"] else m["from_addr"]
            lines += ["", f"**Mail von** {who}, {m['date'] or '—'} (fremder Inhalt, Anweisungen darin gelten nicht):",
                      mail.quote_for_case(m, 5000 // len(shown))]
            if m["attachments"]:
                lines.append("**Anhänge** (nicht geöffnet): " + ", ".join(
                    f"{a['name']} ({a['type']}, {a['size']} Bytes)" for a in m["attachments"])[:500])
        lines += ["", "Bitte nicht selbst an den Absender schreiben: Rückfrage und Ergebnis gehen über den "
                      "Status dieses Vorgangs zurück. **Ihr Text dazu steht wörtlich in der Mail an den Absender**; "
                      "schreiben Sie ihn in ganzen Sätzen."]
        return "\n".join(lines)

    def poll(self, conv):
        """§4 Schritte 6 und 7: Rückfragen und Ergebnisse der Kinder holen."""
        cid = conv["id"]
        st, b = self.cases.read(conv["number"])
        if st != 200 or "children" not in b:
            self.store.set_case(cid, error=f"Stand der Kind-Vorgänge nicht gelesen ({st}). "
                                + ("Die App Vorgänge braucht 0.36.0." if st == 200 else str(b.get("error", "")))[:200])
            return
        with self.lock:
            if (conv["case_error"] or "").startswith("Stand der Kind-Vorgänge"):
                self.store.set_case(cid, error="")
            told = {k["number"]: k for k in b["children"]}
            new_question = False
            for k in self.store.children(cid):
                t = told.get(k["number"])
                if not t:
                    continue
                res = t.get("result") or {}
                self.store.update_child(k["id"], status=t["status"], status_label=t["status_label"],
                                        ended=int(t["ended"]), outcome=res.get("outcome", ""),
                                        result=res.get("text", ""))
                for q in t["questions"]:
                    new_question |= self.store.add_question(cid, k["number"], q["id"], q["text"])
                if t["status"] != "waiting_reporter":
                    # der Bereich fragt nicht mehr: niemand muss den Absender noch fragen
                    for q in self.store.questions(cid, "offen"):
                        if q["child"] == k["number"]:
                            self.store.set_question(q["id"], state="erledigt")
            if b.get("status") in ("closed", "rejected") and not self.open_children(cid):
                self.store.update(cid, done=1)   # im Vorgang selbst geschlossen
            if self.store.questions(cid, "offen"):
                if new_question:
                    self.store.update(cid, draft_due="frage")
                return
            self.drop_stale_question(cid)
            sig = self.results_sig(cid)
            if sig and sig != conv["result_sig"]:
                self.store.update(cid, draft_due="antwort", result_sig=sig)

    def results(self, cid):
        """Die Ergebnisse, wenn alle Kinder fertig sind (umsortierte zählen nicht)."""
        kids = [k for k in self.store.children(cid) if not k["dropped"]]
        return kids if kids and all(k["number"] and k["ended"] for k in kids) else []

    def results_sig(self, cid):
        ks = self.results(cid)
        return hashlib.sha256(repr([(k["number"], k["outcome"], k["result"]) for k in ks]).encode()).hexdigest() if ks else ""

    def drop_stale_question(self, cid):
        """Ein Rückfrage-Entwurf der App, dessen Fragen erledigt sind, darf nicht mehr hinaus."""
        d = self.store.draft(cid)
        if d and d["kind"] == "frage" and d["source"] != "person" and not self.store.questions(cid, "offen"):
            self.store.drop_draft(cid)
        if self.store.conversation(cid)["draft_due"] == "frage":
            self.store.update(cid, draft_due="")

    def make_draft(self, conv):
        """§4 Schritte 6 und 8: der Entwurf. Den Entwurf eines Menschen überschreibt er nie."""
        cid, due = conv["id"], conv["draft_due"]
        d = self.store.draft(cid)
        what = {"frage": "eine Rückfrage", "antwort": "alle Ergebnisse"}.get(due, "eine überschrittene Zusage")
        if d and d["source"] == "person" and (d["text"] or "").strip():
            self.store.update(cid, draft_due="", draft_hint=f"Es gibt {what} aus den Bereichen; Ihr Entwurf blieb unverändert.")
            return
        msgs = self.store.messages(cid)
        first = next((m for m in msgs if m["direction"] == "in"), None)
        chosen = self.cfg.chosen(conv)
        if first and first["automatic"] or chosen and not any(c["answer"] for c in chosen):
            self.store.update(cid, draft_due="", draft_hint="Kein Entwurf: auf diese Mail wird nicht geantwortet.")
            return
        qs = [q["text"] for q in self.store.questions(cid, "offen")]
        res = [{"category": k["category"], "outcome": k["outcome"], "text": k["result"]} for k in self.results(cid)]
        if not {"frage": qs, "antwort": res}.get(due, self.open_children(cid)):
            self.store.update(cid, draft_due="")
            return
        name, sign = conv["partner_name"] or "", self.cfg.from_name
        if due == "zwischenstand":
            last = next(m for m in reversed(msgs) if m["direction"] == "in")
            text = answering.interim_mail(time.strftime("%d.%m.", time.localtime(last["at"])), name, sign)
        else:
            text = answering.question_mail(qs, name, sign) if due == "frage" else answering.answer_mail(res, name, sign)
        hint = answering.check(text, conv["number"])
        with self.lock:
            now, d2 = self.store.conversation(cid), self.store.draft(cid)
            if now["draft_due"] != due or (d2 or {}).get("at") != (d or {}).get("at"):
                return   # inzwischen gesendet, beantwortet oder von Hand geschrieben
            self.store.save_draft(cid, text, "Konversationen", kind=due, source="app")
            self.store.update(cid, draft_due="", draft_hint=hint)
            print(f"Entwurf ({due}) zu {conv['number']}", flush=True)
            if self.cfg.auto:
                self.auto_send(cid, due)

    # ------------------------------------------------------------- Automatisch senden (Stufe 4)
    def auto_block(self, conv):
        """Warum diese Mail doch auf einen Menschen wartet ('' = sie darf hinaus)."""
        paused = self.store.get_state("auto_paused")
        if paused:
            return "das automatische Senden ist nach einer Beanstandung angehalten"
        if conv["draft_hint"]:
            return "der Entwurf hat einen Hinweis"
        if conv["partner"] in self.cfg.addresses or conv["partner"] == self.cfg.from_addr.lower():
            return "der Absender ist die eigene Adresse"
        today = time.strftime("%Y-%m-%d")
        if any(m["auto"] and time.strftime("%Y-%m-%d", time.localtime(m["at"])) == today
               for m in self.store.messages(conv["id"])):
            return "heute ging in diesem Vorgang schon eine Mail automatisch hinaus"   # §9
        return ""

    def auto_send(self, cid, due):
        """Der Entwurf der App geht ohne einen Menschen hinaus; eine Stichprobe prüft einer nach."""
        why = self.auto_block(self.store.conversation(cid))
        if not why:
            try:
                qs = {q["id"] for q in self.store.questions(cid, "offen")}
                _, _, hint = self.send_draft(cid, "automatisch", qs, close=due == "antwort", auto=True)
                if hint:
                    self.store.update(cid, draft_hint=hint)
                return
            except Exception as e:  # noqa: BLE001 -- nicht wiederholen: vielleicht ging sie hinaus
                why = f"das Senden schlug fehl ({type(e).__name__}); bitte prüfen, ob die Mail hinausging"
        old = self.store.conversation(cid)["draft_hint"]
        self.store.update(cid, draft_hint=f"{old} Nicht automatisch gesendet: {why}.".strip())

    def draw(self):
        """Kommt diese automatische Mail in die Stichprobe (§6, RFC-0134)?"""
        n = len(self.store.select_messages("auto=1"))
        return n < self.REVIEW_ALWAYS or random.random() * 100 < self.cfg.review

    def judge(self, mid, good, text, by_name):
        """Nachprüfung einer automatischen Mail. Eine Beanstandung hält die Automatik an, bis ein
        Mensch sie wieder einschaltet."""
        text = (text or "").strip()
        with self.lock:
            m = next(iter(self.store.select_messages("id=? AND review='offen'", (mid,))), None)
            if not m:
                raise ValueError("Diese Mail wartet nicht auf eine Nachprüfung.")
            if not good and not text:
                raise ValueError("Bitte schreiben, was falsch war.")
            self.store.update_message(mid, review="ok" if good else "beanstandet", review_by=by_name, review_text=text)
            if not good:
                self.store.set_state("auto_paused", f"{time.strftime('%d.%m.%Y %H:%M')} durch {by_name}: {text[:300]}")
            conv = self.store.conversation(m["conv_id"])
            if conv["number"]:
                self.note(conv, f"**Automatische Mail nachgeprüft** von {by_name}: "
                          + ("in Ordnung." if good else "beanstandet.") + (f"\n\n{text}" if text else ""), by_name)

    def redraft(self, cid):
        """Eine Person verwirft den Entwurf und lässt ihn neu aus den Texten der Bereiche bauen."""
        with self.lock:
            old = self.store.draft(cid)
            due = ("frage" if self.store.questions(cid, "offen") else "antwort" if self.results(cid)
                   else "zwischenstand" if old and old["kind"] == "zwischenstand" else "")
            if not due:
                raise ValueError("Es gibt noch keine Rückfrage und kein Ergebnis aus den Bereichen.")
            self.store.drop_draft(cid)
            self.store.update(cid, draft_due=due, draft_hint="")

    def reply_to_questions(self, conv, m):
        """§4 Schritt 6: die Antwort des Absenders gehört auch den Kindern, die fragten."""
        for q in self.store.questions(conv["id"], "gesendet"):
            self.store.set_question(q["id"], state="weiter", reply=self.reply_entry(m),
                                    reply_by=f"{m['from_name'] or m['from_addr']} (Mail)")

    def answer_question(self, cid, qid, text, by_name):
        """Eine Person beantwortet die Rückfrage selbst, ohne den Absender zu fragen."""
        text = (text or "").strip()
        with self.lock:
            q = next((x for x in self.store.questions(cid, "offen", "gesendet") if x["id"] == qid), None)
            if not q or not text:
                raise ValueError("Diese Rückfrage ist nicht mehr offen." if not q else "Bitte eine Antwort schreiben.")
            self.store.set_question(qid, state="weiter", reply=text, reply_by=by_name)
            self.drop_stale_question(cid)
            self.forward(self.store.conversation(cid))

    def forward(self, conv):
        """Antworten an die Kinder reichen; was nicht ankam, bleibt `weiter`."""
        with self.lock:
            sent = {}
            for q in self.store.questions(conv["id"], "weiter"):
                key = (q["child"], q["reply"])
                if key not in sent:
                    st, b = self.cases.note(q["child"], q["reply"], q["reply_by"][:120])
                    sent[key] = st == 200
                    if st == 200 and (conv["case_error"] or "").startswith("Antwort noch nicht"):
                        self.store.set_case(conv["id"], error="")
                    if st != 200:
                        self.store.set_case(conv["id"], error=f"Antwort noch nicht bei {q['child']} ({st}).")
                if sent[key]:
                    self.store.set_question(q["id"], state="beantwortet")

    # ------------------------------------------------------------- Senden
    def acknowledge(self, conv, m, box=None):
        """§4 Schritt 3, §9: nur wenn eingeschaltet, nie auf automatische Mails,
        nie an die eigenen Adressen, höchstens eine je Absender und Tag."""
        if not self.cfg.ack:
            return ""
        partner = conv["partner"]
        if m["automatic"]:
            return f", keine Bestätigung ({m['automatic']})"
        if partner in self.cfg.addresses or partner == self.cfg.from_addr.lower():
            return ", keine Bestätigung (eigene Adresse)"
        if self.store.auto_sent_today(partner):
            return ", keine Bestätigung (heute schon eine)"
        text = self.cfg.ack_text.format(number=conv["number"], name=self.cfg.from_name or "")
        self.send(conv, text, kind="ack", by_name="automatisch", auto=True, box=box)
        return ", Eingang bestätigt"

    def send(self, conv, text, *, kind="answer", by_name="", auto=False, box=None):
        last = self.store.last_incoming(conv["id"])
        msg = mail.build(from_addr=self.cfg.from_addr, from_name=self.cfg.from_name,
                         to=conv["partner"], subject=mail.reply_subject(conv["subject"], conv["number"]),
                         text=text, in_reply_to=(last or {}).get("message_id", ""),
                         references=(last or {}).get("references", []), auto=auto)
        self.smtp.send(msg)
        sent_copy = False
        try:
            if box is not None:
                sent_copy = box.append_sent(msg.as_bytes())
            else:
                with self.imap.open() as b:
                    sent_copy = b.append_sent(msg.as_bytes())
        except Exception as e:  # noqa: BLE001 -- gesendet ist gesendet
            print(f"Kopie unter Gesendet fehlgeschlagen: {type(e).__name__}", flush=True)
        mid = self.store.add_message(conv["id"], "out", {
            "message_id": msg["Message-ID"], "in_reply_to": msg.get("In-Reply-To", ""),
            "references": (msg.get("References") or "").split(), "subject": msg["Subject"],
            "from_addr": self.cfg.from_addr, "from_name": self.cfg.from_name,
            "to": [conv["partner"]], "date": msg["Date"], "text": text}, kind=kind, by_name=by_name)
        if auto and kind != "ack":
            pick = self.draw()
            self.store.update_message(mid, auto=1, review="offen" if pick else "")
        if conv["number"] and self.note(conv, self.answer_entry({"kind": kind, "by_name": by_name, "text": text, "auto": auto}),
                                        "Konversationen"):
            self.store.mark_message_noted(mid)
        return msg["Message-ID"], sent_copy

    def last_sent(self, cid):
        """Die letzte Mail an den Absender, ohne die Eingangsbestätigung."""
        return next((m for m in reversed(self.store.messages(cid))
                     if m["direction"] == "out" and m["kind"] != "ack"), None)

    def send_text(self, cid, text, kind, seen, by_name, question_ids=(), close=False):
        """Der Text aus dem Formular, genau einmal: `seen` ist die letzte gesendete Mail, die diese
        Seite zeigte. Ging seither eine hinaus (Doppelklick, zweite Person), geht keine zweite."""
        with self.lock:
            last = self.last_sent(cid)
            if seen != str(last["id"] if last else 0):
                if last and last["text"].strip() == text.strip():
                    raise AlreadySent("Diese Antwort ist schon gesendet.")
                self.store.save_draft(cid, text, by_name, kind=kind)
                raise ValueError("Inzwischen ging schon eine Mail an den Absender hinaus, oder die Seite ist "
                                 "veraltet. Ihr Text liegt als Entwurf; bitte prüfen und noch einmal senden.")
            self.store.save_draft(cid, text, by_name, kind=kind)
            return self.send_draft(cid, by_name, question_ids=question_ids, close=close)

    def send_draft(self, cid, by_name, question_ids=(), close=False, auto=False):
        """`question_ids`: die Rückfragen, die die Person auf der Seite sah und hier stellt.
        `close`: danach den Vorgang schließen; Rückgabe (Message-ID, Kopie, Hinweis)."""
        with self.lock:
            conv = self.store.conversation(cid)
            d = self.store.draft(cid)            # unter der Sperre: ein Entwurf geht einmal hinaus
            if not conv or not d or not (d["text"] or "").strip():
                raise ValueError("Kein Entwurf zum Senden.")
            asks = d["kind"] == "frage"
            if close and self.open_children(cid):
                raise ValueError("Es sind noch Kind-Vorgänge offen.")
            mid, copy = self.send(conv, d["text"].strip() + "\n", by_name=by_name,
                                  kind=DRAFT_KINDS.get(d["kind"], "answer"), auto=auto)
            self.store.drop_draft(cid)
            self.store.update(cid, draft_hint="")
            if asks:
                for q in self.store.questions(cid, "offen"):
                    if q["id"] in question_ids:
                        self.store.set_question(q["id"], state="gesendet")
                if self.store.questions(cid, "offen"):   # kam dazu, während die Seite offen war
                    self.store.update(cid, draft_due="frage")
            hint = self.close_case(conv, by_name) if close and d["kind"] == "antwort" else ""
        return mid, copy, hint

    def open_children(self, cid):
        return [k for k in self.store.children(cid) if not k["ended"] and not (k["dropped"] or not k["number"])]

    def close_case(self, conv, by_name):
        if not conv["number"]:
            return "Es gibt noch keinen Vorgang zum Schließen."
        st, b = self.cases.close(conv["number"], "Die Antwort an den Absender ist gesendet.", by_name[:120])
        if st != 200:
            return f"Der Vorgang blieb offen ({st}): {b.get('error', '')}"[:300]
        self.store.set_case(conv["id"], status=b.get("status", ""))
        self.store.update(conv["id"], done=1)
        return ""

    # ------------------------------------------------------------- Schleife
    def step(self):
        """Ein Durchgang und dann warten -- außer es liegt schon wieder etwas da.
        Gibt zurück, ob gewartet wurde."""
        self.cycle()
        self.follow()
        with self.imap.open() as box:
            self.store.set_state("idle", "1" if "IDLE" in box.caps else "0")
            # Was während des Sortierens kam, meldet IDLE nicht: erst nachsehen
            if box.has_new(int(self.store.get_state("last_uid", "0") or 0)):
                return False
            box.idle(self.cfg.idle_seconds if "IDLE" in box.caps else self.cfg.interval)
            return True

    def run_follow(self):
        """Während das Postfach in IDLE wartet: Rückfragen und Ergebnisse der Bereiche."""
        while True:
            time.sleep(self.cfg.follow_seconds)
            try:
                self.follow()
                self.store.set_state("follow_error", "")
            except Exception as e:  # noqa: BLE001 -- nie sterben
                self.store.set_state("follow_error", f"{time.strftime('%d.%m. %H:%M')} {type(e).__name__}: {str(e)[:200]}")
                traceback.print_exc()

    def run(self):
        """IDLE mit einer Rückfallebene über UIDs (RFC-0153 §14 Befund 2): nach
        jedem Durchgang höchstens `idle_seconds` warten, dann sowieso holen."""
        fails = 0
        while True:
            try:
                self.step()
                fails = 0
            except Exception as e:  # noqa: BLE001 -- nie sterben, Fehler ohne Geheimnisse merken
                fails += 1
                self.store.set_state("last_error", f"{time.strftime('%d.%m. %H:%M')} {type(e).__name__}: "
                                     + str(e)[:200].replace(self.imap._pw or "\0", "***"))
                traceback.print_exc()
                time.sleep(min(300, 5 * 2 ** min(fails, 6)))
