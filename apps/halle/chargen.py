"""Chargen (RFC-0168): die Akte. Jede Rückmeldung in der Halle ist eine Charge mit Herkunft; hier bekommt sie ihre Nummer und bleibt nachschlagbar.

Der Schiedsrichter schickt, was nur er weiß (Mengen, Materialchargen, Zeiten), und wiederholt es, bis wir bestätigen. Die Spielnummer
vergibt diese Datei: Datum und laufendes Spiel des Tages, über alle Räume, weil sich Auftragsnummern auch zwischen Räumen wiederholen.
Personen stehen nirgends, nur Teamnummern.
"""
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
    ZONE = ZoneInfo("Europe/Berlin")
except Exception:       # keine Zonendaten: dann die Uhr des Rechners
    ZONE = None

BEHALTEN = 5            # Spiele je Raum
ZEICHEN = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # ohne I, L, O, 0 und 1
ART = {"R": "Rohling", "K": "Kühlschmierstoff"}
# Alles erfunden. Namen, die niemand für eine Firma hält.
LIEFERANT = {"R": ("Musterguss", "Beispielmetall"), "K": ("Probeöl", "Probeöl")}
SONNE = {"sonnig": .9, "wolkig": .5, "bedeckt": .1}     # Anteil eigener Solarstrom
CO2_NETZ, CO2_ROHLING, CO2_SCHMIER = .4, .8, .02        # kg je kWh, je Rohling, je Teilesatz
LITER = .05

SCHEMA = """
CREATE TABLE IF NOT EXISTS zaehler(tag TEXT PRIMARY KEY, nr INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS spiel(id INTEGER PRIMARY KEY, raum TEXT NOT NULL, runde INTEGER NOT NULL, nummer TEXT NOT NULL UNIQUE, begonnen INTEGER NOT NULL, UNIQUE(raum, runde));
CREATE TABLE IF NOT EXISTS los(id INTEGER PRIMARY KEY, spiel INTEGER NOT NULL REFERENCES spiel(id) ON DELETE CASCADE, nr INTEGER NOT NULL, art TEXT NOT NULL, menge INTEGER NOT NULL, da INTEGER NOT NULL,
  code TEXT NOT NULL UNIQUE, UNIQUE(spiel, nr));
CREATE TABLE IF NOT EXISTS charge(id INTEGER PRIMARY KEY, spiel INTEGER NOT NULL REFERENCES spiel(id) ON DELETE CASCADE, auftrag INTEGER NOT NULL, lfd INTEGER NOT NULL, team INTEGER NOT NULL, menge INTEGER NOT NULL,
  teil TEXT NOT NULL, zeit INTEGER NOT NULL, daten TEXT NOT NULL, code TEXT NOT NULL UNIQUE, UNIQUE(spiel, auftrag, lfd));
CREATE TABLE IF NOT EXISTS verwendung(charge INTEGER NOT NULL REFERENCES charge(id) ON DELETE CASCADE, los INTEGER NOT NULL REFERENCES los(id) ON DELETE CASCADE, menge INTEGER NOT NULL, PRIMARY KEY(charge, los));
CREATE TABLE IF NOT EXISTS ausgang(id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, inhalt TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS verwendung_los ON verwendung(los);
"""


def ganz(w, k, ab=0, bis=1 << 53):
    n = w.get(k)
    if type(n) is not int or not ab <= n <= bis:
        raise ValueError(k)
    return n


def pruefe(w):
    """→ geprüfte Angaben. Der Broker gehört dieser App und Node-RED, trotzdem kommt nur Bekanntes in die Akte."""
    c = {k: ganz(w, k, ab, bis) for k, ab, bis in (("runde", 1, 1 << 53), ("auftrag", 1, 999999), ("lfd", 1, 9999), ("team", 1, 6), ("menge", 1, 9999), ("soll", 1, 99999), ("ist", 1, 99999), ("zeit", 1, 1 << 53),
                                                   ("von", 1, 1 << 53), ("bis", 1, 1 << 53), ("wartezeit", 0, 1 << 30), ("stoerungen", 0, 9999))}
    if not isinstance(w.get("teil"), str) or not 1 <= len(w["teil"]) <= 40:
        raise ValueError("teil")
    c |= {"teil": w["teil"], "eilig": w.get("eilig") is True, "regel": w.get("regel") is True, "wetter": w.get("wetter") if w.get("wetter") in SONNE else None}
    if isinstance(w.get("kwh"), bool) or not isinstance(w.get("kwh"), (int, float)) or not 0 <= w["kwh"] < 1e6:
        raise ValueError("kwh")
    c["kwh"] = w["kwh"]
    r, e = w.get("ruesten"), w.get("euro")
    if isinstance(r, dict):
        c["ruesten"] = {k: ganz(r, k) for k in ("von", "bis")}
    if isinstance(e, dict):
        c["euro"] = {k: ganz(e, k) for k in ("ruesten", "fertigen", "strom")}
    teile = [{"nr": ganz(x, "nr", 1), "menge": ganz(x, "menge", 1), "los": ganz(x, "los", 1), "da": ganz(x, "da", 1), "art": x.get("art")} for x in w.get("teile") or []]
    if len(teile) > 200 or any(sum(x["menge"] for x in teile if x["art"] == a) != c["menge"] for a in ART) or any(x["art"] not in ART for x in teile):
        raise ValueError("teile")       # eine Charge ohne vollständige Herkunft wäre schlimmer als keine
    return c, teile


class Chargen:
    def __init__(self, ordner):
        self.schloss = threading.RLock()
        self.db = sqlite3.connect(os.path.join(ordner, "chargen.sqlite"), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        for x in ("PRAGMA journal_mode=WAL", "PRAGMA synchronous=NORMAL", "PRAGMA foreign_keys=ON"):
            self.db.execute(x)
        self.db.executescript(SCHEMA)
        if "zwilling" not in [x["name"] for x in self.db.execute("PRAGMA table_info(charge)")]:     # seit 0.27: NULL nicht dorthin, '' unterwegs, sonst die Kennung im Zwilling
            self.db.execute("ALTER TABLE charge ADD COLUMN zwilling TEXT")

    def _code(self):
        while True:
            c = "".join(secrets.choice(ZEICHEN) for _ in range(10))
            if not self.db.execute("SELECT 1 FROM charge WHERE code=? UNION SELECT 1 FROM los WHERE code=?", (c, c)).fetchone():
                return c

    def _spiel(self, raum, runde):
        s = self.db.execute("SELECT * FROM spiel WHERE raum=? AND runde=?", (raum, runde)).fetchone()
        if s:
            return s
        tag = datetime.fromtimestamp(runde / 1000, ZONE).strftime("%y%m%d")
        nr = self.db.execute("INSERT INTO zaehler VALUES(?, 1) ON CONFLICT(tag) DO UPDATE SET nr = nr + 1 RETURNING nr", (tag,)).fetchall()[0][0]
        self.db.execute("INSERT INTO spiel(raum, runde, nummer, begonnen) VALUES(?,?,?,?)", (raum, runde, f"{tag}{nr:02d}", runde))
        self.db.execute("DELETE FROM spiel WHERE raum=? AND id NOT IN (SELECT id FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT ?)", (raum, raum, BEHALTEN))
        return self.db.execute("SELECT * FROM spiel WHERE raum=? AND runde=?", (raum, runde)).fetchone()

    def nimm(self, raum, w, hinaus=None):
        """Eine Charge aufnehmen → Kennung oder None, wenn ihr Spiel schon abgeräumt ist. Dieselbe noch einmal ändert nichts.
        hinaus(Charge, Material) → Schreibbefehle für den Zwilling; sie kommen in derselben Buchung in den Ausgang."""
        c, teile = pruefe(w)
        with self.schloss:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                s = self._spiel(raum, c["runde"])
                if s is None:       # älter als die letzten fünf
                    self.db.execute("ROLLBACK")
                    return None
                da = self.db.execute("SELECT code FROM charge WHERE spiel=? AND auftrag=? AND lfd=?", (s["id"], c["auftrag"], c["lfd"])).fetchone()
                if da:
                    self.db.execute("ROLLBACK")
                    return da["code"]
                code = self._code()
                n = self.db.execute("INSERT INTO charge(spiel, auftrag, lfd, team, menge, teil, zeit, daten, code) VALUES(?,?,?,?,?,?,?,?,?)", (
                    s["id"], c["auftrag"], c["lfd"], c["team"], c["menge"], c["teil"], c["zeit"], json.dumps({k: v for k, v in c.items() if k not in ("runde", "auftrag", "lfd", "team", "menge", "teil", "zeit")}), code)).lastrowid
                for x in teile:
                    self.db.execute("INSERT OR IGNORE INTO los(spiel, nr, art, menge, da, code) VALUES(?,?,?,?,?,?)", (s["id"], x["nr"], x["art"], x["los"], x["da"], self._code()))
                    los = self.db.execute("SELECT id FROM los WHERE spiel=? AND nr=? AND art=?", (s["id"], x["nr"], x["art"])).fetchone()
                    if not los:
                        raise ValueError("los")
                    self.db.execute("INSERT INTO verwendung VALUES(?,?,?) ON CONFLICT(charge, los) DO UPDATE SET menge = menge + excluded.menge", (n, los["id"], x["menge"]))
                if hinaus:
                    c_ = self.per_code(code)[1]
                    self.db.execute("INSERT INTO ausgang(code, inhalt) VALUES(?,?)", (code, json.dumps(hinaus(c_, self.herkunft(c_)), ensure_ascii=False)))
                    self.db.execute("UPDATE charge SET zwilling='' WHERE id=?", (n,))
                self.db.execute("COMMIT")
                return code
            except BaseException:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise

    def ausgang(self, hoechstens):
        return self._hole("SELECT * FROM ausgang ORDER BY id LIMIT ?", hoechstens)

    def zugestellt(self, l):
        """l: (Zeile des Ausgangs, Kennung der Charge, Kennung im Zwilling). Die Charge kann inzwischen abgeräumt sein."""
        with self.schloss:
            self.db.execute("BEGIN IMMEDIATE")
            for i, code, ort in l:
                self.db.execute("UPDATE charge SET zwilling=? WHERE code=?", (ort, code))
                self.db.execute("DELETE FROM ausgang WHERE id=?", (i,))
            self.db.execute("COMMIT")

    def raum_weg(self, raum):
        with self.schloss:
            self.db.execute("DELETE FROM spiel WHERE raum=?", (raum,))

    def _hole(self, sql, *w):
        with self.schloss:
            return [dict(x) for x in self.db.execute(sql, w)]

    C = "SELECT c.*, s.nummer AS spielnummer, s.raum FROM charge c JOIN spiel s ON s.id = c.spiel "
    L = "SELECT l.*, s.nummer AS spielnummer, s.raum FROM los l JOIN spiel s ON s.id = l.spiel "

    def per_code(self, code):
        """→ ('charge' | 'los', Zeile) oder None"""
        code = code.upper()
        if x := self._hole(self.C + "WHERE c.code=?", code):
            return "charge", _charge(x[0])
        if x := self._hole(self.L + "WHERE l.code=?", code):
            return "los", _los(x[0])

    def per_nummer(self, raum, text):
        """„C-26122901-1009-02“, „1009-2“, „M-26122901-07“ oder „M-7“ in diesem Raum. Ohne Spielnummer das neueste Spiel mit Chargen."""
        t = re.sub(r"\s+", "", str(text)).upper()
        if m := re.fullmatch(r"(?:C-)?(?:(\d{8,9})-)?(\d{1,6})-(\d{1,4})", t):
            x = self._hole(self.C + "WHERE s.raum=? AND s.nummer=COALESCE(?, (SELECT nummer FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT 1)) AND c.auftrag=? AND c.lfd=?", raum, m[1], raum, int(m[2]), int(m[3]))
            return ("charge", _charge(x[0])) if x else None
        if m := re.fullmatch(r"M-(?:(\d{8,9})-)?(\d{1,6})", t):
            x = self._hole(self.L + "WHERE s.raum=? AND s.nummer=COALESCE(?, (SELECT nummer FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT 1)) AND l.nr=?", raum, m[1], raum, int(m[2]))
            return ("los", _los(x[0])) if x else None

    def herkunft(self, c):
        """Woraus eine Charge besteht: ihre Materialchargen mit Menge."""
        return [_los(x) | {"davon": x["davon"]} for x in self._hole("SELECT l.*, s.nummer AS spielnummer, s.raum, v.menge AS davon FROM verwendung v JOIN los l ON l.id=v.los JOIN spiel s ON s.id=l.spiel WHERE v.charge=? ORDER BY l.art DESC, l.nr", c["id"])]

    def verwendung(self, l):
        """Wo eine Materialcharge steckt: alle Chargen daraus, über alle Teams."""
        return [_charge(x) | {"davon": x["davon"]} for x in self._hole("SELECT c.*, s.nummer AS spielnummer, s.raum, v.menge AS davon FROM verwendung v JOIN charge c ON c.id=v.charge JOIN spiel s ON s.id=c.spiel WHERE v.los=? ORDER BY c.zeit, c.id", l["id"])]

    def spiele(self, raum):
        return self._hole("SELECT s.*, COUNT(c.id) AS chargen, COALESCE(SUM(c.menge), 0) AS stueck FROM spiel s LEFT JOIN charge c ON c.spiel=s.id WHERE s.raum=? GROUP BY s.id ORDER BY s.runde DESC", raum)

    def liste(self, raum, spiel=None, team=0, auftrag=0, hoechstens=50):
        """Neueste zuerst; spiel ist die Spielnummer, sonst das neueste."""
        return [_charge(x) for x in self._hole(self.C + "WHERE s.raum=? AND s.nummer=COALESCE(?, (SELECT nummer FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT 1)) AND (?=0 OR c.team=?) AND (?=0 OR c.auftrag=?) ORDER BY c.zeit DESC, c.id DESC LIMIT ?",
                                               raum, spiel, raum, team, team, auftrag, auftrag, hoechstens)]

    def gemeldet(self, raum, runde, auftrag, lfd, sekunden=1.0):
        """Die Nummer einer eben gemeldeten Charge. Sie kommt auf einem anderen Thema als die Antwort, fast immer davor."""
        ende = time.monotonic() + sekunden
        while True:
            x = self._hole(self.C + "WHERE s.raum=? AND s.runde=? AND c.auftrag=? AND c.lfd=?", raum, runde, auftrag, lfd)
            if x or time.monotonic() > ende:
                return _charge(x[0])["nummer"] if x else None
            time.sleep(.05)


def _charge(x):
    return {**json.loads(x["daten"]), **{k: x[k] for k in ("id", "auftrag", "lfd", "team", "menge", "teil", "zeit", "code", "raum", "spielnummer", "zwilling")}, "nummer": f"C-{x['spielnummer']}-{x['auftrag']}-{x['lfd']:02d}"}


def _los(x):
    return {**{k: x[k] for k in ("id", "nr", "art", "menge", "da", "code", "raum", "spielnummer")}, "nummer": f"M-{x['spielnummer']}-{x['nr']:02d}", "material": ART[x["art"]], "lieferant": LIEFERANT[x["art"]][x["nr"] // 2 % 2]}


def verbrauch(c):
    """Strom und CO₂ einer Charge. Ohne Wetter kennt die Halle den Solaranteil nicht und rechnet mit Netzstrom."""
    anteil = SONNE.get(c.get("wetter"))
    netz = c["kwh"] * (1 - (anteil or 0))
    return {"kwh": c["kwh"], "solar": anteil, "co2_strom": round(netz * CO2_NETZ, 2), "co2_material": round(c["menge"] * (CO2_ROHLING + CO2_SCHMIER), 2),
            "co2": round(netz * CO2_NETZ + c["menge"] * (CO2_ROHLING + CO2_SCHMIER), 2), "schmierstoff_l": round(c["menge"] * LITER, 2)}
