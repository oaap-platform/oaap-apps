"""Spielprofile (CS 1373): alle Einstellungen eines Spiels unter einem Namen, und der eine Weg, ein Spiel damit vorzubereiten.

Die Seite der Leitung und der Assistent „Spielleitung“ rufen dieselbe Funktion `vorbereiten`. Vier Profile sind fest,
eigene stehen in /data/profile.json und gelten in allen Räumen."""
import json
import os
import threading

from mcpdoor import Refused

EIGENE_MAX = 12
SCHALTER = {"tausch": "Tauschen", "sonne": "Strom und Sonne", "fahrgeld": "Fahrten kosten", "vorzug": "Vorziehen und Eilaufträge"}
FAHREN = {0: "keine", 1: "vier, fahren von selbst", 2: "vier, auf Bestellung", 3: "auf Bestellung, mit Ausfällen"}


def _p(name, spiel="gewinn", an=(), grad=0, takte=0, auftraege=8):
    return {"name": name, "spiel": spiel, **{k: k in an for k in SCHALTER}, "grad": grad, "fahrzeuge": 4 if grad else 0, "tempo": 2, "takte": takte, "auftraege": auftraege}


FEST = [_p("Kennenlernen", "stueck"), _p("Gewinn", takte=10), _p("Handel und Sonne", an=("tausch", "sonne"), grad=1, takte=20), _p("Volle Fabrik", an=SCHALTER, grad=2, takte=20)]


def glatt(name):
    return " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())


def worte(p):
    """→ Spalten für Mensch und KI; dieselben Wörter wie auf der Seite."""
    return {"rangliste": "Gewinn" if p["spiel"] == "gewinn" else "gemeldete Stück", "dazu": ", ".join(t for k, t in SCHALTER.items() if p[k]) or "nichts",
            "fahrzeuge": ("drei, " if p["fahrzeuge"] == 3 else "zwei, ") + FAHREN[3] if p["grad"] == 3 else FAHREN[p["grad"]],
            "rundenuhr": f"{p['takte']} Takte, zusammen {p['takte'] * 3 // 2} Minuten" if p["takte"] else "ohne Uhr", "auftraege": p["auftraege"]}


def aus_stand(name, halle_, fahrzeuge, takte, auftraege):
    """Was in einem Raum gerade eingestellt ist, als Profil."""
    gewinn = halle_.get("spiel") == "gewinn"
    return {"name": glatt(name), "spiel": "gewinn" if gewinn else "stueck", **{k: gewinn and bool(halle_.get(k)) for k in SCHALTER},
            "grad": fahrzeuge["grad"], "fahrzeuge": len(fahrzeuge["fahrzeuge"]), "tempo": fahrzeuge.get("tempo", 2), "takte": takte, "auftraege": auftraege}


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
            return [(dict(p), False) for p in FEST] + [(dict(p), True) for p in self.eigene]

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
        if p["takte"] not in (0, 10, 20, 30) or not 1 <= p["auftraege"] <= 12:
            raise Refused("Ein Profil hat 1 bis 12 Aufträge und 10, 20, 30 oder keine Takte.")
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


def vorbereiten(halle, raeume, profile, rid, name, teams=0, loesen=False):
    """Alles einstellen, neu würfeln, angehalten stehen lassen. teams 0: wie bisher. Zuerst die Pause: Scheitert ein
    späterer Schritt, steht die Halle, und dieselbe Handlung noch einmal bringt sie in den richtigen Stand."""
    p, r = profile.finde(name), raeume.raum(rid)
    teams = teams or r["teams"]
    if isinstance(teams, bool) or not isinstance(teams, int) or not 1 <= teams <= 6:
        raise Refused("Ein Spiel hat 1 bis 6 Teams.")
    if raeume.zu(r):
        raise Refused("Dieser Raum ist beendet. Zuerst auf der Seite der Leitung unter Einstellungen den letzten Tag ändern.")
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
        h.befehl("leitung", 0, "spiel", {"rangliste": p["spiel"], **{k: p[k] for k in SCHALTER}})
        h.befehl("leitung", 0, "fahrzeuge", {"grad": p["grad"], "tempo": p["tempo"], **({"anzahl": p["fahrzeuge"]} if p["grad"] == 3 else {})})
        neu = h.befehl("leitung", 0, "wuerfeln", {"anzahl": p["auftraege"], "takte": p["takte"]})
        raeume.merke_profil(rid, p["name"])
    finally:
        EINES.release()
    return {"raum": r["titel"], "profil": p["name"], "teams": teams, **worte(p), "auftraege": neu.get("auftraege"), **({"ohne_team": len(weg)} if weg else {})}
