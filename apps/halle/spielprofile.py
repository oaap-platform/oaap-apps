"""Spielprofile (CS 1373): alle Einstellungen eines Spiels unter einem Namen, und der eine Weg, ein Spiel damit vorzubereiten.

Die Seite der Leitung und der Assistent „Spielleitung“ rufen dieselbe Funktion `vorbereiten`. Acht Profile sind fest,
eigene stehen in /data/profile.json und gelten in allen Räumen."""
import json
import os
import re
import threading

from mcpdoor import Refused

EIGENE_MAX = 12
JE_TEAM, LISTEN = 6, 9999       # wie im Schiedsrichter
SCHALTER = {"tausch": "Tauschen", "sonne": "Strom und Sonne", "fahrgeld": "Fahrten kosten", "vorzug": "Vorziehen und Eilaufträge"}
# Die Halle denkt mit (RFC-0166); gehen auch ohne Gewinn.
REGELN = {"regeln": "Regeln und Empfehlungen", "weitermachen": "Weitermachen"}
# Rückverfolgung (RFC-0168). Chargen allein ändern nichts am Spiel, der Rückruf schon.
HERKUNFT = {"chargen": "Chargen", "rueckruf": "Chargenführung und Rückruf"}
TRAINING = {"training": "Gleiche Aufträge für alle"}
ALLE = SCHALTER | REGELN | HERKUNFT | TRAINING
FAHREN = {0: "keine", 1: "vier, fahren von selbst", 2: "vier, auf Bestellung", 3: "auf Bestellung, mit Ausfällen"}


def _p(name, spiel="gewinn", an=(), grad=0, takte=0, auftraege=8, tempo=2, teams=0, zonen=""):
    """teams 0: wie im Raum. zonen: Gefahrenzonen, wie E3:H8 geschrieben."""
    return {"name": name, "spiel": spiel, **{k: k in an for k in ALLE}, "grad": grad, "fahrzeuge": 4 if grad else 0, "tempo": tempo, "teams": teams, "zonen": zonen, "takte": takte, "auftraege": auftraege}


FEST = [_p("Kennenlernen", "stueck"), _p("Gewinn", takte=10), _p("Handel und Sonne", an=("tausch", "sonne"), grad=1, takte=20), _p("Volle Fabrik", an=SCHALTER, grad=2, takte=20),
        _p("Halle denkt mit", an=("fahrgeld", *REGELN), grad=2, takte=10), _p("Chargen", an=("sonne", "chargen"), grad=1, takte=10), _p("Rückruf", an=HERKUNFT, grad=1, takte=10),
        _p("Training", an=("sonne", *REGELN, *TRAINING), takte=10, auftraege=4)]


def glatt(name):
    return " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())


def worte(p):
    """→ Spalten für Mensch und KI; dieselben Wörter wie auf der Seite."""
    return {"rangliste": "Gewinn" if p["spiel"] == "gewinn" else "gemeldete Stück", "dazu": ", ".join(t for k, t in ALLE.items() if p.get(k)) or "nichts",
            "fahrzeuge": (("drei, " if p["fahrzeuge"] == 3 else "zwei, ") + FAHREN[3] if p["grad"] == 3 else FAHREN[p["grad"]]) + (", schnell" if p["grad"] and p.get("tempo") == 3 else ""),
            "rundenuhr": f"{p['takte']} Takte, zusammen {p['takte'] * 3 // 2} Minuten" if p["takte"] else "ohne Uhr", "auftraege": f"{p['auftraege']} je Team, für alle gleich" if p.get("training") else p["auftraege"], **({"teams": p["teams"]} if p.get("teams") else {}), **({"gefahrenzonen": p["zonen"]} if p.get("zonen") else {})}


def aus_formular(w):
    """Die eine Eingabemaske für Profile und Räume → geprüftes Profil (ohne Namen). Sagt gleich, was nicht zusammenpasst."""
    from werkzeuge import felder
    zahl = lambda k, erlaubt, sonst=None: int(w[k]) if re.fullmatch(r"[0-9]{1,2}", w.get(k, "")) and int(w[k]) in erlaubt else sonst if k not in w and sonst is not None else -1
    p = {"name": glatt(w.get("profil", "")), "spiel": w.get("spiel", ""), **{k: w.get(k) == "1" for k in ALLE}, "tempo": zahl("tempo", (2, 3), 2), "teams": zahl("teams", range(7), 0),
         "zonen": "".join(w.get("zonen", "").upper().split()), "takte": zahl("takte", (0, 10, 20, 30)), "auftraege": zahl("auftraege", range(1, 13))}
    if p["spiel"] not in ("stueck", "gewinn") or not re.fullmatch(r"[0-2]-0|3-[23]", w.get("grad", "")) or -1 in (p["tempo"], p["teams"]):
        raise Refused("So passen die Einstellungen nicht. Bitte die Seite neu laden.")
    if -1 in (p["takte"], p["auftraege"]):
        raise Refused("Ein Spiel hat 1 bis 12 Aufträge und 10, 20, 30 oder keine Takte.")
    p["grad"] = int(w["grad"][0])
    p["fahrzeuge"] = int(w["grad"][2]) if p["grad"] == 3 else 4 if p["grad"] else 0
    if p["spiel"] == "stueck" and (l := [t for k, t in SCHALTER.items() if p[k]]):
        raise Refused(", ".join(f"„{x}“" for x in l) + (" gehen" if len(l) > 1 else " geht") + " nur, wenn die Rangliste nach Gewinn zählt.")
    if p["weitermachen"] and not p["regeln"]:
        raise Refused("„Weitermachen“ geht nur zusammen mit „Regeln und Empfehlungen“.")
    if p["rueckruf"] and not (p["chargen"] and p["spiel"] == "gewinn"):
        raise Refused("„Chargenführung und Rückruf“ geht nur zusammen mit „Chargen“ und wenn die Rangliste nach Gewinn zählt.")
    if p["training"]:
        passt_nicht = [t for k, t in ALLE.items() if k in ("tausch", "vorzug", "rueckruf") and p[k]] + (["Fahrzeuge"] if p["grad"] else [])
        if passt_nicht:
            raise Refused("„Gleiche Aufträge für alle“ geht nicht zusammen mit " + ", ".join(f"„{x}“" for x in passt_nicht) + ". Im Training arbeitet jedes Team für sich.")
        if p["auftraege"] > JE_TEAM:
            raise Refused(f"Im Training liegen je Team höchstens {JE_TEAM} Aufträge bereit.")
    if len(p["zonen"]) > 100:
        raise Refused("Die Gefahrenzonen sind zu lang, höchstens 100 Zeichen.")
    if p["zonen"]:
        felder(p["zonen"])
    return p


def aus_stand(name, halle_, fahrzeuge, takte, auftraege):
    """Was in einem Raum gerade eingestellt ist, als Profil."""
    gewinn = halle_.get("spiel") == "gewinn"
    return {"name": glatt(name), "spiel": "gewinn" if gewinn else "stueck", **{k: gewinn and bool(halle_.get(k)) for k in SCHALTER}, **{k: bool(halle_.get(k)) for k in REGELN | HERKUNFT | TRAINING},
            "grad": fahrzeuge["grad"], "fahrzeuge": len(fahrzeuge["fahrzeuge"]), "tempo": fahrzeuge.get("tempo", 2) if fahrzeuge["grad"] else 2, "teams": 0, "zonen": zonen(fahrzeuge), "takte": takte, "auftraege": auftraege}


def zonen(fahrzeuge):
    """Die Zonenfelder als möglichst wenige Rechtecke: H8:K12 statt fünf Zeilen, damit die Angabe wieder in die Maske passt."""
    rest, l = {(ord(n[0]) - 65, int(n[1:]) - 1) for n in fahrzeuge.get("zonen", [])}, []
    ort = lambda x, y: f"{chr(65 + x)}{y + 1}"
    while rest:
        x, y = x0, y0 = min(rest, key=lambda p: (p[1], p[0]))
        while (x + 1, y0) in rest:
            x += 1
        while all((n, y + 1) in rest for n in range(x0, x + 1)):
            y += 1
        rest -= {(a, b) for a in range(x0, x + 1) for b in range(y0, y + 1)}
        l.append(ort(x0, y0) + (":" + ort(x, y) if (x, y) != (x0, y0) else ""))
    return ",".join(l)


def einstellen(h, p, ganz=True):
    """Spielregeln, Fahrzeuge und Gefahrenzonen eines Raums. ganz=False: mitten im Spiel, Lager und Bestellungen beginnen nur von vorn, wenn sich an den Fahrzeugen etwas ändert."""
    h.befehl("leitung", 0, "spiel", {"rangliste": p["spiel"], **{k: bool(p.get(k)) for k in ALLE}})
    f = h.lies("fahrzeuge")
    if ganz or (f["grad"], len(f["fahrzeuge"]), f["tempo"] if f["grad"] else 2) != (p["grad"], p["fahrzeuge"], p["tempo"] if p["grad"] else 2):
        h.befehl("leitung", 0, "fahrzeuge", {"grad": p["grad"], "tempo": p["tempo"], **({"anzahl": p["fahrzeuge"]} if p["grad"] == 3 else {})})
    soll = set(felder_von(p.get("zonen")))
    if set(f.get("zonen", [])) != soll:
        if alt := zonen(f):
            h.befehl("leitung", 0, "zone", {"bereich": alt if len(alt) <= 100 else "A1:T20", "an": False})
        if soll:
            h.befehl("leitung", 0, "zone", {"bereich": p["zonen"], "an": True})


def felder_von(bereich):
    from werkzeuge import felder, name
    return [name(*x) for x in felder(bereich)] if bereich else []


class Profile:
    def __init__(self, ordner):
        self.datei, self.schloss = os.path.join(ordner, "profile.json"), threading.RLock()
        try:
            with open(self.datei, encoding="utf-8") as f:
                self.eigene = json.load(f)
        except FileNotFoundError:
            self.eigene = []

    def _sichern(self, eigene):
        with open(self.datei + ".neu", "w", encoding="utf-8") as f:
            json.dump(eigene, f, ensure_ascii=False, indent=1)
        os.replace(self.datei + ".neu", self.datei)
        self.eigene = eigene

    def alle(self):
        """→ [(Profil, eigenes?)]"""
        with self.schloss:
            return [(dict(p), False) for p in FEST] + [({**_p(""), **p}, True) for p in self.eigene]      # ältere kennen weder Teams noch Zonen

    def finde(self, name):
        n = glatt(name).casefold()
        for p, _ in self.alle():
            if p["name"].casefold() == n:
                return p
        raise Refused("Dieses Profil gibt es nicht. Es gibt: " + ", ".join(f"„{p['name']}“" for p, _ in self.alle()) + ".")

    def sichere(self, p):
        """Neu oder unter demselben Namen ersetzen → ersetzt? Feste Profile bleiben, wie sie sind."""
        if not 1 <= len(p["name"]) <= 40:
            raise Refused("Der Name des Profils hat 1 bis 40 Zeichen.")
        n = p["name"].casefold()
        if any(f["name"].casefold() == n for f in FEST):
            raise Refused(f"„{p['name']}“ ist ein festes Profil. Bitte einen anderen Namen wählen.")
        with self.schloss:
            rest = [x for x in self.eigene if x["name"].casefold() != n]
            if len(rest) >= EIGENE_MAX:
                raise Refused(f"Höchstens {EIGENE_MAX} eigene Profile. Zuerst eines löschen.")
            ersetzt = len(rest) < len(self.eigene)
            self._sichern(rest + [p])
            return ersetzt

    def loesche(self, name):
        n = glatt(name).casefold()
        with self.schloss:
            rest = [x for x in self.eigene if x["name"].casefold() != n]
            if len(rest) == len(self.eigene):
                raise Refused("Dieses eigene Profil gibt es nicht. Feste Profile bleiben.")
            self._sichern(rest)


EINES = threading.Lock()        # zwei Leitungen zugleich mischen sonst ihre Einstellungen


def vorbereiten(halle, raeume, profile, rid, name, teams=0, loesen=False, liste=0):
    """Alles einstellen, neu würfeln, angehalten stehen lassen. teams 0: wie im Profil, sonst wie bisher. Zuerst die Pause: Scheitert ein
    späterer Schritt, steht die Halle, und dieselbe Handlung noch einmal bringt sie in den richtigen Stand."""
    p, r = profile.finde(name), raeume.raum(rid)
    if isinstance(liste, bool) or not isinstance(liste, int) or not 0 <= liste <= LISTEN:
        raise Refused(f"Die Nummer der Liste ist eine ganze Zahl von 1 bis {LISTEN}.")
    if liste and not p["training"]:
        raise Refused(f"Eine Liste gibt es nur bei Profilen mit „{TRAINING['training']}“, zum Beispiel „Training“.")
    teams = teams or p["teams"] or r["teams"]
    if isinstance(teams, bool) or not isinstance(teams, int) or not 1 <= teams <= 6:
        raise Refused("Ein Spiel hat 1 bis 6 Teams.")
    if raeume.zu(r):
        raise Refused("Dieser Raum ist beendet. Zuerst auf der Seite der Leitung unter „Raum“ den letzten Tag ändern.")
    weg = sorted((v["team"], v["name"]) for v in raeume.personen(rid).values() if v["team"] > teams)
    if weg and not loesen:
        raise Refused(f"Nichts geändert. Mit {teams} Teams verlieren diese Personen ihre Zuordnung: " + ", ".join(f"{n} (Team {t})" for t, n in weg)
                      + ". Erst die Spielleitung fragen; stimmt sie zu, noch einmal mit zuordnungen_loesen.")
    if not EINES.acquire(timeout=20):
        raise Refused("Gerade bereitet jemand anderes ein Spiel vor. Bitte gleich noch einmal.")
    try:
        h = halle(rid)
        h.befehl("leitung", 0, "pause", {"an": True})
        if teams != r["teams"]:
            raeume.aendern(rid, {"teams": teams})
        einstellen(h, p)
        neu = h.befehl("leitung", 0, "wuerfeln", {"anzahl": p["auftraege"], "takte": p["takte"], **({"liste": liste} if liste else {})})
        raeume.merke_profil(rid, p["name"])
        raeume.merke_auftraege(rid, p["auftraege"])
    finally:
        EINES.release()
    return {"raum": r["titel"], "profil": p["name"], **worte(p), "teams": teams, "auftraege": neu.get("auftraege"), **{k: neu[k] for k in ("liste", "versuch") if k in neu}, **({"ohne_team": len(weg)} if weg else {})}
