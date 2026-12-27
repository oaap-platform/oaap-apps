"""0.43.0 (RFC-0102 Stufe 4): Anlagen eines Vorgangs -- prüfen, ablegen, ankündigen, entfernen.

Jede Anlage ist ein Eintrag im Verlauf und eine Zeile in `attachments`; die Bytes liegen unter
files/<vorgang>/<prüfsumme>. Was eine Datei ist, sagen ihre Bytes (filecheck), nie ihr Name.
Aus einer App kommen Anlagen in zwei Schritten: Der Vorgang kündigt sie an und nennt je Anlage
einen Schlüssel -- einmal, 15 Minuten, nur für diese Person. Wer was darf, entscheidet app.py.
"""
import hashlib
import json
import os
import re
import secrets
import time

from filecheck import MAX_SIDE, Refused as BadFile, clean, lines, read  # noqa: F401

PICTURES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}
TEXTS = {"text/plain": "txt", "text/markdown": "md", "text/csv": "csv", "application/json": "json"}
VIEW = "application/vnd.oaap.view+json"      # 0.44.0 (§6): die Daten einer Ansicht aus dem Chat
ENDS = {**PICTURES, **TEXTS, "application/pdf": "pdf", VIEW: "json"}
WORDS = {"image/png": "Bild", "image/jpeg": "Bild", "image/webp": "Bild", "application/pdf": "PDF",
         "text/plain": "Text", "text/markdown": "Markdown", "text/csv": "CSV", "application/json": "JSON",
         VIEW: "Ansicht"}
MAX_BYTES = 10_000_000              # D2: je Datei
MAX_TEXT = 2_000_000                # ein Text wird Zeichen für Zeichen gesäubert
CASE_BYTES = 50_000_000             # je Vorgang
FLAT = 20                           # so viele Ebenen zeigt die Seite eingerückt
MAX_COUNT = 40                      # je Vorgang
ANNOUNCE = 10                       # je Meldung aus einer App
TICKET_SECONDS = 900
NAME = 200
VIEW_ROWS, VIEW_COLUMNS = 100, 12
HEX = re.compile(r"[0-9a-f]{64}")


def size_word(n):
    return f"{n / 1_000_000:.1f} MB".replace(".", ",") if n >= 1_000_000 else f"{max(1, round(n / 1000))} KB"


def name_of(raw):
    return " ".join(clean(str(raw or "")).split())[:NAME] or "Anlage"


def check(data, name):
    """(Bytes, wie sie abgelegt werden, Typ) oder BadFile mit einem Satz."""
    if len(data) > MAX_BYTES:
        raise BadFile(f"Eine Anlage hat höchstens {size_word(MAX_BYTES)}.")
    if data[:5] == b"%PDF-":
        if b"%%EOF" not in data[-2048:]:
            raise BadFile("Diese PDF ist beschädigt oder unvollständig.")
        return data, "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff" or data[:4] == b"RIFF":
        got, kind, _size = read(data)
        return got, kind
    if len(data) > MAX_TEXT:
        raise BadFile(f"Ein Text hat höchstens {size_word(MAX_TEXT)}.")
    try:
        if b"\0" in data:
            raise ValueError
        text = lines(data.decode("utf-8-sig"))
    except ValueError:
        raise BadFile("Diese Datei geht hier nicht. Anlagen sind Bilder (PNG, JPEG, WebP), PDF, Text, "
                      "Markdown, CSV und JSON.") from None
    if not text:
        raise BadFile("Diese Datei ist leer.")
    end = name.lower().rsplit(".", 1)[-1]
    kind = {"md": "text/markdown", "markdown": "text/markdown", "csv": "text/csv",
            "json": "application/json"}.get(end, "text/plain")
    if kind == "application/json":
        try:
            json.loads(text)
        except (ValueError, RecursionError):
            kind = "text/plain"
    return text.encode("utf-8"), kind


def readable(v):
    """Daten zum Lesen: eingerückt, solange sie flach sind. Jede Ebene rückt jede Zeile darunter weiter ein:
    194 KB in 900 Ebenen wurden so eine Seite von 88 MB (CS 1350). Tieferes steht darum in einer Zeile."""
    level = [v]
    for _ in range(FLAT):
        level = [x for y in level if isinstance(y, (dict, list)) for x in (y.values() if isinstance(y, dict) else y)]
        if not level:
            break
    try:
        return json.dumps(v, ensure_ascii=False, indent=None if level else 1)
    except RecursionError:
        return "Zu tief verschachtelt, um es hier zu zeigen."


def view_of(data):
    """Die Daten einer Ansicht oder None, wenn das keine sind."""
    try:
        d = json.loads(data)
    except (ValueError, RecursionError):
        return None
    ok = (isinstance(d, dict) and {"tool", "view", "result"} <= set(d) <= {"tool", "view", "result", "arguments"}
          and isinstance(d["tool"], str) and isinstance(d["view"], str) and d["view"].startswith("ui://")
          and isinstance(d["result"], dict))
    return d if ok else None


def view_table(result):
    """(Kopf, Zeilen, Zahl aller Zeilen), wenn das Ergebnis eine Liste gleichartiger Sätze ist, sonst None."""
    got = result.get("structuredContent")
    if got is None:
        try:
            got = json.loads(next(p["text"] for p in result.get("content") or [] if p.get("type") == "text"))
        except (StopIteration, ValueError, RecursionError, AttributeError, KeyError, TypeError):
            return None
    if isinstance(got, dict):
        lists = [v for v in got.values() if isinstance(v, list) and v]
        got = lists[0] if len(lists) == 1 else None
    if not isinstance(got, list) or not got or not all(isinstance(r, dict) for r in got):
        return None
    head = list(dict.fromkeys(k for r in got[:VIEW_ROWS] for k in r))
    if not head or len(head) > VIEW_COLUMNS:
        return None
    cell = lambda v: "" if v is None else v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)  # noqa: E731
    try:
        return head, [[cell(r.get(k)) for k in head] for r in got[:VIEW_ROWS]], len(got)
    except RecursionError:
        return None


def download_name(name, kind):
    """Die Endung kommt vom geprüften Typ: aus „x.html“ mit Text darin wird „x.html.txt“."""
    end = ENDS.get(kind, "bin")
    stem = re.sub(r'[\\/:*?"<>|]', "_", name)
    known = {"jpg": ("jpg", "jpeg"), "md": ("md", "markdown")}.get(end, (end,))
    return stem if stem.lower().rsplit(".", 1)[-1] in known and "." in stem else f"{stem}.{end}"


class Gone(Exception):
    """Ein Schlüssel, der schon benutzt oder abgelaufen ist."""


class Files:
    def __init__(self, store, root, refused):
        self.s, self.root, self.refused = store, root, refused
        with store.lock, store.db:
            store.db.executescript("""
            CREATE TABLE IF NOT EXISTS attachments (
                id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT NOT NULL, entry INTEGER NOT NULL,
                actor TEXT NOT NULL, sha256 TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
                size INTEGER NOT NULL, state TEXT NOT NULL, ticket TEXT NOT NULL DEFAULT '',
                until REAL NOT NULL DEFAULT 0);
            CREATE INDEX IF NOT EXISTS attachments_case ON attachments(case_id);
            """)
            if "origin" not in {r[1] for r in store.db.execute("PRAGMA table_info(attachments)")}:
                store.db.execute("ALTER TABLE attachments ADD COLUMN origin TEXT NOT NULL DEFAULT ''")

    def _path(self, cid, sha):
        return os.path.join(self.root, cid, sha)

    def rows_in(self, cid):
        """In der Sperre: {Eintrag: Zeile}."""
        return {r["entry"]: dict(r) for r in self.s.db.execute(
            "SELECT id, case_id, entry, actor, sha256, name, type, size, state, until, origin FROM attachments "
            "WHERE case_id=? ORDER BY id", (cid,))}

    def _room_in(self, cid, size, count=1):
        n, used = self.s.db.execute("SELECT COUNT(*), COALESCE(SUM(size), 0) FROM attachments WHERE case_id=? "
                                    "AND state != 'removed'", (cid,)).fetchone()
        if n + count > MAX_COUNT:
            raise self.refused(f"Ein Vorgang trägt höchstens {MAX_COUNT} Anlagen.")
        if used + size > CASE_BYTES:
            raise self.refused(f"Die Anlagen eines Vorgangs haben zusammen höchstens {size_word(CASE_BYTES)}.")

    def _write(self, cid, sha, data):
        path = self._path(cid, sha)
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = f"{path}.{secrets.token_hex(4)}.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)

    def _line_in(self, cid, actor, actor_name, row, internal=False):
        self.s._entry(cid, actor, actor_name, "attachment",
                      f"Anlage „{row['name']}“ ({WORDS.get(row['type'], 'Datei')}, {size_word(row['size'])})",
                      internal=internal)
        seq = self.s.db.execute("SELECT MAX(seq) FROM entries WHERE case_id=?", (cid,)).fetchone()[0]
        self.s.db.execute(
            "INSERT INTO attachments (case_id, entry, actor, sha256, name, type, size, state, ticket, until, origin) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (cid, seq, actor, row["sha256"], row["name"], row["type"], row["size"], row["state"],
             row.get("ticket", ""), row.get("until", 0), row.get("origin", "")))

    def add(self, c, actor, actor_name, raw_name, data, internal=False):
        """Eine Anlage von der Seite des Vorgangs. Kommt sie von der meldenden Person auf eine
        Rückfrage, geht der Vorgang zurück „in Arbeit“ wie bei einem Kommentar."""
        name = name_of(raw_name)
        try:
            data, kind = check(data, name)
        except BadFile as e:
            raise self.refused(str(e)) from None
        sha = hashlib.sha256(data).hexdigest()
        with self.s.lock, self.s.db:
            self._room_in(c["id"], len(data))
            self._write(c["id"], sha, data)
            self._line_in(c["id"], actor, actor_name, {"sha256": sha, "name": name, "type": kind,
                                                       "size": len(data), "state": "here"}, internal)
            self.s._reporter_answered(c, actor, internal)

    def announced(self, raw):
        """Die Liste aus einer Meldung, geprüft -- bevor der Vorgang entsteht."""
        if raw in (None, []):
            return []
        if not isinstance(raw, list) or len(raw) > ANNOUNCE:
            raise self.refused(f"Eine Meldung trägt höchstens {ANNOUNCE} Anlagen.")
        out = []
        for a in raw:
            if not (isinstance(a, dict) and a.get("type") in ENDS and HEX.fullmatch(str(a.get("sha256") or ""))
                    and type(a.get("size")) is int and 0 < a["size"] <= MAX_BYTES):
                raise self.refused("Eine angekündigte Anlage ist unvollständig oder von einer Art, die hier nicht geht.")
            out.append({"name": name_of(a.get("name")), "type": a["type"], "size": a["size"], "sha256": a["sha256"],
                        # §5: nur eine Angabe der App, aus der die Meldung kommt
                        "origin": name_of(a.get("by") or "KI")[:80] if a.get("origin") == "ai" else ""})
        if len({a["sha256"] for a in out}) != len(out):
            raise self.refused("Eine Anlage steht doppelt in der Meldung.")
        if sum(a["size"] for a in out) > CASE_BYTES:
            raise self.refused(f"Die Anlagen eines Vorgangs haben zusammen höchstens {size_word(CASE_BYTES)}.")
        return out

    def announce(self, cid, actor, actor_name, rows, now=None):
        """Schritt 1: je Anlage ein Eintrag und ein Schlüssel. Abgelegt ist nur dessen Prüfsumme."""
        out, until = [], (now or time.time()) + TICKET_SECONDS
        with self.s.lock, self.s.db:
            for a in rows:
                t = secrets.token_urlsafe(32)
                self._line_in(cid, actor, actor_name, dict(
                    a, state="announced", ticket=hashlib.sha256(t.encode()).hexdigest(), until=until))
                out.append({"sha256": a["sha256"], "token": t})
        return out

    def ticket(self, token):
        with self.s.lock:
            r = self.s.db.execute("SELECT * FROM attachments WHERE ticket=?",
                                  (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return dict(r) if r else None

    def arrive(self, row, data, now=None):
        """Schritt 2: genau die angekündigten Bytes, einmal, in der Frist."""
        if row["state"] != "announced" or row["until"] < (now or time.time()):
            raise Gone
        try:
            data, kind = check(data, "x." + ENDS[row["type"]])
        except BadFile as e:
            raise self.refused(str(e)) from None
        if row["type"] == VIEW and view_of(data):
            kind = VIEW
        if (hashlib.sha256(data).hexdigest(), len(data), kind) != (row["sha256"], row["size"], row["type"]):
            raise self.refused("Das ist nicht die angekündigte Anlage.")
        with self.s.lock, self.s.db:
            if not self.s.db.execute("UPDATE attachments SET state='here' WHERE id=? AND state='announced'",
                                     (row["id"],)).rowcount:
                raise Gone
            self._write(row["case_id"], row["sha256"], data)

    def bytes_of(self, row):
        if row["state"] != "here":
            return None
        try:
            with open(self._path(row["case_id"], row["sha256"]), "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def forget_in(self, cid, person):
        """Q6/D8, in der Sperre: Anlagen der meldenden Person fallen weg; Prüfsumme, Art und Größe
        bleiben. Erst die Dateien, dann der Vermerk: Bricht es ab, holt der nächste Lauf es nach.
        False, wenn sich eine Datei nicht entfernen ließ."""
        rows = self.s.db.execute("SELECT id, entry, actor, sha256, type, size FROM attachments WHERE case_id=? "
                                 "AND state!='removed'", (cid,)).fetchall()
        keep = {r["sha256"] for r in rows if r["actor"] != person}
        mine = [r for r in rows if r["actor"] == person]
        for sha in {r["sha256"] for r in mine} - keep:
            try:
                os.remove(self._path(cid, sha))
            except FileNotFoundError:
                pass
            except OSError as e:
                print(f"Löschfrist: Anlage nicht entfernt: {e}", flush=True)
                return False
        for r in mine:
            self.s.db.execute("UPDATE attachments SET name='', actor='', ticket='', state='removed' WHERE id=?",
                              (r["id"],))
            self.s.db.execute("UPDATE entries SET text=? WHERE seq=?",
                              (f"Anlage ({WORDS.get(r['type'], 'Datei')}, {size_word(r['size'])}), entfernt", r["entry"]))
        return True
