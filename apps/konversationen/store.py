"""Ablage der Konversationen (SQLite unter /data, Rohmails als Dateien mit Hash)."""
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, number TEXT DEFAULT '', subject TEXT, partner TEXT, partner_name TEXT,
  created REAL, updated REAL, case_status TEXT DEFAULT '', queue TEXT DEFAULT '',
  case_error TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, direction TEXT, message_id TEXT,
  in_reply_to TEXT, refs TEXT, subject TEXT, from_addr TEXT, from_name TEXT, to_addrs TEXT,
  date TEXT, text TEXT, attachments TEXT, sha256 TEXT, automatic TEXT, kind TEXT,
  by_name TEXT, at REAL, imap_uid TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS messages_mid ON messages(message_id);
CREATE TABLE IF NOT EXISTS drafts (conv_id TEXT PRIMARY KEY, text TEXT, by_name TEXT, at REAL);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS seen (uid_key TEXT PRIMARY KEY, at REAL, outcome TEXT);
CREATE TABLE IF NOT EXISTS sortings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, categories TEXT, confidence REAL,
  reason TEXT, by TEXT, by_name TEXT, rule TEXT, model TEXT, hint TEXT, at REAL,
  noted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS children (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, category TEXT, queue TEXT, number TEXT DEFAULT '',
  brief TEXT DEFAULT '{}', status TEXT DEFAULT '', status_label TEXT DEFAULT '', ended INTEGER DEFAULT 0,
  outcome TEXT DEFAULT '', result TEXT DEFAULT '', error TEXT DEFAULT '', dropped INTEGER DEFAULT 0,
  at REAL, UNIQUE (conv_id, category));
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, child TEXT, qid TEXT, text TEXT, at REAL,
  state TEXT DEFAULT 'offen', reply TEXT DEFAULT '', reply_by TEXT DEFAULT '', UNIQUE (child, qid));
"""
# Spalten, die nach Stufe 1 dazukamen (eine bestehende Ablage bekommt sie nachgetragen)
COLUMNS = [("conversations", "category", "TEXT DEFAULT ''"),
           ("conversations", "sort_state", "TEXT DEFAULT ''"),
           ("conversations", "sort_tries", "INTEGER DEFAULT 0"),
           ("messages", "noted", "INTEGER DEFAULT 0"),
           # Stufe 3: Kind-Vorgänge ('' = noch anzulegen, angelegt, keine, alt), fälliger
           # Entwurf ('', frage, antwort), Ergebnisse des letzten Entwurfs, abgeschlossen
           ("conversations", "child_state", "TEXT DEFAULT ''"),
           ("conversations", "draft_due", "TEXT DEFAULT ''"),
           ("conversations", "draft_hint", "TEXT DEFAULT ''"),
           ("conversations", "result_sig", "TEXT DEFAULT ''"),
           ("conversations", "done", "INTEGER DEFAULT 0"),
           # Stufe 4: ohne einen Menschen gesendet; Nachprüfung ('' = nicht gezogen, offen, ok,
           # beanstandet); die Mail auf dem Server ('' = nicht zu löschen, warten, geloescht,
           # fehlt, bleibt)
           ("messages", "auto", "INTEGER DEFAULT 0"),
           ("messages", "review", "TEXT DEFAULT ''"),
           ("messages", "review_by", "TEXT DEFAULT ''"),
           ("messages", "review_text", "TEXT DEFAULT ''"),
           ("messages", "server", "TEXT DEFAULT ''"),
           ("messages", "server_hint", "TEXT DEFAULT ''"),
           ("drafts", "kind", "TEXT DEFAULT 'antwort'"),
           ("drafts", "source", "TEXT DEFAULT 'person'")]


class Store:
    def __init__(self, data_dir):
        self.dir = data_dir
        os.makedirs(os.path.join(data_dir, "raw"), exist_ok=True)
        self.db = sqlite3.connect(os.path.join(data_dir, "konversationen.db"),
                                  check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock, self.db:
            self.db.executescript(SCHEMA)
            for table, col, decl in COLUMNS:
                have = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
                if col not in have:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
                    if (table, col) == ("messages", "noted"):
                        # Stufe 1 schrieb jede Mail sofort in den Vorgang: nichts nachtragen
                        self.db.execute("UPDATE messages SET noted=1")
                    if (table, col) == ("conversations", "child_state"):
                        # Vor Stufe 3 einsortiert: nicht nachträglich Kind-Vorgänge anlegen;
                        # wer umsortiert, bekommt sie
                        self.db.execute("UPDATE conversations SET child_state='alt' WHERE sort_state<>''")

    # ------------------------------------------------------------ Zustand
    def get_state(self, key, default=""):
        with self.lock:
            r = self.db.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        return r["value"] if r else default

    def set_state(self, key, value):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, str(value)))

    def was_seen(self, uid_key):
        with self.lock:
            return self.db.execute("SELECT 1 FROM seen WHERE uid_key=?", (uid_key,)).fetchone() is not None

    def mark_seen(self, uid_key, outcome):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO seen VALUES (?,?,?)", (uid_key, time.time(), outcome))

    # ------------------------------------------------------------ Rohmail
    def keep_raw(self, sha, raw):
        p = os.path.join(self.dir, "raw", sha + ".eml")
        if not os.path.exists(p):
            with open(p + ".tmp", "wb") as fh:
                fh.write(raw)
            os.replace(p + ".tmp", p)
        return p

    # ------------------------------------------------------------ Konversationen
    def new_conversation(self, m):
        cid = uuid.uuid4().hex[:12]
        now = time.time()
        partner = m.get("reply_to") or m["from_addr"]
        with self.lock, self.db:
            self.db.execute("INSERT INTO conversations (id, subject, partner, partner_name, created, "
                            "updated) VALUES (?,?,?,?,?,?)",
                            (cid, m["subject"] or "(ohne Betreff)", partner, m["from_name"], now, now))
        return cid

    def conversation(self, cid):
        with self.lock:
            r = self.db.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
        return dict(r) if r else None

    def by_number(self, number):
        with self.lock:
            r = self.db.execute("SELECT * FROM conversations WHERE number=?", (number,)).fetchone()
        return dict(r) if r else None

    def by_message_ids(self, ids):
        ids = [i for i in ids if i]
        if not ids:
            return None
        with self.lock:
            r = self.db.execute(
                f"SELECT conv_id FROM messages WHERE message_id IN ({','.join('?' * len(ids))}) "
                "ORDER BY id DESC LIMIT 1", ids).fetchone()
        return self.conversation(r["conv_id"]) if r else None

    def has_message(self, message_id):
        if not message_id:
            return False
        with self.lock:
            return self.db.execute("SELECT 1 FROM messages WHERE message_id=?",
                                   (message_id,)).fetchone() is not None

    def set_case(self, cid, number="", queue="", error=None, status=""):
        """Leere Angaben lassen den Wert stehen; `error=None` lässt den Hinweis stehen."""
        with self.lock, self.db:
            self.db.execute("UPDATE conversations SET number=COALESCE(NULLIF(?,''), number), "
                            "queue=COALESCE(NULLIF(?,''), queue), case_error=COALESCE(?, case_error), "
                            "case_status=COALESCE(NULLIF(?,''), case_status) WHERE id=?",
                            (number, queue, error, status, cid))

    def without_case(self):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM conversations WHERE number='' ORDER BY created")]

    def conversations(self):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM messages WHERE conv_id=c.id) AS n, "
                "(SELECT direction FROM messages WHERE conv_id=c.id ORDER BY id DESC LIMIT 1) AS last_dir, "
                "(SELECT 1 FROM drafts WHERE conv_id=c.id AND text<>'') AS has_draft "
                "FROM conversations c ORDER BY c.updated DESC")]

    # ------------------------------------------------------------ Nachrichten
    def add_message(self, cid, direction, m, *, kind="mail", by_name="", imap_uid=""):
        now = time.time()
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO messages (conv_id, direction, message_id, in_reply_to, refs, subject, "
                "from_addr, from_name, to_addrs, date, text, attachments, sha256, automatic, kind, "
                "by_name, at, imap_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, direction, m.get("message_id", ""), m.get("in_reply_to", ""),
                 " ".join(m.get("references") or []), m.get("subject", ""), m.get("from_addr", ""),
                 m.get("from_name", ""), ", ".join(m.get("to") or []), m.get("date", ""),
                 m.get("text", ""), json.dumps(m.get("attachments") or [], ensure_ascii=False),
                 m.get("sha256", ""), m.get("automatic", ""), kind, by_name, now, imap_uid))
            self.db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, cid))
            return cur.lastrowid

    def messages(self, cid):
        with self.lock:
            rows = [dict(r) for r in self.db.execute(
                "SELECT * FROM messages WHERE conv_id=? ORDER BY id", (cid,))]
        for r in rows:
            r["attachments"] = json.loads(r["attachments"] or "[]")
            r["references"] = (r.pop("refs") or "").split()
        return rows

    def last_incoming(self, cid):
        ms = [m for m in self.messages(cid) if m["direction"] == "in"]
        return ms[-1] if ms else None

    def auto_sent_today(self, partner):
        day = time.strftime("%Y-%m-%d")
        with self.lock:
            rows = self.db.execute(
                "SELECT m.at FROM messages m JOIN conversations c ON c.id=m.conv_id "
                "WHERE m.direction='out' AND m.kind='ack' AND c.partner=?", (partner,)).fetchall()
        return any(time.strftime("%Y-%m-%d", time.localtime(r["at"])) == day for r in rows)

    # ------------------------------------------------------------ Entwürfe
    def draft(self, cid):
        with self.lock:
            r = self.db.execute("SELECT * FROM drafts WHERE conv_id=?", (cid,)).fetchone()
        return dict(r) if r else None

    def save_draft(self, cid, text, by_name, kind="antwort", source="person"):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO drafts (conv_id, text, by_name, at, kind, source) "
                            "VALUES (?,?,?,?,?,?)", (cid, text, by_name, time.time(), kind, source))

    def drop_draft(self, cid):
        with self.lock, self.db:
            self.db.execute("DELETE FROM drafts WHERE conv_id=?", (cid,))

    # ------------------------------------------------------------ Sortieren (Stufe 2)
    def add_sorting(self, cid, categories, confidence, reason, by, *, by_name="", rule="",
                    model="", hint="", state=""):
        """Jede Entscheidung ist ein Eintrag (§5); die Konversation trägt die letzte.
        `by`: regel, agent oder person (wer entschied); `state`: regel/agent = einsortiert,
        wartet = ein Mensch des Posteingangs entscheidet, mensch = von einem Menschen sortiert."""
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT INTO sortings (conv_id, categories, confidence, reason, by, by_name, rule, "
                "model, hint, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (cid, json.dumps(categories, ensure_ascii=False), confidence, reason, by, by_name,
                 rule, model, hint, time.time()))
            self.db.execute("UPDATE conversations SET category=?, sort_state=? WHERE id=?",
                            (", ".join(categories), state or by, cid))
            return cur.lastrowid

    def sortings(self, cid=None):
        with self.lock:
            q = "SELECT * FROM sortings" + (" WHERE conv_id=?" if cid else "") + " ORDER BY id"
            rows = [dict(r) for r in self.db.execute(q, (cid,) if cid else ())]
        for r in rows:
            r["categories"] = json.loads(r["categories"] or "[]")
        return rows

    def unnoted_sortings(self, cid):
        return [s for s in self.sortings(cid) if not s["noted"]]

    def mark_sorting_noted(self, sid):
        with self.lock, self.db:
            self.db.execute("UPDATE sortings SET noted=1 WHERE id=?", (sid,))

    def unsorted(self, max_tries=3):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT * FROM conversations WHERE sort_state='' AND sort_tries<? ORDER BY created",
                (max_tries,))]

    def sort_failed(self, cid, error):
        with self.lock, self.db:
            self.db.execute("UPDATE conversations SET sort_tries=sort_tries+1, case_error=? WHERE id=?",
                            (error[:300], cid))

    # ------------------------------------------------------------ Kind-Vorgänge (Stufe 3)
    def update(self, cid, **values):
        """Spalten der Konversation setzen (Namen nur aus dem Programm)."""
        with self.lock, self.db:
            self.db.execute(f"UPDATE conversations SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), cid))

    def select(self, where, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                f"SELECT * FROM conversations WHERE {where} ORDER BY created", args)]

    def add_child(self, cid, category, queue, brief):
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO children (conv_id, category, queue, brief, at) VALUES (?,?,?,?,?)",
                            (cid, category, queue, json.dumps(brief, ensure_ascii=False), time.time()))

    def children(self, cid):
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM children WHERE conv_id=? ORDER BY id", (cid,))]
        for r in rows:
            r["brief"] = json.loads(r["brief"] or "{}")
        return rows

    def update_child(self, kid, **values):
        with self.lock, self.db:
            self.db.execute(f"UPDATE children SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), kid))

    def add_question(self, cid, child, qid, text):
        """True, wenn die Rückfrage neu ist."""
        with self.lock, self.db:
            return self.db.execute("INSERT OR IGNORE INTO questions (conv_id, child, qid, text, at) "
                                   "VALUES (?,?,?,?,?)", (cid, child, str(qid), text, time.time())).rowcount > 0

    def questions(self, cid, *states):
        """offen (niemand fragte), gesendet (der Absender ist dran), weiter (die Antwort muss
        noch zum Kind), beantwortet, erledigt (das Kind braucht sie nicht mehr)."""
        with self.lock:
            rows = [dict(r) for r in self.db.execute("SELECT * FROM questions WHERE conv_id=? ORDER BY id", (cid,))]
        return [r for r in rows if not states or r["state"] in states]

    def set_question(self, qid, **values):
        with self.lock, self.db:
            self.db.execute(f"UPDATE questions SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), qid))

    def mark_message_noted(self, mid):
        with self.lock, self.db:
            self.db.execute("UPDATE messages SET noted=1 WHERE id=?", (mid,))

    # ------------------------------------------------------------ Stufe 4
    def update_message(self, mid, **values):
        with self.lock, self.db:
            self.db.execute(f"UPDATE messages SET {', '.join(k + '=?' for k in values)} WHERE id=?",
                            (*values.values(), mid))

    def select_messages(self, where="1=1", args=()):
        """Ohne die Texte: für Zählungen und Listen."""
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT id, conv_id, direction, message_id, automatic, kind, by_name, at, sha256, auto, review, "
                f"review_by, review_text, server, server_hint FROM messages WHERE {where} ORDER BY id", args)]

    def raw_ok(self, sha):
        """Liegt die Rohmail hier, unverändert?"""
        try:
            with open(os.path.join(self.dir, "raw", sha + ".eml"), "rb") as fh:
                return bool(sha) and hashlib.sha256(fh.read()).hexdigest() == sha
        except OSError:
            return False

    def sort_stats(self):
        """Für die Übersicht (§10): Stand der Konversationen und wie oft ein Mensch umsortierte.
        Stände: regel, agent (einsortiert), wartet (ein Mensch entscheidet), mensch (von
        einem Menschen sortiert), leer (noch nicht sortiert)."""
        out = {"regel": 0, "agent": 0, "wartet": 0, "mensch": 0, "": 0, "umsortiert": 0}
        with self.lock:
            for r in self.db.execute("SELECT sort_state, COUNT(*) AS n FROM conversations GROUP BY sort_state"):
                out[r["sort_state"] if r["sort_state"] in out else ""] += r["n"]
            out["umsortiert"] = self.db.execute(
                "SELECT COUNT(*) FROM sortings WHERE by='person'").fetchone()[0]
        return out
