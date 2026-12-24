"""Tafeln: eine Sicht auf Vorgänge, PDCA als erste Vorlage (RFC-0159 Stufen 1 und 2b).

Regeln und Ablage; die Seiten stehen in tafel_web.py. Wer etwas DARF, prüft wie bei
store.py der Aufrufer. Hier steht, was GEHT:

- Die Phase steht neben dem Status (§4.1); nur wenige Wechsel ändern den Status mit.
- Eine Karte liegt auf höchstens einer Tafel, und nur, weil jemand sie dorthin gelegt hat (D5).
- Jede Änderung zählt den Stand der Tafel hoch, in derselben Transaktion. Das tun Auslöser
  der Datenbank, nicht die Aufrufer: Seite, Chat, MCP, Prozesse und Löschfrist können es
  damit nicht vergessen (§7.1).
- Der Strom trägt nur Nummern (§7.2); Inhalte gibt es allein über cards() und can_see.
- `screened` = gesichtet (§14.6): Ohne das Merkmal zählt ein Bildschirm eine Karte nur. Es fällt weg,
  wenn der Vorgang in einen anderen Bereich geht: dort hat niemand den Titel für die Halle gelesen.
"""
import json
import re
import threading
import time
import uuid

import store as S

PHASES = (("suggestion", "Vorschläge"), ("plan", "Plan"), ("do", "Do"), ("check", "Check"), ("act", "Act"))
PHASE_LABEL = dict(PHASES)
PRIORITIES = (("high", "hoch"), ("normal", "normal"), ("low", "niedrig"))
LAYOUTS = (("columns", "Spalten"), ("fields", "Vier Felder"), ("hall", "Halle"))
DESIGNS = (("compact", "kompakt"), ("standard", "normal"), ("large", "groß"))
# §6: je Tafel auf der Karte, in den Details oder ausgeblendet
FIELDS = (("category", "Kategorie"), ("priority", "Priorität"), ("age", "Verweildauer"), ("due", "Termin"),
          ("resubmit", "Wiedervorlage"), ("responsible", "Verantwortlich"), ("asset", "Maschine / Objekt"),
          ("round", "Runde"), ("unit", "Team / Ort"), ("number", "Nummer"))
MEETING_DAYS = 365                 # RFC-0163 D8: so lange bleibt eine abgeschlossene Teamrunde stehen
CHANGES = ("board", "phase", "card", "role", "status", "resubmit", "move")      # Einträge, die eine Karte ändern
PLACES = (("card", "auf der Karte"), ("details", "in den Details"), ("hidden", "ausgeblendet"))
FIELD_DEFAULT = {"category": "card", "priority": "card", "age": "card", "due": "card", "resubmit": "details",
                 "responsible": "card", "asset": "card", "round": "card", "unit": "details", "number": "details"}
WARN_DEFAULT = {"suggestion": 7, "plan": 14, "do": 14, "check": 14, "act": 7}
# Farben nur aus der Palette der Plattform (Badges), dazu immer ein Zeichen (§6)
COLORS = (("info", "Blau"), ("ok", "Grün"), ("warn", "Gelb"), ("err", "Rot"), ("test", "Orange"), ("neutral", "Grau"))
CATEGORIES = [{"name": "Sicherheit", "color": "err", "symbol": "▲"}, {"name": "Qualität", "color": "info", "symbol": "◆"},
              {"name": "Ablauf", "color": "neutral", "symbol": "●"}, {"name": "Material", "color": "warn", "symbol": "■"},
              {"name": "Idee", "color": "ok", "symbol": "★"}]
CATEGORIES_MAX = 12
DONE_DAYS = 14                 # §4.1: so lange bleibt eine fertige Karte zu sehen
CARDS_MAX = 500
PUBLIC_MAX = 500               # §14.6: der Text für den Bildschirm
SUG_TITLE, SUG_TEXT = 120, 2000            # Vorschlag ohne Namen
SUG_HOUR, SUG_OPEN = 10, 30    # je Bildschirm und Stunde; ungesichtet je Tafel
SUG_FULL = "Es liegen schon viele Vorschläge vor. Bitte sprich das Team an."
LOG_KEEP = 2000                # so viele Änderungen lassen sich nachholen, davor lädt die Seite alles

# Welche Spalten eines Vorgangs eine Karte verändern
WATCHED = ("board, phase, phase_since, round, unit, priority, category, due, asset, title, status, queue, "
           "responsible, assignee, resubmit, reporter, public_text, screened")


def slug(title):
    t = (title or "").lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:32].strip("-") or "tafel"


def _day(v, word):
    v = (v or "").strip()
    if v:
        try:
            v = time.strftime("%Y-%m-%d", time.strptime(v, "%Y-%m-%d"))     # „2026-1-5“ vergliche sich falsch
        except ValueError:
            raise S.Refused(f"{word}: ein Datum (JJJJ-MM-TT).")
    return v


class Full(S.Refused):
    """Grenze der Vorschläge erreicht."""


class Boards:
    def __init__(self, store):
        self.s = store
        self.hub = Hub(self)
        self.sug_lock = threading.Lock()
        with store.lock, store.db:
            self._schema(store.db)

    def _schema(self, db):
        have = {r[1] for r in db.execute("PRAGMA table_info(cases)")}
        for col, ddl in (("board", "TEXT NOT NULL DEFAULT ''"), ("phase", "TEXT NOT NULL DEFAULT ''"),
                         ("phase_since", "TEXT NOT NULL DEFAULT ''"), ("round", "INTEGER NOT NULL DEFAULT 1"),
                         ("unit", "TEXT NOT NULL DEFAULT ''"), ("priority", "TEXT NOT NULL DEFAULT 'normal'"),
                         ("category", "TEXT NOT NULL DEFAULT ''"), ("due", "TEXT NOT NULL DEFAULT ''"),
                         ("asset", "TEXT NOT NULL DEFAULT ''"), ("public_text", "TEXT NOT NULL DEFAULT ''"),
                         ("screened", "TEXT NOT NULL DEFAULT ''")):
            if col not in have:
                db.execute(f"ALTER TABLE cases ADD COLUMN {col} {ddl}")
        if "screened" not in have:       # aus 0.38: was nicht mehr Vorschlag ist, hat ein Zuständiger bewegt
            db.execute("UPDATE cases SET screened=phase_since WHERE board<>'' AND phase<>'suggestion'")
        db.execute("CREATE INDEX IF NOT EXISTS cases_board ON cases(board)")
        db.execute("CREATE TABLE IF NOT EXISTS boards (id TEXT PRIMARY KEY, title TEXT NOT NULL, queue TEXT NOT NULL, "
                   "unit TEXT NOT NULL DEFAULT '', template TEXT NOT NULL DEFAULT 'pdca', settings TEXT NOT NULL, "
                   "created TEXT NOT NULL, created_by TEXT NOT NULL)")
        # Eine Kennung kommt nie wieder: sonst zeigte der Bildschirm einer gelöschten Tafel die nächste
        db.execute("CREATE TABLE IF NOT EXISTS boards_gone (id TEXT PRIMARY KEY)")
        # case = '' heißt: die Tafel selbst (Einstellungen)
        db.execute("CREATE TABLE IF NOT EXISTS board_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "board TEXT NOT NULL, number TEXT NOT NULL)")
        # Eine abgeschlossene Teamrunde (RFC-0163 §5): Zeiten, wer abschloss, Notiz. Was vereinbart wurde, steht nur im
        # Verlauf der Vorgänge; `lo` < entries.seq <= `hi` sagt, welche Einträge dazugehören.
        db.execute("CREATE TABLE IF NOT EXISTS meetings (id INTEGER PRIMARY KEY AUTOINCREMENT, board TEXT NOT NULL, "
                   "started TEXT NOT NULL, ended TEXT NOT NULL, closed_by TEXT NOT NULL, closed_name TEXT NOT NULL, "
                   "note TEXT NOT NULL DEFAULT '', lo INTEGER NOT NULL, hi INTEGER NOT NULL)")
        for name, when, body in (
                ("board_met", "AFTER INSERT ON meetings", "INSERT INTO board_log (board, number) VALUES (NEW.board, '');"),
                ("board_card_new", "AFTER INSERT ON cases WHEN NEW.board <> ''",
                 "INSERT INTO board_log (board, number) VALUES (NEW.board, NEW.number);"),
                ("board_card_set", f"AFTER UPDATE OF {WATCHED} ON cases WHEN NEW.board <> ''",
                 "INSERT INTO board_log (board, number) VALUES (NEW.board, NEW.number);"),
                ("board_card_off", "AFTER UPDATE OF board ON cases WHEN OLD.board <> '' AND OLD.board <> NEW.board",
                 "INSERT INTO board_log (board, number) VALUES (OLD.board, NEW.number);"),
                ("board_card_moved", "AFTER UPDATE OF queue ON cases WHEN NEW.board <> '' AND NEW.queue <> OLD.queue",
                 "UPDATE cases SET screened='' WHERE id=NEW.id;"),
                ("board_set", "AFTER UPDATE ON boards", "INSERT INTO board_log (board, number) VALUES (NEW.id, '');")):
            db.execute(f"DROP TRIGGER IF EXISTS {name}")     # eine neue Version bringt ihre Fassung mit
            db.execute(f"CREATE TRIGGER {name} {when} BEGIN {body} END")

    # ------------------------------------------------------------ Tafeln
    @staticmethod
    def _board(r):
        b = dict(r)
        b["settings"] = clean_settings(json.loads(b["settings"] or "{}"))
        return b

    def all(self):
        with self.s.lock:
            return [self._board(r) for r in self.s.db.execute("SELECT * FROM boards ORDER BY title, id")]

    def get(self, bid):
        with self.s.lock:
            r = self.s.db.execute("SELECT * FROM boards WHERE id=?", (bid,)).fetchone()
        return self._board(r) if r else None

    def add(self, title, queue, unit, actor):
        title = S._clip((title or "").strip(), 80)
        if not title:
            raise S.Refused("Eine Tafel braucht einen Titel.")
        with self.s.lock, self.s.db:
            if not self.s.db.execute("SELECT 1 FROM queues WHERE id=?", (queue,)).fetchone():
                raise S.Refused("Diesen Bereich gibt es nicht.")
            base = bid = slug(title)
            n = 1
            while self.s.db.execute("SELECT 1 FROM boards WHERE id=? UNION SELECT 1 FROM boards_gone WHERE id=?",
                                    (bid, bid)).fetchone():
                n += 1
                bid = f"{base}-{n}"
            self.s.db.execute("INSERT INTO boards (id, title, queue, unit, settings, created, created_by) "
                              "VALUES (?,?,?,?,?,?,?)",
                              (bid, title, queue, S._clip((unit or "").strip(), 80),
                               json.dumps(clean_settings({}), ensure_ascii=False), S._now(), actor))
        return bid

    def save(self, bid, title, unit, settings):
        title = S._clip((title or "").strip(), 80)
        if not title:
            raise S.Refused("Eine Tafel braucht einen Titel.")
        unit = S._clip((unit or "").strip(), 80)
        with self.s.lock, self.s.db:
            if not self.s.db.execute("UPDATE boards SET title=?, unit=?, settings=? WHERE id=?",
                                     (title, unit, json.dumps(clean_settings(settings), ensure_ascii=False),
                                      bid)).rowcount:
                raise S.Refused("Diese Tafel gibt es nicht.")
            self.s.db.execute("UPDATE cases SET unit=? WHERE board=? AND unit<>?", (unit, bid, unit))

    def remove(self, bid):
        """Nur eine Tafel ohne offene Karten; die Vorgänge bleiben."""
        with self.s.lock, self.s.db:
            n = self.s.db.execute("SELECT COUNT(*) FROM cases WHERE board=? AND status NOT IN "
                                  f"({','.join('?' * len(S.ENDED))})", (bid, *S.ENDED)).fetchone()[0]
            if n:
                raise S.Refused(f"Auf der Tafel liegen noch {n} offene Karten. Bitte zuerst abnehmen oder fertig melden.")
            self.s.db.execute("UPDATE cases SET board='' WHERE board=?", (bid,))
            self.s.db.execute("DELETE FROM boards WHERE id=?", (bid,))
            self.s.db.execute("DELETE FROM meetings WHERE board=?", (bid,))
            self.s.db.execute("INSERT OR IGNORE INTO boards_gone (id) VALUES (?)", (bid,))

    # ------------------------------------------------------------ Karten
    def cards(self, bid, numbers=None, now=None):
        """Die Karten einer Tafel als Vorgänge, mit allem, was can_see braucht -- ohne
        Einträge. Gefiltert wird beim Aufrufer, mit derselben Regel wie die Vorgangsseite."""
        cut = S._iso((now or time.time()) - DONE_DAYS * 86400)
        sql = ("SELECT * FROM cases WHERE board=? AND (status NOT IN "
               f"({','.join('?' * len(S.ENDED))}) OR ended >= ?)")
        args = [bid, *S.ENDED, cut]
        if numbers is not None:
            numbers = [str(n) for n in numbers][:200]
            sql += f" AND number IN ({','.join('?' * len(numbers))})"
            args += numbers
        with self.s.lock:
            rows = [dict(r) for r in self.s.db.execute(sql + f" ORDER BY phase_since, number LIMIT {CARDS_MAX}", args)]
            by = {r["id"]: r for r in rows}
            for r in rows:
                r["tech"], r["observers"], r["involved"] = json.loads(r["tech"] or "{}"), [], set()
            ids = list(by)
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                marks = ",".join("?" * len(part))
                for o in self.s.db.execute(f"SELECT case_id, queue FROM observers WHERE case_id IN ({marks})", part):
                    by[o["case_id"]]["observers"].append(o["queue"])
                for v in self.s.db.execute(f"SELECT case_id, uid, role FROM involved WHERE case_id IN ({marks})", part):
                    c = by[v["case_id"]]
                    if v["role"] not in ("consulted", "tasked") or c["status"] not in S.ENDED:
                        c["involved"].add(v["uid"])
        return rows

    @staticmethod
    def _movable(c):
        if c["status"] in S.ENDED:
            raise S.Refused("Diese Karte ist fertig. Zum Weiterarbeiten den Vorgang wieder öffnen.")
        if (c.get("tech") or {}).get("process"):
            raise S.Refused("Dieser Vorgang folgt einem Prozess. Der Prozess sagt, was als Nächstes kommt.")

    def _status(self, c, new, actor, actor_name, text=""):
        """In der Sperre: der Status folgt der Phase (§4.1), als gewöhnlicher Eintrag."""
        if not self.s.db.execute("UPDATE cases SET status=?, ended=?, mark='' WHERE id=? AND status=?",
                                 (new, S._now() if new in S.ENDED else "", c["id"], c["status"])).rowcount:
            raise S.Refused("Der Vorgang wurde inzwischen geändert. Bitte noch einmal.")
        self.s._entry(c["id"], actor, actor_name, "status", text, {"from": c["status"], "to": new})

    def _follow(self, c, phase, actor, actor_name):
        if phase == "plan" and c["status"] == "new":
            self._status(c, "triage", actor, actor_name)
        elif phase in ("do", "check", "act") and c["status"] in ("new", "triage"):
            self._status(c, "in_progress", actor, actor_name)

    def put(self, c, board, phase, actor, actor_name, title=None, screened=True):
        """Einen Vorgang auf eine Tafel legen (oder von einer anderen hierher). Ein neuer Titel
        gilt in derselben Transaktion: Ein Bildschirm bekommt den alten nie zu sehen."""
        title = check_card({"title": title}, board)["title"] if title is not None else c["title"]
        if phase not in PHASE_LABEL:
            raise S.Refused("Diese Spalte gibt es nicht.")
        if c["status"] in S.ENDED:
            raise S.Refused("Ein beendeter Vorgang kommt nicht mehr auf eine Tafel.")
        if c.get("board") == board["id"]:
            raise S.Refused("Der Vorgang liegt schon auf dieser Tafel.")
        with self.s.lock, self.s.db:
            if not self.s.db.execute(
                    "UPDATE cases SET board=?, phase=?, phase_since=?, round=1, unit=?, category='', title=?, screened=? "
                    "WHERE id=? AND board=?",
                    (board["id"], phase, S._now(), board["unit"], title, S._now() if screened else "", c["id"],
                     c.get("board") or "")).rowcount:
                raise S.Refused("Der Vorgang wurde inzwischen geändert. Bitte noch einmal.")
            if title != c["title"]:
                self.s._entry(c["id"], actor, actor_name, "card", "", {"changes": {"title": [c["title"], title]}}, internal=True)
            self.s._entry(c["id"], actor, actor_name, "board", board["title"],
                          {"event": "put", "board": board["id"], "phase": phase}, internal=True)
            if not (c.get("tech") or {}).get("process"):
                self._follow(c, phase, actor, actor_name)

    def take_off(self, c, actor, actor_name):
        with self.s.lock, self.s.db:
            if not self.s.db.execute("UPDATE cases SET board='', phase='', phase_since='', screened='' WHERE id=? AND board=? "
                                     "AND board<>''", (c["id"], c.get("board") or "")).rowcount:
                raise S.Refused("Der Vorgang liegt nicht mehr auf der Tafel.")
            self.s._entry(c["id"], actor, actor_name, "board", "", {"event": "off", "board": c["board"]}, internal=True)

    def move(self, c, phase, actor, actor_name, reason="", seen=None, screened=False):
        """In eine andere Spalte. `seen` ist die Spalte, die die Person gesehen hat: hat
        jemand die Karte inzwischen bewegt, gewinnt nicht der zweite Klick."""
        reason = S._clip((reason or "").strip(), 2000)
        if phase not in PHASE_LABEL:
            raise S.Refused("Diese Spalte gibt es nicht.")
        self._movable(c)
        old = c["phase"]
        if seen is not None and seen != old:
            raise S.Refused(f"Die Karte liegt inzwischen in „{PHASE_LABEL.get(old, old)}“.")
        if phase == old:
            raise S.Refused("Die Karte liegt schon dort.")
        if phase == "suggestion":
            raise S.Refused("Zurück zu den Vorschlägen geht es nicht.")
        back = old == "check" and phase == "plan"
        if back and not reason:
            raise S.Refused("Von Check zurück nach Plan: bitte kurz schreiben, was nicht gewirkt hat.")
        with self.s.lock, self.s.db:
            if not self.s.db.execute("UPDATE cases SET phase=?, phase_since=?, round=round+?, "
                                     "screened=CASE WHEN screened='' THEN ? ELSE screened END "
                                     "WHERE id=? AND board=? AND phase=?",
                                     (phase, S._now(), 1 if back else 0, S._now() if screened else "",
                                      c["id"], c["board"], old)).rowcount:
                raise S.Refused("Die Karte wurde inzwischen bewegt. Bitte noch einmal.")
            self.s._entry(c["id"], actor, actor_name, "phase", reason,
                          {"from": old, "to": phase, "round": c["round"] + (1 if back else 0)}, internal=True)
            self._follow(c, phase, actor, actor_name)

    def screen(self, c, actor, actor_name):
        """„Auf die Tafel“: ab jetzt zeigt auch der Bildschirm diese Karte. Gelesen wurde der
        Titel, den die Person sah; hat ihn inzwischen jemand geändert, gilt der Klick nicht."""
        if c["status"] in S.ENDED:
            raise S.Refused("Diese Karte ist fertig.")
        with self.s.lock, self.s.db:
            if not self.s.db.execute("UPDATE cases SET screened=? WHERE id=? AND board=? AND screened='' AND title=? "
                                     "AND public_text=? AND queue=?",
                                     (S._now(), c["id"], c["board"], c["title"], c["public_text"], c["queue"])).rowcount:
                raise S.Refused("Die Karte wurde inzwischen geändert oder ist schon freigegeben.")
            self.s._entry(c["id"], actor, actor_name, "board", "", {"event": "screened", "board": c["board"]}, internal=True)

    def done(self, c, actor, actor_name):
        """„Fertig“ in Act schließt den Vorgang (§4.1)."""
        self._movable(c)
        if c["phase"] != "act":
            raise S.Refused("Fertig melden geht in Act.")
        if c["status"] in S.MANUAL_EXCLUDED:
            raise S.Refused(f"Der Vorgang ist noch „{S.STATUS_LABEL[c['status']]}“. Bitte zuerst dort klären.")
        if self.s.app_child(c):
            raise S.Refused("Dieser Vorgang gehört zu einem anderen und braucht ein Ergebnis als Text. "
                            "Bitte im Vorgang abschließen.")
        with self.s.lock, self.s.db:
            self._status(c, "closed", actor, actor_name)

    def set_card(self, c, board, changes, actor, actor_name, *, screens):
        """Titel, Text für den Bildschirm, Priorität, Kategorie, Termin, Objekt. Nur was sich ändert, steht im Verlauf.
        `screens`: Diese Person darf für den Bildschirm freigeben. Schreibt jemand anderes freien Text, ist die
        Karte nicht mehr gesichtet: Gelesen hat ein Zuständiger den alten."""
        if c["status"] in S.ENDED:
            raise S.Refused("Diese Karte ist fertig.")
        new = check_card(changes, board)
        new = {k: v for k, v in new.items() if v != c.get(k)}
        if not new:
            return
        with self.s.lock, self.s.db:
            self._card(c, new, actor, actor_name, screens)

    def change(self, c, board, changes, responsible, actor, actor_name, *, screens):
        """Felder und verantwortliche Person (None = bleibt) in EINER Transaktion: alles oder nichts
        (RFC-0163 §4). Gibt an, ob sich etwas geändert hat."""
        if c["status"] in S.ENDED:
            raise S.Refused("Diese Karte ist fertig.")
        new = {k: v for k, v in check_card(changes, board).items() if v != c.get(k)}
        role = responsible is not None and responsible != c["responsible"]
        with self.s.lock, self.s.db:
            if new:
                self._card(c, new, actor, actor_name, screens)
            if role:
                self.s._role(c, "responsible", responsible, actor, actor_name)
        return bool(new or role)

    def _card(self, c, new, actor, actor_name, screens):
        """In der Sperre: die geänderten Felder schreiben, mit Eintrag im Verlauf."""
        unread = ", screened=''" if not screens and new.keys() & {"title", "public_text", "asset"} else ""
        self.s.db.execute(f"UPDATE cases SET {', '.join(k + '=?' for k in new)}{unread} WHERE id=?", (*new.values(), c["id"]))
        self.s._entry(c["id"], actor, actor_name, "card", "",
                      {"changes": {k: [c.get(k), v] for k, v in new.items()}}, internal=True)

    def happened(self, bid, ids, since, after=0):
        """Was mit diesen Karten seit `since` und nach dem Eintrag `after` geschah, aus dem Verlauf (RFC-0163 §3):
        (aufgelegt, bewegt, von Check zurück nach Plan, geschlossen), je als Menge von Vorgängen."""
        put, moved, back, closed = set(), set(), set(), set()
        with self.s.lock:
            for i in range(0, len(ids), 400):
                part = ids[i:i + 400]
                for e in self.s.db.execute("SELECT case_id, type, data FROM entries WHERE type IN ('phase', 'board', 'status') AND at>=? "
                                           f"AND seq>? AND case_id IN ({','.join('?' * len(part))})", (since, after, *part)):
                    d = json.loads(e["data"] or "{}")
                    if e["type"] == "phase":
                        moved.add(e["case_id"])
                        if (d.get("from"), d.get("to")) == ("check", "plan"):
                            back.add(e["case_id"])
                    elif e["type"] == "status":
                        if d.get("to") == "closed":
                            closed.add(e["case_id"])
                    elif d.get("event") == "put" and d.get("board") == bid:
                        put.add(e["case_id"])
        return put, moved, back, closed

    # ------------------------------------------------------------ abgeschlossene Teamrunden (RFC-0163 §5)
    def _meeting(self, bid):
        r = self.s.db.execute("SELECT * FROM meetings WHERE board=? ORDER BY id DESC LIMIT 1", (bid,)).fetchone()
        return dict(r) if r else None

    def meeting(self, bid):
        """Die letzte abgeschlossene Runde dieser Tafel, oder None."""
        with self.s.lock:
            return self._meeting(bid)

    def close_meeting(self, bid, started, note, actor, actor_name):
        with self.s.lock, self.s.db:
            if not self.s.db.execute("SELECT 1 FROM boards WHERE id=?", (bid,)).fetchone():
                raise S.Refused("Diese Tafel gibt es nicht.")
            last = self._meeting(bid)
            if last and started <= last["ended"]:
                raise S.Refused("Seit diesem Beginn wurde an der Tafel schon eine Runde abgeschlossen.")
            lo = self.s.db.execute("SELECT COALESCE(MAX(seq), 0) FROM entries WHERE at<?", (started,)).fetchone()[0]
            hi = self.s.db.execute("SELECT COALESCE(MAX(seq), 0) FROM entries").fetchone()[0]
            self.s.db.execute("INSERT INTO meetings (board, started, ended, closed_by, closed_name, note, lo, hi) VALUES (?,?,?,?,?,?,?,?)",
                              (bid, started, S._now(), actor, S._clip(actor_name, 120), note, max(lo, last["hi"] if last else 0), hi))
            return self._meeting(bid)

    def forget_meetings(self, now=None):
        """D8: nach einem Jahr. Die Änderungen selbst bleiben im Verlauf der Vorgänge."""
        with self.s.lock, self.s.db:
            return self.s.db.execute("DELETE FROM meetings WHERE ended<?", (S._iso((now or time.time()) - MEETING_DAYS * 86400),)).rowcount

    def meeting_entries(self, m):
        """{Nummer: [(Art, Text, Daten)]}: jede Änderung an Karten, solange sie auf dieser Tafel lagen, wer immer sie
        machte und wo. Ob eine Karte dort lag, sagt ihr Verlauf: Heute kann sie woanders sein."""
        out = {}
        with self.s.lock:
            ids = [r[0] for r in self.s.db.execute(
                f"SELECT case_id FROM entries WHERE seq>? AND seq<=? AND type IN ({','.join('?' * len(CHANGES))}) "
                "GROUP BY case_id ORDER BY MIN(seq)", (m["lo"], m["hi"], *CHANGES))]
            for cid in ids:
                da, got = False, []
                for e in self.s.db.execute("SELECT seq, type, text, data FROM entries WHERE case_id=? AND seq<=? AND "
                                           f"(type='board' OR (seq>? AND type IN ({','.join('?' * len(CHANGES))}))) ORDER BY seq",
                                           (cid, m["hi"], m["lo"], *CHANGES)):
                    d, vorher = json.loads(e["data"] or "{}"), da
                    if e["type"] == "board" and d.get("event") in ("put", "off"):
                        da = d["event"] == "put" and d.get("board") == m["board"]
                    if e["seq"] > m["lo"] and (da or vorher):
                        got.append(("off", "", {}) if vorher and not da else (e["type"], e["text"], d))
                if got:
                    r = self.s.db.execute("SELECT number FROM cases WHERE id=?", (cid,)).fetchone()
                    if r:
                        out[r["number"]] = got
        return out

    def create(self, board, phase, title, body, changes, reporter, reporter_name, attested, screened=False):
        """Eine neue Karte ist ein neuer Vorgang im Bereich der Tafel. `screened`: angelegt von
        jemandem, der den Bereich bearbeitet."""
        new = check_card(changes, board)
        made = self.s.create(kind="internal", title=title, body=body, reporter=reporter, reporter_name=reporter_name,
                             queue=board["queue"], attested=attested)
        c = self.s.get(made["number"])
        self.put(c, board, phase, reporter, reporter_name, screened=screened)
        self.set_card(self.s.get(made["number"]), board, new, reporter, reporter_name, screens=screened)
        return made["number"]

    def suggest(self, board, key, place, title, text, category=""):
        """Ein Vorschlag ohne Namen vom Bildschirm `key` (§14.6). Prüfen und Anlegen in einer
        Sperre: zwei gleichzeitige Absender kommen nicht beide unter die Grenze."""
        title, text = (title or "").strip(), (text or "").strip()
        if not title:
            raise S.Refused("Bitte schreib kurz, worum es geht.")
        if len(title) > SUG_TITLE or len(text) > SUG_TEXT:
            raise S.Refused(f"Höchstens {SUG_TITLE} Zeichen für die Überschrift und {SUG_TEXT} für den Text.")
        with self.sug_lock:
            with self.s.lock:
                hour = self.s.db.execute("SELECT COUNT(*) FROM cases WHERE reporter LIKE 'board:%' AND created>=? "
                                         "AND json_extract(tech, '$.attested.display')=?",
                                         (S._iso(time.time() - 3600), key)).fetchone()[0]
                n = self._unscreened(board["id"])
            if hour >= SUG_HOUR or n >= SUG_OPEN:
                raise Full(SUG_FULL)
            return self.create(board, "suggestion", title, text, {"category": category} if category else {},
                               f"board:{board['id']}", f"Ohne Namen ({place})" if place else "Ohne Namen",
                               {"app": "vorgaenge", "via": "display", "display": key})

    def _unscreened(self, bid):
        return self.s.db.execute("SELECT COUNT(*) FROM cases WHERE board=? AND screened='' AND status NOT IN "
                                 f"({','.join('?' * len(S.ENDED))})", (bid, *S.ENDED)).fetchone()[0]

    def unscreened(self, bid):
        with self.s.lock:
            return self._unscreened(bid)

    # ------------------------------------------------------------ Stand und Strom
    def stamp(self):
        with self.s.lock:
            return self.s.db.execute("SELECT COALESCE(MAX(seq), 0) FROM board_log").fetchone()[0]

    def changes(self, bid, since):
        """(Nummern der seit `since` geänderten Karten, Stand); None = alles neu laden."""
        with self.s.lock:
            lo, hi = self.s.db.execute("SELECT COALESCE(MIN(seq), 1), COALESCE(MAX(seq), 0) FROM board_log").fetchone()
            if since > hi or since < lo - 1:
                return None, hi
            got = [r[0] for r in self.s.db.execute(
                "SELECT DISTINCT number FROM board_log WHERE board=? AND seq>? AND seq<=? ORDER BY number",
                (bid, since, hi))]
        return (None if "" in got or len(got) > 100 else got), hi

    def trim(self):
        with self.s.lock, self.s.db:
            self.s.db.execute("DELETE FROM board_log WHERE seq <= (SELECT MAX(seq) FROM board_log) - ?", (LOG_KEEP,))


class Hub:
    """Weckt die offenen Ströme. EIN Wächter liest den Zähler, nur solange jemand zusieht;
    so genügt ein Auslöser in der Datenbank, und kein Schreiber muss etwas melden."""
    TICK = 0.2
    MAX, MAX_PERSON = 100, 10

    def __init__(self, boards):
        self.b, self.cond, self.nr, self.open, self.by = boards, threading.Condition(), 0, 0, {}
        self.start = uuid.uuid4().hex[:8]      # M7: nach einem Neustart gilt kein alter Stand
        self.running = False

    def enter(self, uid):
        with self.cond:
            if self.open >= self.MAX or self.by.get(uid, 0) >= self.MAX_PERSON:
                return False
            self.open += 1
            self.by[uid] = self.by.get(uid, 0) + 1
            if not self.running:
                self.running = True
                threading.Thread(target=self._watch, daemon=True).start()
            return True

    def leave(self, uid):
        with self.cond:
            self.open -= 1
            self.by[uid] -= 1
            if not self.by[uid]:
                del self.by[uid]

    def _watch(self):
        n = 0
        while True:
            try:
                nr = self.b.stamp()
                n += 1
                if n % 3000 == 1:
                    self.b.trim()
            except Exception as e:  # noqa: BLE001 -- ein Lesefehler darf die Tafeln nicht still anhalten
                print(f"tafel: Stand nicht lesbar ({type(e).__name__})", flush=True)
                time.sleep(1)
                continue
            with self.cond:
                if not self.open:
                    self.running = False
                    return
                if nr != self.nr:
                    self.nr = nr
                    self.cond.notify_all()
            time.sleep(self.TICK)

    def wait(self, seen, seconds):
        with self.cond:
            if self.nr <= seen:
                self.cond.wait(seconds)

    def parse(self, stand):
        """Der Stand eines Betrachters als Zahl; -1 = unbekannt, alles laden."""
        start, _, nr = (stand or "").partition("-")
        return int(nr) if start == self.start and nr.isdigit() else -1


# ---------------------------------------------------------------- Prüfen
def clean_settings(d):
    """Einstellungen einer Tafel: was fehlt oder nicht passt, bekommt die Vorgabe."""
    def pick(v, allowed, default):
        return v if v in dict(allowed) else default
    d = d if isinstance(d, dict) else {}
    warn = {}
    for k, default in WARN_DEFAULT.items():
        try:
            warn[k] = max(0, min(365, int((d.get("warn") or {}).get(k, default))))
        except (TypeError, ValueError):
            warn[k] = default
    cats, seen = [], set()
    for x in (d["categories"] if isinstance(d.get("categories"), list) else CATEGORIES)[:CATEGORIES_MAX]:
        name = S._clip(str((x or {}).get("name") or "").strip(), 40)
        if name and name.lower() not in seen:
            seen.add(name.lower())
            cats.append({"name": name, "color": pick(x.get("color"), COLORS, "neutral"),
                         "symbol": S._clip(str(x.get("symbol") or "").strip(), 2) or "●"})
    f = d.get("fields") or {}
    x = d.get("display") if isinstance(d.get("display"), dict) else {}
    return {"layout": pick(d.get("layout"), LAYOUTS, "columns"), "design": pick(d.get("design"), DESIGNS, "standard"),
            "warn": warn, "categories": cats,
            # §14.6: aus, bis jemand den Bildschirm einschaltet; nur echtes True zählt
            "display": {"layout": pick(x.get("layout"), LAYOUTS, "hall"), "design": pick(x.get("design"), DESIGNS, "standard"),
                        **{k: x.get(k) is True for k in ("on", "names", "suggest")}},
            "fields": {k: pick(f.get(k), PLACES, FIELD_DEFAULT[k]) for k, _ in FIELDS}}


def check_card(d, board):
    out = {}
    if "title" in d:
        out["title"] = (d["title"] or "").strip()
        if not out["title"] or len(out["title"]) > S.TITLE_MAX:
            raise S.Refused(f"Ein Titel ist nötig, höchstens {S.TITLE_MAX} Zeichen.")
    if "public_text" in d:
        out["public_text"] = (d["public_text"] or "").replace("\r\n", "\n").strip()
        if len(out["public_text"]) > PUBLIC_MAX:
            raise S.Refused(f"Der Text für den Bildschirm hat höchstens {PUBLIC_MAX} Zeichen.")
    if "priority" in d:
        if d["priority"] not in dict(PRIORITIES):
            raise S.Refused("Priorität: hoch, normal oder niedrig.")
        out["priority"] = d["priority"]
    if "category" in d:
        c = (d["category"] or "").strip()
        if c and c not in {x["name"] for x in board["settings"]["categories"]}:
            raise S.Refused("Diese Kategorie hat die Tafel nicht.")
        out["category"] = c
    if "due" in d:
        out["due"] = _day(d["due"], "Termin")
    if "asset" in d:
        out["asset"] = S._clip((d["asset"] or "").strip(), 120)
    return out
