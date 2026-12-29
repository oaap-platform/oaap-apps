"""Räume, Zugänge und wer wohin gehört. Eine Datei in /data; Node-RED bekommt daraus die Liste der Räume.

Ein Raum trennt Spiele, keine Kunden. Eine Person ist in höchstens einem Raum. Beitritt mit Team-Code oder durch die Leitung.
"""
import collections
import datetime
import json
import os
import re
import secrets
import threading
import time

from mcpdoor import Refused

ZEICHEN = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"    # ohne I, O, 0, 1
VORGABE, HOECHSTENS = "elbfabrik", 6
NICHT_DA = "Diesen Raum gibt es nicht mehr."


def code(n=6):
    return "".join(secrets.choice(ZEICHEN) for _ in range(n))


def einstellungen(w):
    """Formular → geprüfte Einstellungen."""
    titel = " ".join("".join(c if c.isprintable() else " " for c in w.get("titel", "")).split())
    if not 1 <= len(titel) <= 40:
        raise Refused("Der Name des Raums hat 1 bis 40 Zeichen.")
    if not re.fullmatch(r"[1-6]", w.get("teams", "")):
        raise Refused("Ein Raum hat 1 bis 6 Teams.")
    if not re.fullmatch(r"\d|1[0-2]", w.get("start", "0")):
        raise Refused("Zum Start gibt es 1 bis 12 Aufträge, oder 0 für die acht Übungsaufträge.")
    bis = w.get("bis", "")
    try:
        bis = bis and datetime.date.fromisoformat(bis).isoformat()
    except ValueError:
        raise Refused("Das Ende ist ein Datum, zum Beispiel 2027-01-31, oder leer.") from None
    return {"titel": titel, "teams": int(w["teams"]), "start": int(w.get("start", "0")), "bis": bis, "zwilling": w.get("zwilling") == "1"}


class Raeume:
    def __init__(self, ordner, geaendert=lambda: None):
        self.datei, self.schloss, self.geaendert = os.path.join(ordner, "raeume.json"), threading.RLock(), geaendert
        self.versuche = collections.defaultdict(collections.deque)
        os.makedirs(ordner, exist_ok=True)
        try:
            with open(self.datei, encoding="utf-8") as f:
                self.d = json.load(f)
        except FileNotFoundError:
            self.d = {"raeume": {}, "personen": {}}
            self._anlegen(VORGABE, {"titel": "Elbfabrik", "teams": 6, "start": 0, "bis": ""})
            self._uebernehmen(os.path.join(ordner, "teams.json"))
            self._sichern()

    def _uebernehmen(self, alt):
        """Bis 0.2 gab es eine Halle und teams.json: Codes und Personen kommen in den Raum der Vorgabe."""
        try:
            with open(alt, encoding="utf-8") as f:
                t = json.load(f)
        except FileNotFoundError:
            return
        self.d["raeume"][VORGABE]["codes"] = t["codes"]
        self.d["personen"] = {k: {**v, "raum": VORGABE} for k, v in t["personen"].items()}

    def _sichern(self):
        with open(self.datei + ".neu", "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False, indent=1)
        os.replace(self.datei + ".neu", self.datei)

    def _neue_codes(self, n):
        da, neu = {c for r in self.d["raeume"].values() for c in r["codes"].values()}, set()
        while len(neu) < n:
            neu |= {code()} - da
        return list(neu)

    def _anlegen(self, rid, e):
        self.d["raeume"][rid] = {**e, "anzeige": code(16), "codes": {}, "angelegt": int(time.time())}
        self.d["raeume"][rid]["codes"] = {str(i + 1): c for i, c in enumerate(self._neue_codes(e["teams"]))}

    # ---- lesen
    def alle(self):
        with self.schloss:
            return json.loads(json.dumps(self.d["raeume"]))

    def raum(self, rid):
        r = self.alle().get(rid)
        if not r:
            raise Refused(NICHT_DA)
        return r

    def liste(self):
        """Was Node-RED wissen muss. Die Team-Codes gehören nicht dazu."""
        return [{"id": k, **{f: r[f] for f in ("titel", "teams", "start", "anzeige")}} for k, r in self.alle().items()]

    @staticmethod
    def zu(r):
        return bool(r["bis"]) and time.strftime("%Y-%m-%d") > r["bis"]

    def personen(self, rid=None):
        with self.schloss:
            return {k: dict(v) for k, v in self.d["personen"].items() if rid in (None, v["raum"])}

    def platz(self, person):
        """→ (Raum, Team). Ohne Beitritt (der einzige Raum oder None, 0)."""
        with self.schloss:
            p, r = self.d["personen"].get(person), self.d["raeume"]
            return (p["raum"], p["team"]) if p else (next(iter(r)) if len(r) == 1 else None, 0)

    # ---- ändern
    def oeffnen(self, e):
        with self.schloss:
            if len(self.d["raeume"]) >= HOECHSTENS:
                raise Refused(f"Höchstens {HOECHSTENS} Räume. Zuerst einen löschen.")
            rid = "r-" + code(8).lower()
            self._anlegen(rid, e)
            self._sichern()
        self.geaendert()
        return rid

    def aendern(self, rid, e):
        with self.schloss:
            self.raum(rid)
            r = self.d["raeume"][rid]
            r.update(e)
            r["codes"] = {k: c for k, c in r["codes"].items() if int(k) <= e["teams"]}
            fehlt = [str(i) for i in range(1, e["teams"] + 1) if str(i) not in r["codes"]]
            r["codes"].update(zip(fehlt, self._neue_codes(len(fehlt))))
            self.d["personen"] = {k: p for k, p in self.d["personen"].items() if p["raum"] != rid or p["team"] <= e["teams"]}
            self._sichern()
        self.geaendert()

    def merke_auftraege(self, rid, n):
        """Wie viele Aufträge die nächste neue Runde bekommt."""
        with self.schloss:
            if rid in self.d["raeume"]:
                self.d["raeume"][rid]["auftraege"] = n
                self._sichern()

    def merke_profil(self, rid, name):
        """Womit zuletzt vorbereitet wurde; nur zur Anzeige."""
        with self.schloss:
            if rid in self.d["raeume"]:
                self.d["raeume"][rid]["profil"] = name
                self._sichern()

    def loeschen(self, rid):
        with self.schloss:
            r = self.raum(rid)
            if len(self.d["raeume"]) == 1:
                raise Refused("Der letzte Raum bleibt. Zuerst einen anderen öffnen.")
            del self.d["raeume"][rid]
            self.d["personen"] = {k: p for k, p in self.d["personen"].items() if p["raum"] != rid}
            self._sichern()
        self.geaendert()
        return r["titel"]

    def neue_codes(self, rid):
        with self.schloss:
            self.raum(rid)
            r = self.d["raeume"][rid]
            r["codes"] = {str(i + 1): c for i, c in enumerate(self._neue_codes(r["teams"]))}
            self._sichern()

    def neue_anzeige(self, rid):
        with self.schloss:
            self.raum(rid)
            self.d["raeume"][rid]["anzeige"] = code(16)
            self._sichern()
        self.geaendert()

    def setze(self, person, name, rid, team):
        """team 0 nimmt die Person heraus."""
        with self.schloss:
            if team:
                if team > self.raum(rid)["teams"]:
                    raise Refused("Dieses Team gibt es in diesem Raum nicht.")
                self.d["personen"][person] = {"raum": rid, "team": team, "name": name[:80], "seit": int(time.time())}
            else:
                self.d["personen"].pop(person, None)
            self._sichern()

    def loese_alle(self, rid):
        """Nimmt alle Personen eines Raums aus ihren Teams, zum Beispiel vor dem nächsten Workshop. → wie viele"""
        with self.schloss:
            self.raum(rid)
            weg = [k for k, p in self.d["personen"].items() if p["raum"] == rid]
            for k in weg:
                del self.d["personen"][k]
            self._sichern()
            return len(weg)

    def beitreten(self, person, name, eingabe):
        """→ (Raum, Team)"""
        with self.schloss:
            v, jetzt = self.versuche[person], time.monotonic()
            while v and jetzt - v[0] > 600:
                v.popleft()
            if len(v) >= 10:
                raise Refused("Zu viele falsche Codes. Bitte in zehn Minuten noch einmal oder die Leitung fragen.")
            eingabe = "".join(str(eingabe).upper().split()).replace("-", "")
            for rid, r in self.d["raeume"].items():
                for n, c in r["codes"].items():
                    if secrets.compare_digest(c.encode(), eingabe.encode()):
                        if self.zu(r):
                            raise Refused("Dieser Raum ist beendet. Bitte die Leitung fragen.")
                        v.clear()
                        self.setze(person, name, rid, int(n))
                        return rid, int(n)
            v.append(jetzt)
            raise Refused("Diesen Team-Code gibt es nicht. Der Code hat sechs Zeichen und kommt von der Leitung.")
