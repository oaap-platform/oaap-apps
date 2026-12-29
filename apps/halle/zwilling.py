"""Chargen im digitalen Zwilling des Mandanten (RFC-0168 §7). Die Halle führt, der Zwilling empfängt.

Mit der Charge legt die Akte in derselben Buchung einen Eintrag in ihren Ausgang; hier wird er zugestellt. So geht nichts verloren, wenn der
Zwilling gerade fehlt, der Raum gelöscht wird oder die App neu startet. Der Schlüssel eines Objekts ist die zufällige Kennung aus der Akte,
nicht die Nummer: Zweimal geliefert bleibt es ein Objekt, und zwei Hallen im selben Mandanten kommen sich nicht in die Quere.
"""
import http.client
import json
import sys
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone

import chargen

JE_SENDUNG = 400        # Schreibbefehle; der Zwilling nimmt 500 in einem Stück


def tag(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="seconds")


def satz(schluessel, typ, titel, gruppen):
    return {"op": "upsert", "key": schluessel, "type": typ, "title": titel, "groups": gruppen}


def befehle(c, teile):
    """Eine Charge mit ihrem Artikel und ihren Materialchargen, das Verwiesene zuerst. Keine Personen, Teams nur als Nummer.
    Was ein Kunde sehen dürfte und was nur der Betrieb, steht in zwei Gruppen; so lässt sich später nur die erste freigeben."""
    v, leer = chargen.verbrauch(c), lambda d: {k: w for k, w in d.items() if w is not None}
    l = [satz("artikel:" + c["teil"], "HallPart", c["teil"], {"halle.part": {"attributes": {
        "hallPartName": c["teil"], "hallBillOfMaterial": f"1 Rohling, {str(chargen.LITER).replace('.', ',')} l Kühlschmierstoff je Stück", "hallEnergyPerPiece": round(c["kwh"] / c["menge"], 2), "hallInvented": True}}})]
    for x in teile:
        l.append(satz("material:" + x["code"], "HallMaterialLot", f"{x['nummer']} {x['material']}", {"halle.lot": {"attributes": {
            "hallLotNumber": x["nummer"], "hallMaterial": x["material"], "hallSupplier": x["lieferant"], "hallDeliveredFor": x["menge"], "hallArrivedAt": tag(x["da"]), "hallInvented": True}}}))
    r, e = c.get("ruesten"), c.get("euro") or {}
    l.append(satz("charge:" + c["code"], "HallBatch", c["nummer"], {
        "halle.batch": {"attributes": leer({"hallBatchNumber": c["nummer"], "hallQuantity": c["menge"], "hallMadeAt": tag(c["zeit"]), "hallEnergy": v["kwh"], "hallSolarShare": None if v["solar"] is None else round(v["solar"] * 100),
                                            "hallLubricant": v["schmierstoff_l"], "hallCarbon": v["co2"], "hallInvented": True}),
                        "relations": [{"key": "hallIsOf", "target_key": "artikel:" + c["teil"]}, *({"key": "hallMadeFrom", "target_key": "material:" + x["code"], "annotations": {"hallPieces": x["davon"]}} for x in teile)]},
        "halle.production": {"attributes": leer({"hallRoom": c["raum"], "hallOrder": c["auftrag"], "hallReport": c["lfd"], "hallPlanned": c["soll"], "hallRush": c["eilig"], "hallTeam": c["team"], "hallStartedAt": tag(c["von"]), "hallEndedAt": tag(c["bis"]),
                                                 "hallSetupSeconds": round((r["bis"] - r["von"]) / 1000) if r and r["bis"] else None, "hallFaults": c["stoerungen"], "hallWaitSeconds": c["wartezeit"], "hallByRule": c["regel"],
                                                 "hallCostMaking": e.get("fertigen"), "hallCostEnergy": e.get("strom")})}}))
    return l


class Bote:
    """Leert den Ausgang der Akte, der Reihe nach. Fehlt der Zwilling, wartet er immer länger, höchstens eine Minute."""

    def __init__(self, akte, url, schluessel, sende=None):
        self.akte, self.url, self.schluessel, self.sende = akte, url.rstrip("/"), schluessel, sende or self._http
        self.an = bool(url and schluessel)
        self.weck, self.einzeln = threading.Event(), 0
        if self.an:
            threading.Thread(target=self._laufe, daemon=True).start()

    def _http(self, kennung, l):
        """→ ('ja', Ergebnisse), ('nein', Grund) endgültig oder ('spaeter', Grund)"""
        q = urllib.request.Request(self.url + "/v1/batch", json.dumps({"id": kennung, "operations": l}).encode(), {"Authorization": "Bearer " + self.schluessel, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(q, timeout=30) as a:
                return "ja", json.loads(a.read(4 << 20))["results"]
        except urllib.error.HTTPError as x:
            # Nur was am Inhalt liegt, wird nie besser. 401, 403, 404: Schlüssel, Recht oder Typ fehlen noch.
            return "nein" if x.code in (400, 409, 413, 422) else "spaeter", f"HTTP {x.code} {x.read(300).decode('utf-8', 'replace')}"
        except (OSError, http.client.HTTPException, ValueError, KeyError) as x:
            return "spaeter", type(x).__name__

    def runde(self):
        """Eine Sendung. → True, wenn gleich die nächste folgen darf"""
        offen = self.akte.ausgang(1 if self.einzeln else 100)
        if not offen:
            return None
        l, da, dabei = [], set(), []
        for z in offen:
            neu = [b for b in json.loads(z["inhalt"]) if b["op"] == "status" or b["key"] not in da]    # dasselbe Material steckt in vielen Chargen
            if dabei and len(l) + len(neu) > JE_SENDUNG:
                break
            dabei.append(z)
            l += neu
            da |= {b["key"] for b in neu}
        wie, was = self.sende(f"halle-{dabei[0]['code']}-{dabei[-1]['code']}", l)
        if wie == "ja":
            orte = {b["key"]: str(r["id"]) for b, r in zip(l, was) if b["op"] != "status"}
            self.akte.zugestellt([(z["id"], z["code"], orte.get("charge:" + z["code"])) for z in dabei])
            self.einzeln = max(0, self.einzeln - 1)
            return True
        print(f"Zwilling: {len(dabei)} Chargen, {wie}: {was}", file=sys.stderr, flush=True)
        if wie == "spaeter" and was.startswith("HTTP 404") and any(z["code"].endswith("-s") for z in dabei):
            wie = "nein"        # ein Status für ein Objekt, das dort jemand gelöscht hat, darf den Rest nicht aufhalten
        if wie == "nein":
            if len(dabei) == 1:
                self.akte.zugestellt([(dabei[0]["id"], dabei[0]["code"], None if dabei[0]["code"].endswith("-s") else "abgelehnt")])
            else:
                self.einzeln = len(dabei)       # eine schlechte darf die guten nicht aufhalten
            return True
        return False

    def _laufe(self):
        pause = 1
        while True:
            self.weck.clear()
            try:
                weiter = self.runde()
            except Exception as x:      # der Faden darf nie enden
                print(f"Zwilling: {type(x).__name__}", file=sys.stderr, flush=True)
                weiter = False
            if weiter:
                pause = 1
            elif weiter is None:
                self.weck.wait(60)
            else:
                threading.Event().wait(pause)
                pause = min(60, pause * 2)
