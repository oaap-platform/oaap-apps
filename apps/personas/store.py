"""Datenhaltung der Personas (RFC-0157 §3, §6.2): SQLite auf /data.

Ein Zähler für alles: jede Änderung bekommt die nächste Nummer (`changes.seq`). Sie ist
zugleich die Revision des Objekts (ETag) und die Stelle, ab der ein Partner weiterliest
(cursor). AUTOINCREMENT vergibt keine Nummer zweimal, auch nicht nach Löschen und
Neuanlegen unter derselben Kennung.
"""
import contextlib
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import unicodedata
from datetime import datetime, timedelta, timezone

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}\Z")
EMOTION = re.compile(r"[a-z][a-z0-9-]{0,30}\Z")
MAX_TEXT, MAX_ENTRIES, MAX_PAYLOAD, MAX_ALIASES = 4000, 2000, 512 * 1024, 50
MARKER_DAYS = 180
PACKED = re.compile(r"-(?:gzip|zstd|br|deflate)\Z")
STATUS = ("open", "proposed", "confirmed", "withdrawn")
# Herkunft auf dem Server ↔ die drei Werte von BDT (§6.3)
TO_BDT = {"bdt-profile": "profile", "bdt-ai": "ai", "bdt-user": "user", "expert": "user", "wiki": "user",
          "page": "user"}
FROM_BDT = {"profile": "bdt-profile", "ai": "bdt-ai", "user": "bdt-user"}
# Was der Client an einem Eintrag bestimmt; alles, was der Server führt, wird übergangen und genannt.
ENTRY_SERVER = ("serverOrigin", "author", "place", "revision", "changedAt", "changedBy", "statusHistory", "asked",
                "askedAfter", "wiki")
ENTRY_KNOWN = ("id", "question", "answer", "aliases", "categoryId", "parentId", "origin", "confirmed", "status",
               "creativity", "createdAt", "updatedAt")
# Umschlag von BDT: eigene Buchführung, womöglich Namen echter Personen (E3)
ENVELOPE = ("id", "name", "description", "tags", "classification", "payload")

SCHEMA = """
CREATE TABLE IF NOT EXISTS changes(seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, persona TEXT, id TEXT,
  deleted INTEGER, at TEXT, who TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS changes_obj ON changes(kind, persona, id);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS personas(id TEXT PRIMARY KEY, name TEXT, description TEXT, tags TEXT, classification TEXT,
  payload TEXT, rev INTEGER, changed_at TEXT, changed_by TEXT);
CREATE TABLE IF NOT EXISTS figures(persona TEXT, emotion TEXT, type TEXT, data BLOB, sha TEXT, rev INTEGER,
  PRIMARY KEY(persona, emotion));
CREATE TABLE IF NOT EXISTS entries(persona TEXT, id TEXT, question TEXT, norm TEXT, answer TEXT, aliases TEXT,
  category TEXT, parent TEXT, status TEXT, origin TEXT, creativity TEXT, author TEXT, place TEXT, after TEXT,
  created TEXT, updated TEXT, extra TEXT, rev INTEGER, changed_at TEXT, changed_by TEXT, PRIMARY KEY(persona, id));
CREATE TABLE IF NOT EXISTS status_history(persona TEXT, entry TEXT, at TEXT, status TEXT, who TEXT);
CREATE INDEX IF NOT EXISTS history_entry ON status_history(persona, entry);
CREATE TABLE IF NOT EXISTS asked(persona TEXT, entry TEXT, place TEXT, n INTEGER, first TEXT, last TEXT,
  PRIMARY KEY(persona, entry, place));
CREATE TABLE IF NOT EXISTS places(key TEXT PRIMARY KEY, label TEXT, ref TEXT, rev INTEGER);
CREATE TABLE IF NOT EXISTS codes(id TEXT PRIMARY KEY, persona TEXT, place TEXT, kind TEXT, valid_from TEXT,
  valid_until TEXT, locked INTEGER, history INTEGER, days INTEGER, rev INTEGER);
CREATE TABLE IF NOT EXISTS people(uid TEXT PRIMARY KEY, user TEXT, name TEXT, show_name INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS experts(persona TEXT, user TEXT, uid TEXT, state TEXT, at TEXT, by TEXT,
  PRIMARY KEY(persona, user));
CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, code TEXT, persona TEXT, place TEXT, started TEXT,
  last TEXT, until TEXT);
CREATE TABLE IF NOT EXISTS turns(conv TEXT, n INTEGER, at TEXT, question TEXT, answer TEXT, kind TEXT, basis TEXT,
  PRIMARY KEY(conv, n));
CREATE TABLE IF NOT EXISTS stats(day TEXT, code TEXT, persona TEXT, place TEXT, kind TEXT, n INTEGER,
  PRIMARY KEY(day, code, persona, place, kind));
CREATE TABLE IF NOT EXISTS asks(day TEXT, persona TEXT, place TEXT, entry TEXT, how TEXT, n INTEGER,
  PRIMARY KEY(day, persona, place, entry, how));
CREATE TABLE IF NOT EXISTS audit(at TEXT, who TEXT, what TEXT);
CREATE TABLE IF NOT EXISTS wiki_links(id INTEGER PRIMARY KEY AUTOINCREMENT, persona TEXT, system TEXT, store TEXT,
  book TEXT, path TEXT, title TEXT, uid TEXT, at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS wiki_pages(link INTEGER, path TEXT, title TEXT, url TEXT, revision TEXT, at TEXT,
  PRIMARY KEY(link, path));
CREATE TABLE IF NOT EXISTS wiki_passages(id INTEGER PRIMARY KEY AUTOINCREMENT, link INTEGER, path TEXT, head TEXT,
  text TEXT);
CREATE INDEX IF NOT EXISTS passages_page ON wiki_passages(link, path);
CREATE TABLE IF NOT EXISTS wiki_target(persona TEXT PRIMARY KEY, system TEXT, store TEXT, book TEXT, uid TEXT, at TEXT,
  open INTEGER);
CREATE TABLE IF NOT EXISTS wiki_out(persona TEXT, category TEXT, path TEXT, title TEXT, revision TEXT, entries TEXT,
  at TEXT, PRIMARY KEY(persona, category));
CREATE TABLE IF NOT EXISTS wiki_proposals(id INTEGER PRIMARY KEY AUTOINCREMENT, persona TEXT, category TEXT, kind TEXT,
  entry TEXT, parent TEXT, question TEXT, answer TEXT, who TEXT, url TEXT, at TEXT, state TEXT, key TEXT);
CREATE TABLE IF NOT EXISTS room(persona TEXT PRIMARY KEY, doc TEXT);
CREATE TABLE IF NOT EXISTS sounds(persona TEXT, id TEXT, who TEXT, text TEXT, seconds REAL, data BLOB, PRIMARY KEY(persona, id));
"""


class Problem(Exception):
    """Ein Aufruf, der so nicht geht: Code, Satz und wahlweise der aktuelle Stand."""

    def __init__(self, code, text, current=None):
        super().__init__(text)
        self.code, self.text, self.current = code, text, current


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day(offset=0):
    return (datetime.now(timezone.utc) + timedelta(days=offset)).strftime("%Y-%m-%d")


def norm(text):
    """Gleiche Frage trotz Groß-/Kleinschreibung, Satzzeichen und Leerraum (§4 Schritt 1)."""
    t = unicodedata.normalize("NFKC", text or "").casefold()
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def dumps(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def text_of(v, what, limit=MAX_TEXT, need=False):
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise Problem(422, f"{what} muss ein Text sein.")
    v = v.strip()
    if len(v) > limit:
        raise Problem(422, f"{what} hat mehr als {limit} Zeichen.")
    if need and not v:
        raise Problem(422, f"{what} fehlt.")
    return v


def valid_id(v, what="Kennung"):
    if not isinstance(v, str) or not ID.match(v):
        raise Problem(422, f"{what} ist ungültig: Buchstaben, Ziffern, Punkt, Doppelpunkt, - und _, höchstens 100.")
    return v


def moment(v, what):
    """Eine Zeit mit Zone → UTC-Text; leer bleibt leer."""
    if v in (None, ""):
        return ""
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        raise Problem(422, f"{what} ist keine Zeit wie 2027-01-15T08:00:00Z.") from None
    if t.tzinfo is None:
        raise Problem(422, f"{what} braucht eine Zeitzone, etwa Z.")
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def precondition(current, match, none_match):
    """§6.2: Schreiben braucht If-Match, Anlegen If-None-Match: *. `current`: Objekt mit rev oder None."""
    if match is None and none_match is None:
        raise Problem(428, "If-Match (ändern) oder If-None-Match: * (anlegen) fehlt.")
    if none_match is not None:
        if none_match.strip() != "*":
            raise Problem(400, "If-None-Match kennt hier nur *.")
        if current is not None:
            raise Problem(412, "Das gibt es schon.", current)
    if match is not None:
        # Das Gateway hängt an den ETag einer komprimierten Antwort die Packart: "111-zstd".
        tags = [PACKED.sub("", t.strip().removeprefix("W/").strip('"')) for t in match.split(",")]
        if current is None:
            raise Problem(412, "Das gibt es nicht (mehr).")
        if str(current["revision"]) not in tags:
            raise Problem(412, "Der Stand ist veraltet.", current)


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=20)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        # 0.2.0: aus welcher Wiki-Seite ein Eintrag stammt (JSON: system, store, path, title, url, revision)
        if "wiki" not in {c["name"] for c in self.db.execute("PRAGMA table_info(entries)")}:
            self.db.execute("ALTER TABLE entries ADD COLUMN wiki TEXT NOT NULL DEFAULT ''")
        self.depth = 0

    @contextlib.contextmanager
    def tx(self, dry=False):
        """Eine Änderung ganz oder gar nicht. `dry`: alles prüfen, nichts behalten."""
        with self.lock:
            name = f"s{self.depth}"
            self.db.execute("BEGIN IMMEDIATE" if not self.depth else f"SAVEPOINT {name}")
            self.depth += 1
            ok = False
            try:
                yield
                ok = not dry
            finally:
                self.depth -= 1
                if self.depth:
                    self.db.execute(f"RELEASE {name}" if ok else f"ROLLBACK TO {name}")
                    if not ok:
                        self.db.execute(f"RELEASE {name}")
                else:
                    self.db.execute("COMMIT" if ok else "ROLLBACK")

    def rows(self, sql, *a):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, a).fetchall()]

    def one(self, sql, *a):
        r = self.rows(sql, *a)
        return r[0] if r else None

    def bump(self, kind, persona, oid, who, deleted=False):
        self.db.execute("DELETE FROM changes WHERE kind=? AND persona=? AND id=?", (kind, persona, oid))
        return self.db.execute("INSERT INTO changes(kind, persona, id, deleted, at, who) VALUES(?,?,?,?,?,?)",
                               (kind, persona, oid, int(deleted), now(), who)).lastrowid

    # ------------------------------------------------------------ Personas
    def persona_doc(self, r):
        figs = self.rows("SELECT emotion, rev, sha FROM figures WHERE persona=? ORDER BY emotion", r["id"])
        return {"id": r["id"], "name": r["name"], "description": r["description"], "tags": json.loads(r["tags"]),
                "classification": r["classification"], "payload": json.loads(r["payload"]), "revision": r["rev"],
                "changedAt": r["changed_at"], "changedBy": r["changed_by"],
                "figures": [f["emotion"] for f in figs],
                "figureRevisions": {f["emotion"]: {"revision": f["rev"], "sha256": f["sha"]} for f in figs}}

    def persona(self, pid):
        r = self.one("SELECT * FROM personas WHERE id=?", pid)
        return self.persona_doc(r) if r else None

    def personas(self):
        return [self.persona_doc(r) for r in self.rows("SELECT * FROM personas ORDER BY name COLLATE NOCASE")]

    def put_persona(self, pid, doc, who, match=None, none_match=None):
        """→ (neu?, Dokument, übergangene Felder)"""
        valid_id(pid)
        if not isinstance(doc, dict):
            raise Problem(422, "Der Rumpf muss ein JSON-Objekt sein.")
        with self.tx():
            cur = self.persona(pid)
            precondition(cur, match, none_match)
            if doc.get("id") not in (None, pid):
                raise Problem(422, "Die id im Rumpf ist eine andere als in der Adresse.")
            ignored = sorted(k for k in doc if k not in ENVELOPE)
            old = cur or {"name": "", "description": "", "tags": [], "classification": "", "payload": {}}
            new = {"name": text_of(doc.get("name", old["name"]), "name", 200, True),
                   "description": text_of(doc.get("description", old["description"]), "description"),
                   "classification": text_of(doc.get("classification", old["classification"]), "classification", 100)}
            tags = doc.get("tags", old["tags"]) or []
            if not isinstance(tags, list) or len(tags) > 50 or not all(isinstance(t, str) and len(t) <= 100 for t in tags):
                raise Problem(422, "tags muss eine Liste von höchstens 50 kurzen Texten sein.")
            payload = doc.get("payload", old["payload"]) or {}
            if not isinstance(payload, dict):
                raise Problem(422, "payload muss ein Objekt sein.")
            iv = payload.get("interview")
            if isinstance(iv, dict) and "entries" in iv:
                payload = dict(payload, interview={k: v for k, v in iv.items() if k != "entries"})
                ignored.append("payload.interview.entries")
            raw = dumps(payload)
            if len(raw.encode()) > MAX_PAYLOAD:
                raise Problem(413, f"payload ist größer als {MAX_PAYLOAD // 1024} KB.")
            new.update(tags=tags, payload=payload)
            if cur and all(cur[k] == new[k] for k in new):
                return False, cur, ignored
            rev = self.bump("persona", "", pid, who)
            self.db.execute("INSERT OR REPLACE INTO personas VALUES(?,?,?,?,?,?,?,?,?)",
                            (pid, new["name"], new["description"], dumps(tags), new["classification"], raw, rev,
                             now(), who))
            return cur is None, self.persona(pid), ignored

    def delete_persona(self, pid, who, match=None, force=False):
        with self.tx():
            cur = self.persona(pid)
            if not cur:
                raise Problem(404, "Diese Persona gibt es nicht.")
            if not force:
                precondition(cur, match, None)
            for c in self.rows("SELECT id FROM codes WHERE persona=?", pid):
                self.bump("code", "", c["id"], who, True)
            self.db.execute("DELETE FROM turns WHERE conv IN (SELECT id FROM conversations WHERE persona=?)", (pid,))
            for t in ("wiki_pages", "wiki_passages"):
                self.db.execute(f"DELETE FROM {t} WHERE link IN (SELECT id FROM wiki_links WHERE persona=?)", (pid,))
            for t in ("conversations", "codes", "experts", "asked", "status_history", "entries", "figures", "stats",
                      "wiki_links", "wiki_target", "wiki_out", "wiki_proposals", "room", "sounds"):
                self.db.execute(f"DELETE FROM {t} WHERE persona=?", (pid,))
            # Die Marke der Persona steht für alles darin.
            self.db.execute("DELETE FROM changes WHERE persona=?", (pid,))
            self.db.execute("DELETE FROM personas WHERE id=?", (pid,))
            self.bump("persona", "", pid, who, True)

    # ------------------------------------------------------------- Figuren
    def figure(self, pid, emotion):
        return self.one("SELECT * FROM figures WHERE persona=? AND emotion=?", pid, emotion)

    def best_figure(self, pid, *wanted):
        """Die erste vorhandene der gewünschten, sonst default, sonst irgendeine."""
        have = {r["emotion"]: r["rev"] for r in self.rows(
            "SELECT emotion, rev FROM figures WHERE persona=? ORDER BY emotion", pid)}
        for e in (*wanted, "default", *have):
            if e in have:
                return e, have[e]
        return None

    def figure_doc(self, f):
        return {"emotion": f["emotion"], "type": f["type"], "bytes": len(f["data"]), "sha256": f["sha"],
                "revision": f["rev"]}

    def put_figure(self, pid, emotion, kind, data, who, match=None, none_match=None):
        if not EMOTION.match(emotion):
            raise Problem(422, "Der Name der Emotion ist ungültig: Kleinbuchstaben, Ziffern und -.")
        with self.tx():
            if not self.persona(pid):
                raise Problem(404, "Diese Persona gibt es nicht.")
            cur = self.figure(pid, emotion)
            precondition(self.figure_doc(cur) if cur else None, match, none_match)
            sha = hashlib.sha256(data).hexdigest()
            if cur and cur["sha"] == sha:
                return False, self.figure_doc(cur)
            if not cur and self.one("SELECT COUNT(*) n FROM figures WHERE persona=?", pid)["n"] >= 40:
                raise Problem(422, "Mehr als 40 Figuren je Persona gehen nicht.")
            rev = self.bump("figure", pid, emotion, who)
            self.db.execute("INSERT OR REPLACE INTO figures VALUES(?,?,?,?,?,?)", (pid, emotion, kind, data, sha, rev))
            return cur is None, self.figure_doc(self.figure(pid, emotion))

    def delete_figure(self, pid, emotion, who, match=None):
        with self.tx():
            cur = self.figure(pid, emotion)
            if not cur:
                raise Problem(404, "Diese Figur gibt es nicht.")
            precondition(self.figure_doc(cur), match, None)
            if emotion == "default" and self.one("SELECT COUNT(*) n FROM figures WHERE persona=?", pid)["n"] > 1:
                raise Problem(409, "default bleibt, solange es andere Figuren gibt.")
            self.db.execute("DELETE FROM figures WHERE persona=? AND emotion=?", (pid, emotion))
            self.bump("figure", pid, emotion, who, True)

    # ------------------------------------------------------------ Einträge
    def author_name(self, author):
        """„person:<uid>“ → Name; ein Client steht mit seinem Namen da."""
        if author.startswith("person:"):
            p = self.one("SELECT name FROM people WHERE uid=?", author[7:])
            return p["name"] if p else "ehemaliger Experte"
        return author

    def entry_doc(self, r, full=True):
        d = dict(json.loads(r["extra"]))
        d.update({"id": r["id"], "question": r["question"], "answer": r["answer"], "aliases": json.loads(r["aliases"]),
                  "categoryId": r["category"] or None, "parentId": r["parent"] or None,
                  "origin": TO_BDT[r["origin"]], "confirmed": r["status"] == "confirmed",
                  "creativity": json.loads(r["creativity"]), "createdAt": r["created"], "updatedAt": r["updated"],
                  "status": r["status"], "serverOrigin": r["origin"], "author": self.author_name(r["author"]),
                  "place": r["place"] or None, "askedAfter": r["after"] or None, "revision": r["rev"],
                  "changedAt": r["changed_at"], "changedBy": self.author_name(r["changed_by"]),
                  "wiki": {k: x for k, x in json.loads(r["wiki"]).items() if k in ("title", "url", "revision")}
                  if r["wiki"] else None})
        if full:
            d["statusHistory"] = [{"at": h["at"], "status": h["status"], "by": self.author_name(h["who"])}
                                  for h in self.rows("SELECT * FROM status_history WHERE persona=? AND entry=? "
                                                     "ORDER BY rowid", r["persona"], r["id"])]
            a = self.rows("SELECT * FROM asked WHERE persona=? AND entry=? ORDER BY place", r["persona"], r["id"])
            if a:
                d["asked"] = {"count": sum(x["n"] for x in a), "places": {x["place"]: x["n"] for x in a},
                              "first": min(x["first"] for x in a), "last": max(x["last"] for x in a)}
        return d

    def entry_row(self, pid, eid):
        return self.one("SELECT * FROM entries WHERE persona=? AND id=?", pid, eid)

    def entry(self, pid, eid):
        r = self.entry_row(pid, eid)
        return self.entry_doc(r) if r else None

    def entries(self, pid, status=None, full=True):
        rs = self.rows("SELECT * FROM entries WHERE persona=? ORDER BY rowid", pid)
        return [self.entry_doc(r, full) for r in rs if not status or r["status"] == status]

    def write_entry(self, pid, eid, f, who):
        """Schreibt die Felder `f` (Spaltennamen) und führt Revision und Statusverlauf."""
        old = self.entry_row(pid, eid)
        base = {"question": "", "answer": "", "aliases": "[]", "category": "", "parent": "", "status": "open",
                "origin": "page", "creativity": "null", "author": who, "place": "", "after": "", "created": now(),
                "updated": now(), "extra": "{}", "wiki": ""}
        r = {**(old or base), **f}
        r["norm"] = norm(r["question"])
        cols = ("question", "norm", "answer", "aliases", "category", "parent", "status", "origin", "creativity",
                "author", "place", "after", "created", "updated", "extra", "wiki")
        if old and all(old[c] == r[c] for c in cols):
            return
        if not old and self.one("SELECT COUNT(*) n FROM entries WHERE persona=?", pid)["n"] >= MAX_ENTRIES:
            raise Problem(422, f"Mehr als {MAX_ENTRIES} Einträge je Persona gehen nicht.")
        rev = self.bump("entry", pid, eid, who)
        self.db.execute(
            f"INSERT INTO entries(persona, id, {', '.join(cols)}, rev, changed_at, changed_by) "
            f"VALUES({','.join('?' * (len(cols) + 5))}) ON CONFLICT(persona, id) DO UPDATE SET "
            + ", ".join(f"{c}=excluded.{c}" for c in (*cols, "rev", "changed_at", "changed_by")),
            (pid, eid, *[r[c] for c in cols], rev, now(), who))
        if not old or old["status"] != r["status"]:
            self.db.execute("INSERT INTO status_history VALUES(?,?,?,?,?)", (pid, eid, now(), r["status"], who))

    def put_entry(self, pid, eid, doc, who, match=None, none_match=None):
        """Ein Eintrag vom Client, in seiner Sprache (§6.3). → (neu?, Dokument, übergangen)

        Was fehlt, bleibt, wie es ist. `status` bestimmt der Server aus Antwort und
        `confirmed`; der Client kann nur zurückziehen (withdrawn) und das wieder aufheben."""
        valid_id(eid, "Die Kennung des Eintrags")
        if not isinstance(doc, dict):
            raise Problem(422, "Der Eintrag muss ein JSON-Objekt sein.")
        with self.tx():
            if not self.one("SELECT 1 FROM personas WHERE id=?", pid):
                raise Problem(404, "Diese Persona gibt es nicht.")
            old = self.entry_row(pid, eid)
            cur = self.entry_doc(old) if old else None
            precondition(cur, match, none_match)
            if doc.get("id") not in (None, eid):
                raise Problem(422, "Die id im Eintrag ist eine andere als in der Adresse.")
            # Genannt wird nur, was wirklich verloren ginge: der unveränderte Rücklauf ist still.
            ignored = sorted(k for k in ENTRY_SERVER if k in doc and doc[k] != (cur or {}).get(k))
            f = {}
            if "question" in doc or not old:
                f["question"] = text_of(doc.get("question"), "question", need=True)
            if "answer" in doc:
                f["answer"] = text_of(doc["answer"], "answer")
            if "aliases" in doc:
                al = doc["aliases"] or []
                if not isinstance(al, list) or len(al) > MAX_ALIASES:
                    raise Problem(422, f"aliases muss eine Liste von höchstens {MAX_ALIASES} Texten sein.")
                f["aliases"] = dumps([t for t in (text_of(a, "Ein Alias", 500) for a in al) if t])
            for k, col in (("categoryId", "category"), ("parentId", "parent")):
                if k in doc:
                    f[col] = valid_id(doc[k], k) if doc[k] else ""
            if f.get("parent") == eid:
                raise Problem(422, "Ein Eintrag kann nicht seine eigene Folgefrage sein.")
            if "creativity" in doc:
                f["creativity"] = dumps(doc["creativity"])
            for k, col in (("createdAt", "created"), ("updatedAt", "updated")):
                if doc.get(k):
                    f[col] = text_of(doc[k], k, 40)
            extra = {**json.loads(old["extra"] if old else "{}"),
                     **{k: v for k, v in doc.items() if k not in ENTRY_KNOWN and k not in ENTRY_SERVER}}
            f["extra"] = dumps({k: v for k, v in extra.items() if v is not None})    # null entfernt das Feld
            if len(f["extra"]) > 20000 or len(f.get("creativity", "")) > 2000:
                raise Problem(422, "Die übrigen Felder des Eintrags sind zusammen zu groß.")
            if "origin" in doc:
                if doc["origin"] not in FROM_BDT:
                    raise Problem(422, "origin muss profile, ai oder user sein.")
                if not old or TO_BDT[old["origin"]] != doc["origin"]:
                    f["origin"] = FROM_BDT[doc["origin"]]
            elif not old:
                f["origin"] = "bdt-user"
            st, answer = doc.get("status"), f.get("answer", old["answer"] if old else "")
            if st is not None and st not in STATUS:
                raise Problem(422, "status muss open, proposed, confirmed oder withdrawn sein.")
            was = old["status"] if old else ""
            confirmed = doc.get("confirmed", was == "confirmed")
            if not isinstance(confirmed, bool):
                raise Problem(422, "confirmed muss true oder false sein.")
            if st == "withdrawn" or (was == "withdrawn" and st is None):
                f["status"] = "withdrawn"
            else:
                f["status"] = "open" if not answer else "confirmed" if confirmed else "proposed"
            if not old or "answer" in f and f["answer"] != old["answer"]:
                f["author"] = who
                if old and old["origin"] in ("page", "expert", "wiki") and "origin" not in f:
                    f["origin"] = "bdt-user"
            self.write_entry(pid, eid, f, who)
            return old is None, self.entry(pid, eid), ignored

    def delete_entry(self, pid, eid, who, match=None):
        with self.tx():
            cur = self.entry(pid, eid)
            if not cur:
                raise Problem(404, "Diesen Eintrag gibt es nicht.")
            precondition(cur, match, None)
            self.db.execute("DELETE FROM entries WHERE persona=? AND id=?", (pid, eid))
            for t in ("asked", "status_history"):
                self.db.execute(f"DELETE FROM {t} WHERE persona=? AND entry=?", (pid, eid))
            self.bump("entry", pid, eid, who, True)

    def edit(self, pid, eid, rev, who, **f):
        """Eine Änderung auf der Seite, an die Revision gebunden, die die Person sah."""
        with self.tx():
            r = self.entry_row(pid, eid)
            if not r:
                raise Problem(404, "Diesen Eintrag gibt es nicht mehr.")
            if str(r["rev"]) != str(rev):
                raise Problem(412, "Jemand war schneller: Der Eintrag wurde inzwischen geändert.")
            self.write_entry(pid, eid, {**f, "updated": now()}, who)

    def open_question(self, pid, question, place, after=""):
        """§4 Schritt 4: dieselbe Frage wird gezählt, nicht wiederholt."""
        with self.tx():
            n = norm(question)
            r = self.one("SELECT id FROM entries WHERE persona=? AND norm=? AND parent='' AND status IN "
                         "('open','proposed')", pid, n)
            eid = r["id"] if r else "f-" + secrets.token_hex(8)
            if not r:
                try:
                    self.write_entry(pid, eid, {"question": question, "place": place, "after": after}, "Besucher")
                except Problem:
                    return ""       # voll: die Persona antwortet weiter, merkt sich aber nichts mehr
            self.count_asked(pid, eid, place)
            return eid

    def count_asked(self, pid, eid, place):
        with self.tx():
            self.db.execute("INSERT INTO asked VALUES(?,?,?,1,?,?) ON CONFLICT(persona, entry, place) DO UPDATE "
                            "SET n=n+1, last=excluded.last", (pid, eid, place, now(), now()))

    # ------------------------------------------------- Standorte und Codes
    def place(self, key):
        r = self.one("SELECT * FROM places WHERE key=?", key)
        return {"key": r["key"], "label": r["label"], "ref": r["ref"] or None, "revision": r["rev"]} if r else None

    def places(self):
        return [self.place(r["key"]) for r in self.rows("SELECT key FROM places ORDER BY label COLLATE NOCASE")]

    def put_place(self, key, doc, who, match=None, none_match=None):
        valid_id(key, "Der Schlüssel des Standorts")
        if not isinstance(doc, dict):
            raise Problem(422, "Der Rumpf muss ein JSON-Objekt sein.")
        with self.tx():
            cur = self.place(key)
            precondition(cur, match, none_match)
            label = text_of(doc.get("label", (cur or {}).get("label")), "label", 200, True)
            ref = text_of(doc.get("ref", (cur or {}).get("ref")), "ref", 300)
            if cur and (cur["label"], cur["ref"] or "") == (label, ref):
                return False, cur
            self.db.execute("INSERT OR REPLACE INTO places VALUES(?,?,?,?)",
                            (key, label, ref, self.bump("place", "", key, who)))
            return cur is None, self.place(key)

    def delete_place(self, key, who):
        with self.tx():
            if self.one("SELECT 1 FROM codes WHERE place=?", key):
                raise Problem(409, "An diesem Standort hängen noch QR-Codes.")
            if self.db.execute("DELETE FROM places WHERE key=?", (key,)).rowcount:
                self.bump("place", "", key, who, True)

    def code(self, cid):
        r = self.one("SELECT * FROM codes WHERE id=?", cid)
        return {"id": r["id"], "persona": r["persona"], "place": r["place"], "kind": r["kind"],
                "validFrom": r["valid_from"] or None, "validUntil": r["valid_until"] or None,
                "locked": bool(r["locked"]), "history": bool(r["history"]), "historyDays": r["days"],
                "revision": r["rev"]} if r else None

    def codes(self, pid=None):
        return [self.code(r["id"]) for r in self.rows("SELECT id, persona FROM codes ORDER BY rowid")
                if pid is None or r["persona"] == pid]

    def put_code(self, cid, doc, who, match=None, none_match=None):
        valid_id(cid, "Die Kennung des Codes")
        if len(cid) > 40:
            raise Problem(422, "Die Kennung eines Codes hat höchstens 40 Zeichen.")
        if not isinstance(doc, dict):
            raise Problem(422, "Der Rumpf muss ein JSON-Objekt sein.")
        with self.tx():
            cur = self.code(cid)
            precondition(cur, match, none_match)
            d = {**(cur or {"persona": None, "place": None, "kind": "visitor", "validFrom": None, "validUntil": None,
                            "locked": False, "history": False, "historyDays": 30}), **doc}
            if not self.one("SELECT 1 FROM personas WHERE id=?", d["persona"]):
                raise Problem(422, "Die Persona dieses Codes gibt es nicht.")
            if not self.place(d["place"]):
                raise Problem(422, "Den Standort dieses Codes gibt es nicht.")
            if d["kind"] not in ("visitor", "expert"):
                raise Problem(422, "kind muss visitor oder expert sein.")
            days = d["historyDays"]
            if type(days) is not int or not 1 <= days <= 365:
                raise Problem(422, "historyDays muss zwischen 1 und 365 liegen.")
            if type(d["locked"]) is not bool or type(d["history"]) is not bool:
                raise Problem(422, "locked und history müssen true oder false sein.")
            a, b = moment(d["validFrom"], "validFrom"), moment(d["validUntil"], "validUntil")
            if a and b and a >= b:
                raise Problem(422, "validUntil liegt vor validFrom.")
            new = (d["persona"], d["place"], d["kind"], a, b, int(d["locked"]), int(d["history"]), days)
            if cur and new == (cur["persona"], cur["place"], cur["kind"], cur["validFrom"] or "",
                               cur["validUntil"] or "", int(cur["locked"]), int(cur["history"]), cur["historyDays"]):
                return False, cur
            self.db.execute("INSERT OR REPLACE INTO codes VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (cid, *new, self.bump("code", "", cid, who)))
            return cur is None, self.code(cid)

    @staticmethod
    def code_closed(c, at=None):
        """Warum ein Code gerade nicht gilt, als Satz; '' wenn er gilt."""
        at = at or now()
        if c["locked"]:
            return "Dieser QR-Code ist gesperrt."
        if c["validFrom"] and at < c["validFrom"]:
            return "Dieser QR-Code gilt noch nicht."
        if c["validUntil"] and at >= c["validUntil"]:
            return "Dieser QR-Code gilt nicht mehr."
        return ""

    # ------------------------------------------------------------ Experten
    def seen(self, uid, user, name):
        with self.tx():
            self.db.execute("INSERT INTO people(uid, user, name) VALUES(?,?,?) ON CONFLICT(uid) DO UPDATE SET "
                            "user=excluded.user, name=excluded.name", (uid, user, name))

    def expert_of(self, who):
        """Die Personas, für die diese Person Experte ist. Ein eingetragener Name wird beim
        ersten Besuch an die Kennung gebunden: ein später neu vergebener Name erbt nichts."""
        user, uid = who["user"].lower(), who["uid"]
        short = user.split(".", 1)[-1]
        out = []
        with self.tx():
            for r in self.rows("SELECT * FROM experts WHERE uid=? OR (uid='' AND user IN (?,?))", uid, user, short):
                if not r["uid"]:
                    if self.one("SELECT 1 FROM experts WHERE persona=? AND uid=?", r["persona"], uid):
                        self.db.execute("DELETE FROM experts WHERE persona=? AND user=?", (r["persona"], r["user"]))
                        self.db.execute("UPDATE experts SET state='active' WHERE persona=? AND uid=?",
                                        (r["persona"], uid))
                    else:
                        self.db.execute("UPDATE experts SET uid=? WHERE persona=? AND user=?",
                                        (uid, r["persona"], r["user"]))
                    r["state"] = "active"
                if r["state"] == "active" and r["persona"] not in out:
                    out.append(r["persona"])
            if out:
                self.seen(uid, who["user"], who["name"])
        return out

    def experts(self, pid):
        return self.rows("SELECT e.*, p.name, p.show_name FROM experts e LEFT JOIN people p ON p.uid=e.uid AND e.uid<>'' "
                         "WHERE persona=? ORDER BY e.state DESC, e.user", pid)

    def add_experts(self, pid, users, by):
        n = 0
        with self.tx():
            for u in users[:500]:
                u = u.strip().lower()
                if not re.fullmatch(r"[^\s,;<>\"']{1,150}", u):
                    continue
                n += self.db.execute("INSERT OR IGNORE INTO experts VALUES(?,?,'','active',?,?)",
                                     (pid, u, now(), by)).rowcount
        return n

    def ask_expert(self, pid, who):
        with self.tx():
            self.seen(who["uid"], who["user"], who["name"])
            if not self.one("SELECT 1 FROM experts WHERE persona=? AND uid=?", pid, who["uid"]):
                self.db.execute("INSERT OR IGNORE INTO experts VALUES(?,?,?,'pending',?,'')",
                                (pid, who["user"].lower(), who["uid"], now()))

    def set_expert(self, pid, user, active, by):
        with self.tx():
            if active:
                self.db.execute("UPDATE experts SET state='active', by=? WHERE persona=? AND user=?", (by, pid, user))
            else:
                self.db.execute("DELETE FROM experts WHERE persona=? AND user=?", (pid, user))

    def forget_person(self, uid):
        """§10: aus dem Namen wird „ehemaliger Experte“; die Antworten bleiben."""
        with self.tx():
            self.db.execute("DELETE FROM experts WHERE uid=?", (uid,))
            self.db.execute("DELETE FROM people WHERE uid=?", (uid,))
            for t in ("wiki_links", "wiki_target"):
                self.db.execute(f"UPDATE {t} SET uid='' WHERE uid=?", (uid,))

    def visible_author(self, r):
        """Der Name für Besucher: nur, wenn der Experte zugestimmt hat."""
        if r["origin"] == "expert" and r["author"].startswith("person:"):
            p = self.one("SELECT name FROM people WHERE uid=? AND show_name=1", r["author"][7:])
            return p["name"] if p else ""
        return ""

    # ------------------------------------------- Verlauf, Zahlen, Protokoll
    def turn(self, mark, code, question, answer, kind, basis):
        until = day(code["historyDays"])
        with self.tx():
            self.db.execute("INSERT INTO conversations VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                            "last=excluded.last, until=excluded.until",
                            (mark, code["id"], code["persona"], code["place"], now(), now(), until))
            n = self.one("SELECT COALESCE(MAX(n),0)+1 n FROM turns WHERE conv=?", mark)["n"]
            self.db.execute("INSERT INTO turns VALUES(?,?,?,?,?,?,?)", (mark, n, now(), question, answer, kind, basis))

    def conversations(self, place="", since="", until="", persona=""):
        """`since`/`until`: Tage wie 2027-01-15, beide einschließlich."""
        out = []
        for c in self.rows("SELECT * FROM conversations ORDER BY started"):
            if (place and c["place"] != place) or (persona and c["persona"] != persona) or \
                    (since and c["started"][:10] < since) or (until and c["started"][:10] > until):
                continue
            out.append({"id": c["id"], "code": c["code"], "persona": c["persona"], "place": c["place"],
                        "started": c["started"], "last": c["last"], "deletedOn": c["until"], "turns": [
                            {"at": t["at"], "question": t["question"], "answer": t["answer"], "kind": t["kind"],
                             "basis": t["basis"]}
                            for t in self.rows("SELECT * FROM turns WHERE conv=? ORDER BY n", c["id"])]})
        return out

    def count(self, code, kind):
        with self.tx():
            self.db.execute("INSERT INTO stats VALUES(?,?,?,?,?,1) ON CONFLICT DO UPDATE SET n=n+1",
                            (day(), code["id"], code["persona"], code["place"], kind))

    def count_ask(self, code, entry, how):
        """Welcher Eintrag auf welchem Weg gefragt wurde (web, list, voice) oder im Interview zu hören war. Ohne Person."""
        with self.tx():
            self.db.execute("INSERT INTO asks VALUES(?,?,?,?,?,1) ON CONFLICT DO UPDATE SET n=n+1",
                            (day(), code["persona"], code["place"], entry, how))

    def counted_today(self, code, kind):
        r = self.one("SELECT n FROM stats WHERE day=? AND code=? AND persona=? AND place=? AND kind=?", day(),
                     code["id"], code["persona"], code["place"], kind)
        return r["n"] if r else 0

    def log(self, who, what):
        with self.tx():
            self.db.execute("INSERT INTO audit VALUES(?,?,?)", (now(), who, what))

    def clean(self):
        """Der tägliche Lauf: abgelaufene Gespräche und alte Löschmarken."""
        with self.tx():
            self.db.execute("DELETE FROM turns WHERE conv IN (SELECT id FROM conversations WHERE until<?)", (day(),))
            n = self.db.execute("DELETE FROM conversations WHERE until<?", (day(),)).rowcount
            old = self.one("SELECT MAX(seq) s FROM changes WHERE deleted=1 AND at<?", day(-MARKER_DAYS))["s"]
            if old:
                self.db.execute("DELETE FROM changes WHERE deleted=1 AND at<?", (day(-MARKER_DAYS),))
                self.db.execute("INSERT OR REPLACE INTO meta VALUES('horizon',?)", (str(old),))
        return n

    # ------------------------------------------------------------ Abgleich
    def changes(self, since, limit=200, persona=""):
        """`since` None: nur der heutige Cursor. `persona`: sie selbst, ihre Figuren und Einträge."""
        with self.lock:
            top = self.one("SELECT seq FROM sqlite_sequence WHERE name='changes'")
            top = top["seq"] if top else 0
            horizon = int((self.one("SELECT v FROM meta WHERE k='horizon'") or {"v": 0})["v"])
            # Vor dem Horizont fehlen Löschmarken; nach dem Ende ist die Datenbank eine ältere (Sicherung).
            if since is None:
                return {"changes": [], "cursor": top, "more": False}
            if since and since < horizon or since > top:
                raise Problem(410, "Dieser Cursor ist zu alt oder unbekannt. Bitte ohne since alles neu lesen und "
                                   "entfernen, was dabei nicht mehr vorkommt.")
            rs = self.rows("SELECT * FROM changes WHERE seq>? AND (?='' OR persona=? OR kind='persona' AND id=?) "
                           "ORDER BY seq LIMIT ?", since, persona, persona, persona, limit + 1)
            more, rs = len(rs) > limit, rs[:limit]
            out = []
            for r in rs:
                d = {"seq": r["seq"], "kind": r["kind"], "id": r["id"], "deleted": bool(r["deleted"]), "at": r["at"],
                     "by": self.author_name(r["who"])}
                if r["persona"]:
                    d["persona"] = r["persona"]
                if not r["deleted"]:
                    d["object"] = {"persona": lambda r: self.persona(r["id"]), "code": lambda r: self.code(r["id"]),
                                   "place": lambda r: self.place(r["id"]),
                                   "entry": lambda r: self.entry(r["persona"], r["id"]),
                                   "figure": lambda r: self.figure_doc(self.figure(r["persona"], r["id"]))
                                   }[r["kind"]](r)
                out.append(d)
            return {"changes": out, "cursor": out[-1]["seq"] if more else top, "more": more}


def new_code_id():
    """Acht Zeichen ohne Verwechsler (0/o, 1/l/i)."""
    return "".join(secrets.choice("23456789abcdefghjkmnpqrstuvwxyz") for _ in range(8))
