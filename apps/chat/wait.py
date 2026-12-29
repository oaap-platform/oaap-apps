"""Warten ohne Modell (0.54.0, RFC-0166 §5), ohne Netz.

Ein lesendes Werkzeug sagt über das Gateway, dass es wartet: `_meta["oaap/wait"]` nennt die Felder
seiner Antwort, an denen man das Ende erkennt. Der Chat ruft es dann selbst noch einmal auf, solange
die Seite offen ist, und fragt das Modell erst mit dem Ergebnis. Im Gespräch steht nur dieses eine.
`conv["waiting"]` ist der Vermerk dazu; solange er da ist, ist der Aufruf offen.
"""
import json
import time

import loop

META = "oaap/wait"
MAX_SECONDS = 300
FREE_TURNS = 10             # so viele Modellzüge, die nur warten ließen, zählen nicht zu den Schritten
STOPPED = "Abgebrochen: Die Person hat nicht weiter gewartet."
SKIPPED = "Nicht ausgeführt: Die Person hat das Warten davor beendet."


def declared(tools):
    """{Name: {until, max, title}} der Werkzeuge, die warten. Nur lesende, die das Modell sieht."""
    out = {}
    for t in tools or []:
        w = (t.get("_meta") or {}).get(META) if isinstance(t, dict) and isinstance(t.get("_meta"), dict) else None
        if not isinstance(w, dict) or not isinstance(t.get("name"), str) or loop.effect_of(t) != "read" or not loop.visible_to_model(t):
            continue
        until, most = w.get("until"), w.get("max_seconds")
        if isinstance(until, dict) and until and type(most) is int and most > 0:
            out[t["name"]] = {"until": until, "max": min(most, MAX_SECONDS), "title": loop.tool_desc(t)["title"] or t["name"]}
    return out


def begin(conv, call, name, args, spec):
    conv["waiting"] = dict(spec, call=call, name=name, args=args, since=time.time())


def seconds(w):
    return max(0, int(time.time() - w["since"]))


def answer(raw):
    """Die Antwort als Objekt: strukturiert oder der eine Text als JSON, sonst None."""
    if not isinstance(raw, dict) or raw.get("isError"):
        return None
    doc = raw.get("structuredContent")
    if doc is None:
        texts = [c.get("text") for c in raw.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"]
        try:
            doc = json.loads(texts[0]) if len(texts) == 1 else None
        except (TypeError, ValueError):
            return None
    return doc if isinstance(doc, dict) else None


def goes_on(w, raw):
    """Noch einmal? Nur, wenn die Antwort alle Felder nennt und eines noch nicht so weit ist: Ein Fehler
    oder eine unerwartete Antwort beendet das Warten."""
    doc = answer(raw)
    if doc is None or any(k not in doc for k in w["until"]):
        return False
    return any(type(doc[k]) is not type(v) or doc[k] != v for k, v in w["until"].items())


def finish(conv, text, at, late=False, **note):
    """Das Ergebnis ins Gespräch; danach ist der Aufruf nicht mehr offen."""
    w, own = conv.pop("waiting"), conv["messages"][-1:]
    n = seconds(w)
    if late:
        text += (f"\n[Vermerk des Chats] Nach {n} Sekunden Warten noch nicht so weit. Sag der Person den Stand und frag, "
                 "ob du weiter warten sollst.")
    by = {"by": "person"} if own and own[0].get("by") == "person" else {}
    conv["messages"].append(dict({"role": "tool", "tool_call_id": w["call"], "name": w["name"], "content": text, "at": at,
                                  "waited": n}, **by, **note))
    return bool(by)


def stop(conv, at):
    """Die Person beendet das Warten: Jeder offene Aufruf bekommt ein Ergebnis, sonst nimmt kein Modell das Gespräch mehr an."""
    last = conv["waiting"].get("last")
    by_person = finish(conv, STOPPED + (" Letzter Stand: " + last if last else ""), at)
    for c in loop.pending_calls(conv["messages"]):
        conv["messages"].append({"role": "tool", "tool_call_id": c["id"], "name": c["function"]["name"], "content": SKIPPED, "at": at})
    return by_person


def shown(conv):
    w = conv.get("waiting")
    return {"call": w["call"], "title": w["title"], "seconds": seconds(w), "max": w["max"]} if w else None
