"""Die MCP-Werkzeuge der Teams. Raum und Team sind nie Parameter: sie kommen aus der angemeldeten Person.
Die Werkzeuge an_maschine_* nennen die Maschine, vor der jemand steht. Sie wählt nichts aus und gibt kein Recht: Sie muss
die eigene sein, sonst lehnt die App ab. Für Assistenten, denen eine Kontextkarte sagt, wo die Person ist (RFC-0164).
Die Werkzeuge der Spielleitung (leitung_lage, spiel_*, stoerung_ausloesen …) prüfen bei jedem Aufruf die Rolle der Person.

Beschreibungen sind fest (eine Änderung sperrt das Werkzeug im MCP-Gateway bis zur neuen Freigabe).
Der Text von Sprechblasen geht nie an die KI: sonst könnte ein Team der KI eines anderen etwas unterschieben.
"""
import collections
import re
import threading
import time
from urllib.parse import unquote

import bon
import chargenpass
import mcpdoor
import rueckruf
import spielprofile
import strategie
import training
from halle import reicht
from mcpdoor import Refused

FARBEN = {"1": "rot", "2": "grün", "3": "gelb", "4": "blau", "5": "violett", "6": "weiß"}
# Zwei Fragen, zwei Felder: Wie leuchtet es, und welche Kanten. „aus“ ist keine Farbe, dafür gibt es ein eigenes Werkzeug.
LICHT = {"a": "dauerhaft", "b": "blinkend", "l": "laufend"}
MUSTER, FORM = {"dauerhaft": "an", "blinkend": "blinken", "laufend": "lauf"}, {"ganze Fläche": "alle", "nur Umriss": "außen"}
BEREICH = "Feld (E15), Rechteck (E3:H8) oder Weg über Eckpunkte (E3>E15>K15); mehrere mit Komma. Spalten A bis T, Zeilen 1 bis 20."
JE_MINUTE = 60
LEITUNG = {"admin", "tenant_admin", "keyuser"}
ART = {"bringen": "Teile bringen", "abholen": "Teile abholen"}
BETRIEB = ["Es fahren keine Fahrzeuge.", "Die Fahrzeuge fahren von selbst, Bestellen ist nicht nötig.", "Fahrzeuge fahren nur auf Bestellung.", "Wenige Fahrzeuge, nur auf Bestellung, und sie fallen manchmal aus."]
TUT = {"depot": "frei", "laden": "lädt", "hin": "fährt hin", "dock": "steht an der Maschine", "zurueck": "fährt zurück", "defekt": "außer Betrieb", "kein Weg": "wartet, kein freier Weg"}


def felder(bereich):
    """Wie im Schiedsrichter, hier nur fürs Lesen."""
    def feld(t):
        m = re.fullmatch(r"([A-T])([1-9]|1\d|20)", t.strip().upper())
        if not m:
            raise Refused(f"„{t[:20]}“ ist kein Feld. Felder heißen A1 bis T20.")
        return ord(m[1]) - 65, int(m[2]) - 1
    erg = {}
    for teil in str(bereich or "A1:T20")[:200].split(","):
        if ">" in teil:
            p = [feld(t) for t in teil.split(">")]
            if any(a[0] != b[0] and a[1] != b[1] for a, b in zip(p, p[1:])):
                raise Refused("Ein Weg geht nur gerade: Nenne jeden Eckpunkt, zum Beispiel E3>E15>K15.")
            paare = list(zip(p, p[1:]))
        else:
            e = [feld(t) for t in teil.split(":")]
            if len(e) > 2:
                raise Refused("Ein Rechteck hat genau zwei Ecken, zum Beispiel E3:H8.")
            paare = [(e[0], e[-1])]
        for (a, b), (c, d) in paare:
            for z in range(min(b, d), max(b, d) + 1):
                for s in range(min(a, c), max(a, c) + 1):
                    erg[s, z] = True
    return list(erg)


def name(s, z):
    return f"{chr(65 + s)}{z + 1}"


def laeufe(liste):
    """Felder zeilenweise zusammenfassen: E13:H13, E14."""
    aus, menge = [], set(liste)
    for s, z in sorted(menge, key=lambda f: (f[1], f[0])):
        if (s - 1, z) in menge:
            continue
        e = s
        while (e + 1, z) in menge:
            e += 1
        aus.append(name(s, z) if e == s else f"{name(s, z)}:{name(e, z)}")
    return ", ".join(aus)


def boden(bild, bereich):
    ganz, teil = collections.defaultdict(list), collections.defaultdict(list)
    for s, z in felder(bereich):
        k = (z * 20 + s, (z + 1) * 20 + s, 420 + z * 21 + s, 421 + z * 21 + s)
        je = collections.Counter((bild["f"][i], bild["m"][i]) for i in k if bild["f"][i] != "0")
        for art, n in je.items():
            (ganz if n == 4 else teil)[art].append((s, z))
    def zeig(d):
        return [{"farbe": FARBEN.get(f, f), "licht": LICHT.get(m, m), "felder": laeufe(l)} for (f, m), l in sorted(d.items())]
    return {"alle_vier_kanten": zeig(ganz), "einzelne_kanten": zeig(teil),
            **({"hinweis": "Nachbarfelder teilen sich eine Kante. Ein Umriss erscheint darum auch bei den Feldern daneben."} if teil else {})}


WORTE = {"frei": ("frei", ""), "ruesten": ("rüstet", "warn"), "bereit": ("gerüstet", "warn"), "produktion": ("Produktion", "ok"), "fertig": ("fertig", "info"), "stoerung": ("Störung", "err")}


def tafelsicht(m):
    """0.11.0 (RFC-0165): fertige Worte für die Tafel neben der Maschine; der Chat rechnet und deutet nichts."""
    return {"zustand": "wartet" if m.get("wartet") else WORTE.get(m["status"], (m["status"],))[0],
            "fortschritt": f'{m["ist"]} von {m["soll"]}' if m["auftrag"] else None}


# Die Halle denkt mit (RFC-0166): Name → (Schlüssel in der Halle, wann, was, was es kostet). Die Halle führt sie aus, nicht die KI.
REGELN = {"Fertig melden": ("melden", "ein Vorgang ist fertig: meldet die Menge zum Auftrag", "kostet nichts"),
          "Nachschub": ("nachschub", "das Team wählt einen Auftrag oder ein Vorgang endet, und das Material reicht nicht: bestellt „Teile bringen“", "eine normale Fahrt, nie eine Eilfahrt"),
          "Abholen": ("abholen", "eine volle Ladung Fertigteile liegt da oder der nächste Vorgang passt nicht mehr ins Lager: bestellt „Teile abholen“", "eine normale Fahrt, nie eine Eilfahrt"),
          "Weitermachen": ("weitermachen", "eine Menge ist gemeldet, der Auftrag nicht fertig, Material und Platz reichen: startet den nächsten Vorgang desselben Auftrags", "wie von Hand gestartet, auch bei teurem Strom")}
SELBST = {"Fertig melden": "melden", "Nachschub": "Material bestellen", "Abholen": "Fertigteile abholen lassen", "Weitermachen": "den nächsten Vorgang desselben Auftrags starten"}


def regelsicht(m):
    """Nur für die eigene Maschine: welche Regeln laufen, was die KI deshalb nicht tun muss, und die Empfehlung der Halle."""
    if "regeln" not in m:
        return {}
    r = m.get("rat")
    rest = {"gilt_noch_sekunden": max(0, int(r["bis"] / 1000 - time.time()))} if r and r["bis"] else {}
    return {**({"regeln_an": m["regeln"], "tut_die_halle_selbst": ", ".join(SELBST[n] for n in m["regeln"] if n in SELBST) + ". Das nicht selbst aufrufen."} if m["regeln"] else {}),
            **({"hinweise": [{"empfehlung": r["text"], **rest}]} if r else {})}


def arbeitet(m):
    """Rüstet, fertigt oder macht gleich von selbst weiter."""
    return m["status"] in ("ruesten", "produktion") or bool(m.get("weiter"))


def maschinensicht(m, eigene):
    return {"maschine": m["nr"], "eigene": m["nr"] == eigene, "status": m["status"], "hinweis": m["text"], "auftrag": m["auftrag"],
            "material": m["material"], "soll": m["soll"], "gemeldet": m["ist"], "hoechstmenge_je_vorgang": m["hoechst"],
            "gefertigt_noch_nicht_gemeldet": m["ungemeldet"], **({"gespielt_von": "Computer"} if m.get("computer") else {}), **lagersicht(m), **(regelsicht(m) if m["nr"] == eigene else {})}


def lagersicht(m):
    """Nur wenn Fahrzeuge fahren; sonst ist immer genug da."""
    if not (l := m.get("lager")):
        return {}
    return {"lager": {"material": l["material"], "fertigteile": l["fertigteile"], "platz_je_lager": l["platz"]}}


def aussicht(x):
    """Was ein Auftrag noch bringt, wenn man ihn neu rüstet und fertigstellt. Die Halle rechnet; sonst vergisst die KI gern die Restkosten (gemessen).
    Liegt er gerade gerüstet auf der Maschine, passt die Rechnung nicht, dann fehlt sie."""
    if "kosten_noch" not in x or x["status"] == "erledigt" or (x["status"] == "in Arbeit" and not x.get("unterbrochen")):
        return {}
    ohne = x["umsatz"] - x["kosten"] - x["kosten_noch"]
    # Mit Strom und Sonne (0.15.0) gilt der Preis von jetzt; daneben, was bei anderem Wetter bliebe.
    return {"kosten_noch_euro": x["kosten_noch"], "gewinn_wenn_fertig_euro": ohne,
            **({"gewinn_wenn_ganz_gefertigt_bei_euro": {w: ohne + x["strom_jetzt"] - e for w, e in x["strom_rest"].items()}} if "strom_rest" in x else {})}


def wettersicht(w):
    """0.15.0: das Wetter jetzt und die Vorhersage. w: der Stand zustand/wetter."""
    rest = (w["steht"] if w["steht"] is not None else max(0, w["bis"] - time.time() * 1000)) / 1000
    aus = {"jetzt": {"wetter": w["arten"][0], "strompreis_euro_je_kwh": w["preise"][w["arten"][0]], "noch_sekunden": int(rest)},
           "vorhersage": [{"beginnt_in_sekunden": int(rest + i * w["abschnitt"] / 1000), "wetter": a, "strompreis_euro_je_kwh": w["preise"][a], "sicher": i == 0} for i, a in enumerate(w["arten"][1:])],
           "regel": "Für einen Vorgang gilt der Preis beim Start, bis zum Ende. Rüsten kostet keinen Strom."}
    if w["steht"] is not None:
        aus["achtung"] = "Pause: Das Wetter steht still."
    return aus


def kartensicht(x):
    """0.12.0: die Auftragskarte in Worten. Was in dieser Stufe nicht zählt, bekommt die KI nicht als Wert, sonst plant sie danach."""
    if not (k := x.get("karte")):
        return {}
    aus = {"sterne": {z["name"]: z["sterne"] for z in k if z["zaehlt"]}}
    if fehlt := [z["name"] for z in k if not z["zaehlt"]]:
        aus["zaehlt_noch_nicht"] = fehlt
    if "umsatz" in x:       # 0.14.0, nur wenn die Rangliste nach Gewinn zählt
        aus |= {**aussicht(x), "umsatz_wenn_fertig_euro": x["umsatz"], "kosten_bisher_euro": x["kosten"], "ruesten_sekunden": next((int(z["wert"].split()[0]) for z in k if z["art"] == "ruesten" and z["wert"]), None)}
    if x.get("unterbrochen"):
        aus["unterbrochen"] = f'Liegt angefangen an Maschine {x["maschine"]}. Nur dieses Team kann ihn dort durch neues Rüsten fortsetzen.'
    return aus


def logsicht(z):
    text = "hat eine Sprechblase gezeigt" if z.get("aktion") == "sagen" and z.get("ok") else z.get("kommando")
    return {"vor_sekunden": max(0, int(time.time() - z["zeit"] / 1000)), "team": z.get("team") or "Leitung", **({"gespielt_von": "Computer"} if z.get("computer") else {}),
            "ergebnis": "ausgeführt" if z.get("ok") else "abgelehnt", "kommando": text}


def rangliste(punkte, gewinn=False, computer_zaehlt=True):
    """Nach Stück oder Gewinn, dann nach fertigen Aufträgen; bei Gleichstand derselbe Platz. Zählen Computerspieler nicht, stehen sie ohne Platz am Ende."""
    aus, nach = [], "gewinn_euro" if gewinn else "stueck"
    ohne = lambda x: bool(x.get("computer")) and not computer_zaehlt
    for i, x in enumerate(sorted(punkte, key=lambda x: (ohne(x), -x["gewinn" if gewinn else "punkte"], -x.get("auftraege", 0), x["team"]))):
        v = aus[-1] if aus else None
        z = {"platz": i + 1, "team": x["team"], **({"gewinn_euro": x["gewinn"]} if gewinn else {}), **({"fahrten": x["fahrten"], "fahrtkosten_euro": x["fahrtkosten"]} if gewinn and "fahrten" in x else {}), **({"chargenfuehrung_euro": x["fuehrungskosten"], "rueckrufe_euro": x["rueckrufkosten"]} if gewinn and "fuehrungskosten" in x else {}), "stueck": x["punkte"], "auftraege": x.get("auftraege", 0)}
        if v and (v[nach], v["auftraege"]) == (z[nach], z["auftraege"]):
            z["platz"] = v["platz"]
        if x.get("computer"):
            z["gespielt_von"] = "Computer"
        if ohne(x):
            z["platz"] = "außer Wertung"
        aus.append(z)
    return aus


def fahrpreise(f, m, rang):
    """0.16.0, nur wenn Fahrten Geld kosten. f: zustand/fahrzeuge, m: die eigene Maschine, rang: zustand/rangliste."""
    if not (p := f.get("preise")) or not (l := m.get("lager")):
        return {}
    hin, her, voll = min(f["ladung"], l["platz"] - l["material"]), min(f["ladung"], l["fertigteile"]), f["ladung"]
    euro, cent = p["beides"] if hin and her else p["einfach"], lambda e, n: f"{round(100 * e / n)} Cent je Stück"
    return {"fahrt_kostet_euro": {"nur_bringen": p["einfach"], "nur_abholen": p["einfach"], "beides_auf_einer_fahrt": p["beides"], "eilfahrt_eine_leistung": p["einfach"] * p["eil"], "eilfahrt_beides": p["beides"] * p["eil"]},
            "fahrt_jetzt": f"bringt {hin} und holt {her} Stück für {euro} €, das sind {cent(euro, hin + her)}; voll beladen in beide Richtungen {cent(p['beides'], 2 * voll)}" if hin + her else "nichts zu bringen und nichts zu holen",
            "bisher_fuer_fahrten_bezahlt_euro": next((x.get("fahrtkosten", 0) for x in rang if x["team"] == m["team"]), 0),
            "regel": "Bezahlt das Team bei der Ankunft, voll oder halb leer gleich viel. Der Gewinn bei den Aufträgen ist ohne Fahrten gerechnet."}


GRIFF = 15      # Sekunden, die ein Team je Vorgang für Starten und Melden im Chat braucht (gemessen: 10 bis 15)
GRIFF_REGEL = 1     # dasselbe, wenn die Halle selbst meldet und weitermacht; beide Zahlen stehen auch im Schiedsrichter


def griff(m):
    return GRIFF_REGEL if {"Fertig melden", "Weitermachen"} <= set(m.get("regeln") or ()) else GRIFF


def dauer(x, m, ruesten):
    """Wie lange ein Auftrag noch etwa braucht, mit der Zeit für den Chat und ohne Warten auf Fahrzeuge. m: die eigene Maschine."""
    stueck = max(0, x["soll"] - x["ist"] - (m["ungemeldet"] if x["nummer"] == m["auftrag"] else 0))
    return (x.get("ruest_s", 8) if ruesten else 0) + -(-stueck // 2) + griff(m) * max(1, -(-stueck // x["hoechst"]))


def rundenrest(u):
    """0.18.0: Sekunden bis zum Ende der Runde. u: die Uhr aus zustand/halle; None ohne Uhr."""
    if not u or not u.get("an"):
        return None
    if u["aus"]:
        return 0
    return int(((u["steht"] if u["steht"] is not None else max(0, u["bis"] - time.time() * 1000)) + (u["takte"] - u["nr"]) * u["abschnitt"]) / 1000)


ENDE = "Die Runde ist zu Ende. Befehle wirken erst wieder, wenn die Leitung eine neue Runde beginnt."


def rundensicht(u):
    if (rest := rundenrest(u)) is None:
        return {"rundenuhr": "ohne Uhr, die Runde läuft, bis die Leitung sie beendet"}
    if u["aus"]:
        return {"rundenuhr": ENDE}
    return {"rundenuhr": {"takt": u["nr"], "von_takten": u["takte"], "takt_noch_sekunden": rest - (u["takte"] - u["nr"]) * u["abschnitt"] // 1000, "runde_noch_sekunden": rest, "runde_noch": f"{rest // 60} Minuten {rest % 60} Sekunden",
                          **({"achtung": "Pause: Die Uhr steht."} if u["steht"] is not None else {})}}


def endesicht(x, m, u):
    """Wird dieser Auftrag bis zum Ende der Runde noch fertig? Nur mit Uhr, nur für Aufträge, die das eigene Team fertigen kann."""
    rest = rundenrest(u)
    if rest is None or not m or x["status"] == "erledigt" or x["maschine"] not in (0, m["nr"]):
        return {}
    noch = dauer(x, m, m["auftrag"] != x["nummer"])
    return {"bis_rundenende": f"braucht noch etwa {noch} s, die Runde dauert noch {rest} s: " + ("wird nicht mehr fertig" if noch > rest else "wird knapp" if noch * 1.3 > rest else "reicht")}


def eilsicht(x, m=None, alle=()):
    """0.17.0: Frist und Aufschlag eines Eilauftrags, dazu die Rechnung, ob Vorziehen lohnt. m: die eigene Maschine, alle: alle Aufträge."""
    if not (e := x.get("eil")):
        return {"eilauftrag": "Frist verpasst, es gilt der normale Umsatz"} if x.get("eil_verpasst") else {"eilauftrag": f'rechtzeitig fertig, {x["aufschlag_bekommen"]} € Aufschlag sind im Umsatz enthalten'} if x.get("aufschlag_bekommen") else {}
    rest = int((e["steht"] if e["steht"] is not None else max(0, e["bis"] - time.time() * 1000)) / 1000)
    aus = {"frist_noch_sekunden": rest, "aufschlag_wenn_rechtzeitig_euro": e["aufschlag"], "regel": "Rechtzeitig heißt: die letzte Menge ist vor Ablauf der Frist gemeldet. Danach gilt der normale Umsatz, keine Strafe."}
    if "gewinn_wenn_fertig_euro" in (a := aussicht(x)):
        aus["gewinn_wenn_rechtzeitig_euro"] = a["gewinn_wenn_fertig_euro"] + e["aufschlag"]
    if not m or x["maschine"] not in (0, m["nr"]):
        return {"eilauftrag": aus}
    drauf = m["auftrag"] == x["nummer"]
    noch = dauer(x, m, not drauf)
    aus["braucht_noch_etwa_sekunden"] = noch
    alt = next((y for y in alle if y["nummer"] == m["auftrag"]), None) if not drauf else None
    if noch > rest:
        aus["rat"] = "Die Frist ist kaum noch zu schaffen. Ohne Aufschlag eilt der Auftrag nicht."
    elif alt:
        zuerst, bleibt = dauer(alt, m, False), e["aufschlag"] - alt["ruesten_euro"]
        aus["vorziehen"] = {"unterbricht_auftrag": alt["nummer"], "wenn_ihr_unterbrecht": f'{e["aufschlag"]} € Aufschlag − {alt["ruesten_euro"]} € neues Rüsten für Auftrag {alt["nummer"]} = {bleibt} € ' + ("Vorteil" if bleibt > 0 else "Nachteil") if zuerst + noch > rest else f'kostet unnötig {alt["ruesten_euro"]} € neues Rüsten für Auftrag {alt["nummer"]}', "erst_fertigmachen_dauert_etwa_sekunden": zuerst}
        aus["rat"] = (f'Unterbrechen ist nicht nötig: Auftrag {alt["nummer"]} erst fertigmachen, dann reicht die Zeit noch. Solange der Eilauftrag offen liegt, kann ihn aber auch ein anderes Team nehmen.' if zuerst + noch <= rest else
                      f'Vorziehen lohnt sich um {bleibt} €: Erst Auftrag {alt["nummer"]} fertigzumachen dauert zu lange.' if bleibt > 0 else
                      f'Vorziehen lohnt sich nicht: Das neue Rüsten für Auftrag {alt["nummer"]} kostet {-bleibt} € mehr, als der Aufschlag bringt.')
    else:
        aus["rat"] = "Die Zeit reicht, wenn ihr jetzt anfangt." if not drauf else "Die Zeit reicht, wenn ihr dranbleibt."
    aus["rechnung"] = f"Zeiten sind geschätzt, mit {griff(m)} Sekunden je Vorgang für Starten und Melden und ohne Warten auf Fahrzeuge."
    return {"eilauftrag": aus}


def kundensicht(x, m=None):
    """0.30.0: Kunde wartet. Der Bonus schmilzt vom Erscheinen an gleichmäßig auf null; gezahlt wird, was beim Melden der letzten Menge übrig ist."""
    if not (k := x.get("kunde")):
        return {}
    rest = max(0, k["steht"] if k["steht"] is not None else k["bis"] - time.time() * 1000) / 1000
    wert = lambda s: round(k["bonus"] * max(0, s) * 1000 / k["dauer"])
    aus = {"bonus_jetzt_euro": wert(rest), "schmilzt_je_minute_euro": round(k["bonus"] * 60000 / k["dauer"]), "bonus_weg_in_sekunden": int(rest), "regel": "Es zählt, was beim Melden der letzten Menge noch übrig ist. Danach gilt der normale Umsatz, keine Strafe."}
    if m and x["maschine"] in (0, m["nr"]):
        noch = dauer(x, m, m["auftrag"] != x["nummer"])
        aus |= {"braucht_noch_etwa_sekunden": noch, "davon_bleiben_euro": wert(rest - noch)}
    return {"kunde_wartet": aus}


def nach_gewinn(halle_):
    """halle_: der Stand zustand/halle; ältere Flows kennen das Feld nicht."""
    return halle_.get("spiel") == "gewinn"


def angebotssicht(o, auftraege, t):
    je = {x["nummer"]: x for x in auftraege}
    def kurz(n):
        x = je.get(n) or {}
        return {**aussicht({**x, "status": "", "kosten_noch": x.get("kosten_noch", 0)} if "umsatz" in x else {}), "auftrag": n, "material": x.get("material"), "gemeldet": x.get("ist"), "soll": x.get("soll"), "umsatz_wenn_fertig_euro": x.get("umsatz"), "kosten_bisher_euro": x.get("kosten")}
    return {"angebot": o["nr"], "von_team": o["von"], "an_team": o["an"], "richtung": "an das eigene Team" if o["an"] == t else "vom eigenen Team" if o["von"] == t else "zwischen anderen Teams",
            "gilt_noch_sekunden": max(0, int(o["bis"] / 1000 - time.time())), "bietet": kurz(o["auftrag"]), "will_dafuer": kurz(o["gegen"]) if o["gegen"] else "nichts"}


def bauen(version, halle, raeume, logbuch, profile, akte, basis, rueckrufe):
    """halle: Funktion Raum → Sicht auf den Raum (oder Ablehnung); logbuch: Funktion Raum → Zeilen, neueste zuerst."""
    tuer = mcpdoor.Door("oaap-halle", version, (
        "Eine simulierte Fabrikhalle: LED-Boden mit 20 mal 20 Feldern, sechs Maschinen, Aufträge. Jede Person gehört zu "
        "einem Team, Team 3 bedient Maschine 3. Ein Auftrag läuft so: Auftrag lesen, Maschine rüsten, warten, starten, "
        "warten, Menge melden, und das wiederholen, bis die Sollmenge erreicht ist. Je Vorgang gilt eine Höchstmenge. "
        "Eine Ablehnung nennt ihren Grund; danach den nächsten Schritt selbst wählen."))
    takt, schloss = collections.defaultdict(collections.deque), threading.Lock()

    def person(who):
        if not who.get("user_id"):
            raise Refused("Hinter diesem Aufruf steht keine angemeldete Person.")
        return who["user_id"]

    def platz(who):
        """→ (Raum, Team oder 0). Lesen geht ohne Team nur, wenn klar ist, in welchem Raum."""
        rid, t = raeume.platz(person(who))
        return (rid, t) if rid else _kein_team()

    def mein_team(who):
        rid, t = platz(who)
        return (rid, t) if t else _kein_team()

    def _kein_team():
        raise Refused("Sie gehören noch zu keinem Team. Mit team_beitreten und dem Team-Code der Leitung beitreten.")

    def bremse(who):
        with schloss:
            q, jetzt = takt[who["user_id"]], time.monotonic()
            while q and jetzt - q[0] > 60:
                q.popleft()
            if len(q) >= JE_MINUTE:
                raise Refused(f"Mehr als {JE_MINUTE} Befehle in einer Minute. Kurz warten, dann weiter.")
            q.append(jetzt)

    def nummer(w):
        """Auftrags- und Angebotsnummern sind ganze Zahlen. Etwas anderes geht nicht in die Halle und steht in keiner Antwort."""
        if isinstance(w, float) and w.is_integer():
            w = int(w)
        if isinstance(w, bool) or not isinstance(w, (int, str)) or not re.fullmatch(r"[0-9]{1,6}", str(w).strip()[:9]):
            raise Refused("Die Nummer ist eine ganze Zahl, zum Beispiel 1000.")
        return int(w)

    def tu(who, thema, aktion, werte):
        werte = {k: nummer(v) if k in ("auftrag", "gegen", "angebot") else v for k, v in werte.items()}
        rid, t = mein_team(who)
        if raeume.zu(raeume.raum(rid)):
            raise Refused("Dieser Raum ist beendet. Lesen geht noch, Befehle nicht mehr.")
        bremse(who)
        erg = halle(rid).befehl(thema.replace("{t}", str(t)), t, aktion, werte)
        lfd, runde = erg.pop("charge_lfd", 0), erg.pop("charge_runde", 0)
        wie = halle(rid).maschine(t).get("fuehrung") if lfd else None
        if lfd and wie in ("keine", "auftrag"):
            erg["charge"] = "nicht geführt" if wie == "keine" else f"geführt unter Auftrag {werte['auftrag']}, ohne eigene Nummer"
        elif lfd:
            erg["charge"] = akte.gemeldet(rid, runde, werte["auftrag"], lfd) or "angelegt, die Nummer folgt gleich"
        return erg

    def liest(n, titel, text, felder_=None, pflicht=(), zaehlt=True):
        """Jeder lesende Aufruf eines Teams zählt als Nachfrage auf der Hallenanzeige; er kostet nichts (RFC-0166 D7)."""
        def deko(f):
            def g(a, who):
                erg = f(a, who)
                rid, t = raeume.platz(who["user_id"]) if zaehlt and who.get("user_id") else (None, 0)
                if rid and t:
                    halle(rid).nachgefragt(t)
                return erg
            return tuer.tool(n, titel, text, felder_, pflicht)(g)
        return deko

    def aendert(n, titel, text, felder_=None, pflicht=()):
        return tuer.tool(n, titel, text, felder_, pflicht, read_only=False)

    ZAHL, TEXT = {"type": "integer"}, {"type": "string"}

    @aendert("team_beitreten", "Team beitreten", "Ordnet die angemeldete Person dem Team zu, zu dem der Code gehört. Den Code gibt die Leitung aus. Nur nötig, wenn noch kein Team da ist oder das Team wechselt.",
             {"code": {**TEXT, "title": "Team-Code", "description": "Team-Code mit sechs Zeichen"}}, ["code"])
    def _(a, who):
        rid, t = raeume.beitreten(person(who), unquote(who["display_name"]) or who["user"], a.get("code") or "")
        return {"raum": raeume.raum(rid)["titel"], "team": t, "eigene_maschine": t, **({"hinweis": "Der Computer hat die Maschine übergeben. Sie steht da, wie er sie verlassen hat, auch mit seinen eingeschalteten Regeln."} if strategie.uebernimm(halle(rid), t) else {})}

    @liest("maschinen_status", "Maschinen ansehen", "Zeigt das eigene Team und alle sechs Maschinen: Status (frei, ruesten, bereit, produktion, fertig, stoerung), Auftrag, Soll und gemeldete Menge.")
    def _(a, who):
        rid, t = platz(who)
        h, r = halle(rid), raeume.raum(rid)
        aus = {"raum": r["titel"], "eigenes_team": t or None, "maschinen": [maschinensicht(h.maschine(n), t) for n in range(1, r["teams"] + 1)]}
        if uhr(h):
            aus |= rundensicht(uhr(h))
        if h.lies("halle").get("pause"):
            aus["achtung"] = "Pause: Die Leitung hat die Halle angehalten. Befehle werden bis dahin abgelehnt."
        if h.lies("halle").get("vorfuehrung"):
            aus["achtung"] = "Die Vorführung läuft: Künstliche Befehle bedienen alle Maschinen. Die Leitung beendet sie vor der Runde."
        if t and h.lies("halle").get("rueckruf"):
            aus["unsere_chargenfuehrung"] = rueckruf.NAME.get(h.maschine(t).get("fuehrung"))
            if ruf := rueckrufe.laeuft(rid):
                aus["rueckruf"] = f"läuft, noch {rueckruf.rest(ruf)} Sekunden: Material {ruf['nummer']}. Mit rueckruf_ansehen nachsehen, was zu sperren ist."
        if n := len([o for o in angebote(h) if o["an"] == t]):
            aus["tauschangebote_an_uns"] = n
        return aus

    def angebote(h):
        return h.lies("angebote") if h.lies("halle").get("tausch") else []

    def uhr(h):
        u = h.lies("halle").get("uhr")
        return u if u and u["an"] else None

    @liest("rundenuhr_lesen", "Rundenuhr ansehen", "Sagt, welcher Takt läuft, wie lange die Runde noch dauert und ob der Auftrag auf der eigenen Maschine bis dahin noch fertig wird. Ändert nichts.")
    def _(a, who):
        rid, t = platz(who)
        h = halle(rid)
        aus, m = rundensicht(uhr(h)), h.maschine(t) if t else None
        if m and m["auftrag"] and (e := next((endesicht(x, m, uhr(h)) for x in h.lies("auftraege") if x["nummer"] == m["auftrag"]), {})) and rundenrest(uhr(h)):
            aus["eigener_auftrag"] = {"auftrag": m["auftrag"], **e}
        return aus

    @liest("auftraege_lesen", "Aufträge ansehen", "Liste der Fertigungsaufträge mit Material, Sollmenge, gemeldeter Menge, Höchstmenge je Vorgang, Status und Hinweis.",
           {"status": {**TEXT, "title": "Status", "enum": ["offen", "in Arbeit", "erledigt"], "description": "nur Aufträge mit diesem Status"}})
    def _(a, who):
        rid, t = platz(who)
        alle, m = halle(rid).lies("auftraege"), halle(rid).maschine(t) if t else None
        return [auftragssicht(x, m, alle, uhr(halle(rid))) for x in alle if (not a.get("status") or x["status"] == a["status"]) and (not t or x.get("fuer") in (None, t))]

    @liest("auftrag_lesen", "Einen Auftrag lesen", "Ein Fertigungsauftrag mit Restmenge und der Zahl der Vorgänge, die noch nötig sind.",
           {"auftrag": {**ZAHL, "title": "Auftrag", "description": "Auftragsnummer, zum Beispiel 1000"}}, ["auftrag"])
    def _(a, who):
        rid, t = platz(who)
        n, alle = nummer(a.get("auftrag")), halle(rid).lies("auftraege")
        for x in alle:
            if x["nummer"] == n:
                return auftragssicht(x, halle(rid).maschine(t) if t else None, alle, uhr(halle(rid)))
        raise Refused(f"Auftrag {n} gibt es nicht. Mit auftraege_lesen nachsehen.")

    def auftragssicht(x, m=None, alle=(), u=None):
        rest = max(0, x["soll"] - x["ist"])
        return {"auftrag": x["nummer"], "material": x["material"], "soll": x["soll"], "gemeldet": x["ist"], "rest": rest,
                "hoechstmenge_je_vorgang": x["hoechst"], "vorgaenge_noch": -(-rest // x["hoechst"]), "status": x["status"],
                "maschine": x["maschine"] or None, "hinweis": x["hinweis"], **({"vorgemerkt_fuer_team": x["fuer"], "stelle_in_der_liste": x["platz"]} if x.get("fuer") else {}), **kartensicht(x), **eilsicht(x, m, alle), **kundensicht(x, m), **endesicht(x, m, u)}

    def bonlage(who):
        rid, t = platz(who)
        h = halle(rid)
        if not nach_gewinn(h.lies("halle")):
            raise Refused("Einen Bon gibt es nur, wenn die Rangliste nach Gewinn zählt. Das stellt die Leitung ein.")
        return h, t, bool(h.lies("halle").get("regeln"))

    @liest("auftrag_analysieren", "Auftrag analysieren", "Der Kassenbon eines Auftrags: Umsatz, jeder Kostenposten mit seinem Anteil, Gewinn, und wo es günstiger gegangen wäre. Ohne Nummer der Auftrag auf der eigenen Maschine, sonst der zuletzt fertige. Teams sehen nur eigene Aufträge. Ändert nichts.",
           {"auftrag": {**ZAHL, "title": "Auftrag", "description": "Auftragsnummer, sonst der letzte eigene"}})
    def _(a, who):
        h, t, regeln = bonlage(who)
        alle = h.lies("auftraege")
        n = nummer(a["auftrag"]) if a.get("auftrag") else bon.letzter(alle, h.maschine(t)) if t else 0
        x = next((x for x in alle if x["nummer"] == n), None)
        if not n:
            raise Refused("Euer Team hat noch keinen Auftrag begonnen." if t else "Welcher Auftrag? Die Nummer nennen.")
        if not x or t and x["maschine"] != t:       # derselbe Satz, ob es ihn gibt oder nicht
            raise Refused(f"Auftrag {n} gehört nicht eurem Team. Einen Bon gibt es nur für eigene Aufträge.")
        return bon.auftrag(x, regeln) or {"auftrag": n, "ergebnis": "Dieser Auftrag hat noch nichts gekostet."}

    @liest("abrechnung_ansehen", "Abrechnung ansehen", "Der Kassenbon des eigenen Teams für diese Runde: Umsatz, alle Kosten mit ihrem Anteil, Gewinn, und wo es günstiger gegangen wäre. Ändert nichts.")
    def _(a, who):
        h, t, regeln = bonlage(who)
        if not t:
            raise Refused("Die Abrechnung gehört zu einem Team. Zuerst einem Team beitreten.")
        z = next((x for x in h.lies("rangliste") if x["team"] == t), None)
        return z and bon.team(z, h.lies("zaehler"), regeln) or {"ergebnis": "Die Halle schreibt noch keine Bons. Die Verwaltung spielt in Node-RED den neuen Stand der Workshop-Halle ein."}

    @liest("versuche_vergleichen", "Versuche vergleichen", "Nur im Training mit gleichen Aufträgen: alle Versuche des eigenen Teams mit derselben Liste nebeneinander, mit Gewinn, Dauer, Kosten, Wartezeit, eingeschalteten Regeln und Nachfragen. Ändert nichts.")
    def _(a, who):
        rid, t = platz(who)
        if not t:
            raise Refused("Versuche gehören zu einem Team. Zuerst einem Team beitreten.")
        h = halle(rid)
        h.lies("halle")
        return training.vergleich(h.h.stand.get((rid, "versuche")), t) or {"ergebnis": training.LEER}

    KNAME = {**TEXT, "title": "Karte", "maxLength": 24, "description": "Name der Strategiekarte"}

    def strategien(who):
        rid, t = mein_team(who)
        h = halle(rid)
        h.lies("halle")
        return h, t, strategie.eigene(h.h.stand.get((rid, "strategien")), t)

    @liest("strategie_lesen", "Strategien ansehen", "Nur im Training: die Strategiekarten des eigenen Teams und das Ergebnis der letzten Simulation, mit Gewinn im Mittel, schlechtester und bester Liste und dem Vergleich zweier Karten. Ändert nichts.",
           {"nur_karten": {"title": "Nur die Karten", "type": "boolean", "description": "nur die Liste der Karten, für die Auswahl"}}, zaehlt=False)
    def _(a, who):
        h, t, (l, j) = strategien(who)
        if a.get("nur_karten") is True:
            return [strategie.karte(k) for k in l]
        v = strategie.vorschlag(h.h.stand.get((h.id, "versuche")), t)
        return {**({"karten": [strategie.karte(k) for k in l]} if l else {"ergebnis": strategie.LEER}), **({"simulation": d} if (d := strategie.ergebnis(j)) else {}),
                **({"euer_letzter_versuch": {"regeln": ", ".join(v["regeln"]) or "keine", "reaktion_im_mittel_sekunden": v["sekunden"], "passende_reaktion": v["reaktion"]}} if v else {})}

    @aendert("strategie_setzen", "Strategiekarte anlegen oder ändern", "Nur im Training: speichert eine Strategiekarte des eigenen Teams, höchstens drei. Derselbe Name ändert die Karte. Die Karte bedient nicht die eigene Maschine, sie wird mit strategie_durchrechnen simuliert. Vorschlagen ist erlaubt, speichern nur auf Wunsch der Person.",
             {"name": KNAME, "auftrag_zuerst": {**TEXT, "title": "Welcher Auftrag zuerst?", "enum": list(strategie.WAHL)}, "fertig_melden": {"title": "Regel Fertig melden", "type": "boolean"}, "weitermachen": {"title": "Regel Weitermachen", "type": "boolean"},
              "wartet_auf_strom": {**TEXT, "title": "Auf billigeren Strom warten?", "enum": list(strategie.WARTEN), "description": "sonst nie"}, "reaktion": {**TEXT, "title": "Reaktion", "enum": list(strategie.REAKTION), "description": "wie schnell der Computerspieler handelt, sonst normal"}}, ["name", "auftrag_zuerst"])
    def _(a, who):
        wahl, warten, denkt = strategie.WAHL.get(a.get("auftrag_zuerst")), strategie.WARTEN.get(a.get("wartet_auf_strom") or "nie"), strategie.REAKTION.get(a.get("reaktion") or "normal (8 s)")
        if not (wahl and warten and denkt):
            raise Refused("Auftrag zuerst, Warten auf Strom und Reaktion haben feste Werte, siehe die Auswahl.")
        return tu(who, "maschine/{t}", "strategie", {"name": str(a.get("name") or "").strip(), "wahl": wahl, "warten": warten, "denkt": denkt, "regeln": [r for k, r in (("fertig_melden", "melden"), ("weitermachen", "weitermachen")) if a.get(k) is True]})

    @liest("strategie_durchrechnen", "Strategie durchrechnen", "Nur im Training: Ein Computerspieler spielt eine oder zwei Strategiekarten des eigenen Teams im Zeitraffer, auf zehn zufälligen Listen oder auf einer Liste, die das Team schon zu Ende gespielt hat. Wartet bis zu 45 Sekunden auf das Ergebnis; steht dann „rechnet“, später strategie_lesen. Am Spiel ändert sich nichts.",
           {"karte": KNAME, "vergleich_mit": {**KNAME, "title": "Im Vergleich mit", "description": "zweite Karte, freiwillig"}, "liste": {**ZAHL, "title": "Liste", "minimum": 0, "maximum": 9999, "description": "leer oder 0: zehn zufällige Listen"}}, ["karte"], zaehlt=False)
    def _(a, who):
        n = a.get("liste") or 0
        if isinstance(n, bool) or not isinstance(n, int):
            raise Refused("Die Liste ist eine Zahl von 1 bis 9999, oder leer für zehn zufällige Listen.")
        nr = tu(who, "maschine/{t}", "durchrechnen", {"namen": [str(x) for x in (a.get("karte"), a.get("vergleich_mit")) if x], "liste": n})["rechnung"]
        ende = time.monotonic() + 45
        while True:
            h, t, (_l, j) = strategien(who)
            if j and j["nr"] != nr or not j and time.monotonic() > ende - 42:
                raise Refused("Diese Rechnung wurde zurückgezogen, weil eine neue Runde begonnen hat.")
            if j and j["fertig"] or time.monotonic() >= ende:
                return strategie.ergebnis(j) or {"stand": "wartet"}
            with h.h.neu:
                h.h.neu.wait(1)

    @aendert("maschine_ruesten", "Maschine rüsten", "Bereitet die eigene Maschine auf einen Auftrag vor. Das dauert einige Sekunden; danach ist sie bereit zum Start.",
             {"auftrag": {**ZAHL, "title": "Auftrag", "description": "Auftragsnummer"}}, ["auftrag"])
    def _(a, who):
        return tu(who, "maschine/{t}", "ruesten", {"auftrag": a.get("auftrag")})

    @aendert("maschine_starten", "Fertigung starten", "Startet einen Vorgang auf der eigenen, gerüsteten Maschine. Gefertigt wird höchstens die Höchstmenge des Auftrags. Die Antwort nennt Menge und Dauer.")
    def _(a, who):
        return tu(who, "maschine/{t}", "starten", {})

    @aendert("vorgang_anhalten", "Vorgang anhalten", "Hält den laufenden Vorgang der eigenen Maschine an. Schon gefertigte Stück bleiben und müssen gemeldet werden; danach kann die Maschine umrüsten oder ohne neues Rüsten weiterfertigen. Ob sich Vorziehen lohnt, steht bei auftrag_lesen. Nur auf ausdrücklichen Wunsch der Person.")
    def _(a, who):
        return tu(who, "maschine/{t}", "anhalten", {})

    @liest("auf_maschine_warten", "Auf die Maschine warten", "Wartet, bis die eigene Maschine fertig gerüstet oder gefertigt hat, oder bis bestellte Fahrzeuge da waren, je Aufruf höchstens 20 Sekunden. Steht danach weiter_warten auf true, noch einmal aufrufen. Ändert nichts.",
           {"sekunden": {**ZAHL, "title": "Sekunden", "minimum": 1, "maximum": 20, "description": "höchstens so lange, sonst 20"}})
    def _(a, who):
        (rid, t), n = mein_team(who), a.get("sekunden")
        m, noch = halle(rid).warte(t, min(max(n, 1), 20) if isinstance(n, int) else 20, ("ruesten", "produktion"))
        aus = {"weiter_warten": noch, "noch_beschaeftigt": arbeitet(m), **maschinensicht(m, t)}
        if (u := uhr(halle(rid))) and u["aus"]:
            return {**aus, "weiter_warten": False, "noch_beschaeftigt": False, "achtung": ENDE}
        if m.get("lager"):
            aus["lieferung_offen"] = [ART[x] for x in m["bestellt"]] or "nichts, alles Bestellte ist erledigt"
        if reicht(m) and not m.get("weiter"):
            aus["naechster_schritt"] = "Material und Platz reichen für den nächsten Vorgang: starten, nicht auf Fahrzeuge warten."
        return aus

    @aendert("menge_melden", "Menge melden", "Meldet gefertigte Stück der eigenen Maschine zum Auftrag zurück. Erst möglich, wenn der Vorgang fertig ist, und höchstens die Höchstmenge.",
             {"auftrag": {**ZAHL, "title": "Auftrag", "description": "Auftragsnummer"}, "menge": {**ZAHL, "title": "Menge", "minimum": 1, "description": "Stück"}}, ["auftrag", "menge"])
    def _(a, who):
        return tu(who, "maschine/{t}", "melden", {"auftrag": a.get("auftrag"), "menge": a.get("menge")})

    @aendert("stoerung_beheben", "Störung beheben", "Behebt die Störung an der eigenen Maschine. Sie macht dort weiter, wo sie stand.")
    def _(a, who):
        return tu(who, "maschine/{t}", "beheben", {})

    @aendert("teile_bringen", "Teile bringen", "Bestellt ein Fahrzeug, das Material zum Lager der eigenen Maschine bringt. Die Fahrt dauert; welches Fahrzeug fährt, entscheidet der Leitstand der Halle.")
    def _(a, who):
        return tu(who, "maschine/{t}", "bringen", {})

    @aendert("teile_abholen", "Teile abholen", "Bestellt ein Fahrzeug, das Fertigteile aus dem Lager der eigenen Maschine abholt. Zusammen mit teile_bringen bestellt, erledigt ein Fahrzeug beides auf einer Fahrt.")
    def _(a, who):
        return tu(who, "maschine/{t}", "abholen", {})

    @aendert("eilfahrt_bestellen", "Eilfahrt bestellen", "Bestellt eine Eilfahrt zur eigenen Maschine. Sie kommt vor den normalen Bestellungen dran und kostet das Dreifache; die Preise nennt lager_lesen. Holt auch eine schon wartende eigene Bestellung nach vorn. Nur auf ausdrücklichen Wunsch der Person.",
             {"was": {**TEXT, "title": "Was", "enum": ["bringen", "abholen", "beides"], "description": "Material bringen, Fertigteile abholen oder beides auf einer Fahrt"}}, ["was"])
    def _(a, who):
        return tu(who, "maschine/{t}", "eilfahrt", {"was": a.get("was")})

    @liest("lager_lesen", "Lager ansehen", "Zeigt die Füllstände der eigenen Maschine: Material und Fertigteile, dazu die offenen Bestellungen. Ohne Material oder ohne Platz für Fertigteile wartet die Maschine.")
    def _(a, who):
        rid, t = mein_team(who)
        m, f = halle(rid).maschine(t), halle(rid).lies("fahrzeuge")
        if not f["grad"]:
            return {"maschine": t, "hinweis": "Zurzeit fahren keine Fahrzeuge. Material und Platz sind immer genug da."}
        frei = [b for b in f["bestellungen"] if not b["fahrzeug"]]
        return {"maschine": t, **lagersicht(m), "maschine_wartet": {"material": "auf Material", "platz": "auf Platz für Fertigteile"}.get(m.get("wartet"), "nein"),
                "ladung_je_fahrt": f["ladung"], "bestellungen": [{"was": ART[b["art"]], "stand": f"Fahrzeug {b['fahrzeug']} ist unterwegs" if b["fahrzeug"] else f"wartet, {frei.index(b)} Bestellungen davor", **({"eilfahrt": True} if b.get("eil") else {})}
                                                                for b in f["bestellungen"] if b["maschine"] == t], "hinweis": BETRIEB[f["grad"]], **fahrpreise(f, m, halle(rid).lies("rangliste"))}

    @liest("fahrzeuge_status", "Fahrzeuge ansehen", "Zeigt alle Fahrzeuge der Halle, die Reihe der Bestellungen aller Teams die Gefahrenzonen und die Sperrflächen der Teams.")
    def _(a, who):
        f = halle(platz(who)[0]).lies("fahrzeuge")
        return {"betrieb": BETRIEB[f["grad"]], "fahrzeuge": [{"fahrzeug": v["nr"], "feld": v["feld"] or "im Hauptlager", "status": TUT.get(v["status"], v["status"]), "fuer_maschine": v["maschine"]} for v in f["fahrzeuge"]],
                "bestellungen": [{"maschine": b["maschine"], "was": ART[b["art"]], "fahrzeug": b["fahrzeug"], **({"eilfahrt": True} if b.get("eil") else {})} for b in f["bestellungen"]],
                "gefahrenzonen": laeufe([(ord(n[0]) - 65, int(n[1:]) - 1) for n in f["zonen"]]) or "keine",
                "gesperrt_von_teams": ", ".join(f"{x['bereich']} (Team {x['team']})" for x in f.get("sperren", [])) or "nichts"}

    @aendert("sprechblase_zeigen", "Sprechblase zeigen", "Zeigt an der eigenen Maschine auf der Hallenanzeige für neun Sekunden eine Sprechblase, gern mit Emojis. Höchstens 80 Zeichen. Ein leerer Text klappt sie sofort zu.",
             {"text": {**TEXT, "title": "Text", "description": "Text der Sprechblase"}}, ["text"])
    def _(a, who):
        return tu(who, "maschine/{t}", "sagen", {"text": a.get("text")})

    @aendert("boden_faerben", "Boden färben", "Lässt Bodenfelder leuchten. Nur ein Zeichen: Fahrzeuge halten davor nicht an, zum Sperren gibt es flaeche_sperren. Benachbarte Felder teilen sich eine Kante, die letzte Farbe gilt.",
             {"bereich": {**TEXT, "title": "Bereich", "description": BEREICH}, "farbe": {**TEXT, "title": "Farbe", "enum": [*FARBEN.values()]},
              "licht": {**TEXT, "title": "Licht", "enum": [*MUSTER], "description": "sonst dauerhaft"},
              "form": {**TEXT, "title": "Form", "enum": [*FORM], "description": "ganze Fläche: jedes Feld bekommt einen Rahmen; sonst ganze Fläche"}}, ["bereich", "farbe"])
    def _(a, who):
        if a.get("farbe") not in FARBEN.values() or a.get("licht", "dauerhaft") not in MUSTER or a.get("form", "ganze Fläche") not in FORM:
            raise Refused("Farbe: " + ", ".join(FARBEN.values()) + ". Licht: " + ", ".join(MUSTER) + ". Form: " + ", ".join(FORM) + ". Zum Löschen gibt es farbe_loeschen.")
        return tu(who, "boden", "faerben", {"bereich": a.get("bereich"), "farbe": a["farbe"], "muster": MUSTER[a.get("licht", "dauerhaft")], "kanten": FORM[a.get("form", "ganze Fläche")]})

    @aendert("farbe_loeschen", "Farbe löschen", "Schaltet das Licht in einem Bereich des Bodens aus. Gewichte und Sperrflächen bleiben.", {"bereich": {**TEXT, "title": "Bereich", "description": BEREICH + " Ganzer Boden: A1:T20."}}, ["bereich"])
    def _(a, who):
        return tu(who, "boden", "faerben", {"bereich": a.get("bereich"), "farbe": "aus"})

    @aendert("flaeche_sperren", "Fläche sperren", "Sperrt Bodenfelder für Fahrzeuge, sie fahren außen herum. Die Hallenanzeige umrandet die Fläche rot blinkend. Höchstens 40 Felder und drei Flächen je Team; zu jeder Maschine muss ein Weg frei bleiben.",
             {"bereich": {**TEXT, "title": "Bereich", "description": BEREICH}}, ["bereich"])
    def _(a, who):
        return tu(who, "boden", "sperren", {"bereich": a.get("bereich")})

    @aendert("flaeche_freigeben", "Fläche freigeben", "Hebt eine Sperrfläche des eigenen Teams wieder auf. Ein Feld daraus genügt. Die Farbe des Bodens bleibt, wie sie ist.",
             {"bereich": {**TEXT, "title": "Bereich", "description": "gesperrte Fläche oder ein Feld daraus, zum Beispiel E8:F9"}}, ["bereich"])
    def _(a, who):
        return tu(who, "boden", "freigeben", {"bereich": a.get("bereich")})

    @liest("sperren_lesen", "Gesperrte Flächen", "Zeigt die Sperrflächen der Teams auf dem Boden: Bereich, Team, Zahl der Felder. Gefahrenzonen der Leitung zeigt fahrzeuge_status.", {"nur_eigenes_team": {"title": "Nur eigenes Team", "type": "boolean"}})
    def _(a, who):
        rid, t = platz(who)
        return [{"bereich": x["bereich"], "team": x["team"] or "Leitung", "felder": len(x["felder"])} for x in halle(rid).lies("fahrzeuge").get("sperren", []) if not a.get("nur_eigenes_team") or (t and x["team"] == t)]

    @liest("boden_lesen", "Boden ansehen", "Farben, Licht und Gewichte in einem Bereich des Bodens. Gesperrte Flächen zeigt sperren_lesen.", {"bereich": {**TEXT, "title": "Bereich", "description": BEREICH + " Leer: der ganze Boden."}})
    def _(a, who):
        bild = halle(platz(who)[0]).lies("boden")
        drin = {name(*f) for f in felder(a.get("bereich"))}
        return {**boden(bild, a.get("bereich")), "gewichte_kg": {k: v for k, v in bild["kg"].items() if k in drin}}

    @aendert("gewicht_setzen", "Gewicht setzen", "Simuliert eine Last auf einem Bodenfeld. 0 kg nimmt sie weg.",
             {"feld": {**TEXT, "title": "Feld", "description": "Feld, zum Beispiel E15"}, "kg": {"title": "Gewicht in kg", "type": "number", "minimum": 0, "maximum": 1000}}, ["feld", "kg"])
    def _(a, who):
        return tu(who, "gewicht", "setzen", {"feld": a.get("feld"), "kg": a.get("kg")})

    @liest("gewicht_suchen", "Belastete Felder suchen", "Findet Bodenfelder, die mindestens so viel tragen.", {"ab_kg": {"title": "Ab Gewicht in kg", "type": "number", "description": "kleinstes Gewicht, sonst alle belasteten Felder"}})
    def _(a, who):
        rid = platz(who)[0]
        ab = a.get("ab_kg") if isinstance(a.get("ab_kg"), (int, float)) else 0
        return [{"feld": k, "kg": v} for k, v in sorted(halle(rid).lies("boden")["kg"].items(), key=lambda x: -x[1]) if v >= ab]

    # ---- Tauschen (0.14.0). Ein Angebot trägt nur Nummern: So kann kein Team der KI eines anderen Text unterschieben.
    def tausch(who, aktion, werte):
        if not halle(mein_team(who)[0]).lies("halle").get("tausch"):
            raise Refused("Tauschen ist in diesem Raum ausgeschaltet. Die Leitung schaltet es ein.")
        return tu(who, "tausch", aktion, werte)

    ANGEBOT = {"angebot": {**ZAHL, "title": "Angebot", "description": "Nummer des Angebots"}}

    @liest("wetter_lesen", "Wetter und Strompreis ansehen", "Das Wetter jetzt, die Vorhersage und der Strompreis dazu, außerdem die Stromkosten für den nächsten Vorgang der eigenen Maschine bei jedem Wetter. Ändert nichts.")
    def _(a, who):
        rid, t = platz(who)
        h = halle(rid)
        if not h.lies("halle").get("sonne"):
            return {"strom_und_sonne": "ausgeschaltet, Strom kostet nichts"}
        aus = {"strom_und_sonne": "eingeschaltet", **wettersicht(h.lies("wetter"))}
        m = h.maschine(t) if t else {}
        x = next((x for x in h.lies("auftraege") if x["nummer"] == m.get("auftrag") and x["status"] == "in Arbeit"), {})
        if m.get("status") in ("ruesten", "bereit") and "strom_vorgang" in x:
            aus["naechster_vorgang"] = {"auftrag": x["nummer"], "stueck": min(x["hoechst"], x["soll"] - x["ist"]), "stromkosten_bei_euro": x["strom_vorgang"]}
        return aus

    @liest("tauschangebote_lesen", "Tauschangebote ansehen", "Offene Angebote, Aufträge zu tauschen, mit gemeldeter Menge, Umsatz und den Kosten, die mitgehen. Ändert nichts.")
    def _(a, who):
        rid, t = platz(who)
        h = halle(rid)
        if not h.lies("halle").get("tausch"):
            return {"tauschen": "ausgeschaltet", "angebote": []}
        return {"tauschen": "erlaubt", "angebote": [angebotssicht(o, h.lies("auftraege"), t) for o in angebote(h)]}

    @aendert("tausch_anbieten", "Auftrag zum Tausch anbieten", "Bietet einem anderen Team einen angefangenen Auftrag des eigenen Teams an, wahlweise gegen einen angefangenen von diesem Team. Erst wenn es annimmt, wechselt der Auftrag. Nur auf ausdrücklichen Wunsch der Person.",
             {"auftrag": {**ZAHL, "title": "Auftrag", "description": "eigener angefangener Auftrag"}, "an_team": {**ZAHL, "title": "An Team", "minimum": 1, "maximum": 6, "description": "Nummer des anderen Teams"},
              "gegen_auftrag": {**ZAHL, "title": "Gegen Auftrag", "description": "angefangener Auftrag des anderen Teams, sonst ohne Gegenleistung"}}, ["auftrag", "an_team"])
    def _(a, who):
        rid, n = mein_team(who)[0], a.get("an_team")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= raeume.raum(rid)["teams"]:
            raise Refused(f"Dieses Team gibt es in diesem Raum nicht. Es gibt die Teams 1 bis {raeume.raum(rid)['teams']}.")
        return tausch(who, "anbieten", {"auftrag": a.get("auftrag"), "an": n, **({"gegen": a["gegen_auftrag"]} if a.get("gegen_auftrag") else {})})

    @aendert("tausch_annehmen", "Tauschangebot annehmen", "Nimmt ein Angebot an das eigene Team an. Gemeldete Menge und bisherige Kosten gehen mit dem Auftrag über, den Umsatz bekommt, wer ihn fertigstellt. Nur auf ausdrücklichen Wunsch der Person.", ANGEBOT, ["angebot"])
    def _(a, who):
        return tausch(who, "annehmen", {"angebot": a.get("angebot")})

    @aendert("tausch_ablehnen", "Tauschangebot ablehnen", "Lehnt ein Angebot an das eigene Team ab oder zieht ein eigenes zurück.", ANGEBOT, ["angebot"])
    def _(a, who):
        return tausch(who, "ablehnen", {"angebot": a.get("angebot")})

    # ---- Regeln (0.21.0, RFC-0166). Eine feste Liste: Die KI kann eine einschalten, aber keine erfinden.
    @liest("regeln_lesen", "Regeln ansehen", "Zeigt, was die Halle für das eigene Team von selbst tun kann, welche Regeln davon eingeschaltet sind, wie oft das Team nachgefragt hat und die Empfehlung der Halle. Ändert nichts.")
    def _(a, who):
        rid, t = mein_team(who)
        h = halle(rid)
        p, m, z = h.lies("halle"), h.maschine(t), h.lies("zaehler")
        if not p.get("regeln"):
            return {"regeln": "ausgeschaltet, die Leitung kann sie erlauben"}
        return {"regeln": [{"regel": n, "an": n in m["regeln"], "wann_und_was": was, "kosten": kosten, **({} if k != "weitermachen" or p.get("weitermachen") else {"gesperrt": "von der Leitung nicht freigegeben"})} for n, (k, was, kosten) in REGELN.items()],
                "nachfragen_in_dieser_runde": z["nachfragen"][t - 1], "von_regeln_ausgefuehrt": z["regeln"][t - 1], "hinweise": regelsicht(m).get("hinweise") or "gerade keine",
                "regel": "Eine neue Runde beginnt ohne eingeschaltete Regeln. Nachfragen kosten nichts und zählen nicht für die Rangliste."}

    @aendert("regel_schalten", "Regel ein- oder ausschalten", "Schaltet für die eigene Maschine eine Regel, die die Halle danach von selbst ausführt. " + " ".join(f"{n}: {was}; {kosten}." for n, (_k, was, kosten) in REGELN.items()) + " Nur auf ausdrücklichen Wunsch der Person; vorschlagen ist erlaubt.",
             {"regel": {**TEXT, "title": "Regel", "enum": [*REGELN, "alle"], "description": "alle: alle, die die Leitung freigegeben hat"}, "an": {"title": "Einschalten", "type": "boolean", "description": "true einschalten, false ausschalten"}}, ["regel", "an"])
    def _(a, who):
        if a.get("regel") not in (*REGELN, "alle") or not isinstance(a.get("an"), bool):
            raise Refused("Die Regel heißt " + ", ".join(REGELN) + " oder alle, und an ist true oder false.")
        return tu(who, "maschine/{t}", "regel", {"regel": REGELN.get(a["regel"], ("alle",))[0], "an": a["an"]})

    @liest("rangliste_lesen", "Rangliste ansehen", "Platz, gemeldete Stück und fertige Aufträge aller sechs Teams in dieser Runde.")
    def _(a, who):
        rid, t = platz(who)
        g = nach_gewinn(halle(rid).lies("halle"))
        return {"eigenes_team": t or None, "zaehlt_nach": ("Gewinn: Umsatz fertiger Aufträge minus Kosten" + "".join(w for k, w in (("sonne", ", auch für Strom"), ("fahrgeld", ", auch für Fahrten")) if halle(rid).lies("halle").get(k))) if g else "gemeldeten Stück", "rangliste": rangliste(halle(rid).lies("rangliste")[:raeume.raum(rid)["teams"]], g, halle(rid).lies("halle").get("computerzaehlt", True))}

    @liest("logbuch_lesen", "Logbuch lesen", "Die letzten Kommandos aller Teams, neueste zuerst.",
           {"anzahl": {**ZAHL, "title": "Anzahl", "minimum": 1, "maximum": 50, "description": "sonst 10"}, "nur_eigenes_team": {"title": "Nur eigenes Team", "type": "boolean"}})
    def _(a, who):
        (rid, t), n = platz(who), a.get("anzahl")
        z = [x for x in logbuch(rid) if not a.get("nur_eigenes_team") or (t and x.get("team") == t)]
        return [logsicht(x) for x in z[:min(max(n, 1), 50) if isinstance(n, int) else 10]]

    # ---- Chargen (RFC-0168): nur im eigenen Raum
    def alles(who, t):
        """Wer leitet und selbst mitspielt, sieht im Chat wie sein Team; alles zeigt die Seite der Leitung."""
        return not t and bool(LEITUNG & set(who.get("roles") or ()))

    def verdeckt(x, who, t):
        return rueckruf.geheim(x) and not alles(who, t)

    def geheim(rid):
        return any(rueckruf.geheim(s) for s in akte.spiele(rid)[:1])

    def finde(who, wert, art):
        rid, t = platz(who)
        if not akte.spiele(rid):
            raise Refused("In diesem Raum gibt es noch keine Chargen." if halle(rid).lies("halle").get("chargen") else "Dieser Raum schreibt keine Chargen. Die Spielleitung schaltet sie ein.")
        x = akte.per_nummer(rid, str(wert or "")[:40])
        if x and x[0] == "charge" and not rueckruf.sieht(x[1], t, alles(who, t)):
            x = None            # derselbe Satz wie für eine, die es nicht gibt
        if x and x[0] == "los" and verdeckt(x[1], who, t) and not rueckrufe.eigene(rid, t, x[1]):
            x = None
        if not x or x[0] != art:
            raise Refused((rueckruf.NICHT if geheim(rid) else "Diese Charge gibt es im Raum nicht.") + " Eine Charge heißt zum Beispiel C-26122901-1009-02 oder kurz 1009-2." if art == "charge" else "Diese Materialcharge gibt es im Raum nicht, oder noch nichts daraus ist gemeldet" + (", oder sie steckt in nichts, was Ihr Team führt" if geheim(rid) else "") + ". Sie heißt zum Beispiel M-26122901-07 oder kurz M-7.")
        return rid, t, x[1]

    @liest("chargen_lesen", "Chargen ansehen", "Liste der Chargen dieses Spiels, neueste zuerst: Nummer, Teil, Menge, Team. Jede Rückmeldung ist eine Charge. Ändert nichts.",
           {"nur_eigenes_team": {"title": "Nur eigenes Team", "type": "boolean"}, "auftrag": {**ZAHL, "title": "Auftrag", "description": "nur Chargen dieses Auftrags"}})
    def _(a, who):
        rid, t = platz(who)
        l = akte.liste(rid, None, t if a.get("nur_eigenes_team") else 0, nummer(a["auftrag"]) if a.get("auftrag") else 0, blick=None if alles(who, t) else t)
        if not l and not halle(rid).lies("halle").get("chargen"):
            raise Refused("Dieser Raum schreibt keine Chargen. Die Spielleitung schaltet sie ein.")
        return {"eigenes_team": t or None, "chargen": [{"charge": c["nummer"], "teil": c["teil"], "menge": c["menge"], "team": c["team"], "gefertigt": chargenpass.zeit(c["zeit"])} for c in l], **({"hinweis": "Nur die neuesten 50."} if len(l) == 50 else {}),
                **({"spiel_mit_rueckruf": "Hier stehen nur Chargen, die das eigene Team je Meldung führt.", "je_auftrag_gefuehrt": ", ".join(e["einheit"] for e in rueckrufe.auftraege(rid, t)) or "nichts"} if t and geheim(rid) else {})}

    @liest("charge_lesen", "Chargenpass lesen", "Woraus eine Charge besteht und wie sie entstand: Materialchargen mit Lieferant, Auftrag, Team, Zeiten, Störungen, Strom und geschätztes CO₂. Ändert nichts.",
           {"charge": {**TEXT, "title": "Charge", "description": "C-26122901-1009-02 oder kurz 1009-2 für das laufende Spiel"}}, ["charge"])
    def _(a, who):
        _rid, t, c = finde(who, a.get("charge"), "charge")
        return chargenpass.chargensicht(akte, c, f"{basis()}/charge?c={c['code']}" if basis() else "", bool(t or LEITUNG & set(who.get("roles") or ())))

    @liest("material_verwendung", "Wo steckt dieses Material?", "Zu einer Materialcharge eines Lieferanten: alle Chargen aller Teams, die daraus gefertigt sind, mit Menge. Ändert nichts.",
           {"materialcharge": {**TEXT, "title": "Materialcharge", "description": "M-26122901-07 oder kurz M-7 für das laufende Spiel"}}, ["materialcharge"])
    def _(a, who):
        _rid, t, l = finde(who, a.get("materialcharge"), "los")
        return chargenpass.lossicht(akte, l, t, rueckrufe.eigene(_rid, t, l) if verdeckt(l, who, t) else None)

    @aendert("chargenfuehrung_waehlen", "Chargenführung wählen", "Legt fest, wie genau das eigene Team Chargen führt: gar nicht (kostenlos), je Auftrag oder je Meldung (genauer, teurer). Je genauer, desto weniger muss es bei einem Rückruf sperren. Gilt ab der nächsten Meldung. Nur auf ausdrücklichen Wunsch der Person.",
             {"wie": {**TEXT, "title": "Chargen führen", "enum": list(rueckruf.FUEHREN)}}, ["wie"])
    def _(a, who):
        if a.get("wie") not in rueckruf.FUEHREN:
            raise Refused("Chargen führen: " + ", ".join(rueckruf.FUEHREN) + ".")
        return tu(who, "maschine/{t}", "fuehren", {"wie": rueckruf.FUEHREN[a["wie"]]})

    @liest("rueckruf_ansehen", "Rückruf ansehen", "Läuft gerade ein Rückruf? Nennt das zurückgerufene Material, die Restzeit und je Einheit des eigenen Teams, ob sie betroffen und ob sie gesperrt ist; danach das Ergebnis. Ändert nichts.")
    def _(a, who):
        rid, t = mein_team(who)
        if not (p := rueckrufe.stand(rid)):
            raise Refused("In diesem Raum gibt es keine Rückrufe. Die Spielleitung schaltet sie ein.")
        aus = {"unsere_chargenfuehrung": rueckruf.NAME.get(halle(rid).maschine(t).get("fuehrung")), "kosten_euro": {"gar nicht": 0, "je Auftrag": p["preise"]["auftrag"], "je Meldung": p["preise"]["meldung"]}}
        if not (ruf := p["ruf"]):
            return {**aus, "rueckruf": "keiner", "einheiten": []}
        aus["material"] = {"materialcharge": ruf["nummer"], "material": ruf["material"], "lieferant": ruf["lieferant"]}
        if ruf["ergebnis"]:
            e = next((x for x in ruf["ergebnis"] if x["team"] == t), {})
            return {**aus, "rueckruf": "abgerechnet", "unser_ergebnis": {"betroffen_stueck": e.get("betroffen", 0), "richtig_gesperrt_stueck": e.get("gesperrt", 0), "umsonst_gesperrt_stueck": e.get("umsonst", 0), "verpasst_stueck": e.get("verpasst", 0), "kosten_euro": e.get("euro", 0)}, "einheiten": []}
        if ruf["ende"]:
            return {**aus, "rueckruf": "Frist zu Ende, die Halle rechnet ab", "einheiten": []}
        l = rueckrufe.zeilen(rid, t, ruf)
        offen = [x for x in l if x["betroffen"] != "nicht betroffen" and x["gesperrt"] != "ja"]
        return {**aus, "rueckruf": "läuft", "frist_noch_sekunden": rueckruf.rest(ruf), "einheiten": l,
                "rat": "Noch zu sperren: " + ", ".join(x["einheit"] for x in offen) + f". Sperren kostet {sum(x['umsatz_euro'] for x in offen)} € Umsatz. Was davon wirklich betroffen ist und frei bleibt, kostet das Dreifache." if offen else "Nichts mehr zu sperren."}

    @aendert("chargen_sperren", "Chargen sperren", "Sperrt während eines Rückrufs Einheiten des eigenen Teams, genau wie rueckruf_ansehen sie nennt. Gesperrtes verliert seinen Umsatz. Bis zum Ende der Frist lässt es sich aufheben.",
             {"einheiten": {**TEXT, "title": "Was sperren", "description": "eine oder mehrere, mit Komma: C-26122901-1009-02, Auftrag 1009 oder ohne Chargenführung"}}, ["einheiten"])
    def _(a, who):
        return sperre(a, who, False)

    @aendert("sperre_aufheben", "Sperre aufheben", "Gibt während eines Rückrufs gesperrte Einheiten des eigenen Teams wieder frei.",
             {"einheiten": {**TEXT, "title": "Was freigeben", "description": "eine oder mehrere, mit Komma, wie in rueckruf_ansehen"}}, ["einheiten"])
    def _(a, who):
        return sperre(a, who, True)

    def sperre(a, who, frei):
        rid, t = mein_team(who)
        return rueckrufe.sperre(rid, t, a.get("einheiten"), frei, lambda aktion, werte: tu(who, "maschine/{t}", aktion, werte))

    # ---- an der Maschine: Sie steht im Aufruf, meist vom gescannten Ort gesetzt
    HIER = {"maschine": {**ZAHL, "title": "Maschine", "minimum": 1, "maximum": 6, "description": "Nummer der Maschine, vor der die Person steht"}}

    def an(a, who):
        """→ (Raum, Team oder 0, Maschine), wenn es die Maschine in diesem Raum gibt."""
        (rid, t), n = platz(who), a.get("maschine")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= raeume.raum(rid)["teams"]:
            raise Refused(f"Maschine {str(n)[:12]} gibt es in diesem Raum nicht. Es gibt die Maschinen 1 bis {raeume.raum(rid)['teams']}.")
        return rid, t, n

    def hier(a, who, aktion, werte=None):
        rid, t, n = an(a, who)
        if not t:
            _kein_team()
        if n != t:
            raise Refused(f"Sie stehen an Maschine {n}, Ihr Team {t} bedient Maschine {t}. Hier dürfen Sie nur ansehen. Zum Bedienen an Maschine {t} gehen und deren Code scannen.")
        return tu(who, "maschine/{t}", aktion, werte or {})

    @liest("an_maschine_ansehen", "Diese Maschine ansehen", "Zeigt die Maschine, vor der die Person steht: Status, Auftrag, gemeldete und noch nicht gemeldete Menge, Lager, und ob das eigene Team sie bedient. Mit sekunden wartet es vorher, bis sie fertig gerüstet oder gefertigt hat. Ändert nichts.",
           {**HIER, "sekunden": {**ZAHL, "title": "Höchstens warten (Sekunden)", "minimum": 0, "maximum": 20, "description": "höchstens so lange warten, sonst gar nicht"}}, ["maschine"])
    def _(a, who):
        rid, t, n = an(a, who)
        s = a.get("sekunden")
        h = halle(rid)
        m, noch = h.warte(n, min(s, 20), ("ruesten", "produktion")) if isinstance(s, int) and s > 0 else (h.maschine(n), False)
        aus = {**({"weiter_warten": True} if noch else {}), "eigenes_team": t or None, "eigene_maschine": t or None, "bedienen": n == t, "noch_beschaeftigt": arbeitet(m), **maschinensicht(m, t), **tafelsicht(m)}
        if m.get("lager"):
            aus["lieferung_offen"] = [ART[x] for x in m["bestellt"]] or "nichts, alles Bestellte ist erledigt"
        return aus

    @aendert("an_maschine_ruesten", "Diese Maschine rüsten", "Bereitet die Maschine, vor der die Person steht, auf einen Auftrag vor. Nur, wenn das eigene Team sie bedient. Das dauert einige Sekunden.",
             {**HIER, "auftrag": {**ZAHL, "title": "Auftrag", "description": "Auftragsnummer"}}, ["maschine", "auftrag"])
    def _(a, who):
        return hier(a, who, "ruesten", {"auftrag": a.get("auftrag")})

    @aendert("an_maschine_starten", "Hier die Fertigung starten", "Startet einen Vorgang auf der gerüsteten Maschine, vor der die Person steht. Nur, wenn das eigene Team sie bedient. Die Antwort nennt Menge und Dauer.", HIER, ["maschine"])
    def _(a, who):
        return hier(a, who, "starten")

    @aendert("an_maschine_melden", "Hier die Menge melden", "Meldet gefertigte Stück der Maschine, vor der die Person steht, zu dem Auftrag, der darauf liegt. Ohne Menge alles, was fertig und noch nicht gemeldet ist.",
             {**HIER, "menge": {**ZAHL, "title": "Menge", "minimum": 1, "description": "Stück, sonst alles Fertige"}}, ["maschine"])
    def _(a, who):
        rid, t, n = an(a, who)
        m = halle(rid).maschine(n) if n == t else {}
        if n == t and (not m["auftrag"] or ("menge" not in a and not m["ungemeldet"])):
            raise Refused("An dieser Maschine ist nichts zu melden." if m["auftrag"] else "Auf dieser Maschine liegt kein Auftrag.")
        return hier(a, who, "melden", {"auftrag": m.get("auftrag"), "menge": a.get("menge", m.get("ungemeldet"))})

    @aendert("an_maschine_beheben", "Hier die Störung beheben", "Behebt die Störung an der Maschine, vor der die Person steht. Nur, wenn das eigene Team sie bedient.", HIER, ["maschine"])
    def _(a, who):
        return hier(a, who, "beheben")

    @aendert("an_maschine_bringen", "Teile hierher bringen", "Bestellt ein Fahrzeug, das Material zu der Maschine bringt, vor der die Person steht. Nur, wenn das eigene Team sie bedient.", HIER, ["maschine"])
    def _(a, who):
        return hier(a, who, "bringen")

    @aendert("an_maschine_abholen", "Teile hier abholen", "Bestellt ein Fahrzeug, das Fertigteile von der Maschine abholt, vor der die Person steht. Nur, wenn das eigene Team sie bedient.", HIER, ["maschine"])
    def _(a, who):
        return hier(a, who, "abholen")

    # ---- Spielleitung: Die Rolle kommt mit jedem Aufruf von der Plattform, nie aus dem Gespräch.
    RAUM = {"raum": {**TEXT, "title": "Raum", "description": "Name des Raums, nur nötig bei mehreren Räumen"}}

    NUR_LEITUNG = "Das darf nur die Spielleitung. Für Teams gibt es den Assistenten der Halle."

    def leitet(a, who):
        """→ Raumkennung. Bei mehreren Räumen muss einer genannt sein, geraten wird nicht."""
        person(who)
        if not LEITUNG & set(who["roles"]):
            raise Refused(NUR_LEITUNG)
        alle, wunsch = raeume.alle(), " ".join(str(a.get("raum") or "").split()).casefold()
        wahl = [k for k, r in alle.items() if not wunsch or wunsch in (k, r["titel"].casefold())]
        if len(wahl) == 1:
            return wahl[0]
        raise Refused(("Diesen Raum gibt es nicht. " if not wahl else "Mehrere Räume passen. ") + "Bitte den Raum nennen: " + ", ".join(f"„{r['titel']}“" for r in alle.values()) + ".")

    def leite(a, who, aktion, werte):
        rid = leitet(a, who)
        bremse(who)
        return {"raum": raeume.raum(rid)["titel"], **halle(rid).befehl("leitung", 0, aktion, werte)}

    @liest("leitung_lage", "Lage für die Spielleitung", "Nur für die Spielleitung: Spielprofile, eingestellte Regeln, Pause, Rundenuhr, Zahl der Personen je Team, Maschinen und Rangliste eines Raums. Ändert nichts.", RAUM, zaehlt=False)
    def _(a, who):
        rid = leitet(a, who)
        r, h, je = raeume.raum(rid), halle(rid), collections.Counter(p["team"] for p in raeume.personen(rid).values())
        p, l = h.lies("halle"), h.lies("auftraege")
        u = p.get("uhr") if (p.get("uhr") or {}).get("an") else None
        jetzt = spielprofile.worte(spielprofile.aus_stand("", p, h.lies("fahrzeuge"), u["takte"] if u else 0, 0))
        jetzt.pop("auftraege")
        return {"raum": r["titel"], "zustand": "beendet, der letzte Tag ist vorbei" if raeume.zu(r) else "Vorführung läuft, es ist kein Spiel" if p.get("vorfuehrung") else "Runde zu Ende" if u and u["aus"] else "Pause, Befehle der Teams werden abgelehnt" if p.get("pause") else "Spiel läuft",
                "zuletzt_vorbereitet_mit": r.get("profil") or "noch keinem Profil", "eingestellt": jetzt, **rundensicht(u), "personen_je_team": {f"Team {n}": je[n] for n in range(1, r["teams"] + 1)},
                **({"training": {"liste": p["liste"], "versuche_bisher": len({x["nr"] for x in training.versuche(h.lies("versuche"))[1]})}} if p.get("liste") else {}),
                "auftraege_offen": sum(x["status"] == "offen" for x in l), "auftraege_erledigt": sum(x["status"] == "erledigt" for x in l),
                "maschinen": [{k: m[k] for k in ("nr", "status", "auftrag")} for m in (h.maschine(n) for n in range(1, r["teams"] + 1))],
                "rangliste": rangliste(h.lies("rangliste")[:r["teams"]], nach_gewinn(p), p.get("computerzaehlt", True)),
                **({"computerspieler": strategie.liste(strategie.sitzen(h)) or "keine", "freie_maschinen": strategie.freie(raeume, rid)} if p.get("training") else {}),
                **({"rueckruf": ruflage(rid), "chargenfuehrung_je_team": {f"Team {n}": rueckruf.NAME.get(h.maschine(n).get("fuehrung")) for n in range(1, r["teams"] + 1)}} if p.get("rueckruf") else {}),
                "profile": [{"name": x["name"], **spielprofile.worte(x)} for x, _ in profile.alle()]}

    def ruflage(rid):
        ruf = (rueckrufe.stand(rid) or {}).get("ruf")
        if not ruf or ruf["ergebnis"]:
            return {"zustand": "abgerechnet" if ruf else "noch keiner", **({"materialcharge": ruf["nummer"], "ergebnis": [{"team": x["team"], "betroffen": x["betroffen"], "richtig_gesperrt": x["gesperrt"], "umsonst_gesperrt": x["umsonst"], "verpasst": x["verpasst"], "kosten_euro": x["euro"]} for x in ruf["ergebnis"]]} if ruf else {}),
                    "auszuloesen_moeglich": len(rueckrufe.kandidaten(rid)) > 0}
        return {"zustand": "wird abgerechnet" if ruf["ende"] else "läuft", "materialcharge": ruf["nummer"], "frist_noch_sekunden": rueckruf.rest(ruf)}

    @liest("spielauswahl_lesen", "Räume oder Spielprofile zur Auswahl", "Nur für die Spielleitung: die Räume oder die Spielprofile als kurze Liste, für das Auswahlfeld eines Formulars. Für den Stand des Spiels ist leitung_lage da. Ändert nichts.",
           {"was": {**TEXT, "title": "Was", "enum": ["raeume", "profile"]}}, ["was"], zaehlt=False)
    def _(a, who):
        person(who)
        if not LEITUNG & set(who["roles"]):
            raise Refused(NUR_LEITUNG)
        if a.get("was") == "raeume":
            return [{"raum": r["titel"], "teams": r["teams"], "zustand": "beendet" if raeume.zu(r) else "offen", "zuletzt": r.get("profil") or "noch kein Profil"} for r in raeume.alle().values()]
        if a.get("was") == "profile":
            return [{"profil": x["name"], "art": "eigenes" if eigen else "mitgeliefert"} for x, eigen in profile.alle()]
        raise Refused("was ist raeume oder profile.")

    @tuer.tool("spiel_vorbereiten", "Neues Spiel vorbereiten", "Nur für die Spielleitung: stellt alles nach einem Spielprofil ein, löscht Boden, Aufträge und Punkte des Raums, würfelt neu und hält die Halle an. Los geht es erst mit spiel_starten. Nur auf ausdrücklichen Wunsch der Person.",
               {"profil": {**TEXT, "title": "Profil", "description": "Name eines Profils aus leitung_lage"}, "teams": {**ZAHL, "title": "Teams", "minimum": 1, "maximum": 6, "description": "Zahl der Teams, sonst wie bisher"},
                "liste": {**ZAHL, "title": "Liste im Training", "minimum": 1, "maximum": 9999, "description": "nur bei Profilen mit gleichen Aufträgen für alle: Nummer einer früheren Liste, um sie zu wiederholen; sonst eine neue"},
                "zuordnungen_loesen": {"title": "Überzählige Personen aus ihrem Team nehmen", "type": "boolean", "description": "nur, wenn die Halle danach gefragt und die Person zugestimmt hat"}, **RAUM}, ["profil"], read_only=False, destructive=True)
    def _(a, who):
        rid = leitet(a, who)
        bremse(who)
        return {**spielprofile.vorbereiten(halle, raeume, profile, rid, a.get("profil") or "", a.get("teams") or 0, a.get("zuordnungen_loesen") is True, a.get("liste") or 0), "zustand": "Pause. Die Halle wartet auf spiel_starten."}

    @aendert("spiel_starten", "Los geht’s", "Nur für die Spielleitung: hebt die Pause auf, alle Teams können sofort arbeiten. Startet ein vorbereitetes Spiel oder setzt ein angehaltenes fort.", RAUM)
    def _(a, who):
        p = halle(leitet(a, who)).lies("halle")
        if p.get("vorfuehrung") or (p.get("uhr") or {}).get("aus"):
            raise Refused(("Die Vorführung läuft." if p.get("vorfuehrung") else "Die Runde ist zu Ende.") + " Zuerst mit spiel_vorbereiten ein Spiel vorbereiten.")
        if not p.get("pause"):
            raise Refused("Das Spiel läuft schon.")
        return leite(a, who, "pause", {"an": False})

    @aendert("spiel_anhalten", "Pause", "Nur für die Spielleitung: hält die Halle an. Befehle der Teams werden abgelehnt, laufende Vorgänge laufen zu Ende, die Rundenuhr steht.", RAUM)
    def _(a, who):
        if halle(leitet(a, who)).lies("halle").get("pause"):
            raise Refused("Die Halle ist schon angehalten.")
        return leite(a, who, "pause", {"an": True})

    @aendert("stoerung_ausloesen", "Störung auslösen", "Nur für die Spielleitung: löst an einer Maschine eine Störung aus, die das Team beheben muss. Ohne Maschine trifft es zufällig eine, die gerade arbeitet.",
             {"maschine": {**ZAHL, "title": "Maschine", "minimum": 1, "maximum": 6, "description": "sonst zufällig"}, "text": {**TEXT, "title": "Text", "maxLength": 60, "description": "was die Anzeige meldet, sonst zufällig"}, **RAUM})
    def _(a, who):
        n = a.get("maschine", 0)
        if n and (isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= raeume.raum(leitet(a, who))["teams"]):
            raise Refused("Diese Maschine gibt es in diesem Raum nicht.")
        return leite(a, who, "stoerung", {"maschine": n or 0, "text": str(a.get("text") or "")[:60]})

    @aendert("eilauftrag_einwerfen", "Eilauftrag einwerfen", "Nur für die Spielleitung: legt sofort einen Eilauftrag mit Frist auf. Geht nur, wenn „Vorziehen und Eilaufträge“ eingeschaltet ist und keiner mehr offen liegt.", RAUM)
    def _(a, who):
        return leite(a, who, "eilauftrag", {})

    @aendert("auftraege_dazuwuerfeln", "Aufträge dazuwürfeln", "Nur für die Spielleitung: gibt weitere Aufträge in das laufende Spiel. Punkte und angefangene Arbeit bleiben.",
             {"anzahl": {**ZAHL, "title": "Anzahl", "minimum": 1, "maximum": 12}, **RAUM}, ["anzahl"])
    def _(a, who):
        return leite(a, who, "wuerfeln", {"anzahl": a.get("anzahl"), "dazu": True})

    @aendert("rueckruf_ausloesen", "Rückruf auslösen", "Nur für die Spielleitung: Ein Lieferant ruft eine Materialcharge zurück. Die Teams haben zwei Minuten zum Sperren, danach rechnet die Halle ab. Ohne Materialcharge wählt die Halle zufällig eine, die schon bei zwei Teams steckt. Nur auf ausdrücklichen Wunsch der Person.",
             {"materialcharge": {**TEXT, "title": "Materialcharge", "description": "zum Beispiel M-7, sonst zufällig"}, **RAUM})
    def _(a, who):
        rid = leitet(a, who)
        bremse(who)
        return {"raum": raeume.raum(rid)["titel"], **rueckrufe.loese_aus(rid, a.get("materialcharge") or "")}

    @aendert("computerspieler_setzen", "Computer mitspielen lassen", "Nur für die Spielleitung, nur im Training: setzt Computerspieler an freie Maschinen, also an solche, zu deren Team niemand gehört. Ein Computerspieler ist ein Programm mit fester Strategiekarte, keine KI. Tritt ein Mensch dem Team bei, übernimmt er die Maschine.",
             {"karte": {**TEXT, "title": "Karte", "enum": [*strategie.FERTIG, strategie.GEMISCHT], "description": "Einsteiger langsam und ohne Regeln, Solide ordentlich, Fuchs schnell und gerechnet; gemischt: reihum"},
              "maschine": {**ZAHL, "title": "Maschine", "minimum": 1, "maximum": 6, "description": "sonst alle freien"}, **RAUM}, ["karte"])
    def _(a, who):
        rid = leitet(a, who)
        bremse(who)
        if a.get("karte") not in (*strategie.FERTIG, strategie.GEMISCHT):
            raise Refused("Die Karte heißt " + ", ".join(strategie.FERTIG) + f" oder {strategie.GEMISCHT}.")
        return {"raum": raeume.raum(rid)["titel"], "computerspieler": strategie.liste(strategie.besetze(halle(rid), raeume, rid, a.get("maschine") or 0, a["karte"]))}

    @aendert("computerspieler_wegnehmen", "Computer wegnehmen", "Nur für die Spielleitung: Der Computerspieler hört auf, die Maschine bleibt, wie sie ist. Ohne Maschine hören alle auf.",
             {"maschine": {**ZAHL, "title": "Maschine", "minimum": 1, "maximum": 6, "description": "sonst alle"}, **RAUM})
    def _(a, who):
        n = a.get("maschine") or 0
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 6:
            raise Refused("Diese Maschine gibt es in diesem Raum nicht.")
        return leite(a, who, "computer_weg", {"team": n})

    @tuer.tool("maschine_freigeben", "Maschine freigeben", "Nur für die Spielleitung: hilft einem Team, das feststeckt. Der Auftrag der Maschine wird wieder offen, nicht gemeldete Stück verfallen. Nur auf ausdrücklichen Wunsch der Person.",
               {"maschine": {**ZAHL, "title": "Maschine", "minimum": 1, "maximum": 6}, **RAUM}, ["maschine"], read_only=False, destructive=True)
    def _(a, who):
        n = a.get("maschine")
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= raeume.raum(leitet(a, who))["teams"]:
            raise Refused("Diese Maschine gibt es in diesem Raum nicht.")
        return leite(a, who, "freigeben", {"maschine": n})

    # RFC-0166 §5: Diese beiden warten. Ein Chat wiederholt sie selbst, statt jedes Mal das Modell zu fragen.
    for n in ("auf_maschine_warten", "an_maschine_ansehen"):
        tuer.tools[n][0]["_meta"] = {"oaap/wait": {"until": {"weiter_warten": False}, "max_seconds": 300}}
    return tuer
