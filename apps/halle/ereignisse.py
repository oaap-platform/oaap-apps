"""Was die Halle nach außen meldet (RFC-0166 §8, Chargen RFC-0168 §8): fünf Ereignisse auf dem Ereignisdienst des Mandanten (oaap.events.bus).

Der Schiedsrichter meldet über MQTT, hier wird daraus ein Ereignis: nur Zahlen, keine Personen, kein Freitext. Empfangen
kann es nur, wem der Mandant es freigibt. Ohne Ereignisdienst auf dem Knoten fehlt der Schlüssel, dann geschieht nichts.
Der Ausgang liegt im Speicher: Startet die App neu, bevor etwas gesendet ist, fehlt dieses Ereignis.
"""
import collections
import http.client
import json
import sys
import threading
import urllib.error
import urllib.request

ZAHLEN = {"team": "team", "auftrag": "order", "menge": "quantity", "umsatz": "revenue_euro", "kosten": "cost_euro"}
JE_TEAM = {"team": "team", "auftraege": "orders", "stueck": "pieces", "gewinn": "profit_euro"}
ARTEN = {"gewaehlt": "app.halle.order.chosen.v1", "erledigt": "app.halle.order.finished.v1", "runde_zu_ende": "app.halle.round.ended.v1", "charge": "app.halle.batch.recorded.v1", "rueckruf": "app.halle.recall.started.v1"}


def _zahlen(wert, namen):
    return {en: wert[de] for de, en in namen.items() if type(wert.get(de)) is int}


def ereignis(raum, wert):
    """→ das Ereignis oder None. Nur Bekanntes geht hinaus, was der Flow auch schickt."""
    art = ARTEN.get(wert.get("art"))
    if not art:
        return None
    if wert["art"] == "rueckruf":
        return {"type": art, "subject": f"{raum}/{wert['nummer']}", "data": {"room": raum, "lot": wert["nummer"], "material": wert["material"], "supplier": wert["lieferant"], "teams": wert["teams"]}}
    daten = {"room": raum, **_zahlen(wert, ZAHLEN)}
    if wert["art"] == "runde_zu_ende":
        daten = {"room": raum, "teams": [{**_zahlen(t, JE_TEAM), **({"computer": True} if t.get("computer") is True else {})} for t in wert.get("teams") or [] if isinstance(t, dict)][:6]}
    elif "order" not in daten:
        return None
    if wert["art"] == "charge":
        daten["batch"] = wert["nummer"]
        return {"type": art, "subject": f"{raum}/{wert['nummer']}", "data": daten}
    return {"type": art, "subject": f"{raum}/{daten['order']}" if "order" in daten else raum, "data": daten}


class Ausgang:
    """Schickt der Reihe nach. Ist der Dienst nicht da, wartet er immer länger, höchstens eine Minute."""

    def __init__(self, url, schluessel, sende=None):
        self.url, self.schluessel, self.sende = url.rstrip("/"), schluessel, sende or self._http
        self.an = bool(url and schluessel)
        self.offen, self.gesehen = collections.deque(), collections.deque(maxlen=500)
        self.neu = threading.Condition()
        if self.an:
            threading.Thread(target=self._laufe, daemon=True).start()

    def nimm(self, wert):
        """Eine Meldung des Schiedsrichters. MQTT darf sie zweimal bringen, hinaus geht sie einmal."""
        if not self.an or not isinstance(wert.get("id"), str):
            return
        e, k = ereignis(wert["raum"], wert), (wert["raum"], wert["id"][:80])
        with self.neu:
            if e is None or k in self.gesehen:
                return
            self.gesehen.append(k)
            if len(self.offen) >= 200:
                print(f"Ereignis verworfen, der Ausgang ist voll: {self.offen.popleft()['type']}", file=sys.stderr, flush=True)
            self.offen.append(e)
            self.neu.notify()

    def _http(self, e):
        """→ 'ja', 'nein' (endgültig) oder 'spaeter'"""
        r = urllib.request.Request(self.url + "/", json.dumps(e).encode(), {"Authorization": "Bearer " + self.schluessel, "Content-Type": "application/cloudevents+json"})
        try:
            with urllib.request.urlopen(r, timeout=15) as a:
                return "ja" if a.status == 202 else "spaeter"
        except urllib.error.HTTPError as x:
            endgueltig = 400 <= x.code < 500 and x.code not in (409, 429)     # 409: der Speicher des Mandanten fehlt noch
            print(f"Ereignis {e['type']}: HTTP {x.code}", file=sys.stderr, flush=True)
            return "nein" if endgueltig else "spaeter"
        except (OSError, http.client.HTTPException, ValueError) as x:
            print(f"Ereignis {e['type']}: {type(x).__name__}", file=sys.stderr, flush=True)
            return "spaeter"

    def _laufe(self):
        pause = 1
        while True:
            with self.neu:
                self.neu.wait_for(lambda: self.offen)
                e = self.offen[0]
            try:
                wie = self.sende(e)
            except Exception as x:      # der Faden darf nie enden
                print(f"Ereignis {e['type']}: {type(x).__name__}", file=sys.stderr, flush=True)
                wie = "nein"
            with self.neu:
                if wie != "spaeter":
                    if self.offen and self.offen[0] is e:
                        self.offen.popleft()
                    pause = 1
                    continue
            threading.Event().wait(pause)
            pause = min(60, pause * 2)
