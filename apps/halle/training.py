"""Training (CS 1409): die Versuche mit derselben Liste nebeneinander. Die Zahlen schreibt der Schiedsrichter mit, hier wird nur geordnet."""
import bon

LEER = "Noch kein Versuch. Im Profil „Training“ bekommen alle Teams dieselben Aufträge; danach stehen hier die Versuche nebeneinander."


def dauer(s):
    return f"{s // 60}:{s % 60:02d} Minuten"


def versuche(v):
    """→ (Nummer der Liste, ihre Versuche mit dem laufenden am Ende). v: zustand/versuche oder None bei einem älteren Flow."""
    v = v or {}
    alle = v.get("alle") or []
    nr = v.get("liste") or (alle[-1]["liste"] if alle else 0)
    return nr, [x for x in alle if x["liste"] == nr] + ([v["jetzt"]] if v.get("jetzt") else [])


def vergleich(v, team=0):
    """Eine Zeile je Versuch, für ein Team oder für alle. → None, wenn es nichts zu vergleichen gibt."""
    nr, l = versuche(v)
    zeilen, zahl = [], {}
    for x in l:
        geld = x["spiel"] == "gewinn"
        for t in x["teams"]:
            if team and t["team"] != team:
                continue
            zeilen.append({"versuch": x["nr"], **({} if team else {"team": t["team"]}), "stand": x["ende"], **({"gewinn": bon.euro(t["gewinn"])} if geld else {}), "stueck": t["stueck"], "auftraege": t["auftraege"],
                           "dauer": dauer(x["sekunden"] if t["sekunden"] is None else t["sekunden"]), **({"ruesten": bon.euro(t["ruesten"]), "strom": bon.euro(t["strom"])} if geld else {}),
                           "maschine_wartete": dauer(t["wartezeit"]), "regeln": ", ".join(t["regeln"]) or "keine", "nachfragen": t["nachfragen"], **({"gespielt_von": "Computer"} if t.get("computer") else {})})
            if x["ende"] == "fertig" and not t.get("computer"):
                zahl.setdefault(t["team"], []).append((t["gewinn"] if geld else t["stueck"], -(t["sekunden"] or 0), x["nr"]))
    if not zeilen:
        return None
    aus = {"liste": nr, "versuche": zeilen}
    if team and len(zahl.get(team, [])) > 1:
        aus["bester_versuch"] = max(zahl[team], key=lambda z: z[:2])[2]
    if len({(x["takte"], x["je"], x["spiel"], x["sonne"]) for x in l}) > 1:
        aus["achtung"] = "Die Versuche liefen mit verschiedenen Einstellungen, also mit anderer Rundenuhr, Zahl der Aufträge, Wertung oder ohne Strom. Ihre Zahlen lassen sich nicht direkt vergleichen."
    return aus
