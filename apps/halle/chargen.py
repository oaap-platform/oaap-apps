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
CREATE TABLE IF NOT EXISTS rueckruf(id INTEGER PRIMARY KEY AUTOINCREMENT, spiel INTEGER NOT NULL REFERENCES spiel(id) ON DELETE CASCADE, los INTEGER NOT NULL REFERENCES los(id) ON DELETE CASCADE, ergebnis TEXT);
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
    if w.get("fuehrung") is not None:       # nur in Spielen mit Rückruf (Stufe 3)
        if w["fuehrung"] not in ("keine", "auftrag", "meldung"):
            raise ValueError("fuehrung")
        c |= {"fuehrung": w["fuehrung"], "preis": ganz(w, "preis", 1, 9999)}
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
        # seit 0.28, Rückruf. status: NULL frei, gesperrt, zurueck. abgerechnet: der Rückruf, der sie erledigt hat. geheim: Spiel mit Rückruf, offen: von der Leitung aufgedeckt.
        for tafel, spalte in (("charge", "fuehrung TEXT"), ("charge", "status TEXT"), ("charge", "abgerechnet INTEGER"), ("spiel", "geheim INTEGER NOT NULL DEFAULT 0"), ("spiel", "offen INTEGER NOT NULL DEFAULT 0")):
            if spalte.split()[0] not in [x["name"] for x in self.db.execute(f"PRAGMA table_info({tafel})")]:
                self.db.execute(f"ALTER TABLE {tafel} ADD COLUMN {spalte}")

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
                n = self.db.execute("INSERT INTO charge(spiel, auftrag, lfd, team, menge, teil, zeit, daten, code, fuehrung) VALUES(?,?,?,?,?,?,?,?,?,?)", (
                    s["id"], c["auftrag"], c["lfd"], c["team"], c["menge"], c["teil"], c["zeit"], json.dumps({k: v for k, v in c.items() if k not in ("runde", "auftrag", "lfd", "team", "menge", "teil", "zeit", "fuehrung")}), code, c.get("fuehrung"))).lastrowid
                if c.get("fuehrung"):
                    self.db.execute("UPDATE spiel SET geheim=1 WHERE id=?", (s["id"],))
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
                if ort:         # ein neuer Status ändert die Kennung nicht
                    self.db.execute("UPDATE charge SET zwilling=? WHERE code=?", (ort, code))
                self.db.execute("DELETE FROM ausgang WHERE id=?", (i,))
            self.db.execute("COMMIT")

    def raum_weg(self, raum):
        with self.schloss:
            self.db.execute("DELETE FROM spiel WHERE raum=?", (raum,))

    def _hole(self, sql, *w):
        with self.schloss:
            return [dict(x) for x in self.db.execute(sql, w)]

    C = "SELECT c.*, s.nummer AS spielnummer, s.raum, s.offen FROM charge c JOIN spiel s ON s.id = c.spiel "
    L = "SELECT l.*, s.nummer AS spielnummer, s.raum, s.geheim, s.offen FROM los l JOIN spiel s ON s.id = l.spiel "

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
        return [_los(x) | {"davon": x["davon"]} for x in self._hole("SELECT l.*, s.nummer AS spielnummer, s.raum, s.geheim, s.offen, v.menge AS davon FROM verwendung v JOIN los l ON l.id=v.los JOIN spiel s ON s.id=l.spiel WHERE v.charge=? ORDER BY l.art DESC, l.nr", c["id"])]

    def verwendung(self, l):
        """Wo eine Materialcharge steckt: alle Chargen daraus, über alle Teams."""
        return [_charge(x) | {"davon": x["davon"]} for x in self._hole("SELECT c.*, s.nummer AS spielnummer, s.raum, s.offen, v.menge AS davon FROM verwendung v JOIN charge c ON c.id=v.charge JOIN spiel s ON s.id=c.spiel WHERE v.los=? ORDER BY c.zeit, c.id", l["id"])]

    def spiele(self, raum):
        return self._hole("SELECT s.*, COUNT(c.id) AS chargen, COALESCE(SUM(c.menge), 0) AS stueck FROM spiel s LEFT JOIN charge c ON c.spiel=s.id WHERE s.raum=? GROUP BY s.id ORDER BY s.runde DESC", raum)

    def liste(self, raum, spiel=None, team=0, auftrag=0, hoechstens=50, blick=None):
        """Neueste zuerst; spiel ist die Spielnummer, sonst das neueste. blick: nur, was dieses Team sehen darf (rueckruf.sieht), None alles."""
        return [_charge(x) for x in self._hole(self.C + "WHERE s.raum=? AND s.nummer=COALESCE(?, (SELECT nummer FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT 1)) AND (?=0 OR c.team=?) AND (?=0 OR c.auftrag=?) AND (? IS NULL OR c.fuehrung IS NULL OR s.offen OR (c.fuehrung='meldung' AND c.team=?)) ORDER BY c.zeit DESC, c.id DESC LIMIT ?",
                                               raum, spiel, raum, team, team, auftrag, auftrag, blick, blick, hoechstens)]

    # ---- Rückruf (rueckruf.py)
    def offene(self, raum, team=0, spiel=0, alle=False):
        """Noch nicht durch einen Rückruf erledigte Chargen des neuesten (oder dieses) Spiels, mit der Menge ihrer Materialchargen. alle: auch die erledigten."""
        l = [_charge(x) | {"lose": set()} for x in self._hole(self.C + "WHERE s.id=COALESCE(NULLIF(?, 0), (SELECT id FROM spiel WHERE raum=? ORDER BY runde DESC LIMIT 1)) AND (?=0 OR c.team=?) AND (? OR c.abgerechnet IS NULL) ORDER BY c.zeit, c.id", spiel, raum, team, team, int(alle))]
        je = {c["id"]: c for c in l}
        for v in self._hole("SELECT v.charge, v.los FROM verwendung v JOIN charge c ON c.id=v.charge WHERE c.spiel=?", l[0]["spiel"]) if l else ():
            if v["charge"] in je:
                je[v["charge"]]["lose"].add(v["los"])
        return l

    def lose(self, ids):
        return [_los(x) for x in self._hole(self.L + f"WHERE l.id IN ({','.join('?' * len(ids))}) ORDER BY l.art DESC, l.nr", *ids)]

    def lose_mit_teams(self, raum):
        """Materialchargen des neuesten Spiels, noch nicht zurückgerufen, mit den Teams, die daraus gemeldet haben."""
        je = {}
        for c in self.offene(raum):
            for i in c["lose"]:
                je.setdefault(i, set()).add(c["team"])
        weg = {x["los"] for x in self._hole("SELECT los FROM rueckruf WHERE ergebnis IS NOT NULL")}
        return [_los(x) | {"spiel": x["spiel"], "runde": x["runde"], "teams": sorted(je[x["id"]])} for x in self._hole(self.L.replace("s.raum,", "s.raum, s.runde,") + "WHERE s.raum=? ORDER BY l.nr", raum) if x["id"] in je and x["id"] not in weg]

    def setze_status(self, ids, status):
        with self.schloss:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.executemany("UPDATE charge SET status=? WHERE id=? AND abgerechnet IS NULL", [(status, i) for i in ids])
            self.db.execute("COMMIT")

    def rueckruf_neu(self, spiel, los):
        with self.schloss:
            return self.db.execute("INSERT INTO rueckruf(spiel, los) VALUES(?,?)", (spiel, los)).lastrowid

    def rueckruf(self, nr):
        x = self._hole("SELECT r.*, s.raum FROM rueckruf r JOIN spiel s ON s.id=r.spiel WHERE r.id=?", nr)
        return {**x[0], "ergebnis": json.loads(x[0]["ergebnis"]) if x[0]["ergebnis"] else None} if x else None

    def abgerechnet(self, r, teams):
        """Ergebnis festhalten: Betroffenes ist zurückgerufen, umsonst Gesperrtes bleibt gesperrt. Was im Zwilling steht, bekommt dort denselben Status."""
        with self.schloss:
            l = self.offene(r["raum"], 0, r["spiel"])
            self.db.execute("BEGIN IMMEDIATE")
            try:
                for c in l:
                    drin = r["los"] in c["lose"]
                    if not drin and c["status"] != "gesperrt":
                        continue
                    self.db.execute("UPDATE charge SET status=?, abgerechnet=? WHERE id=?", ("zurueck" if drin else "gesperrt", r["id"], c["id"]))
                    if c["zwilling"] not in (None, "abgelehnt"):
                        self.db.execute("INSERT INTO ausgang(code, inhalt) VALUES(?,?)", (c["code"] + "-s", json.dumps([{"op": "status", "key": "charge:" + c["code"], "to": s, "reason": "Rückruf in der Workshop-Halle"} for s in (("blocked", "recalled") if drin else ("blocked",))], ensure_ascii=False)))
                self.db.execute("UPDATE rueckruf SET ergebnis=? WHERE id=?", (json.dumps(teams), r["id"]))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def decke_auf(self, raum, nummer):
        """Danach sehen alle Teams alle Chargen dieses Spiels. → gab es etwas aufzudecken?"""
        with self.schloss:
            return self.db.execute("UPDATE spiel SET offen=1 WHERE raum=? AND nummer=? AND geheim=1 AND offen=0", (raum, nummer)).rowcount > 0

    def gemeldet(self, raum, runde, auftrag, lfd, sekunden=1.0):
        """Die Nummer einer eben gemeldeten Charge. Sie kommt auf einem anderen Thema als die Antwort, fast immer davor."""
        ende = time.monotonic() + sekunden
        while True:
            x = self._hole(self.C + "WHERE s.raum=? AND s.runde=? AND c.auftrag=? AND c.lfd=?", raum, runde, auftrag, lfd)
            if x or time.monotonic() > ende:
                return _charge(x[0])["nummer"] if x else None
            time.sleep(.05)


def _charge(x):
    return {**json.loads(x["daten"]), **{k: x[k] for k in ("id", "auftrag", "lfd", "team", "menge", "teil", "zeit", "code", "raum", "spielnummer", "zwilling", "spiel", "fuehrung", "status", "abgerechnet", "offen")}, "nummer": f"C-{x['spielnummer']}-{x['auftrag']}-{x['lfd']:02d}"}


def _los(x):
    return {**{k: x[k] for k in ("id", "nr", "art", "menge", "da", "code", "raum", "spielnummer", "geheim", "offen")}, "nummer": f"M-{x['spielnummer']}-{x['nr']:02d}", "material": ART[x["art"]], "lieferant": LIEFERANT[x["art"]][x["nr"] // 2 % 2]}


def verbrauch(c):
    """Strom und CO₂ einer Charge. Ohne Wetter kennt die Halle den Solaranteil nicht und rechnet mit Netzstrom."""
    anteil = SONNE.get(c.get("wetter"))
    netz = c["kwh"] * (1 - (anteil or 0))
    return {"kwh": c["kwh"], "solar": anteil, "co2_strom": round(netz * CO2_NETZ, 2), "co2_material": round(c["menge"] * (CO2_ROHLING + CO2_SCHMIER), 2),
            "co2": round(netz * CO2_NETZ + c["menge"] * (CO2_ROHLING + CO2_SCHMIER), 2), "schmierstoff_l": round(c["menge"] * LITER, 2)}
