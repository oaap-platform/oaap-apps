"""0.50.0 (RFC-0165 Stufe 1, oaap.ai.assistants §2k): Werte eines Ortes neben seinem Etikett.

Die Seite nennt nur den Code und den Assistenten. Welches Werkzeug läuft und womit, sagen der
gespeicherte Assistent und die Karte. Gelesen wird als die Person, ohne Modell und ohne
Gespräch. Ohne HTTP; wer liest und was das Gateway sagt, steht in app.py.
"""
import json
import re
import threading
import time

import loop
import place

NONE = "–"
CUT = 80
REFRESH = 5


def refresh(a):
    return a["board"].get("refresh_s", REFRESH)


def arguments(a, card, tools):
    """(Argumente, "") oder (None, warum diese Tafel gerade nichts lesen darf)."""
    name = a["board"]["tool"]
    tool = next((t for t in tools if isinstance(t, dict) and t.get("name") == name), None)
    if tool is None:
        return None, f"Das Werkzeug {name} dieser Tafel gibt es in der Sicht nicht."
    if loop.effect_of(tool) != "read":
        return None, f"Das Werkzeug {name} ändert etwas. Eine Tafel darf nur lesen."
    x = place.bound(a, card, tools).get(name)
    if x is None or x["why"]:
        return None, (x or {}).get("why") or f"Das Werkzeug {name} bekommt keinen Wert vom Ort."
    need = (tool.get("inputSchema") or {}).get("required") or []
    left = [str(r) for r in need if r not in x["values"]]
    return (None, f"Das Werkzeug {name} braucht auch {', '.join(left)}.") if left else (x["values"], "")


def answer(result):
    """Die flache Antwort des Werkzeugs als dict: structuredContent, sonst JSON im ersten Text."""
    doc = result.get("structuredContent")
    if not isinstance(doc, dict):
        try:
            doc = json.loads(next(c["text"] for c in result.get("content") or [] if c.get("type") == "text"))
        except (StopIteration, KeyError, TypeError, ValueError, AttributeError):
            doc = None
    return doc if isinstance(doc, dict) else {}


def word(v):
    """Ein Wert als reiner Text: eine Zeile, höchstens 80 Zeichen, nichts Unsichtbares."""
    if isinstance(v, bool):
        v = "ja" if v else "nein"
    elif isinstance(v, float):
        v = str(v).replace(".", ",")
    elif isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v):
        v = ", ".join(map(word, v))
    elif not isinstance(v, (str, int)):
        return NONE
    return loop._plain(v, CUT) or NONE


def values(a, result):
    doc = answer(result)
    out = []
    for f in a["board"]["fields"]:
        w = word(doc.get(f["key"]))
        out.append({"label": f["label"], "value": w, "unit": f.get("unit", "") if w != NONE else ""})
    return out


def beside(names, origin):
    """Eine andere App dieses Mandanten, <app>.<mandant>.<knoten>. Die Plattform nennt der App ihre Namen, den automatischen zuletzt."""
    m = re.fullmatch(r"(https?://)[a-z0-9-]+((?:\.[a-z0-9-]+)+)(:\d+)?", names[-1].lower().rstrip("/")) if names else None
    return bool(m and m[2].count(".") > 1 and re.fullmatch(re.escape(m[1]) + "[a-z0-9-]+" + re.escape(m[2]) + r"(:\d+)?", origin or "")
                and (m[3] or not re.search(r":\d+$", origin)))


class Memory:
    """Kurz Gemerktes je Person, nur im Speicher: der Fund eines Codes, der Assistent mit seinen Werkzeugen."""

    def __init__(self, keep, most=2000):
        self.keep, self.most, self.have, self.lock = keep, most, {}, threading.Lock()

    def get(self, key):
        with self.lock:
            x = self.have.get(key)
            return x[1] if x and time.monotonic() - x[0] < self.keep else None

    def put(self, key, value):
        with self.lock:
            if len(self.have) >= self.most:
                now = time.monotonic()
                self.have = {k: v for k, v in self.have.items() if now - v[0] < self.keep}
                if len(self.have) >= self.most:
                    self.have.clear()
            self.have[key] = (time.monotonic(), value)
        return value

    def drop(self, key):
        with self.lock:
            self.have.pop(key, None)
