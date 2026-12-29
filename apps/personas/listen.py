"""Gesprochene Fragen (RFC-0167 D13): die Aufnahme zur App Spracherkennung desselben Mandanten bringen und Text zurückholen.

Die Aufnahme bleibt im Speicher, bis die Antwort da ist. Gefragt wird damit noch nichts: Der Besucher sieht erst den Text.
"""
import difflib
import json
import urllib.error
import urllib.request

from store import Problem, norm

MAX_AUDIO = 1 << 20         # 15 Sekunden Opus sind rund 60 KB
NEAR = 0.72                 # ab hier „Meinst du …“; „Das ist der Rollwagen“ liegt bei 0,95


class Ear:
    def __init__(self, url, timeout=40):
        self.url, self.timeout = (url or "").rstrip("/"), timeout

    def hear(self, data):
        """→ Text, leer ohne Sprache"""
        if not self.url:
            raise Problem(503, "Die Spracherkennung ist nicht eingerichtet.")
        req = urllib.request.Request(self.url + "/erkennen?sprache=de", data, {"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                text = json.loads(r.read(1 << 20))["text"]
            if isinstance(text, str):
                return " ".join(text.split())[:500]
            raise ValueError
        except urllib.error.HTTPError as e:
            try:
                said = str(json.loads(e.read(4096))["error"])[:200] if e.code in (422, 503) else ""
            except (ValueError, KeyError, TypeError):
                said = ""
            print(f"Spracherkennung antwortet {e.code}", flush=True)
            raise Problem(422 if e.code == 422 else 503, said or "Die Spracherkennung geht gerade nicht.") from None
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"Spracherkennung nicht nutzbar: {type(e).__name__}", flush=True)
            raise Problem(503, "Die Spracherkennung geht gerade nicht.") from None


def near(rows, text):
    """Bis zu zwei bestätigte Fragen, die fast so klingen: [Eintrag-ID]. Die Erkennung verhört sich um einzelne Buchstaben."""
    n, out = norm(text), []
    for r in rows:
        if n and r["status"] == "confirmed" and not r["parent"]:
            best = max(difflib.SequenceMatcher(None, n, x, autojunk=False).ratio() for x in (r["norm"], *(norm(a) for a in json.loads(r["aliases"]))))
            if best >= NEAR:
                out.append((-best, r["id"]))
    out.sort()
    return [i for _, i in out[:1 if out and out[0][0] == -1 else 2]]        # genau diese Frage: keine zweite anbieten
