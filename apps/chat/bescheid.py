"""Bescheid geben, wenn niemand hinsieht (0.55.0, RFC-0166 §6).

Die Person bittet im Gespräch darum, das Modell ruft das Werkzeug des Chats, und der Chat merkt sich die
Nummer. Kommt das Ereignis des Mandanten, bekommt das Gespräch eine Markierung und einen festen Satz.
Mehr nicht: Ob die Person die Einzelheiten noch sehen darf, weiß der Chat nicht. Kein Modell läuft.

Der Satz steht in `conv["notices"]`, nicht im Verlauf: So geht er nie ans Modell und stört keinen
offenen Werkzeugaufruf. Der Merkzettel aller Personen liegt in einer Datei; ohne Netz ist hier nur
`Post.feed`.
"""
import calendar
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

NAME = "bescheid_geben"
TYPES = {"app.vorgaenge.case.progressed.v1": "{} hat einen neuen Stand."}
NUMBER = re.compile(r"(?<![\w-])V-\d{4}-\d{4,}(?![\w-])")
DAYS = 30
PER_CONV, PER_PERSON = 10, 50
SEEN = 300                  # so viele Ereignis-Kennungen gegen doppelte Zustellung
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": "Gibt der Person in diesem Gespräch einmal Bescheid, sobald ein Vorgang einen neuen Stand hat, auch wenn sie die Seite "
                   "geschlossen hat. Nur aufrufen, wenn sie darum bittet. Es wartet nicht und liest nichts.",
    "parameters": {"type": "object", "properties": {"vorgang": {"type": "string", "description": "Nummer des Vorgangs, z. B. V-2026-0051"}},
                   "required": ["vorgang"], "additionalProperties": False}}}


def tool(still):
    """Das Werkzeug mit dem, was gerade aussteht: Der Bescheid selbst geht nie ans Modell, also hielte es einen
    alten Vermerk für offen und riefe beim zweiten Mal nicht mehr auf (gemessen am 29.12.2026)."""
    f = TOOL["function"]
    return {"type": "function", "function": dict(f, description=f["description"] + " Jeder Vermerk gilt nur einmal. Gerade vermerkt: "
                                                 + (", ".join(still) or "nichts") + ". Alles andere aus dem Verlauf ist erledigt; bittet die Person noch einmal, ruf es noch einmal auf.")}


UNKNOWN = ("Nicht vermerkt: {} kam in diesem Gespräch noch aus keinem Werkzeug. Lies den Vorgang zuerst als die Person, "
           "dann noch einmal.")


def _numbers(msgs, roles):
    return {n for m in msgs if m.get("role") in roles and isinstance(m.get("content"), str) for n in NUMBER.findall(m["content"])}


def offered(conv, listed):
    """Bietet der Chat sein Werkzeug hier an? Erst, wenn es um einen Vorgang geht, und nie anstelle eines
    gleichnamigen Werkzeugs der Sicht."""
    return bool(listed) and not any(isinstance(t, dict) and t.get("name") == NAME for t in listed) \
        and bool(_numbers(conv["messages"], ("user", "assistant", "tool")))


def readable(conv, number):
    """Nur, was ein Werkzeug der Person hier schon gezeigt hat: Sonst verriete ein Bescheid, dass es einen
    fremden Vorgang gibt und wann er sich bewegt. Eigene Meldungen aus dem Gespräch zählen auch."""
    return number in _numbers([m for m in conv["messages"] if m.get("name") != NAME and m.get("confirmed") is not False
                               and not str(m.get("content")).startswith("Fehler")], ("tool",)) \
        or any(c.get("number") == number for c in conv.get("cases") or [])


def _stamp(text):
    try:
        return calendar.timegm(time.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0


class Post:
    """Merkzettel und Zustellung. `deliver(person, conv, satz)` sagt True (steht drin), None (Gespräch
    gibt es nicht mehr) oder False (gerade belegt, später noch einmal)."""

    def __init__(self, path, url, key, secret, deliver):
        self.path, self.url, self.key, self.secret, self.deliver = path, url, key, secret, deliver
        self.on = bool(url and key)
        self.lock, self.wake = threading.Lock(), threading.Event()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                doc = json.load(f)
        except (FileNotFoundError, ValueError):
            doc = {}
        doc = {"cursor": "", "came": "", "seen": [], "watch": [], **(doc if isinstance(doc, dict) else {})}
        old = time.time() - DAYS * 86400
        doc["watch"] = [w for w in doc["watch"] if w["at"] > old or w.get("due")]
        return doc

    def _save(self, doc):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def ask(self, person, conv, args):
        """Der Aufruf des Modells -> Antwort an das Modell."""
        n = str(args.get("vorgang") or "").strip().upper()
        if not NUMBER.fullmatch(n):
            return "Fehler: vorgang ist eine Nummer wie V-2026-0051."
        if not readable(conv, n):
            return UNKNOWN.format(n)
        with self.lock:
            doc = self._load()
            mine = [w for w in doc["watch"] if w["person"] == person and not w.get("due")]
            here = [w for w in mine if w["conv"] == conv["id"]]
            if not any(w["subject"] == n for w in here):
                if len(here) >= PER_CONV or len(mine) >= PER_PERSON:
                    return (f"Nicht vermerkt: Höchstens {PER_CONV} Vorgänge je Gespräch und {PER_PERSON} je Person. "
                            "Die Person kann unter dem Gespräch einen beenden.")
                doc["watch"].append({"id": secrets.token_hex(6), "person": person, "conv": conv["id"], "subject": n, "at": int(time.time())})
                self._save(doc)
            came = doc["came"]
        return (f"Vermerkt: Beim nächsten neuen Stand von {n} bekommt dieses Gespräch eine Markierung und einen Satz, einmal und höchstens "
                f"{DAYS} Tage lang. Was sich geändert hat, steht dort nicht. Keine Mail, keine Nachricht aufs Telefon."
                + ("" if came else " In diesem Chat ist noch nie so ein Ereignis angekommen: Es klappt nur, wenn die Verwaltung es dem Chat im "
                   "Portal unter „Ereignisse“ freigegeben hat. Sag das der Person."))

    def of(self, person, cid=None):
        """Was noch aussteht, einer Person oder (person None) eines Gesprächs."""
        with self.lock:
            return [{"subject": w["subject"], "until": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(w["at"] + DAYS * 86400))}
                    for w in self._load()["watch"] if person in (None, w["person"]) and cid in (None, w["conv"]) and not w.get("due")]

    def drop(self, person, cid, subject=None):
        """Ein Vermerk (oder alle eines gelöschten Gesprächs) endet."""
        with self.lock:
            doc = self._load()
            rest = [w for w in doc["watch"] if not (w["person"] == person and w["conv"] == cid and subject in (None, w["subject"]))]
            if len(rest) != len(doc["watch"]):
                doc["watch"] = rest
                self._save(doc)

    def take(self, ev, cursor=False):
        """Ein Ereignis der Plattform, höchstens einmal. Was davor geschah, zählt nicht."""
        if not isinstance(ev, dict) or not isinstance(ev.get("id"), str):
            return
        with self.lock:
            doc = self._load()
            if ev["id"] not in doc["seen"] and ev.get("type") in TYPES:
                doc["seen"] = (doc["seen"] + [ev["id"]])[-SEEN:]
                doc["came"] = str(ev.get("time") or "")
                for w in doc["watch"]:
                    if w["subject"] == ev.get("subject") and _stamp(ev.get("time")) >= w["at"] and not w.get("due"):
                        w["due"] = TYPES[ev["type"]].format(w["subject"])
            if cursor:
                doc["cursor"] = ev["id"]
            self._save(doc)
        self.wake.set()

    def hand_out(self):
        """Fällige Sätze in ihre Gespräche; was gerade belegt ist, bleibt liegen -> Zahl der liegengebliebenen."""
        with self.lock:
            due = [w for w in self._load()["watch"] if w.get("due")]
        done = {w["id"] for w in due if self.deliver(w["person"], w["conv"], w["due"]) is not False}
        if done:
            with self.lock:
                doc = self._load()
                doc["watch"] = [w for w in doc["watch"] if w["id"] not in done]
                self._save(doc)
        return len(due) - len(done)

    def signed(self, header, body):
        try:
            parts = dict(x.split("=", 1) for x in (header or "").split(","))
            ts = int(parts["t"])
        except (ValueError, KeyError):
            return False
        if abs(time.time() - ts) > 300 or not self.secret:
            return False
        mac = hmac.new(self.secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(mac.encode(), parts.get("v1", "").encode())

    def feed(self):
        """Nachlesen, was der Push nicht brachte (der Chat war aus)."""
        with self.lock:
            since = self._load()["cursor"]
        req = urllib.request.Request(self.url.rstrip("/") + "/feed" + (f"?since={urllib.parse.quote(since)}" if since else ""),
                                     headers={"Authorization": f"Bearer {self.key}"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                page = json.loads(r.read(4_000_000) or b"{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 400 and since:            # der Zeiger ist dem Dienst zu alt: von vorn
                with self.lock:
                    doc = self._load()
                    doc["cursor"] = ""
                    self._save(doc)
            return 0
        except (OSError, ValueError):
            return 0
        events = page.get("events") if isinstance(page, dict) else None
        for ev in events or []:
            self.take(ev, cursor=True)
        return len(events or [])

    def run(self, feed_every=300, retry=5):
        """Der Faden: Er schläft, bis ein Ereignis kommt, und liest selten nach."""
        last = 0
        while True:
            left = 0
            try:
                if self.on and time.monotonic() - last > feed_every or not last:
                    while self.on and self.feed():
                        pass
                    last = time.monotonic()
                self.wake.clear()
                left = self.hand_out()
            except Exception as exc:      # noqa: BLE001 -- der Faden soll weiterlaufen
                print(f"Bescheid: {type(exc).__name__}", flush=True)
                left = 1
            self.wake.wait(retry if left else feed_every)
