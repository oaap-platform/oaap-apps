"""Strategiekarten und Simulation (RFC-0169). Karten und Ergebnisse führt der Schiedsrichter in Node-RED, hier stehen Namen, Sätze und Auswertung."""
import bon
from training import dauer

WAHL = {"der Reihe nach": "reihe", "höchster Umsatz": "umsatz", "höchster Gewinn": "gewinn", "höchster Gewinn je Minute": "minute", "kürzestes Rüsten": "ruesten"}
WARTEN = {"nie": "nie", "nur bei Wolken (5 €)": "wolken", "immer, wenn es billiger wird": "immer"}
REAKTION = {"ruhig (15 s)": 15, "normal (8 s)": 8, "schnell (3 s)": 3}
REGELN = {"Fertig melden": "melden", "Weitermachen": "weitermachen"}
HINWEIS = "Simulation: Ein Computerspieler hat die Karte mit denselben Regeln der Halle gespielt. Zählt nicht für die Rangliste."
LEER = "Noch keine Strategiekarte. Im Training legt sie jedes Team selbst an und lässt sie durchrechnen."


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
        if t and x["ende"] == "fertig" and t.get("griffe"):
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
        aus["euer_versuch"] = {"versuch": e["versuch"], "gewinn" if geld else "menge": form(e["gewinn"] if geld else e["stueck"]), "auftraege": e["auftraege"], "regeln": ", ".join(e["regeln"]) or "keine", "maschine_wartete": dauer(e["wartezeit"])}
    return {**aus, "hinweis": HINWEIS}
