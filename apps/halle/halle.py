"""Verbindung zur Halle: hält den letzten Stand aus MQTT, schickt Befehle, wartet auf die Antwort.

Der Schiedsrichter sitzt in Node-RED. Hier wird nie Erfolg angenommen: keine Antwort heißt „ungewiss“.
Befehle gehen mit QoS 0: nach einem Abbruch darf keiner verspätet noch einmal ankommen.
"""
import json
import sys
import threading
import time
import uuid

import paho.mqtt.client as mqtt

from mcpdoor import Refused

ANTWORT_S = 3
ALT_S = 15      # die Halle meldet sich alle 5 s
WEG = "Die Halle ist gerade nicht erreichbar. Es wurde nichts ausgeführt. Bitte der Leitung Bescheid geben."


class Halle:
    """Die Verbindung zum Broker für alle Räume."""

    def __init__(self, host, port, user="", password="", thema="halle", raeume=lambda: [], bei_logbuch=None, bei_meldung=None, bei_charge=None, bei_rueckruf=None):
        self.thema, self.raeume, self.bei_logbuch, self.bei_meldung, self.bei_charge, self.bei_rueckruf = thema + "/", raeume, bei_logbuch, bei_meldung, bei_charge, bei_rueckruf
        self.neu = threading.Condition()
        self.stand, self.antworten, self.wartet, self.fehler = {}, {}, set(), "noch keine Verbindung"
        self.verbunden = False
        c = self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if user:
            c.username_pw_set(user, password)
        c.reconnect_delay_set(1, 10)
        c.on_connect, c.on_disconnect, c.on_message = self._an, self._ab, self._nachricht
        c.connect_async(host, port, 30)
        c.loop_start()

    def _an(self, c, _u, _f, grund, _p):
        self.verbunden = not grund.is_failure
        self.fehler = "" if self.verbunden else f"Anmeldung abgelehnt ({grund})"
        if self.verbunden:
            c.subscribe([(self.thema + "+/" + t, 1) for t in ("zustand/#", "ergebnis/+", "ereignis/logbuch", "ereignis/meldung", "ereignis/charge", "ereignis/rueckruf")])
            self.melde_raeume()

    def melde_raeume(self):
        """Die Liste ist gehalten: Node-RED bekommt sie auch nach seinem Neustart."""
        if self.verbunden:
            self.c.publish(self.thema + "raeume", json.dumps(self.raeume()), qos=1, retain=True)

    def _ab(self, _c, _u, _f, grund, _p):
        self.verbunden, self.fehler = False, self.fehler or f"getrennt ({grund})"

    def lebt(self):
        """Läuft der Faden, der die Nachrichten liest? Ist er tot, bleibt verbunden stehen und nur ein Neustart hilft."""
        f = getattr(self.c, "_thread", None)
        return f is not None and f.is_alive()

    def _nachricht(self, c, u, m):
        """Was hier herausfällt, beendet den Faden von paho und trennt alle Räume: Eine schlechte Nachricht wird gemeldet und übergangen."""
        try:
            self._nimm(m)
        except Exception as e:
            print(f"Nachricht aus der Halle übergangen: {type(e).__name__}", file=sys.stderr, flush=True)

    def _nimm(self, m):
        try:
            raum, art, rest = m.topic[len(self.thema):].split("/", 2)
            wert = json.loads(m.payload) if m.payload else None
            if b"\\ud" in m.payload.lower():     # halbe Zeichen lassen sich weder speichern noch ausliefern
                wert = json.loads(json.dumps(wert, ensure_ascii=False).encode("utf-8", "replace"))
        except ValueError:
            return
        with self.neu:
            if art == "zustand":
                self.stand[raum, rest] = wert
            elif art == "ergebnis" and isinstance(wert, dict) and (raum, wert.get("id")) in self.wartet:
                self.antworten[raum, wert["id"]] = wert     # ein Thema je Team, die Nummer steht in der Antwort
            self.neu.notify_all()
        bei = {"logbuch": self.bei_logbuch, "meldung": self.bei_meldung, "charge": self.bei_charge, "rueckruf": self.bei_rueckruf}.get(rest) if art == "ereignis" else None
        if bei and isinstance(wert, dict) and not m.retain:
            bei({**wert, "raum": raum})

    def quittiere(self, raum, ids, marke=None):
        """Chargen sind in der Akte. Geht das verloren, schickt die Halle sie noch einmal."""
        self.c.publish(f"{self.thema}{raum}/befehl/quittung", json.dumps({"ids": ids, **({"marke": marke} if marke else {})}), qos=1)

    def raum(self, rid):
        return Raum(self, rid)


def reicht(m):
    """Gerüstet, und Material und Platz genügen für den ganzen nächsten Vorgang."""
    l = m.get("lager")
    return bool(l) and m["status"] == "bereit" and min(l["material"], l["platz"] - l["fertigteile"]) >= min(m["hoechst"], m["soll"] - m["ist"])


class Raum:
    """Ein Raum, wie ihn Werkzeuge und Seiten sehen."""

    def __init__(self, halle, rid):
        self.h, self.id = halle, rid

    def zustandssatz(self):
        """'' wenn der Raum lebt, sonst was fehlt."""
        if not self.h.lebt():
            return "die App liest nicht mehr mit, sie braucht einen Neustart"
        if not self.h.verbunden:
            return self.h.fehler or "getrennt"
        puls = self.h.stand.get((self.id, "halle")) or {}
        alter = time.time() - puls.get("zeit", 0) / 1000
        return "" if abs(alter) < ALT_S else "der Broker antwortet, aber die Halle in Node-RED meldet sich nicht"

    def lies(self, thema):
        """Letzter Stand eines Themas; lieber keine Antwort als eine alte."""
        with self.h.neu:
            wert = self.h.stand.get((self.id, thema))
        if self.zustandssatz() or wert is None:
            raise Refused("Die Halle ist gerade nicht erreichbar, der Stand ist unbekannt. Bitte der Leitung Bescheid geben.")
        return wert

    def maschine(self, nr):
        return self.lies(f"maschine/{nr}")

    def nachgefragt(self, team):
        """Zählt einen lesenden Aufruf für die Anzeige (RFC-0166 D7). Geht eine Zahl verloren, fehlt sie nur dort."""
        if self.h.verbunden:
            self.h.c.publish(f"{self.h.thema}{self.id}/befehl/nachfrage", json.dumps({"team": team}), qos=0)

    def warte(self, nr, sekunden, status):
        """Bis Maschine nr keinen dieser Zustände mehr hat. Ruht sie schon und ist ein Fahrzeug bestellt, bis es da war
        oder die Lager für den nächsten Vorgang reichen.
        Steht sie, weil niemand das Fehlende bestellt hat, sofort zurück: dann muss jemand handeln.
        Ergebnis: (Maschine, ob es sich lohnt, gleich weiter zu warten)."""
        ende, m = time.monotonic() + sekunden, self.maschine(nr)
        ruht = m["status"] in ("frei", "bereit") and not m.get("weiter")
        def weiter():
            if (self.lies("halle").get("uhr") or {}).get("aus"):      # Runde zu Ende, die Maschine bleibt stehen
                return False
            if m.get("weiter"):        # die Regel „Weitermachen“ startet gleich selbst
                return True
            if ruht:
                return m["status"] in ("frei", "bereit") and bool(m.get("bestellt")) and not reicht(m)
            if m["status"] not in status:
                return False
            fehlt, l = {"material": "bringen", "platz": "abholen"}.get(m.get("wartet")), m.get("lager") or {}
            if l and (l["material"] > 0 if fehlt == "bringen" else l["fertigteile"] < l["platz"]):
                return True            # gerade geliefert: Die Maschine läuft beim nächsten Takt von selbst weiter
            return not (fehlt and fehlt not in m["bestellt"] and self.lies("fahrzeuge")["grad"] > 1)
        while weiter() and (rest := ende - time.monotonic()) > 0:
            with self.h.neu:
                self.h.neu.wait(min(rest, 1))
            m = self.maschine(nr)
        return m, weiter()

    def befehl(self, thema, team, aktion, werte):
        if self.zustandssatz():
            raise Refused(WEG)
        h, nr = self.h, uuid.uuid4().hex
        k = self.id, nr
        with h.neu:
            h.wartet.add(k)
        try:
            info = h.c.publish(f"{h.thema}{self.id}/befehl/{thema}", json.dumps(
                {"id": nr, "zeit": int(time.time() * 1000), "team": team, "aktion": aktion, "werte": werte}), qos=0)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise Refused(WEG)
            with h.neu:
                h.neu.wait_for(lambda: k in h.antworten, ANTWORT_S)
                erg = h.antworten.pop(k, None)
        finally:
            with h.neu:
                h.wartet.discard(k)
                h.antworten.pop(k, None)
        if erg is None:
            raise Refused("Die Halle hat nicht geantwortet. Ungewiss, ob der Befehl gewirkt hat: erst den Stand lesen, dann entscheiden.")
        if not erg.get("ok"):
            raise Refused(str(erg.get("text") or "abgelehnt"))
        return {"ergebnis": erg.get("text"), **(erg.get("werte") or {})}
