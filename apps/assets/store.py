"""Datenhaltung der Assets (RFC-0167 §2): Dinge, ihre Etiketten und wohin sie führen. SQLite auf /data."""
import base64
import csv
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit

import svgcheck
from etikett import MIDDLES, SHEETS

KINDS = ("Maschine", "Persona", "Ort", "Exponat")
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"        # ohne 0 O 1 I L
CODE = re.compile(f"[{ALPHABET}]{{10}}\\Z")
HOST = re.compile(r"(\*\.)?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+\Z")
MAX_ASSETS, MAX_LABELS, MAX_PLATE, MAX_ACTIONS, MAX_ROWS = 2000, 40, 8, 5, 500
MAX_PICTURE = 1024 * 1024
FORMAT = "oaap-assets/1"

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, title TEXT, kind TEXT, plate TEXT, actions TEXT, picture TEXT,
  ratio REAL, crop INTEGER, state TEXT, at TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS pictures(asset TEXT PRIMARY KEY, type TEXT, data BLOB);
-- Eine Kennung bleibt für immer stehen, auch ohne Asset: Ein altes Etikett führt nie zu etwas anderem.
CREATE TABLE IF NOT EXISTS labels(code TEXT PRIMARY KEY, asset TEXT, sheet TEXT, size REAL, middle TEXT, place TEXT,
  partner TEXT, state TEXT, at TEXT, by TEXT);
CREATE INDEX IF NOT EXISTS labels_asset ON labels(asset);
CREATE TABLE IF NOT EXISTS scans(code TEXT, day TEXT, n INTEGER, PRIMARY KEY(code, day));
CREATE TABLE IF NOT EXISTS hosts(host TEXT PRIMARY KEY, at TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS audit(at TEXT, who TEXT, what TEXT);
"""


class Problem(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code, self.text = code, text


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tidy(text, most):
    """Eine Zeile Text ohne Steuer- und Richtungszeichen."""
    text = "".join(" " if c in "\t\r\n" else c for c in str(text or "")
                   if c in "\t\r\n" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Zl", "Zp"))
    return " ".join(text.split())[:most].strip()


def plate_of(text):
    """Zeilen „Baujahr: 2026“ → [[Bezeichnung, Wert]]; ohne Doppelpunkt nur ein Wert."""
    out = []
    for line in text if isinstance(text, list) else re.split(r"[\r\n]+", str(text or "")):
        a, b = line if isinstance(line, (list, tuple)) and len(line) == 2 else \
            (line.split(":", 1) if ":" in str(line) else ("", line))
        a, b = tidy(a, 40), tidy(b, 80)
        if a or b:
            out.append([a, b])
    if len(out) > MAX_PLATE:
        raise Problem(422, f"Ein Typenschild hat höchstens {MAX_PLATE} Zeilen.")
    return out


class Site:
    """Unter welchen Adressen der Mandant erreichbar ist. Die Plattform nennt der App ihre eigenen Namen, den
    der Mandantenadresse zuerst und die automatischen zuletzt: <app>.<mandant>.<knoten>."""

    def __init__(self, names=""):
        own = [n.strip().rstrip("/") for n in names.split(",") if n.strip().startswith(("https://", "http://"))]
        self.base = own[0] if own else ""
        self.own = {n.split("://", 1)[1].lower() for n in own}
        last = own[-1].split("://", 1)[1].lower().partition(".")[2] if own else ""
        self.suffix = last if "." in last else ""
        self.scheme = own[-1].split("://", 1)[0] if own else ""

    def beside(self, origin):
        """Eine andere App dieses Mandanten: <app>.<mandant>.<knoten>. Freigegebene fremde Namen gehören nicht dazu."""
        scheme, _, host = origin.partition("://")
        app = host[:-len(self.suffix) - 1] if self.suffix and host.endswith("." + self.suffix) else ""
        return bool(re.fullmatch(r"[a-z0-9-]+", app)) and scheme == self.scheme

    def allowed(self, host, extra=()):
        if host in self.own or self.suffix and (host == self.suffix or host.endswith("." + self.suffix)
                                                and "." not in host[:-len(self.suffix) - 1]):
            return True
        return any(host == x or x.startswith("*.") and host.endswith(x[1:]) for x in extra)


class Store:
    def __init__(self, path, site=None):
        self.site = site or Site()
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript(SCHEMA)

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def one(self, sql, *args):
        return next(iter(self.rows(sql, *args)), None)

    def change(self):
        """`with store.change() as db:` -- alles oder nichts."""
        store = self

        class Change:
            def __enter__(self):
                store.lock.acquire()
                try:
                    store.db.execute("BEGIN IMMEDIATE")
                except BaseException:
                    store.lock.release()
                    raise
                return store.db

            def __exit__(self, kind, *_):
                try:
                    store.db.execute("ROLLBACK" if kind else "COMMIT")
                finally:
                    store.lock.release()
        return Change()

    def log(self, db, who, what):
        db.execute("INSERT INTO audit VALUES(?,?,?)", (now(), who, what[:300]))

    # ---------------------------------------------------------- Adressen
    def hosts(self):
        return [r["host"] for r in self.rows("SELECT host FROM hosts ORDER BY host")]

    def check_url(self, text):
        """Eine Adresse, zu der ein Etikett führen darf; sonst Problem mit einem Satz."""
        url = str(text or "").strip()
        if not url:
            raise Problem(422, "Die Adresse fehlt.")
        if len(url) > 600 or any(ord(c) < 33 or ord(c) == 127 or c in '\\<>"`{}|^' for c in url):
            raise Problem(422, "Die Adresse ist zu lang oder enthält Zeichen, die dort nicht hingehören.")
        url = quote(url, safe="%/:=&?~#+!$,;'@()*[]")
        try:
            p = urlsplit(url)
            port, host = p.port, (p.hostname or "").lower()
        except ValueError:
            raise Problem(422, "Das ist keine gültige Adresse.") from None
        if p.scheme not in ("https", "http") or not host or "@" in p.netloc:
            raise Problem(422, "Eine Adresse beginnt mit https:// und einem Namen.")
        full = host if port in (None, 443 if p.scheme == "https" else 80) else f"{host}:{port}"
        if p.scheme == "http" and not self.site.base.startswith("http://"):
            raise Problem(422, "Eine Adresse beginnt mit https://.")
        if not self.site.allowed(full, self.hosts()):
            raise Problem(422, f"„{full}“ gehört nicht zu diesem Mandanten. Ein Administrator kann den Namen unter "
                               "Einstellungen freigeben.")
        if full in self.site.own and re.match(r"/+(e|%65|%45)(/|$)", p.path or "/", re.I):
            raise Problem(422, "Ein Etikett kann nicht zu einem Etikett führen.")
        return url

    def usable(self, url):
        """Beim Scannen noch einmal gefragt: Ein Name kann inzwischen entzogen sein."""
        try:
            self.check_url(url)
            return True
        except Problem:
            return False

    def actions_of(self, pairs):
        out = []
        for title, url in pairs:
            if not str(url or "").strip():
                if tidy(title, 60):
                    raise Problem(422, f"Zum Ziel „{tidy(title, 60)}“ fehlt die Adresse.")
                continue
            out.append([tidy(title, 60) or "Öffnen", self.check_url(url)])
        if len(out) > MAX_ACTIONS:
            raise Problem(422, f"Ein Asset hat höchstens {MAX_ACTIONS} Ziele.")
        return out

    def add_host(self, host, who):
        host = tidy(host, 200).lower().removeprefix("https://").strip("/")
        if not HOST.match(host) or host.startswith("*.") and host.count(".") < 2:
            raise Problem(422, "Bitte nur einen Namen eintragen, etwa wiki.example.org oder *.example.org.")
        with self.change() as db:
            db.execute("INSERT OR IGNORE INTO hosts VALUES(?,?,?)", (host, now(), who))
            self.log(db, who, f"Adresse freigegeben: {host}")

    def drop_host(self, host, who):
        with self.change() as db:
            if db.execute("DELETE FROM hosts WHERE host=?", (host,)).rowcount:
                self.log(db, who, f"Adresse entzogen: {host}")

    # ------------------------------------------------------------ Assets
    @staticmethod
    def _asset(r):
        return dict(r, plate=json.loads(r["plate"]), actions=json.loads(r["actions"])) if r else None

    def assets(self, everything=True):
        return [self._asset(r) for r in self.rows(
            "SELECT * FROM assets" + ("" if everything else " WHERE state='active'") + " ORDER BY kind, title, id")]

    def asset(self, aid):
        return self._asset(self.one("SELECT * FROM assets WHERE id=?", aid))

    def need(self, aid):
        a = self.asset(aid)
        if not a:
            raise Problem(404, "Dieses Asset gibt es nicht (mehr).")
        return a

    def save(self, aid, doc, who, db=None):
        """Anlegen (aid leer) oder ändern. doc: title, kind, plate, actions, crop, state. → Kennung"""
        title, kind = tidy(doc["title"], 80), tidy(doc["kind"], 40)
        if not title:
            raise Problem(422, "Der Titel fehlt.")
        row = (title, kind or "Ding", json.dumps(plate_of(doc["plate"]), ensure_ascii=False),
               json.dumps(self.actions_of(doc["actions"]), ensure_ascii=False), int(bool(doc.get("crop"))),
               "inactive" if doc.get("state") == "inactive" else "active", now(), who)
        if db is None:
            with self.change() as db:
                return self._write(db, aid, row, who)
        return self._write(db, aid, row, who)

    def _write(self, db, aid, row, who):
        if aid and db.execute("UPDATE assets SET title=?, kind=?, plate=?, actions=?, crop=?, state=?, at=?, by=? WHERE id=?",
                              (*row, aid)).rowcount:
            self.log(db, who, f"Geändert: {row[0]}")
            return aid
        if db.execute("SELECT count(*) FROM assets").fetchone()[0] >= MAX_ASSETS:
            raise Problem(422, f"Mehr als {MAX_ASSETS} Assets nimmt diese App nicht auf.")
        aid = aid or secrets.token_hex(5)
        db.execute("INSERT INTO assets(title, kind, plate, actions, crop, state, at, by, id, picture, ratio) "
                   "VALUES(?,?,?,?,?,?,?,?,?,'',1)", (*row, aid))
        self.log(db, who, f"Angelegt: {row[0]}")
        return aid

    def delete(self, aid, who):
        a = self.need(aid)
        with self.change() as db:
            db.execute("DELETE FROM assets WHERE id=?", (aid,))
            db.execute("DELETE FROM pictures WHERE asset=?", (aid,))
            db.execute("UPDATE labels SET state='withdrawn', asset='', place='', partner='' WHERE asset=?", (aid,))
            self.log(db, who, f"Gelöscht: {a['title']}")

    def set_picture(self, aid, data, who, db=None):
        """Bild ablegen; leere Daten entfernen es."""
        kind = picture_type(data) if data else ""

        def put(db):
            db.execute("DELETE FROM pictures WHERE asset=?", (aid,))
            if data:
                db.execute("INSERT INTO pictures VALUES(?,?,?)", (aid, kind, data))
            sha = hashlib.sha256(data).hexdigest()[:12] if data else ""
            if not db.execute("UPDATE assets SET picture=?, ratio=?, at=?, by=? WHERE id=?",
                              (sha, ratio_of(data), now(), who, aid)).rowcount:
                raise Problem(404, "Dieses Asset gibt es nicht (mehr).")
        if db is not None:
            return put(db)
        with self.change() as db:
            put(db)

    def picture(self, aid):
        return self.one("SELECT type, data FROM pictures WHERE asset=?", aid)

    # --------------------------------------------------------- Etiketten
    def labels(self, aid):
        return self.rows("SELECT l.*, (SELECT coalesce(sum(n),0) FROM scans s WHERE s.code=l.code AND s.day>=?) AS scans "
                         "FROM labels l WHERE asset=? ORDER BY state, sheet, at, code",
                         (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d"), aid)

    def label(self, code):
        return self.one("SELECT * FROM labels WHERE code=?", code)

    def _new_label(self, db, aid, sheet, middle, place, partner, who):
        if db.execute("SELECT count(*) FROM labels WHERE asset=? AND state='active'", (aid,)).fetchone()[0] >= MAX_LABELS:
            raise Problem(422, f"Ein Asset hat höchstens {MAX_LABELS} Etiketten. Ziehen Sie alte zurück.")
        while True:
            code = "".join(secrets.choice(ALPHABET) for _ in range(10))
            if not db.execute("SELECT 1 FROM labels WHERE code=?", (code,)).fetchone():
                break
        db.execute("INSERT INTO labels VALUES(?,?,?,?,?,?,?,'active',?,?)",
                   (code, aid, sheet, SHEETS[sheet][1], middle, place, partner, now(), who))
        return code

    def for_print(self, aids, sheets, middle, place, strip, fresh, who):
        """Die Etiketten für einen Druck: vorhandene wieder, fehlende neu. `place` leer: egal welcher Ort.
        → [Kennung]"""
        middle, place, out = middle if middle in MIDDLES else "auto", tidy(place, 80), []
        with self.change() as db:
            made = 0
            for aid in aids:
                for sheet in sheets:
                    r = None if fresh else db.execute(
                        "SELECT code FROM labels WHERE asset=? AND sheet=? AND state='active' AND (?='' OR place=?) "
                        "ORDER BY at, code LIMIT 1", (aid, sheet, place, place)).fetchone()
                    if r:
                        code = r["code"]
                        db.execute("UPDATE labels SET middle=? WHERE code=?", (middle, code))
                    else:
                        code, made = self._new_label(db, aid, sheet, middle, place, "", who), made + 1
                    if sheet == "boden" and strip and not db.execute(
                            "SELECT 1 FROM labels WHERE partner=? AND state='active'", (code,)).fetchone():
                        self._new_label(db, aid, "abschnitt", "none", place, code, who)
                        made += 1
                    out.append(code)
            if made:
                self.log(db, who, f"{made} neue Etiketten")
        return out

    def strip_of(self, code):
        return self.one("SELECT * FROM labels WHERE partner=? AND state='active'", code)

    def change_label(self, code, who, place=None, line=None, withdraw=False):
        lb = self.label(code)
        if not lb or not lb["asset"]:
            raise Problem(404, "Dieses Etikett gibt es nicht.")
        with self.change() as db:
            if withdraw:
                db.execute("UPDATE labels SET state='withdrawn' WHERE code=?", (code,))
                self.log(db, who, f"Etikett zurückgezogen: {code}")
            if place is not None:
                db.execute("UPDATE labels SET place=? WHERE code=?", (tidy(place, 80), code))
            if line:
                try:
                    mm = float(line.replace(",", "."))
                except ValueError:
                    mm = 0
                if not 50 <= mm <= 150:
                    raise Problem(422, "Die Linie misst zwischen 50 und 150 mm.")
                db.execute("UPDATE labels SET size=? WHERE code=?", (round(SHEETS[lb["sheet"]][1] * mm / 100, 1), code))
        return lb

    def scan(self, code, count=True):
        """→ (Etikett, Asset). Unbekannt, zurückgezogen und abgeschaltet klingen gleich."""
        lb = self.label(code) if CODE.match(code) else None
        a = self.asset(lb["asset"]) if lb and lb["state"] == "active" else None
        if not a or a["state"] != "active":
            raise Problem(404, "Dieses Etikett gilt nicht, oder nicht mehr.")
        if count:
            with self.change() as db:
                db.execute("INSERT INTO scans VALUES(?,?,1) ON CONFLICT(code, day) DO UPDATE SET n=n+1", (code, now()[:10]))
        return lb, a

    # ---------------------------------------------------------- Einlesen
    def read_table(self, text, prefix=""):
        """Eingefügte Tabelle → [Zeile]. Spalten: Titel; Art; Adresse; Typenschild (Baujahr=2026 | Typ=X).
        Eine Zeile gehört zu einem vorhandenen Asset, wenn Titel und Art gleich sind."""
        lines = [x for x in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n") if x.strip()]
        if len(lines) > MAX_ROWS:
            raise Problem(422, f"Höchstens {MAX_ROWS} Zeilen auf einmal.")
        sep = "\t" if any("\t" in x for x in lines) else ";"
        have, out, seen = {(a["title"].lower(), a["kind"].lower()): a for a in self.assets()}, [], set()
        try:
            table = list(csv.reader(lines, delimiter=sep))
        except csv.Error as e:
            raise Problem(422, f"Die Tabelle ist nicht lesbar ({e}).") from None
        for i, cells in enumerate(table):
            cells = [c.strip() for c in cells] + [""] * 4
            if i == 0 and cells[0].lower().lstrip("\ufeff") in ("titel", "title", "name"):
                continue
            title, kind, url, plate = tidy(cells[0].lstrip("\ufeff"), 80), tidy(cells[1], 40) or "Ding", cells[2], cells[3]
            row = {"title": title, "kind": kind, "url": "", "plate": [], "id": "", "error": ""}
            try:
                if not title:
                    raise Problem(422, "Der Titel fehlt.")
                if url and "://" not in url:
                    url = prefix.strip() + url
                row["url"] = self.check_url(url) if url else ""
                row["plate"] = plate_of([re.sub(r"^([^=:]*)=", r"\1:", x, count=1) for x in plate.split("|")])
                key = title.lower(), kind.lower()
                if key in seen:
                    raise Problem(422, "Titel und Art stehen schon weiter oben.")
                seen.add(key)
                row["id"] = have[key]["id"] if key in have else ""
            except Problem as e:
                row["error"] = e.text
            out.append(row)
        return out

    def take_table(self, rows, who):
        """Alle Zeilen übernehmen. Bei vorhandenen Assets ersetzt eine Adresse das erste Ziel. → [Kennung]"""
        bad = [r for r in rows if r["error"]]
        if bad or not rows:
            raise Problem(422, f"{len(bad)} Zeilen sind noch nicht in Ordnung." if bad else "Die Tabelle ist leer.")
        out = []
        with self.change() as db:
            for r in rows:
                old = self.asset(r["id"]) if r["id"] else None
                acts = [list(x) for x in old["actions"]] if old else []
                if r["url"]:
                    acts = [[acts[0][0] if acts else "Öffnen", r["url"]]] + acts[1:]
                out.append(self.save(r["id"], {"title": r["title"], "kind": r["kind"], "actions": acts,
                                               "plate": r["plate"] or (old["plate"] if old else []),
                                               "crop": old["crop"] if old else 0,
                                               "state": old["state"] if old else "active"}, who, db))
        return out

    # ------------------------------------------------- Ausgeben, Zurückholen
    def export(self):
        out = []
        for a in self.assets():
            p = self.picture(a["id"])
            out.append({**{k: a[k] for k in ("id", "title", "kind", "plate", "actions", "state")}, "crop": bool(a["crop"]),
                        "picture": base64.b64encode(p["data"]).decode() if p else "",
                        "labels": [{k: lb[k] for k in ("code", "sheet", "size", "middle", "place", "partner", "state")}
                                   for lb in self.labels(a["id"])]})
        return {"format": FORMAT, "at": now(), "assets": out}

    def restore(self, doc, who):
        """Eine Ausgabe zurückholen, Kennungen eingeschlossen. → (Zahl der Assets, [Hinweis])"""
        if not isinstance(doc, dict) or doc.get("format") != FORMAT or not isinstance(doc.get("assets"), list):
            raise Problem(422, "Das ist keine Ausgabe dieser App.")
        notes = []
        try:
            with self.change() as db:
                for x in doc["assets"]:
                    if not re.fullmatch(r"[0-9a-f]{10}", str(x["id"])):
                        raise Problem(422, "Eine Kennung in der Datei ist ungültig.")
                    acts = []
                    for title, url in x["actions"]:
                        try:
                            acts += self.actions_of([(title, url)])
                        except Problem as e:
                            notes.append(f"{tidy(x['title'], 80)}: Ziel „{tidy(title, 60)}“ ausgelassen. {e.text}")
                    self.save(x["id"], {**x, "actions": acts}, who, db)
                    self.set_picture(x["id"], base64.b64decode(x.get("picture") or "", validate=True), who, db)
                    for lb in x["labels"]:
                        code = str(lb["code"])
                        if not CODE.match(code) or lb["sheet"] not in SHEETS or lb["middle"] not in MIDDLES:
                            raise Problem(422, "Ein Etikett in der Datei ist ungültig.")
                        old = db.execute("SELECT asset FROM labels WHERE code=?", (code,)).fetchone()
                        if old and old["asset"] not in ("", x["id"]):
                            notes.append(f"{tidy(x['title'], 80)}: Etikett {code} gehört hier schon zu etwas anderem.")
                            continue
                        partner = str(lb.get("partner") or "")
                        db.execute("INSERT OR REPLACE INTO labels VALUES(?,?,?,?,?,?,?,?,?,?)",
                                   (code, x["id"], lb["sheet"], min(300.0, max(10.0, float(lb["size"]))), lb["middle"],
                                    tidy(lb["place"], 80), partner if CODE.match(partner) else "",
                                    "active" if lb["state"] == "active" else "withdrawn", now(), who))
                self.log(db, who, f"Ausgabe eingelesen: {len(doc['assets'])} Assets")
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Problem(422, "Die Datei ist unvollständig oder beschädigt. Nichts wurde geändert.") from None
        return len(doc["assets"]), notes


def ratio_of(data):
    """Höhe durch Breite eines Bildes; 1, wenn sie nicht zu erkennen ist."""
    w = h = 0
    if data[:4] == b"\x89PNG":
        w, h = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    elif data[:3] == b"\xff\xd8\xff":
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            if 0xC0 <= data[i + 1] <= 0xCF and data[i + 1] not in (0xC4, 0xC8, 0xCC):
                h, w = int.from_bytes(data[i + 5:i + 7], "big"), int.from_bytes(data[i + 7:i + 9], "big")
                break
            i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    else:
        m = re.search(rb"<svg\b[^>]*?\sviewBox\s*=\s*[\"']([^\"']*)", data[:20000])
        try:
            w, h = [float(x) for x in re.split(r"[\s,]+", m[1].decode().strip())][2:4] if m else (0, 0)
        except ValueError:
            pass
    return min(6.0, max(.1, h / w)) if w > 0 and h > 0 else 1.0


def picture_type(data):
    if data[:3] == b"\xff\xd8\xff":
        if len(data) > MAX_PICTURE:
            raise Problem(413, "Das Bild ist größer als 1 MB.")
        return "image/jpeg"
    try:
        return svgcheck.check(data)
    except svgcheck.Refused as e:
        raise Problem(422, f"Dieses Bild geht nicht: {e}") from None
