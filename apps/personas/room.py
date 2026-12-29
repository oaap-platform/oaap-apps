"""Die Persona im Raum (RFC-0167 D9): was eine Raumansicht daneben braucht, damit die Figur dort spricht.

    /c/<code>/raum          Fragen, bestätigte Antworten, Gesichter, Interview, Vorgaben (JSON)
    /c/<code>/figur/<name>  eine Zeichnung
    /c/<code>/ton/<id>      ein vorab gesprochener Text

Lesen darf, wer den Code auch als Besucher öffnen darf, und im Browser nur eine App desselben Mandanten.
Ein Ton gehört zu seinem Wortlaut: Wird die Antwort geändert, passt er nicht mehr und wird nicht mehr genannt.
"""
import base64
import hashlib
import json
import re
from urllib.parse import quote

import answer as ans
from store import EMOTION, Problem

MAX_PACK, MAX_SOUND, MAX_SOUNDS, MAX_QUESTIONS = 24 << 20, 2 << 20, 400, 60
WHO = ("persona", "fragt")
TEXTS, BUBBLES = ("klein", "mittel", "groß"), ("vorn", "oben")
PROBE = "So klinge ich."
FIXED = (ans.UNKNOWN, ans.AWAY)        # hört nur, wer frei fragen darf
START = {"height": 165, "text": "mittel", "bubble": "vorn", "turns": True, "aloud": True, "hello": "", "helloMood": "happy",
         "on": False, "mic": False, "intro": "", "end": "", "pause": 1.2, "order": [], "moods": {}, "voices": {}}


def beside(names, origin):
    """Eine andere App dieses Mandanten: <app>.<mandant>.<knoten>. Die Plattform nennt der App ihre Namen, den automatischen zuletzt."""
    own = [n.strip().rstrip("/").lower() for n in names.split(",") if n.strip().startswith(("https://", "http://"))]
    scheme, _, host = own[-1].partition("://") if own else ("", "", "")
    rest = host.partition(".")[2]
    return "." in rest and bool(re.fullmatch(re.escape(scheme) + r"://[a-z0-9-]+\." + re.escape(rest), origin.strip().lower()))


def plain(text):
    return " ".join(str(text or "").split())


def key(who, text):
    return hashlib.sha256(f"{who}\0{plain(text)}".encode()).hexdigest()[:32]


def stored(store, p):
    r = store.one("SELECT doc FROM room WHERE persona=?", p["id"])
    return {**START, **(json.loads(r["doc"]) if r else {})}


def greeting(p):
    return plain(f"Hallo, ich bin {p['name']}. {ans.as_text(p['payload'].get('quote'))}")


def settings(store, p):
    d = stored(store, p)
    return {**d, "hello": d["hello"] or greeting(p)}


def confirmed(store, pid):
    return store.rows("SELECT id, question, answer FROM entries WHERE persona=? AND status='confirmed' ORDER BY rowid LIMIT ?",
                      pid, MAX_QUESTIONS)


def spoken(store, p, d=None):
    """Was gesprochen wird: [(wer, Text)], jeder Wortlaut einmal."""
    d, rows = d or settings(store, p), confirmed(store, p["id"])
    out = [("persona", d["hello"]), ("persona", PROBE)] + [("persona", r["answer"]) for r in rows] + [("persona", t) for t in FIXED if d["mic"]]
    if d["on"]:
        by = {r["id"]: r for r in rows}
        out += [("fragt", t) for t in (d["intro"], *(by[i]["question"] for i in d["order"] if i in by), d["end"])]
    return list(dict.fromkeys((w, plain(t)) for w, t in out if plain(t)))


def tone(store, p, text):
    """Die Kennung des Tons zu genau diesem Wortlaut, sonst leer."""
    k = key("persona", text)
    return k if store.one("SELECT 1 FROM sounds WHERE persona=? AND id=?", p["id"], k) else ""


def missing(store, p):
    have = {r["id"] for r in store.rows("SELECT id FROM sounds WHERE persona=?", p["id"])}
    return [(w, t) for w, t in spoken(store, p) if key(w, t) not in have]


def shown(store, p, hears=False):
    """Alles für die Raumansicht. Adressen nur als Kennung, sie gelten unter /c/<code>/. `hears`: Es gibt eine Spracherkennung."""
    d, rows = settings(store, p), confirmed(store, p["id"])
    have = {r["id"] for r in store.rows("SELECT id FROM sounds WHERE persona=?", p["id"])}
    faces = {r["emotion"]: r["rev"] for r in store.rows("SELECT emotion, rev FROM figures WHERE persona=?", p["id"])}
    first = store.best_figure(p["id"], "neutral")
    face = lambda m: m if m in faces else first[0] if first else ""      # noqa: E731

    def say(who, text, mood=""):
        k = key(who, text)
        return {"text": plain(text) if who == "fragt" else str(text), "tone": k if k in have else "", **({"mood": face(mood)} if who == "persona" else {})}
    qs = [{"id": r["id"], "ask": say("fragt", r["question"]), "say": say("persona", r["answer"], d["moods"].get(r["id"], "neutral"))}
          for r in rows]
    ids = {r["id"] for r in rows}
    order = [i for i in d["order"] if i in ids]
    hello = say("persona", d["hello"], d["helloMood"])
    mic = bool(hears and d["mic"])
    used = {q["say"]["mood"] for q in qs} | {hello["mood"], face("neutral")} | ({face("confused")} if mic else set())
    return {"name": p["name"], "hello": hello, "probe": say("persona", PROBE, "neutral"), "questions": qs,
            "faces": {m: f"figur/{quote(m)}?v={faces[m]}" for m in sorted(used - {""})}, "face": face("neutral"), "mic": mic, "lost": face("confused"), "fixed": [k for k in (tone(store, p, t) for t in FIXED) if k] if mic else [],
            "voice": d["voices"].get("persona", "") if have else "",
            "interview": {"order": order, "intro": say("fragt", d["intro"]), "end": say("fragt", d["end"]), "pause": d["pause"]}
            if d["on"] and order else None,
            "defaults": {k: d[k] for k in ("height", "text", "bubble", "turns", "aloud")}}


def number(text, low, high, what):
    try:
        x = float(str(text).replace(",", "."))
    except ValueError:
        x = None
    if x is None or not low <= x <= high:
        raise Problem(422, f"{what}: bitte eine Zahl von {low:g} bis {high:g}.")
    return x


def save(store, p, f, me):
    """Die Maske der Gastgeber."""
    line = lambda k: plain(f.get(k, ""))[:600]       # noqa: E731
    ids, place, moods = {r["id"] for r in confirmed(store, p["id"])}, [], {}
    for i in range(MAX_QUESTIONS):
        eid = f.get(f"e{i}", "")
        if eid not in ids:
            continue
        if f.get(f"n{i}"):
            place.append((number(f[f"n{i}"], 1, 99, "Reihenfolge"), i, eid))
        if EMOTION.match(f.get(f"m{i}", "")):
            moods[eid] = f[f"m{i}"]
    hello = line("hello")
    d = {"height": int(number(f.get("height", "165"), 30, 200, "Größe")), "pause": number(f.get("pause", "1,2"), 0, 10, "Pause"),
         "text": f.get("text") if f.get("text") in TEXTS else "mittel", "bubble": f.get("bubble") if f.get("bubble") in BUBBLES else "vorn",
         "turns": f.get("turns") == "1", "aloud": f.get("aloud") == "1", "on": f.get("on") == "1", "mic": f.get("mic") == "1", "hello": "" if hello == greeting(p) else hello,      # die Vorgabe folgt Name und Zitat
         "helloMood": f.get("hellomood") if EMOTION.match(f.get("hellomood", "")) else "happy",
         "intro": line("intro"), "end": line("end"), "order": [e for _, _, e in sorted(place)], "moods": moods, "voices": stored(store, p)["voices"]}
    if d["on"] and not d["order"]:
        raise Problem(422, "Für ein Interview braucht mindestens eine Frage eine Nummer.")
    write(store, p["id"], d)
    store.log(me, f"Raum eingestellt: {p['name']}")


def write(store, pid, d):
    with store.tx():
        store.db.execute("INSERT INTO room VALUES(?,?) ON CONFLICT(persona) DO UPDATE SET doc=excluded.doc",
                         (pid, json.dumps(d, ensure_ascii=False)))


def add_sounds(store, p, data, me):
    """Eine Datei {"persona": {"name", "texte": {Wortlaut: {"s", "mp3"}}}, "fragt": {…}}. Gleicher Wortlaut wird ersetzt."""
    try:
        doc = json.loads(data)
        packs = [(w, str(doc[w].get("name") or "")[:60], dict(doc[w]["texte"])) for w in WHO if w in doc]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        packs = []
    if not packs:
        raise Problem(422, "Das ist keine Datei mit gesprochenen Texten.")
    rows = []
    for who, name, texts in packs:
        for text, x in texts.items():
            try:
                raw = base64.b64decode(x["mp3"], validate=True)
                seconds = float(x.get("s") or 0)
            except (ValueError, KeyError, TypeError, AttributeError):
                raw, seconds = b"", 0
            if not (raw[:3] == b"ID3" or raw[:1] == b"\xff" and len(raw) > 1 and raw[1] & 0xE0 == 0xE0) or len(raw) > MAX_SOUND or len(text) > 4000:
                raise Problem(422, f"Kein brauchbarer Ton (MP3 bis 2 MB) bei: {plain(text)[:60]}")
            rows.append((p["id"], key(who, text), who, plain(text), seconds, raw))
    with store.tx():
        store.db.executemany("INSERT OR REPLACE INTO sounds VALUES(?,?,?,?,?,?)", rows)
        if store.one("SELECT COUNT(*) n FROM sounds WHERE persona=?", p["id"])["n"] > MAX_SOUNDS:
            raise Problem(422, f"Mehr als {MAX_SOUNDS} gesprochene Texte je Persona gehen nicht. Bitte zuerst alle entfernen.")
        d = stored(store, p)
        write(store, p["id"], {**d, "voices": {**d["voices"], **{w: n for w, n, _ in packs}}})
        store.log(me, f"{len(rows)} gesprochene Texte geladen: {p['name']}")
    return len(rows)


def drop_sounds(store, p, me):
    with store.tx():
        store.db.execute("DELETE FROM sounds WHERE persona=?", (p["id"],))
        store.log(me, f"Gesprochene Texte entfernt: {p['name']}")
