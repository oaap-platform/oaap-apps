"""Kacheln und Formulare im Chat (RFC-0160), ohne Netz.

Ein Bedienfeld gehört zum Assistenten. Jede Kachel nennt ein Werkzeug seiner Sicht; was
sie ist -- Knopf oder Formular --, ergibt sich aus den Feldern, die noch offen sind.
Diese Datei baut aus dem gespeicherten Bedienfeld und den Werkzeugen, die das Gateway
JETZT nennt, die Kacheln für die Seite und aus einem Druck die Argumente des Aufrufs.
Der Browser schickt nur Werte offener Felder; alles andere steht hier fest.
"""
import hashlib
import json
import re

import loop

ALL = "alle:"                       # Kennung einer Kachel aus „Alle Werkzeuge“ (kein ID des Formats)
MAX_ROWS, MAX_COLS, MAX_CELL = 50, 12, 300
MAX_OPTIONS = 200
MAX_CHOICES = 100                   # Einträge einer Suchhilfe (Stufe 3)
CHOOSABLE = ("string", "integer", "number")
LINES_FROM = 200                    # erlaubt ein Feld mehr Zeichen, ist es mehrzeilig
TYPES = ("string", "integer", "number", "boolean")


def _unwrap(s):
    """`anyOf: [X, null]` und `type: [x, "null"]` sind ein freiwilliges X."""
    for k in ("anyOf", "oneOf"):
        alts = s.get(k)
        if isinstance(alts, list) and alts and "type" not in s:
            real = [a for a in alts if isinstance(a, dict) and a.get("type") != "null"]
            if len(real) == 1:
                return dict({x: v for x, v in s.items() if x != k}, **real[0])
            if len(real) == len(alts) and all("const" in a for a in real):
                return dict({x: v for x, v in s.items() if x != k}, enum=[a["const"] for a in real],
                            _titles={str(a["const"]): a["title"] for a in real if isinstance(a.get("title"), str)})
    if isinstance(s.get("type"), list):
        real = [t for t in s["type"] if t != "null"]
        if len(real) == 1:
            return dict(s, type=real[0])
    return s


def field_of(name, schema, required, words=None, labels=None):
    """Ein Eingabefeld -- oder None, wenn das Schema nicht flach ist (Liste, Objekt, Verweis)."""
    s = _unwrap(schema) if isinstance(schema, dict) else {}
    options = s.get("enum") if isinstance(s.get("enum"), list) else [s["const"]] if "const" in s else None
    kind = s.get("type")
    if options is not None:
        options = [o for o in options if o is not None]
        if not options or len(options) > MAX_OPTIONS or not all(isinstance(o, (str, int, float)) for o in options):
            return None
        kind = "choice"
    elif kind not in TYPES:
        return None
    f = {"name": name, "type": kind, "required": bool(required),
         "label": (labels or {}).get(name) or loop._plain(name, 60),
         "help": loop._plain(s["description"], 300) if isinstance(s.get("description"), str) else ""}
    if options is not None:
        titles = dict(s.get("_titles") or {}, **(words or {}))
        f["options"] = [{"value": o, "label": loop._plain(titles.get(str(o)) or loop._value(o), 80)} for o in options]
    if kind in ("integer", "number"):
        for k, to in (("minimum", "min"), ("maximum", "max")):
            if isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool):
                f[to] = s[k]
    if kind == "string":
        if isinstance(s.get("maxLength"), int):
            f["maxlen"] = s["maxLength"]
        f["lines"] = isinstance(s.get("maxLength"), int) and s["maxLength"] > LINES_FROM
    if isinstance(s.get("default"), (str, int, float)):
        f["default"] = loop._value(s["default"], words)
    return f


def split(tool):
    """(offene Felder in der Reihenfolge des Schemas, freiwillige nicht flache, nötige nicht flache)."""
    schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    need = [r for r in schema.get("required") or [] if isinstance(r, str)]
    desc = loop.tool_desc(tool)
    fields, skipped, blocked = [], [], []
    for name, s in props.items():
        f = field_of(name, s, name in need, desc["words"].get(name), desc["labels"])
        if f:
            fields.append(f)
        else:
            (blocked if name in need else skipped).append(name)
    blocked += [r for r in need if r not in props]
    return fields, skipped, blocked


def _digest(doc):
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:24]


def _whole(v, words):
    """Ein fester Wert, ungekürzt: Das Formular ist selbst die Zustimmung, also muss alles dastehen, was
    hinausgeht. Zeilen bleiben; Steuer- und Richtungszeichen werden sichtbar (Zeichennummer)."""
    short = loop._value(v, words)
    text = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    if short == text or (words and short == words.get(str(v))) or v is None or isinstance(v, bool):
        return short
    return loop._HIDDEN.sub(lambda m: m[0] if m[0] in "\n\t" else "".join(f"\\u{ord(c):04x}" for c in m[0]), text)


def tile_of(t, tool, bound=None):
    """Eine Kachel für die Seite. `kind`: button | form | off (dann sagt `why`, warum).
    `bound` ist der Eintrag dieses Werkzeugs aus place.bound: Felder, die der Ort füllt."""
    out = {"id": t["id"], "tool": t["tool"], "label": loop._plain(t["label"], 80),
           "icon": t.get("icon") or "", "color": t.get("color") or "", "kind": "off", "why": ""}
    if tool is None:
        return dict(out, why=f"Das Werkzeug {t['tool']} gibt es in dieser Sicht nicht (mehr).")
    if not loop.visible_to_model(tool):
        return dict(out, why=f"{t['tool']} ist nur für die Ansicht einer App da.")
    if bound and bound["why"]:
        return dict(out, why=bound["why"])
    placed = (bound or {}).get("values") or {}
    desc = loop.tool_desc(tool)
    fields, skipped, blocked = split(tool)
    fixed, preset = t.get("fixed") or {}, t.get("preset") or {}
    schema = tool.get("inputSchema") if isinstance(tool.get("inputSchema"), dict) else {}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    unknown = [k for k in list(fixed) + list(preset) if k not in props]
    blocked = [b for b in blocked if b not in fixed and b not in placed]
    name = lambda k: desc["labels"].get(k) or loop._plain(k, 60)
    if unknown:
        return dict(out, why="Das Werkzeug kennt kein Feld " + ", ".join(loop._plain(k, 60) for k in unknown) + ".")
    if blocked:
        return dict(out, why="Nur im Gespräch möglich: " + ", ".join(name(k) for k in blocked)
                    + " ist eine Liste oder ein Objekt.")
    open_ = []
    for f in fields:
        if f["name"] in fixed or f["name"] in placed:
            continue
        if f["name"] in preset:
            f["preset"] = preset[f["name"]]
        if f["name"] in (t.get("choices") or {}) and f["type"] in CHOOSABLE:
            f["choices"] = True         # die Liste holt die Seite erst, wenn das Formular aufgeht
        open_.append(f)
    out.update(kind="form" if open_ else "button", title=desc["title"] or t["tool"], source=desc["source"],
               about=loop._plain(tool.get("description") or "", 400), effect=loop.effect_of(tool),
               destructive=(tool.get("annotations") or {}).get("destructiveHint") is True,
               fields=open_, skipped=[name(k) for k in skipped if k not in fixed and k not in placed],
               fixed=[[name(k), _whole(v, desc["words"].get(k))] for k, v in fixed.items()],
               say=bool(t.get("say")))
    if placed:
        out["placed"] = [[name(k), _whole(v, desc["words"].get(k))] for k, v in placed.items()]
    # Was die Person sah, ist, was läuft (§4): Der Druck schickt diese Prüfsumme zurück.
    out["digest"] = _digest([out, fixed, t.get("say") or ""])
    return out


def stored(panel):
    """{Kennung: gespeicherte Kachel} der gepflegten Kacheln."""
    return {t["id"]: t for g in (panel or {}).get("groups") or [] for t in g.get("tiles") or []}


def every(panel, tools):
    """Die Kacheln aus „Alle Werkzeuge“: was keine eigene Kachel hat, ohne feste Werte."""
    have = {t["tool"] for t in stored(panel).values()}
    out = []
    for t in tools:
        if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"] not in have \
                and loop.visible_to_model(t):
            out.append({"id": ALL + t["name"], "tool": t["name"],
                        "label": loop.tool_desc(t)["title"] or t["name"]})
    return out


def view(panel, tools, bound=None):
    """Das ganze Bedienfeld für die Seite: [{title, tiles, closed, all}]. „Alle Werkzeuge“ ist anfangs zu,
    wenn es eigene Gruppen gibt."""
    by, bound = {t.get("name"): t for t in tools if isinstance(t, dict)}, bound or {}
    groups = [{"title": loop._plain(g["title"], 60), "tiles": [tile_of(t, by.get(t["tool"]), bound.get(t["tool"])) for t in g["tiles"]],
               "closed": g.get("closed") is True}
              for g in (panel or {}).get("groups") or [] if g.get("tiles")]
    if (panel or {}).get("all_tools"):
        rest = [tile_of(t, by.get(t["tool"]), bound.get(t["tool"])) for t in every(panel, tools)]
        if rest:
            groups.append({"title": "Alle Werkzeuge", "tiles": rest, "closed": bool(groups), "all": True})
    return groups


def find(panel, tools, tid):
    """(gespeicherte Kachel, Werkzeug) -- oder (None, None): eine andere Kennung gibt es nicht."""
    by = {t.get("name"): t for t in tools if isinstance(t, dict)}
    t = stored(panel).get(tid)
    if t is None and (panel or {}).get("all_tools") and str(tid).startswith(ALL):
        t = next((x for x in every(panel, tools) if x["id"] == tid), None)
    return (t, by.get(t["tool"])) if t else (None, None)


def _convert(f, v):
    """(Wert, Fehlersatz) -- nur die Form; Grenzen und Muster prüft das Gateway (argcheck)."""
    kind = f["type"]
    if kind == "choice":
        for o in f["options"]:
            if type(o["value"]) is type(v) and o["value"] == v or isinstance(v, str) and str(o["value"]) == v:
                return o["value"], ""
        return None, "ist keine der Möglichkeiten"
    if kind == "boolean":
        return (v, "") if isinstance(v, bool) else (None, "ist ja oder nein")
    if kind == "string":
        return (v, "") if isinstance(v, str) else (None, "ist ein Text")
    if isinstance(v, str):
        try:
            v = int(v.strip()) if kind == "integer" else float(v.strip().replace(",", "."))
        except ValueError:
            return None, "ist eine ganze Zahl" if kind == "integer" else "ist eine Zahl"
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or v in (float("inf"), float("-inf")):
        return None, "ist eine Zahl"
    if kind == "integer" and v != int(v):
        return None, "ist eine ganze Zahl"
    return (int(v) if v == int(v) else v), ""


def arguments(t, shown, values, placed=None):
    """(Argumente, Fehlersätze) aus der gespeicherten Kachel und den Werten der offenen Felder.

    Ein Wert für ein festes oder unbekanntes Feld ist ein Fehler, er wird nicht still
    übergangen. Ein leeres freiwilliges Feld geht nicht mit: „nicht angegeben“ und
    „leer“ sind für ein Werkzeug zweierlei."""
    values = values if isinstance(values, dict) else {}
    fields = {f["name"]: f for f in shown["fields"]}
    errs = [f"{loop._plain(k, 60)}: dieses Feld ist hier nicht offen." for k in values if k not in fields]
    args = dict(t.get("fixed") or {}, **(placed or {}))
    for name, f in fields.items():
        v = values.get(name)
        if v is None or v == "":
            if f["required"]:
                errs.append(f"{f['label']}: fehlt noch.")
            continue
        got, bad = _convert(f, v)
        if bad:
            errs.append(f"{f['label']} {bad}.")
        else:
            args[name] = got
    return args, errs


def sentence(t, tool, args):
    """Dieselbe Aktion als Satz (§6), gefüllt nur mit den Werten dieses Aufrufs -- oder ""."""
    if not t.get("say"):
        return ""
    return loop.fill(loop._plain(t["say"], 200), args, loop.tool_desc(tool)["words"])[0]


# ---------------------------------------------------------------- das Ergebnis lesbar (§5)

def _flat(d):
    return isinstance(d, dict) and all(not isinstance(v, (dict, list)) for v in d.values())


def _cell(v):
    if isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v):
        return loop._plain(", ".join(_text(x) for x in v), MAX_CELL)
    return loop._plain(_text(v), MAX_CELL)


def _text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "ja" if v else "nein"
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)


def _head(k):
    """Ein Name aus dem Ergebnis, lesbar: hoechstmenge_je_vorgang -> hoechstmenge je vorgang."""
    return loop._plain(str(k).replace("_", " "), 60)


def _table(title, rows):
    cols = list(dict.fromkeys(k for r in rows[:MAX_ROWS] for k in r))
    return {"title": _head(title), "cols": [_head(c) for c in cols[:MAX_COLS]],
            "rows": [[_cell(r.get(c)) for c in cols[:MAX_COLS]] for r in rows[:MAX_ROWS]],
            "more": max(0, len(rows) - MAX_ROWS), "more_cols": max(0, len(cols) - MAX_COLS)}


def _data(raw):
    """Die Daten eines CallToolResult -- None, wenn es keine sind oder das Werkzeug abgelehnt hat."""
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("isError"):
        return None
    data = raw.get("structuredContent")
    if data is None:
        parts = [c.get("text", "") for c in raw.get("content") or []
                 if isinstance(c, dict) and c.get("type") == "text"]
        try:
            data = json.loads("\n".join(parts))
        except ValueError:
            return None
    if isinstance(data, dict) and set(data) == {"result"}:
        data = data["result"]           # MCP packt eine Liste so ein
    return data


def readable(raw):
    """Blöcke für die Seite aus einem CallToolResult: Felder, Tabellen -- sonst [] (dann Text).

    Ein Objekt gibt seine einfachen Werte als „Feld: Wert“, jede Liste flacher Objekte
    darin als Tabelle. Alles bleibt Text; die Seite macht nie HTML oder einen Link daraus."""
    data = _data(raw)
    if data in ([], {}):
        return [{"empty": True}]
    if isinstance(data, list):
        return [_table("", data)] if data and all(_flat(r) for r in data) else []
    if not isinstance(data, dict):
        return []
    fields, tables = [], []
    for k, v in data.items():
        if isinstance(v, list) and v and all(_flat(r) for r in v):
            tables.append(_table(k, v))
        else:
            fields.append([_head(k), _cell(v)])
    out = [{"fields": fields[:MAX_ROWS], "more": max(0, len(fields) - MAX_ROWS)}] if fields else []
    return out + tables[:6]


# ---------------------------------------------------------------- Suchhilfe an einem Feld (Stufe 3)

def choice_tool(c, tools, bound=None):
    """(Werkzeug, Argumente, "") einer Auswahl -- oder (None, {}, warum nicht). Nur, was liest."""
    name = loop._plain(c["tool"], 60)
    tool = next((x for x in tools if isinstance(x, dict) and x.get("name") == c["tool"]), None)
    if tool is None or not loop.visible_to_model(tool):
        return None, {}, f"Das Werkzeug {name} gibt es in dieser Sicht nicht."
    if loop.effect_of(tool) != "read":
        return None, {}, f"{name} liest nicht nur. Eine Auswahl darf nichts ändern."
    here = (bound or {}).get(c["tool"]) or {}
    if here.get("why"):
        return None, {}, here["why"]
    return tool, dict(c.get("args") or {}, **(here.get("values") or {})), ""


def choice_problems(panel, tools):
    """Für den Editor: Sätze zu Auswahlen, die beim Öffnen nicht gingen."""
    by, errs = {t.get("name"): t for t in tools if isinstance(t, dict)}, []
    for t in stored(panel).values():
        fields = {f["name"]: f for f in split(by[t["tool"]])[0]} if t["tool"] in by else None
        for name, c in (t.get("choices") or {}).items():
            why = choice_tool(c, tools)[2]
            if not why and fields is not None and (name not in fields or fields[name]["type"] not in CHOOSABLE):
                why = "Eine Auswahl gibt es nur für ein Feld mit Text oder Zahl."
            if why:
                errs.append(f"{loop._plain(t['label'], 60)}, {loop._plain(name, 60)}: {why}")
    return errs


def options(c, f, raw):
    """{options, more} aus dem Ergebnis des Werkzeugs -- oder {error}. Der Wert steht immer im Text:
    Das Formular ist die Zustimmung, also darf eine Beschriftung ihn nicht verschweigen."""
    data = _data(raw)
    if data is None:
        parts = (raw or {}).get("content") or []
        said = next((x.get("text") for x in parts if isinstance(x, dict) and isinstance(x.get("text"), str)), "")
        return {"error": loop._plain(said, 200) or "Das Werkzeug hat keine Liste geliefert."}
    lists = [data] if isinstance(data, list) else \
        [v for v in data.values() if isinstance(v, list)] if isinstance(data, dict) else []
    lists = [[r for r in v if isinstance(r, dict)] for v in lists]
    hits = [v for v in lists if any(c["value"] in r for r in v)]
    if len(hits) != 1:
        have = list(dict.fromkeys(k for v in lists for r in v[:MAX_ROWS] for k in r))[:MAX_COLS]
        if not hits and not have and lists:
            return {"options": [], "more": 0}
        what = loop._plain(c["value"], 60)
        return {"error": f"Im Ergebnis steht „{what}“ in mehreren Listen." if hits else
                f"Im Ergebnis gibt es kein Feld „{what}“." + (" Es gibt: " + ", ".join(loop._plain(k, 60) for k in have) + "."
                                                              if have else "")}
    out, seen = [], set()
    for r in hits[0]:
        v = r.get(c["value"])
        if v is None or v == "" or isinstance(v, (bool, dict, list)):
            continue
        v, bad = _convert(f, str(v) if f["type"] == "string" else v)
        if bad or v in seen or f["type"] == "string" and len(v) > f.get("maxlen", 10 ** 6):
            continue
        seen.add(v)
        text = re.sub(r"\{([^{}]{1,64})\}", lambda m: _cell(r.get(m[1])), c.get("label") or "{" + c["value"] + "}")
        plain, text = _whole(v, None), loop._plain(text, 120)
        out.append({"value": v, "label": text if re.search(r"(?<!\w)" + re.escape(plain) + r"(?!\w)", text) else f"{text} ({plain})" if text else plain})
    return {"options": out[:MAX_CHOICES], "more": max(0, len(out) - MAX_CHOICES)}
