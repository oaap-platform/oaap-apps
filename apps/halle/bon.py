"""Der Kassenbon (CS 1407): Umsatz oben, darunter jeder Posten mit seinem Anteil an den Kosten, unten der Gewinn. Dazu, wo es günstiger gegangen wäre.

Die Beträge schreibt der Schiedsrichter Posten für Posten mit (`bon` bei Auftrag und Rangliste); hier wird nur geordnet und nichts geschätzt.
Eine KI ist nicht beteiligt: Dieselben Zeilen stehen im Chat, auf der Seite des Teams und bei der Leitung.
"""
WARTEN_AB = 20      # Sekunden, ab denen Wartezeit auf dem Bon steht


def euro(n):
    return f"{round(n):,} €".replace(",", ".").replace("-", "−")


def dauer(ms):
    s = round(ms / 1000)
    return f"{s} Sekunden" if s < 60 else f"{s // 60}:{s % 60:02d} Minuten"


def anteile(werte):
    """Ganze Prozent, die zusammen immer 100 ergeben: Der Rest geht an die größten Nachkommastellen."""
    summe = sum(werte)
    if summe <= 0 or min(werte) < 0:
        return [""] * len(werte)
    genau = [100 * w / summe for w in werte]
    aus = [int(g) for g in genau]
    for i in sorted(range(len(werte)), key=lambda i: aus[i] - genau[i])[:100 - sum(aus)]:
        aus[i] += 1
    return [f"{a} %" for a in aus]


def zeilen(einnahmen, kosten, gewinn, unten):
    """[{position, betrag, anteil_der_kosten}]; Posten ohne Betrag entfallen. Was sich nicht zuordnen lässt, steht als eigener Posten da, der Bon geht immer auf."""
    rest = round(sum(b for _, b in einnahmen) - sum(b for _, b in kosten) - gewinn)
    kosten = [(n, b) for n, b in [*kosten, ("Vor der Umstellung auf Bons", rest)] if b]
    summe = sum(b for _, b in kosten)
    aus = [{"position": n, "betrag": euro(b), "anteil_der_kosten": ""} for i, (n, b) in enumerate(einnahmen) if b or not i]
    aus += [{"position": n, "betrag": euro(-b), "anteil_der_kosten": a} for (n, b), a in zip(kosten, anteile([b for _, b in kosten]))]
    return aus + [{"position": "Kosten zusammen", "betrag": euro(-summe), "anteil_der_kosten": "100 %" if summe else ""}, {"position": unten, "betrag": euro(gewinn), "anteil_der_kosten": ""}]


def sparen(b, regeln, eil):
    """Was nachweislich teurer war als nötig. regeln: Darf das Team hier Regeln einschalten? eil: Name des entgangenen Aufschlags."""
    l = []
    dazu = lambda wo, betrag, wie: l.append({"wo": wo, "betrag": betrag, "wie": wie})
    if b.get("d"):
        dazu("Mehrfach gerüstet", euro(b["d"]), "Einen Auftrag ohne Unterbrechung zu Ende bringen.")
    if b.get("weg"):
        dazu("Kosten für Aufträge, die wieder offen wurden", euro(b["weg"]), "Erst rüsten, wenn feststeht, dass ihr den Auftrag auch fertigt.")
    if b.get("sonne") and (n := b.get("s", 0) - b.get("sm", 0)) > 0:
        dazu("Strom zu teuer", "bis zu " + euro(n), "Vorgänge starten, wenn die Sonne scheint. Warten kostet allerdings Zeit.")
    if b.get("eilmehr"):
        dazu("Eilfahrten", euro(b["eilmehr"]), "Früher bestellen, dann genügt eine normale Fahrt.")
    if b.get("entg"):
        dazu(eil, euro(b["entg"]), "Solche Aufträge zuerst anfangen und die letzte Menge schneller melden.")
    if b.get("leer", 0) >= WARTEN_AB * 1000:
        dazu("Maschine wartete auf ein Kommando", dauer(b["leer"]), "Die Regeln „Fertig melden“ und „Weitermachen“ erledigen Melden und Starten sofort." + ("" if regeln else " Die Leitung kann sie einschalten."))
    if b.get("halt", 0) >= WARTEN_AB * 1000:
        dazu("Maschine wartete auf ein Fahrzeug", dauer(b["halt"]), "Material und Abholung früher bestellen oder die Regeln „Nachschub“ und „Abholen“ nutzen.")
    return l


SAUBER = "Keine Stelle gefunden, an der es günstiger gegangen wäre."


def auftrag(x, regeln=False):
    """x: ein Auftrag aus zustand/auftraege im Spiel um Gewinn. → None, wenn er noch nichts gekostet hat."""
    if "umsatz" not in x or not (b := x.get("bon")) and not x.get("kosten"):
        return None
    b, fertig = b or {}, x["status"] == "erledigt"
    plus = b.get("plus", 0) if fertig else 0
    umsatz = x["umsatz"] - plus if fertig else 0
    n = b.get("n", 0)
    aus = {"auftrag": x["nummer"], "teil": x["material"], "menge": f'{x["ist"]} von {x["soll"]} Stück', "team": x["maschine"] or None, "stand": "fertig" if fertig else "noch nicht fertig"}
    if k := x.get("kam"):
        aus["im_tausch_uebernommen"] = f'von Team {k["team"]}, mit {euro(k["euro"])} Kosten'
    if not fertig:
        aus["umsatz_wenn_fertig"] = euro(x["umsatz"])
    aus["bon"] = zeilen([("Umsatz", umsatz), ("Aufschlag oder Bonus", plus)], [(f"Rüsten, {n} mal" if n > 1 else "Rüsten", b.get("r", 0)), ("Fertigen", b.get("f", 0)), ("Strom", b.get("s", 0))],
                        umsatz + plus - x["kosten"], "Gewinn" if fertig else "Bisher")
    l = sparen(b, regeln, "Entgangener Aufschlag" if x.get("eil_verpasst") else "Geschmolzener Bonus")
    return {**aus, **({"einsparungen": l} if l else {"ergebnis": SAUBER if fertig else "Bisher " + SAUBER[0].lower() + SAUBER[1:]})}


def team(z, zaehler=None, regeln=False):
    """z: eine Zeile aus zustand/rangliste im Spiel um Gewinn. → None bei einem Flow, der noch keine Posten mitschreibt."""
    if not (b := z.get("bon")):
        return None
    t = z["team"]
    aus = {"team": t, "fertige_auftraege": z["auftraege"], "gemeldet": f'{z["punkte"]} Stück'}
    if b.get("offen"):
        aus["davon_fuer_laufende_auftraege"] = f'{euro(b["offen"])} Kosten, ihr Umsatz fehlt noch'
    if zaehler:
        aus |= {"nachfragen_im_chat": f'{zaehler["nachfragen"][t - 1]}, kosten nichts', "von_regeln_erledigt": zaehler["regeln"][t - 1]}
    aus["bon"] = zeilen([("Umsatz", b["umsatz"] - b.get("plus", 0)), ("Aufschläge und Boni", b.get("plus", 0))], [("Rüsten", b["r"]), ("Fertigen", b["f"]), ("Strom", b["s"]), ("Fahrten", b["fahrt"]), ("Chargenführung", b["fuehrung"]), ("Rückrufe", b["rueckruf"])], z["gewinn"], "Gewinn")
    l = sparen(b, regeln, "Entgangene Aufschläge und Boni")
    return {**aus, **({"einsparungen": l} if l else {"ergebnis": SAUBER})}


def letzter(auftraege, m):
    """Der Auftrag, den ein Team mit „analysiere unseren Auftrag“ meint: der auf der Maschine, sonst der zuletzt fertige."""
    if m.get("auftrag"):
        return m["auftrag"]
    l = [x for x in auftraege if x["maschine"] == m["nr"] and x["status"] == "erledigt"]
    return max(l, key=lambda x: x.get("fertig_um", 0))["nummer"] if l else 0
