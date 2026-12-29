"""Die Schleife eines Gesprächs, ohne Netz (RFC-0074 D6, D7).

Ein Gespräch ist eine Liste von Nachrichten in der Form der OpenAI-Schnittstelle
(die das KI-Gateway weiterreicht): `user`, `assistant` (Text oder
`tool_calls`), `tool` (Ergebnis zu einer `tool_call_id`). Diese Datei
entscheidet nur, WAS als Nächstes geschieht; Netz und Datei macht `app.py`.

Die Reihenfolge einer Runde ist Absicht: erst die offenen Werkzeugaufrufe
(sie brauchen die Zusicherung der Person, und die ist am Anfang einer Anfrage
am frischesten), dann der Modellzug (er braucht keine Zusicherung und darf
lange dauern). Ein Werkzeugaufruf geschieht also nie mit einer Zusicherung,
die ein langsames Modell schon gealtert hat.
"""
import codes
import documents
import images
import json
import re

EFFECTS = ("read", "write", "execute")
META_EFFECT = "oaap/effect"
MAX_MODEL_TURNS = 6
MAX_RESULT_CHARS = 12_000
REFUSED = "Abgelehnt: Die Person hat diesen Aufruf nicht freigegeben. Nichts wurde geändert."


def effect_of(tool):
    """Die Wirkungsklasse, die das MCP-Gateway für ein Werkzeug der Sicht nennt.

    Nur das Gateway macht ein Werkzeug zum lesenden: Fehlt seine Angabe (ein
    älteres Gateway), gilt `write` -- also nachfragen. Der `readOnlyHint` der
    Quell-App ist ein Hinweis des Herstellers, keine Freigabe des Mandanten.
    """
    meta = tool.get("_meta") if isinstance(tool.get("_meta"), dict) else {}
    eff = meta.get(META_EFFECT)
    return eff if eff in EFFECTS else "write"


def tool_ui(tool):
    """`_meta.ui` eines Tools (MCP Apps): {resourceUri, visibility} oder None."""
    meta = tool.get("_meta") if isinstance(tool.get("_meta"), dict) else {}
    ui = meta.get("ui") if isinstance(meta.get("ui"), dict) else None
    if not ui or not str(ui.get("resourceUri") or "").startswith("ui://"):
        return None
    vis = ui.get("visibility")
    vis = [v for v in vis if v in ("model", "app")] if isinstance(vis, list) else ["model", "app"]
    return {"resourceUri": ui["resourceUri"], "visibility": vis or ["model", "app"]}


def visible_to_model(tool):
    """MCP Apps: ein Tool, dessen visibility "model" nicht enthält, sieht das Modell nicht."""
    ui = tool_ui(tool)
    return ui is None or "model" in ui["visibility"]


def tools_for_model(mcp_tools):
    """MCP-Werkzeuge -> (Werkzeuge für das Modell, {Name: Wirkungsklasse}).

    Die Wirkungsklassen gelten für ALLE Tools der Sicht (auch die nur für eine
    Ansicht); die Liste für das Modell lässt die weg, die nur die Ansicht ruft."""
    out, effects = [], {}
    for t in mcp_tools or []:
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            continue
        effects[t["name"]] = effect_of(t)
        if not visible_to_model(t):
            continue
        schema = t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {}
        schema = dict(schema) or {"type": "object", "properties": {}}
        schema.setdefault("type", "object")
        out.append({"type": "function", "function": {
            "name": t["name"], "description": (t.get("description") or "")[:1024],
            "parameters": schema}})
    return out, effects


# 0.33.0 (RFC-0154 §2.2, V27): der Satz der Bestätigungskarte -- gebaut aus dem, was das Gateway
# über das Werkzeug sagt (Titel, Feldnamen), und den Argumenten des Aufrufs. Nie Text des Modells.
SAYS_FIELDS = 5
SAYS_VALUE = 80
_HIDDEN = re.compile("[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")


def _plain(text, cut):
    """Eine Zeile ohne Steuer- und Richtungszeichen, gekürzt mit „…“."""
    text = " ".join(_HIDDEN.sub(" ", str(text)).split())
    return text if len(text) <= cut else text[:cut - 1] + "…"


TEMPLATE_MAX = 200
_SLOT = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]{0,63})\}")


def tool_desc(tool):
    """Was die Karte über ein Werkzeug weiß: {title, order, labels, template, words, source}.

    Alles kommt vom Gateway (Stufe 2): `annotations["oaap/confirm"]` ist eine Satzvorlage
    wie „Vorgang {number} kommentieren“, `annotations["oaap/values"]` nennt Wörter für
    Kennwerte ({Feld: {Wert: Wort}}), `_meta["oaap/source"]` den Namen der Quelle."""
    tool = tool if isinstance(tool, dict) else {}
    ann = tool.get("annotations") if isinstance(tool.get("annotations"), dict) else {}
    meta = tool.get("_meta") if isinstance(tool.get("_meta"), dict) else {}
    title = tool.get("title") if isinstance(tool.get("title"), str) else ann.get("title")
    schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    tmpl = ann.get("oaap/confirm")
    words = ann.get("oaap/values") if isinstance(ann.get("oaap/values"), dict) else {}
    source = meta.get("oaap/source")
    return {"title": _plain(title, 120) if isinstance(title, str) else "",
            "order": [k for k in props if isinstance(k, str)][:40],
            "labels": {k: _plain(v["title"], 60) for k, v in props.items()
                       if isinstance(k, str) and isinstance(v, dict)
                       and isinstance(v.get("title"), str) and v["title"].strip()},
            "template": _plain(tmpl, TEMPLATE_MAX) if isinstance(tmpl, str) and len(tmpl) <= TEMPLATE_MAX else "",
            "words": {f: {str(k): _plain(w, 60) for k, w in list(m.items())[:50] if isinstance(w, str)}
                      for f, m in list(words.items())[:40] if isinstance(f, str) and isinstance(m, dict)},
            "source": _plain(source, 60) if isinstance(source, str) else ""}


def _value(v, words=None):
    if words and isinstance(v, (str, int, bool)) and not isinstance(v, bool) and str(v) in words:
        return words[str(v)]
    if v is None:
        return ""
    if isinstance(v, bool):
        return "ja" if v else "nein"
    if isinstance(v, (int, float, str)):
        return _plain(v, SAYS_VALUE)
    return _plain(json.dumps(v, ensure_ascii=False), SAYS_VALUE)


def fill(template, args, words):
    """Die Vorlage, gefüllt nur aus den Argumenten -- oder "" und die benutzten Felder, wenn ein
    Feld fehlt oder leer ist (dann gilt der Titel)."""
    used = []

    def slot(m):
        val = _value(args.get(m.group(1)), words.get(m.group(1))) if m.group(1) in args else ""
        if not val:
            raise KeyError(m.group(1))
        used.append(m.group(1))
        return val
    try:
        return _SLOT.sub(slot, template), used
    except KeyError:
        return "", []


def confirm_says(desc, args, placed=()):
    """{title, source, fields: [[Feld, Wert]], more}: der Satz -- aus der Vorlage der Quelle oder
    dem Titel -- und höchstens fünf Felder in der Reihenfolge des Schemas; was die Vorlage schon
    sagt, steht nicht noch einmal als Feld da. Was der Ort festlegt (`placed`), steht für sich in
    `place` und fällt nie unter „weitere Angaben“ (0.46.0, RFC-0164 §5)."""
    desc = desc if isinstance(desc, dict) else {}
    args = args if isinstance(args, dict) else {}
    words = desc.get("words") or {}
    title, used = fill(desc.get("template") or "", args, words) if desc.get("template") else ("", [])
    order = [k for k in desc.get("order") or [] if k in args]
    order += [k for k in args if k not in order]
    labels = desc.get("labels") or {}
    fields = []
    for k in order:
        val = _value(args[k], words.get(k)) if k not in used and k not in placed else ""
        if val:
            fields.append([labels.get(k) or _plain(k, 60), val])
    out = {"title": title or desc.get("title") or "", "source": desc.get("source") or "",
           "fields": fields[:SAYS_FIELDS], "more": max(0, len(fields) - SAYS_FIELDS)}
    if placed:
        out["place"] = [[labels.get(k) or _plain(k, 60), _value(args[k], words.get(k))] for k in placed]
    return out


def ui_map(mcp_tools):
    """{Name: {resourceUri, visibility}} der Tools mit Ansicht."""
    return {t["name"]: tool_ui(t) for t in mcp_tools or []
            if isinstance(t, dict) and isinstance(t.get("name"), str) and tool_ui(t)}


MAX_RAW = 60_000                    # liegt im Gespräch
MAX_RAW_CALL = 1_100_000            # geht nur an die Ansicht (0.38.0): Platz für ein Bild; das Gateway endet bei 1 MB


def raw_result(msgs, limit=MAX_RAW):
    """Das CallToolResult einer Antwort, gekürzt -- für die Ansicht (tool-result)."""
    for m in msgs:
        res = m.get("result")
        if isinstance(res, dict):
            keep = {k: res[k] for k in ("content", "structuredContent", "isError") if k in res}
            return keep if len(json.dumps(keep, ensure_ascii=False)) <= limit else \
                {"content": [{"type": "text", "text": result_text(msgs)}], "isError": bool(res.get("isError"))}
        if "error" in m:
            return {"content": [{"type": "text", "text": result_text(msgs)}], "isError": True}
    return {"content": [{"type": "text", "text": "Fehler: keine Antwort des Werkzeugs."}], "isError": True}


def last_user_index(msgs):
    for i in range(len(msgs) - 1, -1, -1):
        if msgs[i].get("role") == "user":
            return i
    return -1


def model_turns_since_user(msgs, free=0):
    """Modellzüge seit der letzten Nachricht der Person. Bis zu `free` davon zählen nicht, wenn sie
    nur gewartet haben (0.54.0, RFC-0166 §5)."""
    since = msgs[last_user_index(msgs) + 1:]
    waited = {m.get("tool_call_id") for m in since if m.get("role") == "tool" and "waited" in m}
    turns = [m for m in since if m.get("role") == "assistant" and m.get("by") != "person"]
    idle = sum(1 for m in turns if m.get("tool_calls") and all(c.get("id") in waited for c in m["tool_calls"]))
    return len(turns) - min(idle, free)


def pending_calls(msgs):
    """Werkzeugaufrufe des letzten Modellzugs, zu denen noch kein Ergebnis steht."""
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if m.get("role") == "assistant":
            done = {x.get("tool_call_id") for x in msgs[i + 1:] if x.get("role") == "tool"}
            return [c for c in (m.get("tool_calls") or []) if c.get("id") not in done]
        if m.get("role") == "user":
            return []
    return []


def call_args(call):
    """(Argumente als dict, Fehlersatz) -- das Modell liefert sie als JSON-Text."""
    raw = (call.get("function") or {}).get("arguments")
    if isinstance(raw, dict):
        return raw, ""
    try:
        args = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return None, "Die Argumente des Aufrufs sind kein JSON."
    if not isinstance(args, dict):
        return None, "Die Argumente des Aufrufs sind kein Objekt."
    return args, ""


def full_args(call):
    """Was wirklich hinausging: die Argumente des Modells und die des Ortes (0.46.0)."""
    args = call_args(call)[0]
    return dict(args, **call["placed"]) if call.get("placed") and args is not None else args


def result_text(msgs):
    """Antwort der via-Tür auf tools/call -> Text für das Modell."""
    for m in msgs:
        if "error" in m:
            err = m["error"] if isinstance(m["error"], dict) else {}
            return "Fehler: " + str(err.get("message") or "unbekannt")
        res = m.get("result")
        if isinstance(res, dict):
            parts = [c.get("text", "") for c in res.get("content") or []
                     if isinstance(c, dict) and c.get("type") == "text"]
            if not parts and "structuredContent" in res:
                parts = [json.dumps(res["structuredContent"], ensure_ascii=False)]
            text = "\n".join(parts) or "(leeres Ergebnis)"
            text = ("Fehler: " + text) if res.get("isError") else text
            return text[:MAX_RESULT_CHARS]
    return "Fehler: keine Antwort des Werkzeugs."


PRESSED = ("[Vermerk des Chats] Die Person hat dieses Werkzeug selbst im Bedienfeld ausgelöst, "
           "ohne dich. Rechne mit dem neuen Stand: ")
PRESSES_FOR_MODEL = 12              # so viele Aufrufe der Person gehen mit vollem Ergebnis ans Modell


def said_with_images(m, urls, before):
    """0.41.0 (RFC-0102): eine Nachricht mit Bildern fürs Modell. Mit `urls` gehen sie als
    Teile mit; ohne steht nur da, dass es sie gab. Namen in Anführungszeichen wie Codes.
    `before` ist der Text davor (Person, Codes, Dokumente)."""
    names = "\n".join(f"- {json.dumps(p['name'], ensure_ascii=False)}" for p in m["images"])
    text = "\n\n".join([before] * bool(before)
                       + [(images.MARK if urls else images.GONE) + "\n" + names])
    return text if not urls else [{"type": "text", "text": text}] + [
        {"type": "image_url", "image_url": {"url": u}} for u in urls]


def for_model(msgs, pics=None, docs=None):
    """Nur die Felder, die das Modell kennt -- eigene Vermerke bleiben in der Datei.

    0.22.0 (RFC-0121 §5.3): was der CHAT selbst aufrief (`by: chat`, das Ablegen des
    Gesprächs), geht nicht ans Modell -- weder der Aufruf noch sein Ergebnis."""
    out = []
    own = {c.get("id") for m in msgs if m.get("role") == "assistant"
           for c in m.get("tool_calls") or [] if c.get("by") == "chat"}
    # 0.39.0 (RFC-0160 §5): was die Person selbst über das Bedienfeld auslöste, erfährt das
    # Modell mit der nächsten Nachricht -- als Aufruf mit Ergebnis, eingeleitet vom Chat.
    presses = [m.get("tool_call_id") for m in msgs if m.get("role") == "tool" and m.get("by") == "person"]
    old = set(presses[:-PRESSES_FOR_MODEL])
    for i, m in enumerate(msgs):
        role = m.get("role")
        if m.get("by") == "chat" or (role == "tool" and m.get("tool_call_id") in own):
            continue
        if role == "user":
            text = codes.for_model(m)                     # 0.40.0: mit gescannten Codes
            if m.get("documents"):                        # 0.42.0: der Text der Dokumente
                text = "\n\n".join([text] * bool(text) + [documents.said(m["documents"], (docs or {}).get(i))])
            out.append({"role": "user", "content": said_with_images(m, (pics or {}).get(i), text)
                        if m.get("images") else text})
        elif role == "assistant":
            if m.get("by") == "person":
                out.append({"role": "user", "content": PRESSED + ", ".join(
                    c["function"]["name"] for c in m.get("tool_calls") or [])})
            x = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                x["tool_calls"] = [{"id": c["id"], "type": "function",
                                    "function": {"name": c["function"]["name"],
                                                 "arguments": c["function"].get("arguments")
                                                 if isinstance(c["function"].get("arguments"), str)
                                                 else json.dumps(c["function"].get("arguments")
                                                                 or {})}}
                                   for c in m["tool_calls"]]
            out.append(x)
        elif role == "tool":
            out.append({"role": "tool", "tool_call_id": m.get("tool_call_id"),
                        "content": "(älteres Ergebnis, weggelassen)" if m.get("tool_call_id") in old
                        else m.get("content", "")})
    return out


def model_message(reply):
    """Antwort von /chat/completions -> eine Nachricht für das Gespräch, oder ValueError."""
    try:
        msg = reply["choices"][0]["message"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("Das Modell antwortete ohne Nachricht.") from None
    out = {"role": "assistant", "content": msg.get("content") or ""}
    calls = []
    for n, c in enumerate(msg.get("tool_calls") or []):
        fn = c.get("function") if isinstance(c, dict) else None
        if not isinstance(fn, dict) or not isinstance(fn.get("name"), str):
            continue
        calls.append({"id": str(c.get("id") or f"call_{n}"), "type": "function",
                      "function": {"name": fn["name"], "arguments": fn.get("arguments") or "{}"}})
    if calls:
        out["tool_calls"] = calls
    return out
