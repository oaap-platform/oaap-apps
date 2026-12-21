"""Ablage der Konversationen (SQLite unter /data, Rohmails als Dateien mit Hash)."""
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
"""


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
            self.db.execute(
                "INSERT INTO messages (conv_id, direction, message_id, in_reply_to, refs, subject, "
                "from_addr, from_name, to_addrs, date, text, attachments, sha256, automatic, kind, "
                "by_name, at, imap_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (cid, direction, m.get("message_id", ""), m.get("in_reply_to", ""),
                 " ".join(m.get("references") or []), m.get("subject", ""), m.get("from_addr", ""),
                 m.get("from_name", ""), ", ".join(m.get("to") or []), m.get("date", ""),
                 m.get("text", ""), json.dumps(m.get("attachments") or [], ensure_ascii=False),
                 m.get("sha256", ""), m.get("automatic", ""), kind, by_name, now, imap_uid))
            self.db.execute("UPDATE conversations SET updated=? WHERE id=?", (now, cid))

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

    def save_draft(self, cid, text, by_name):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO drafts VALUES (?,?,?,?)",
                            (cid, text, by_name, time.time()))

    def drop_draft(self, cid):
        with self.lock, self.db:
            self.db.execute("DELETE FROM drafts WHERE conv_id=?", (cid,))
