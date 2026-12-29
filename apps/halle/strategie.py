"""Strategiekarten und Simulation (RFC-0169). Karten und Ergebnisse führt der Schiedsrichter in Node-RED, hier stehen Namen, Sätze und Auswertung."""
import collections

import bon
from mcpdoor import Refused
from training import dauer

WAHL = {"der Reihe nach": "reihe", "höchster Umsatz": "umsatz", "höchster Gewinn": "gewinn", "höchster Gewinn je Minute": "minute", "kürzestes Rüsten": "ruesten"}
WARTEN = {"nie": "nie", "nur bei Wolken (5 €)": "wolken", "immer, wenn es billiger wird": "immer"}
REAKTION = {"ruhig (15 s)": 15, "normal (8 s)": 8, "schnell (3 s)": 3}
REGELN = {"Fertig melden": "melden", "Weitermachen": "weitermachen"}
HINWEIS = "Simulation: Ein Computerspieler hat die Karte mit denselben Regeln der Halle gespielt. Zählt nicht für die Rangliste."
LEER = "Noch keine Strategiekarte. Im Training legt sie jedes Team selbst an und lässt sie durchrechnen."


# Drei fertige Karten für Computerspieler, deutlich verschieden stark (gemessen in flow/test/strategie.js)
FERTIG = {"Einsteiger": {"name": "Einsteiger", "wahl": "reihe", "regeln": [], "warten": "nie", "denkt": 15},
          "Solide": {"name": "Solide", "wahl": "umsatz", "regeln": ["melden", "weitermachen"], "warten": "nie", "denkt": 8},
          "Fuchs": {"name": "Fuchs", "wahl": "minute", "regeln": ["melden", "weitermachen"], "warten": "nie", "denkt": 3}}
GEMISCHT = "gemischt"


def wort(tafel, wert):
    return next((k for k, v in tafel.items() if v == wert), str(wert))


def karte(k):
    """Eine Karte in Worten."""
    return {"name": k["name"], "auftrag_zuerst": wort(WAHL, k["wahl"]), "regeln": ", ".join(n for n, r in REGELN.items() if r in k["regeln"]) or "keine", "wartet_auf_strom": wort(WARTEN, k["warten"]), "reaktion": wort(REAKTION, k["denkt"])}


def eigene(z, team):
    """→ (Karten, letzte Rechnung oder None) eines Teams. z: zustand/strategien oder None bei einem älteren Flow."""
    z = z or {}
    return (z.get("karten") or [[]] * 6)[team - 1], (z.get("rechnungen") or [None] * 6)[team - 1]


def vorschlag(v, team):
    """Regeln und Reaktion aus dem letzten Versuch des Teams, der zu Ende war. → {} ohne einen."""
    for x in reversed((v or {}).get("alle") or []):
        t = next((t for t in x["teams"] if t["team"] == team), None)
        if t and x["ende"] == "fertig" and t.get("griffe") and not t.get("computer"):
            s = t["wartezeit"] / t["griffe"]
            return {"regeln": [r for r in t["regeln"] if r in REGELN], "sekunden": round(s), "reaktion": min(REAKTION, key=lambda k: abs(REAKTION[k] - s))}
    return {}


def ergebnis(j):
    """Die letzte Rechnung als Tabelle und in einem Satz."""
    if not j:
        return None
    alle = len(j["karten"]) * len(j["listen"])
    worauf = {"liste": j["listen"][0]} if j["eigen"] else {"listen": len(j["listen"])}
    if not j["fertig"]:
        return {"stand": f"rechnet, Runde {j['n']} von {alle}" if j["n"] else "wartet oder rechnet die erste Runde", **worauf}
    if j.get("fehler"):
        return {"stand": "abgebrochen", "grund": "Die Halle konnte diese Rechnung nicht zu Ende führen. Bitte der Leitung Bescheid geben."}
    geld = j["spiel"] == "gewinn"
    mass = lambda x: (x["gewinn"] if geld else x["stueck"], -(x["sekunden"] or 0))
    form = bon.euro if geld else lambda n: f"{n} Stück"
    zeilen = []
    for k, l in zip(j["karten"], j["werte"]):
        w, mittel = [mass(x)[0] for x in l], lambda f: round(sum(x[f] for x in l) / len(l))
        zeilen.append({"karte": k["name"], **({"gewinn" if geld else "menge": form(w[0])} if len(l) == 1 else {"im_mittel": form(round(sum(w) / len(w))), "von": form(min(w)), "bis": form(max(w))}),
                       "auftraege": mittel("auftraege"), **({"ruesten": bon.euro(mittel("ruesten")), "strom": bon.euro(mittel("strom"))} if geld else {}), "maschine_wartete": dauer(mittel("wartezeit"))})
    aus = {"stand": "fertig", **worauf, "karten": zeilen}
    if len(zeilen) == 2:
        paare = [(mass(a), mass(b)) for a, b in zip(*j["werte"])]
        a, b = sum(x > y for x, y in paare), sum(y > x for x, y in paare)
        na, nb = (k["name"] for k in j["karten"])
        n = len(paare)
        if n == 1:
            aus["vergleich"] = f"„{na if a else nb}“ war auf dieser Liste besser. Eine einzelne Liste beweist wenig." if a or b else "Beide Karten kamen auf dieser Liste gleich heraus."
        else:
            aus["vergleich"] = f"„{na}“ war auf {a} von {n} Listen besser, „{nb}“ auf {b}." + (f" {n - a - b} gingen gleich aus." if a + b < n else "") + (" Das ist zu knapp, um eine Karte besser zu nennen." if abs(a - b) < n * .6 else "")
    if e := j["eigen"]:
        aus["euer_versuch"] = {"versuch": e["versuch"], "gewinn" if geld else "menge": form(e["gewinn"] if geld else e["stueck"]), "auftraege": e["auftraege"], "regeln": ", ".join(e["regeln"]) or "keine", "maschine_wartete": dauer(e["wartezeit"]), **({"gespielt_von": "Computer"} if e.get("computer") else {})}
    return {**aus, "hinweis": HINWEIS}


# ---- Computerspieler live (Stufe 2)
def karten_der_teams(h, teams):
    """→ {"2:Plan A": (2, Karte)}; für die Leitung, sie darf jede Karte an eine Maschine setzen."""
    z = h.lies("strategien")
    return {f'{t}:{k["name"]}': (t, k) for t in range(1, teams + 1) for k in eigene(z, t)[0]}


def freie(raeume, rid):
    """Maschinen, zu deren Team niemand gehört."""
    da = {p["team"] for p in raeume.personen(rid).values()}
    return [t for t in range(1, raeume.raum(rid)["teams"] + 1) if t not in da]


def besetze(h, raeume, rid, team, karte):
    """Setzt Computerspieler an eine freie Maschine, team 0 an alle freien. Wo ein Mensch zugeordnet ist, nie."""
    r, frei = raeume.raum(rid), freie(raeume, rid)
    if isinstance(team, bool) or not isinstance(team, int) or not 0 <= team <= r["teams"]:
        raise Refused("Diese Maschine gibt es in diesem Raum nicht.")
    if not h.lies("halle").get("training"):
        raise Refused("Computerspieler gibt es nur im Training mit gleichen Aufträgen, zum Beispiel mit dem Profil „Training“.")
    if team and team not in frei:
        n = collections.Counter(p["team"] for p in raeume.personen(rid).values())[team]
        raise Refused(f"Zu Team {team} {'gehört schon eine Person' if n == 1 else f'gehören schon {n} Personen'}. Ist dort niemand mehr, die Zuordnung zuerst auf der Seite der Leitung im Reiter „Teams“ unter „Teilnehmer“ lösen.")
    if not frei:
        raise Refused("Keine Maschine ist frei, zu jedem Team gehört noch jemand. Sind das Personen vom letzten Mal: auf der Seite der Leitung im Reiter „Teams“ unter „Teilnehmer“ einzeln herausnehmen oder „Alle Zuordnungen lösen“.")
    if karte == GEMISCHT:
        wahl = [(0, k) for k in FERTIG.values()]
    elif karte in FERTIG:
        wahl = [(0, FERTIG[karte])]
    elif isinstance(karte, str) and karte in (alle := karten_der_teams(h, r["teams"])):
        wahl = [alle[karte]]
    else:
        raise Refused("Diese Strategiekarte gibt es nicht. Fertige Karten heißen: " + ", ".join(FERTIG) + f" oder {GEMISCHT}.")
    for i, t in enumerate([team] if team else frei):
        von, k = wahl[i % len(wahl)]
        h.befehl("leitung", 0, "computer", {"team": t, "karte": k, "von": von})
    return sitzen(h)


def sitzen(h):
    """→ {"Team 3": "Solide"}: wo gerade ein Computer spielt und nach welcher Karte. Nur für die Leitung."""
    try:
        l = h.lies("strategien").get("computer") or []
    except Refused:
        return {}
    return {f"Team {i + 1}": c["name"] + (f' (Karte von Team {c["von"]})' if c["von"] else "") for i, c in enumerate(l) if c}


def liste(sitzt):
    """Dasselbe als Zeilen, damit der Chat eine Tabelle zeigt."""
    return [{"maschine": int(t.split()[1]), "karte": k} for t, k in sitzt.items()]


def uebernimm(h, team):
    """Ein Mensch ist dem Team beigetreten: Der Computer steht auf. → True, wenn dort einer saß. Geht das gerade nicht, tut es die Halle beim ersten Befehl des Menschen."""
    try:
        if team not in (h.lies("halle").get("computer") or []):
            return False
        h.befehl("leitung", 0, "computer_weg", {"team": team, "mensch": True})
        return True
    except Refused:
        return False
