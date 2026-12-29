"""Rückruf und Chargenführung (RFC-0168 §5): wer was sieht, sperren, abrechnen.

Die Akte (chargen.py) kennt immer die ganze Wahrheit. Was ein Team davon sieht, hängt daran, wie genau es Chargen führt, und genau das
entscheidet `sieht`: Seite, Pass, Etiketten, Werkzeuge, Code an der Maschine, Ereignis und Zwilling fragen alle hier. Frist und Geld
führt der Schiedsrichter in der Halle; hier steht, welche Chargen betroffen und welche gesperrt sind.
"""
import random
import re
import sys
import threading
import time

from mcpdoor import Refused

FUEHREN = {"gar nicht": "keine", "je Auftrag": "auftrag", "je Meldung": "meldung"}
NAME = {v: k for k, v in FUEHREN.items()}
OHNE = "ohne Chargenführung"
NICHT = "Diese Charge gibt es im Raum nicht, oder Ihr Team führt sie nicht."
STRAFE = 3              # so viel mal der Umsatz kostet ein betroffenes Stück, das niemand gesperrt hat
PREIS = 10              # für Chargen von vor der Chargenführung, die keinen Preis tragen


def geheim(x):
    """Spielt dieses Spiel mit Rückruf und hat die Leitung es noch nicht aufgedeckt?"""
    return bool(x.get("geheim")) and not x.get("offen")


def sieht(c, team, alles=False):
    """Darf dieses Team diese eine Charge sehen? alles: die Leitung auf ihrer Seite."""
    return alles or not c.get("fuehrung") or bool(c.get("offen")) or (bool(team) and c["team"] == team and c["fuehrung"] == "meldung")


def hinaus(w):
    """Darf eine Charge den Raum verlassen: Code an der Maschine, Ereignis, Zwilling? Nur, was einzeln geführt ist."""
    return w.get("fuehrung") in (None, "meldung")


def rest(ruf):
    """Sekunden bis zum Ende der Frist"""
    return 0 if not ruf or ruf["ende"] else max(0, int((ruf["steht"] if ruf["steht"] is not None else ruf["bis"] - time.time() * 1000) / 1000))


def rechne(chargen, los):
    """→ Abrechnung je Team. chargen: alle noch nicht abgerechneten des Spiels, mit `lose` als Menge der Materialchargen."""
    je = {}
    for c in chargen:
        z = je.setdefault(c["team"], dict.fromkeys(("betroffen", "gesperrt", "umsonst", "verpasst", "euro"), 0))
        drin, zu, preis = los in c["lose"], c["status"] == "gesperrt", c.get("preis") or PREIS
        z["betroffen"] += c["menge"] * drin
        if drin or zu:
            z["gesperrt" if drin and zu else "umsonst" if zu else "verpasst"] += c["menge"]
            z["euro"] += c["menge"] * preis * (1 if zu else STRAFE)
    return je


class Rueckrufe:
    def __init__(self, akte, raeume, halle, melde=lambda _w: None, weck=lambda: None):
        """halle: Funktion Raum → Sicht auf den Raum; melde: ein Ereignis nach draußen; weck: der Bote zum Zwilling hat zu tun"""
        self.akte, self.raeume, self.halle, self.melde, self.weck = akte, raeume, halle, melde, weck
        self.schloss = threading.RLock()        # Sperren und Abrechnen dürfen sich nicht mischen

    def stand(self, rid):
        """→ der gehaltene Stand des Rückrufs oder None, wenn der Raum ohne spielt"""
        h = self.halle(rid)
        return h.lies("rueckruf") if h.lies("halle").get("rueckruf") else None

    def laeuft(self, rid):
        ruf = (self.stand(rid) or {}).get("ruf")
        return ruf if ruf and not ruf["ende"] and not ruf["ergebnis"] else None

    # ---- was ein Team hat
    def einheiten(self, rid, team, los=None, alle=False):
        """Wovon ein Team etwas sperren kann: einzelne Chargen, ganze Aufträge oder nur alles Ungeführte auf einmal. los: das zurückgerufene Material. alle: auch, was ein früherer Rückruf schon erledigt hat."""
        je = {}
        for c in self.akte.offene(rid, team, alle=alle):
            wie = c["fuehrung"] or "meldung"
            name = {"meldung": c["nummer"], "auftrag": f"Auftrag {c['auftrag']}", "keine": OHNE}[wie]
            e = je.setdefault(name, {"einheit": name, "wie": wie, "teil": c["teil"], "stueck": 0, "gesperrt": 0, "euro": 0, "drin": False, "lose": set(), "chargen": []})
            e["stueck"] += c["menge"]
            e["gesperrt"] += c["menge"] * (c["status"] == "gesperrt")
            e["euro"] += c["menge"] * (c.get("preis") or PREIS)
            e["drin"] |= los in c["lose"]
            e["lose"] |= c["lose"]
            e["chargen"].append(c["id"])
            if wie == "keine":
                e["teil"] = "alles, was Ihr Team ohne Chargenführung gemeldet hat"
        return list(je.values())

    def eigene(self, rid, team, los):
        """Was dieses Team im neuesten Spiel führt und worin das Material steckt, mit den Materialchargen dazu. Ungeführtes nie: Das erfährt es erst im Rückruf."""
        return [e for e in self.einheiten(rid, team, los["id"], alle=True) if e["wie"] != "keine" and e["drin"]]

    def auftraege(self, rid, team):
        """Je Auftrag Geführtes für die Liste, mit den Materialchargen, die irgendwo darin stecken."""
        return [e | {"material": self.akte.lose(e["lose"])} for e in self.einheiten(rid, team, alle=True) if e["wie"] == "auftrag"]

    def zeilen(self, rid, team, ruf):
        """Dasselbe in Worten für Chat und Seite."""
        l = []
        for e in self.einheiten(rid, team, self.los_nr(ruf)):
            wort = ("enthält das Material" if e["drin"] else "nicht betroffen") if e["wie"] != "keine" else "enthält das Material, wo genau ist unbekannt" if e["drin"] else "nicht betroffen"
            l.append({"einheit": e["einheit"], "was": e["teil"], "stueck": e["stueck"], "umsatz_euro": e["euro"], "betroffen": wort, "gesperrt": "ja" if e["gesperrt"] == e["stueck"] else "zum Teil" if e["gesperrt"] else "nein"})
        return sorted(l, key=lambda x: x["betroffen"] == "nicht betroffen")

    def los_nr(self, ruf):
        r = self.akte.rueckruf(ruf["nr"]) if ruf else None
        return r["los"] if r else None

    def waehle(self, rid, team, wunsch, los):
        """„C-…-1009-02, 1009-3, Auftrag 1007, ohne Chargenführung“ → Einheiten dieses Teams; Fremdes und Unbekanntes sagt denselben Satz."""
        da, wahl = self.einheiten(rid, team, los), []
        for t in (wunsch if isinstance(wunsch, list) else str(wunsch or "").split(","))[:60]:
            t = " ".join(str(t).split()).casefold()[:60]
            if not t:
                continue
            kurz = re.fullmatch(r"(?:c-)?(?:(\d{8,9})-)?(\d{1,6})-0*(\d{1,4})", t)
            def passt(e):
                n = e["einheit"].casefold()
                return t == n or e["wie"] == "auftrag" and t == n[8:] or bool(kurz) and e["wie"] == "meldung" and n.endswith(f"-{kurz[2]}-{int(kurz[3]):02d}") and (not kurz[1] or n.startswith(f"c-{kurz[1]}-"))
            treffer = [e for e in da if passt(e)]
            if not treffer:
                raise Refused(f"„{t}“: {NICHT} Sperren kann Ihr Team: " + (", ".join(e["einheit"] for e in da[:12]) or "nichts, es hat noch nichts gemeldet") + ".")
            wahl += [e for e in treffer if e not in wahl]
        if not wahl:
            raise Refused("Bitte nennen, was gesperrt werden soll, zum Beispiel C-26122901-1009-02, Auftrag 1009 oder „ohne Chargenführung“.")
        return wahl

    def sperre(self, rid, team, wunsch, frei, befehl):
        """befehl(aktion, werte): schickt es als dieses Team durch die Halle. Erst wenn sie zustimmt, steht es in der Akte."""
        with self.schloss:
            ruf = self.laeuft(rid)
            if not ruf:
                raise Refused("Gerade läuft kein Rückruf. Sperren geht nur, solange einer läuft.")
            los = self.los_nr(ruf)
            wahl = [e for e in self.waehle(rid, team, wunsch, los) if (e["gesperrt"] > 0 if frei else e["gesperrt"] < e["stueck"])]
            if not wahl:
                raise Refused("Das ist " + ("nicht gesperrt." if frei else "schon gesperrt."))
            n = sum(e["gesperrt"] if frei else e["stueck"] - e["gesperrt"] for e in wahl)
            befehl("chargen_sperren", {"rueckruf": ruf["nr"], "stueck": n, "frei": frei})
            self.akte.setze_status([i for e in wahl for i in e["chargen"]], None if frei else "gesperrt")
            return {"wieder_frei" if frei else "gesperrt": [e["einheit"] for e in wahl], "stueck": n, "umsatz_euro": sum(e["euro"] for e in wahl), "frist_noch_sekunden": rest(ruf)}

    # ---- die Leitung
    def kandidaten(self, rid):
        """Materialchargen des laufenden Spiels, die schon bei mindestens zwei Teams gemeldet sind."""
        return [x for x in self.akte.lose_mit_teams(rid) if len(x["teams"]) > 1]

    def loese_aus(self, rid, wunsch=""):
        h = self.halle(rid)
        if not h.lies("halle").get("rueckruf"):
            raise Refused("Rückrufe gibt es nur, wenn „Chargenführung und Rückruf“ eingeschaltet ist.")
        alle = self.akte.lose_mit_teams(rid)
        if t := "".join(str(wunsch or "").split()).upper()[:40]:
            x = self.akte.per_nummer(rid, t)
            l = next((z for z in alle if x and x[0] == "los" and z["id"] == x[1]["id"]), None)
            if not l:
                raise Refused("Diese Materialcharge gibt es im laufenden Spiel nicht, sie ist schon zurückgerufen, oder noch nichts daraus ist gemeldet.")
        elif not (k := self.kandidaten(rid)):
            raise Refused("Noch steckt keine Materialcharge in gemeldeten Stück von zwei Teams. Nach den nächsten Meldungen noch einmal versuchen.")
        else:
            l = random.choice(k)
        nr = self.akte.rueckruf_neu(l["spiel"], l["id"])
        try:
            h.befehl("leitung", 0, "rueckruf", {"runde": l["runde"], "nr": nr, "los": l["nr"], "nummer": l["nummer"], "art": l["art"], "material": l["material"], "lieferant": l["lieferant"]})
        except Refused:
            if ((h.lies("rueckruf") or {}).get("ruf") or {}).get("nr") != nr:       # ohne Antwort kann er trotzdem laufen
                raise
        self.melde({"raum": rid, "id": f"rueckruf-{nr}", "art": "rueckruf", "nummer": l["nummer"], "material": l["material"], "lieferant": l["lieferant"], "teams": l["teams"]})
        return {"rueckruf": l["nummer"], "material": l["material"], "lieferant": l["lieferant"], "teams_mit_diesem_material": l["teams"], "frist_sekunden": 120}

    def rechne_ab(self, rid, nr):
        """Die Frist ist um. Die Halle ruft alle zehn Sekunden, bis sie das Ergebnis hat; gerechnet wird einmal."""
        try:
            with self.schloss:
                r = self.akte.rueckruf(nr) if isinstance(nr, int) else None
                if not r or r["raum"] != rid:
                    return
                teams = r["ergebnis"]
                if teams is None:
                    je = rechne(self.akte.offene(rid, 0, r["spiel"]), r["los"])
                    leer = dict.fromkeys(("betroffen", "gesperrt", "umsonst", "verpasst", "euro"), 0)
                    teams = [{"team": t, **je.get(t, leer)} for t in range(1, max([self.raeume.raum(rid)["teams"], *je]) + 1)]
                    self.akte.abgerechnet(r, teams)
                    self.weck()
            self.halle(rid).befehl("leitung", 0, "rueckruf_abrechnen", {"nr": nr, "teams": teams})
        except Refused as e:
            print(f"Rückruf nicht abgerechnet: {e}", file=sys.stderr, flush=True)
