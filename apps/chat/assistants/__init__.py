"""oaap.ai.assistants 0.1 -- ein Assistent prüfen (RFC-0074 §2, D1-D4).

Ein Assistent ist eine Sicht, ein Systemprompt mit Begrüßung, ein Modellname
und eine Sichtbarkeit. KEINE Rechte: kein Schlüssel, keine Rolle, kein
`on_behalf_of`. Ein Feld, das nach einem Recht aussieht, wird mit einem Satz
abgelehnt, statt still übergangen -- wer es schreibt, glaubt, es wirke.

Nur Standardbibliothek; die Funktion ist rein, damit ein Chat sie beim
Import einer Datei und beim Speichern gleich anwendet.
"""
import json
import re

VERSION = 1
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
MODEL = re.compile(r"^[a-z0-9][a-z0-9._:-]{0,63}$")
INSTANCE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
CONTEXT_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
# 0.6 (RFC-0101 D6): der Bereich der App Vorgänge, in den „Nicht zufrieden“ geht
QUEUE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
FIELDS = {"id", "title", "greeting", "system", "model", "view", "gateway", "visibility",
          "owner", "commands", "views", "support_queue", "from", "panel", "inputs", "context", "board"}
# 0.8 (RFC-0117 Stufe 2): `from` in einer Austauschdatei nennt die Vorlage, aus der die
# Einrichtung den Assistenten machte -- recipe:<id>@<major>. Eine Auskunft für den Import,
# kein Recht und kein Teil, nach dem sich der Assistent verhält.
FROM = re.compile(r"^recipe:[a-z0-9][a-z0-9-]{0,62}@[0-9]{1,4}$")
# 0.7 (RFC-0116 D9): `view` ist freiwillig -- ein Assistent ohne Sicht spricht ohne
# Werkzeuge (der wörtliche „Assistent ohne MCP“). `gateway` ohne `view` bleibt ein Fehler:
# wer ein Gateway nennt, glaubt, der Assistent habe dort Werkzeuge.
REQUIRED = ("id", "title", "system", "model", "visibility", "owner")
# Was nach einem Recht aussieht (D1): ausdrücklich abgelehnt.
RIGHTS = {"key", "api_key", "token", "secret", "roles", "role", "on_behalf_of", "principal",
          "scopes", "scope", "grants", "password"}
SCOPES = ("private", "context", "tenant")
LIMITS = {"title": 80, "greeting": 500, "system": 8000, "owner": 64}
# 0.12 (RFC-0160): das Bedienfeld neben dem Gespräch -- Kacheln, die ein Werkzeug der Sicht
# ohne Modell aufrufen. Es gibt kein Recht: Die Sicht bleibt die Grenze, und was nicht liest,
# braucht wie immer die Zustimmung der Person.
PANEL_ICONS = ("folder", "document", "code", "calendar", "tool", "person", "people", "bulb", "chart",
               "chat", "mail", "book", "star", "flag", "home", "briefcase", "cart", "shield", "globe",
               "cloud", "gear", "rocket", "heart", "box", "play")
PANEL_COLORS = ("blue", "green", "amber", "red", "purple", "pink", "teal", "slate")
# 0.22 (RFC-0160 §2a): 12 Gruppen und 60 Kacheln statt 6 und 24, weil Gruppen sich einklappen lassen;
# `closed` sagt nur, ob eine Gruppe anfangs zu ist. Danach entscheidet die Person.
PANEL_GROUPS, PANEL_TILES, PANEL_LABEL, PANEL_SAY, PANEL_VALUES = 12, 60, 40, 200, 4000
TILE_FIELDS = {"id", "tool", "label", "icon", "color", "fixed", "preset", "say", "choices"}
TOOL = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
# 0.21 (RFC-0160 Stufe 3): die Suchhilfe eines Felds -- ein lesendes Werkzeug der Sicht, dessen Liste zur
# Auswahl steht. Sie hilft beim Ausfüllen und schränkt nichts ein; dass es liest, prüft der Chat beim Aufruf.
CHOICE_FIELDS, CHOICE_KEY, CHOICE_LABEL = 10, 64, 200
# 0.13 (RFC-0102 §1a): was die Person außer Text in eine Nachricht legen darf. Fehlt das Feld oder
# ein Schalter, heißt das nein. Der Schalter erlaubt nur: Mandant, Modell und Ampel gelten weiter.
INPUTS = ("codes", "images", "photos", "documents")
# 0.18 (RFC-0164): der Ort aus einem Scan. `kinds` sind Kartenarten des MCP-Gateways; ob es sie
# gibt, sagt erst die Einrichtungsprüfung. Kein Recht: Die Karte füllt aus, sie erlaubt nichts.
CONTEXT_KINDS = 10
BIND_TOOLS, BIND_ARGS = 20, 10
BIND_KEY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")      # ein Schlüssel der Kartenart (oaap.ai.mcp-gateway §3.9f)

# 0.20 (RFC-0165): die Tafel an einem Ort -- ein lesendes Werkzeug der Sicht und die Werte daraus, die
# neben dem Etikett stehen. Was das Werkzeug braucht, kommt von der Karte; gefragt wird nie.
BOARD_FIELDS, BOARD_LABEL, BOARD_UNIT, BOARD_REFRESH = 6, 40, 12, (2, 60, 5)      # kürzestens, längstens, Vorgabe
BOARD_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")


def _text(v, n):
    return isinstance(v, str) and 0 < len(v.strip()) and len(v) <= n


def check_tile(t, at):
    if not isinstance(t, dict):
        return [f"{at}: eine Kachel ist ein Objekt."]
    errs = [f"{at}: unbekanntes Feld {f}." for f in sorted(set(t) - TILE_FIELDS)]
    if not (isinstance(t.get("id"), str) and ID.match(t["id"])):
        errs.append(f"{at}: id aus Kleinbuchstaben, Ziffern, Bindestrich, höchstens 48 Zeichen.")
    if not (isinstance(t.get("tool"), str) and TOOL.match(t["tool"])):
        errs.append(f"{at}: tool ist der Name eines Werkzeugs der Sicht.")
    if not _text(t.get("label"), PANEL_LABEL):
        errs.append(f"{at}: Beschriftung mit 1 bis {PANEL_LABEL} Zeichen.")
    if "icon" in t and t["icon"] not in PANEL_ICONS:
        errs.append(f"{at}: icon ist eines von " + ", ".join(PANEL_ICONS) + ".")
    if "color" in t and t["color"] not in PANEL_COLORS:
        errs.append(f"{at}: color ist eine von " + ", ".join(PANEL_COLORS) + ".")
    if "say" in t and not _text(t["say"], PANEL_SAY):
        errs.append(f"{at}: der Satz (say) hat 1 bis {PANEL_SAY} Zeichen.")
    for k in ("fixed", "preset"):
        if k in t and not (isinstance(t[k], dict) and all(isinstance(x, str) and x for x in t[k])
                           and len(json.dumps(t[k], ensure_ascii=False)) <= PANEL_VALUES):
            errs.append(f"{at}: {k} ist {{Feld: Wert}}, zusammen höchstens {PANEL_VALUES} Zeichen.")
        elif k == "preset" and any(not isinstance(x, (str, int, float)) for x in (t.get(k) or {}).values()):
            errs.append(f"{at}: preset kennt nur Text, Zahl und ja/nein.")
    if isinstance(t.get("fixed"), dict) and isinstance(t.get("preset"), dict):
        for f in sorted(set(t["fixed"]) & set(t["preset"])):
            errs.append(f"{at}: {f} ist entweder fest oder vorbelegt, nicht beides.")
    if "choices" in t:
        errs += check_choices(t, at)
    return errs


def check_choice(c, at):
    """Eine Suchhilfe: {tool, value} und freiwillig {args, label}."""
    if not isinstance(c, dict) or set(c) - {"tool", "args", "value", "label"} \
            or not (isinstance(c.get("tool"), str) and TOOL.match(c["tool"])) \
            or not _text(c.get("value"), CHOICE_KEY):
        return [f"{at}: eine Auswahl ist {{tool, value}}, freiwillig mit args und label."]
    errs = []
    if "args" in c and not (isinstance(c["args"], dict)
                            and len(json.dumps(c["args"], ensure_ascii=False)) <= PANEL_VALUES):
        errs.append(f"{at}: args einer Auswahl ist {{Feld: Wert}}, höchstens {PANEL_VALUES} Zeichen.")
    if "label" in c and not _text(c["label"], CHOICE_LABEL):
        errs.append(f"{at}: label einer Auswahl hat 1 bis {CHOICE_LABEL} Zeichen.")
    return errs


def check_choices(t, at):
    ch = t["choices"]
    if not isinstance(ch, dict) or len(ch) > CHOICE_FIELDS or not all(isinstance(f, str) and f for f in ch):
        return [f"{at}: choices ist {{Feld: Auswahl}} mit höchstens {CHOICE_FIELDS} Feldern."]
    errs = []
    for f, c in ch.items():
        errs += check_choice(c, f"{at}, {f}")
        if isinstance(t.get("fixed"), dict) and f in t["fixed"]:
            errs.append(f"{at}: {f} ist fest und braucht keine Auswahl.")
    return errs


def check_panel(p):
    """Das Bedienfeld (RFC-0160 §2). Ob ein Werkzeug in der Sicht liegt, sagt erst der Chat."""
    if not isinstance(p, dict) or set(p) - {"groups", "all_tools"}:
        return ["panel: {groups: [{title, tiles, closed}], all_tools: true oder false}."]
    errs = []
    if "all_tools" in p and not isinstance(p["all_tools"], bool):
        errs.append("panel.all_tools: true oder false.")
    groups = p.get("groups", [])
    if not isinstance(groups, list) or len(groups) > PANEL_GROUPS:
        return errs + [f"panel.groups: eine Liste mit höchstens {PANEL_GROUPS} Gruppen."]
    n, seen = 0, set()
    for i, g in enumerate(groups):
        if not isinstance(g, dict) or set(g) - {"title", "tiles", "closed"} or not _text(g.get("title"), PANEL_LABEL) \
                or not isinstance(g.get("tiles"), list):
            errs.append(f"panel: Gruppe {i + 1} ist {{title, tiles}}, der Titel mit 1 bis {PANEL_LABEL} Zeichen.")
            continue
        if not isinstance(g.get("closed", False), bool):
            errs.append(f"panel: Gruppe {i + 1}, closed: true oder false.")
        for k, t in enumerate(g["tiles"]):
            n += 1
            errs += check_tile(t, f"panel: Kachel {k + 1} in „{g['title']}“")
            tid = t.get("id") if isinstance(t, dict) else None
            if isinstance(tid, str) and tid in seen:
                errs.append(f"panel: die Kachel {tid} kommt zweimal vor.")
            if isinstance(tid, str):
                seen.add(tid)
    if n > PANEL_TILES:
        errs.append(f"panel: höchstens {PANEL_TILES} Kacheln, hier sind es {n}.")
    return errs


def check(a):
    """Liste von Sätzen; leer = gültig."""
    if not isinstance(a, dict):
        return ["Ein Assistent ist ein Objekt."]
    errs = []
    for f in sorted(set(a) & RIGHTS):
        errs.append(f"{f}: ein Assistent hat keine Rechte (RFC-0074 D1) -- er handelt mit den "
                    "Rechten der Person, die mit ihm spricht.")
    for f in sorted(set(a) - FIELDS - RIGHTS):
        errs.append(f"{f}: unbekanntes Feld in oaap.ai.assistants 0.1.")
    for f in REQUIRED:
        if f not in a:
            errs.append(f"{f}: fehlt.")
    if "id" in a and not (isinstance(a["id"], str) and ID.match(a["id"])):
        errs.append("id: Kleinbuchstaben, Ziffern, Bindestrich, höchstens 48 Zeichen.")
    for f, n in LIMITS.items():
        if f in a and not (isinstance(a[f], str) and 0 < len(a[f]) <= n):
            errs.append(f"{f}: Text mit 1 bis {n} Zeichen.")
    if "model" in a and not (isinstance(a["model"], str) and MODEL.match(a["model"])):
        errs.append("model: ein NAME des KI-Gateways (z. B. standard), nie ein Modell oder eine "
                    "Adresse (RFC-0074 D3).")
    if "view" in a and not (isinstance(a["view"], str) and ID.match(a["view"])):
        errs.append("view: der Name einer Sicht des MCP-Gateways.")
    if "gateway" in a and not (isinstance(a["gateway"], str) and INSTANCE.match(a["gateway"])):
        errs.append("gateway: der Name einer Gateway-Instanz des Mandanten.")
    if "gateway" in a and "view" not in a:
        errs.append("gateway ohne view: ein Gateway nennt nur, wer dort eine Sicht nutzt -- "
                    "ohne Sicht spricht der Assistent ohne Werkzeuge und braucht keins "
                    "(oaap.ai.assistants 0.7).")
    if a.get("views") is True and "view" not in a:
        errs.append("views ohne view: Ansichten kommen aus den Werkzeugen einer Sicht.")
    if "from" in a and not (isinstance(a["from"], str) and FROM.match(a["from"])):
        errs.append("from: recipe:<vorlage>@<hauptversion>, z. B. recipe:hilfe-assistent@1 "
                    "(oaap.ai.assistants 0.8).")
    if "commands" in a and not isinstance(a["commands"], bool):
        errs.append("commands: true oder false.")
    if "views" in a and not isinstance(a["views"], bool):
        errs.append("views: true oder false (Ansichten von MCP Apps zeigen, RFC-0075 D2).")
    if "support_queue" in a and not (isinstance(a["support_queue"], str) and QUEUE.match(a["support_queue"])):
        errs.append("support_queue: die Kennung eines Bereichs der App Vorgänge (z. B. sap-support), "
                    "Kleinbuchstaben, Ziffern, Bindestrich, höchstens 40 Zeichen.")
    if "inputs" in a:
        i = a["inputs"]
        if not isinstance(i, dict) or set(i) - set(INPUTS) or not all(isinstance(x, bool) for x in i.values()):
            errs.append("inputs: {" + ", ".join(INPUTS) + "}, je true oder false.")
    if "context" in a:
        c = a["context"]
        if not isinstance(c, dict) or set(c) - {"required", "kinds", "bind"} or not isinstance(c.get("required", False), bool):
            errs.append("context: {required: true oder false, kinds: [Kartenart, …], bind: {Werkzeug: {Feld: Schlüssel}}}.")
        else:
            k = c.get("kinds")
            if not isinstance(k, list) or not 1 <= len(k) <= CONTEXT_KINDS or len(set(map(str, k))) != len(k) \
                    or not all(isinstance(x, str) and ID.match(x) for x in k):
                errs.append(f"context.kinds: 1 bis {CONTEXT_KINDS} Kennungen von Kartenarten, jede einmal.")
            if "bind" in c:
                errs += check_bind(c["bind"], a)
    if "board" in a:
        errs += check_board(a["board"], a)
    if "panel" in a:
        errs += check_panel(a["panel"])
        if "view" not in a:
            errs.append("panel ohne view: Kacheln rufen die Werkzeuge einer Sicht.")
    v = a.get("visibility")
    if "visibility" in a:
        if not isinstance(v, dict) or v.get("scope") not in SCOPES:
            errs.append("visibility: {scope: private | context | tenant}.")
        elif v["scope"] == "context":
            ctx = v.get("context")
            if set(v) - {"scope", "context"} or not isinstance(ctx, dict) or len(ctx) != 1 \
                    or not all(isinstance(k, str) and CONTEXT_KEY.match(k)
                               and isinstance(x, str) and 0 < len(x) <= 64
                               for k, x in ctx.items()):
                errs.append("visibility: scope context nennt genau einen Kontext, "
                            "z. B. {team: service}.")
        elif set(v) - {"scope"}:
            errs.append(f"visibility: scope {v['scope']} hat keine weiteren Angaben.")
    return errs


def check_document(doc):
    """Eine Datei zum Austausch zwischen Chats: {"v": 1, "assistants": [...]}."""
    if not isinstance(doc, dict) or doc.get("v") != VERSION \
            or not isinstance(doc.get("assistants"), list):
        return ['Eine Datei ist {"v": 1, "assistants": [...]}.']
    errs, seen = [], set()
    for i, a in enumerate(doc["assistants"]):
        errs += [f"[{i}] {e}" for e in check(a)]
        aid = a.get("id") if isinstance(a, dict) else None
        if aid in seen:
            errs.append(f"[{i}] id: {aid} kommt zweimal vor.")
        seen.add(aid)
    return errs


# ------------------------------------------------------------- Sichtbarkeit (D4)
# Seit RFC-0097 Stufe 1 ein gemeinsames Modul (lib/assistants, Kopien in chat und
# mcp-gateway, geprüft von check-shared.py): Der Chat prüft damit Assistenten aus
# seiner Konfiguration und seiner alten Datei, das MCP-Gateway die, die bei ihm
# liegen. Eine Regel, zwei Leser -- nicht zwei Regeln, die sich eines Tages
# widersprechen.
#
# | scope   | sieht                                   | verwaltet                          |
# |---------|-----------------------------------------|------------------------------------|
# | private | nur `owner`                             | nur `owner`                        |
# | context | wer `assistant.use` im Team hat         | wer `assistant.manage` im Team hat |
# | tenant  | jede Person, die die App öffnen darf    | `tenant_admin`                     |
#
# Sind die fachlichen Berechtigungen nicht lesbar (grants None), sieht niemand
# einen Team-Assistenten (geschlossen scheitern, wie authz_client).

CONTEXT_FIELD = "team"


class Who:
    """Wer fragt: Kennung, Plattformrollen, fachliche Berechtigungen (oder None)."""

    def __init__(self, uid, roles, grants):
        self.uid, self.roles, self.grants = uid, set(roles), grants


def may_in(grants, permission, **fields):
    """Rein: erlauben schon aufgelöste Berechtigungen `objekt.tätigkeit`? (wie authz_client)"""
    ob, _, act = (permission or "").partition(".")
    for g in grants or ():
        if not isinstance(g, dict) or g.get("object") != ob \
                or act not in (g.get("activities") or ()):
            continue
        fl = g.get("fields") or {}
        if all(fk in fields and fields[fk] in have for fk, have in fl.items()) \
                and all(fl[fk] is None or fields[fk] in fl[fk]
                        for fk in fields if fk in fl):
            return True
    return False


def _team(a):
    ctx = (a.get("visibility") or {}).get("context") or {}
    return ctx.get(CONTEXT_FIELD)


def can_see(a, who):
    scope = (a.get("visibility") or {}).get("scope")
    if scope == "tenant":
        return True
    if scope == "private":
        return bool(who.uid) and a.get("owner") == who.uid
    if scope == "context":
        team = _team(a)
        return bool(team) and (may_in(who.grants, "assistant.use", team=team)
                               or may_in(who.grants, "assistant.manage", team=team))
    return False


def can_manage(a, who):
    scope = (a.get("visibility") or {}).get("scope")
    if scope == "tenant":
        return "tenant_admin" in who.roles
    if scope == "private":
        return bool(who.uid) and a.get("owner") == who.uid
    if scope == "context":
        team = _team(a)
        return bool(team) and may_in(who.grants, "assistant.manage", team=team)
    return False


def allows(a, kind):
    """Darf in diesem Assistenten `kind` (INPUTS) in eine Nachricht? Nur ein ausdrückliches Ja zählt."""
    i = a.get("inputs") if isinstance(a, dict) else None
    return isinstance(i, dict) and i.get(kind) is True


def check_bind(b, a):
    """Werte des Ortes in Werkzeugen (§2j). Ob es Werkzeug und Feld gibt, sagt erst der Chat."""
    if not isinstance(b, dict) or not 1 <= len(b) <= BIND_TOOLS or not all(
            isinstance(t, str) and TOOL.match(t) and isinstance(f, dict) and 1 <= len(f) <= BIND_ARGS
            and all(isinstance(x, str) and 1 <= len(x) <= 64 and isinstance(k, str) and BIND_KEY.match(k)
                    for x, k in f.items()) for t, f in b.items()):
        return [f"context.bind: {{Werkzeug: {{Feld: Schlüssel der Karte}}}}, höchstens {BIND_TOOLS} Werkzeuge "
                f"mit je 1 bis {BIND_ARGS} Feldern."]
    errs = [] if "view" in a else ["context.bind ohne view: Werkzeuge kommen aus einer Sicht."]
    p = a.get("panel")
    if not isinstance(p, dict) or check_panel(p):
        return errs                     # ein kaputtes Bedienfeld meldet check_panel selbst
    for g in p.get("groups") or []:
        for t in g.get("tiles") or []:
            for f in sorted((set(t.get("fixed") or {}) | set(t.get("preset") or {})) & set(b.get(t["tool"]) or {})):
                errs.append(f"Kachel {t['id']}: {f} kommt schon vom Ort (context.bind).")
    return errs


def check_board(b, a):
    """Die Tafel (§2k). Ob das Werkzeug liest und was es braucht, weiß erst das Gateway."""
    if not isinstance(b, dict) or set(b) - {"tool", "fields", "refresh_s"}:
        return ["board: {tool, fields: [{key, label, unit}], refresh_s}."]
    errs = [] if "view" in a else ["board ohne view: Die Werte kommen aus einem Werkzeug einer Sicht."]
    tool, c = b.get("tool"), a.get("context")
    if not (isinstance(tool, str) and TOOL.match(tool)):
        errs.append("board.tool: der Name eines lesenden Werkzeugs der Sicht.")
    elif not (isinstance(c, dict) and isinstance(c.get("bind"), dict) and tool in c["bind"]):
        errs.append(f"board.tool: {tool} bekommt keinen Wert vom Ort. Nenne es in context.bind.")
    low, high, _ = BOARD_REFRESH
    r = b.get("refresh_s", low)
    if isinstance(r, bool) or not isinstance(r, int) or not low <= r <= high:
        errs.append(f"board.refresh_s: eine ganze Zahl von {low} bis {high} (Sekunden).")
    fs = b.get("fields")
    if not isinstance(fs, list) or not 1 <= len(fs) <= BOARD_FIELDS or not all(
            isinstance(f, dict) and not set(f) - {"key", "label", "unit"} and isinstance(f.get("key"), str)
            and BOARD_KEY.match(f["key"]) and _text(f.get("label"), BOARD_LABEL)
            and ("unit" not in f or _text(f["unit"], BOARD_UNIT)) for f in fs):
        errs.append(f"board.fields: 1 bis {BOARD_FIELDS} Werte {{key, label (bis {BOARD_LABEL} Zeichen), "
                    f"unit (bis {BOARD_UNIT} Zeichen, freiwillig)}}.")
    elif len({f["key"] for f in fs}) != len(fs):
        errs.append("board.fields: jeder Wert nur einmal.")
    return errs


def takes_card(a, kind):
    """Nimmt dieser Assistent eine Karte dieser Art?"""
    c = a.get("context") if isinstance(a, dict) else None
    return isinstance(c, dict) and kind in (c.get("kinds") or [])


def needs_card(a):
    """Spricht dieser Assistent nur mit einer Karte? Ein kaputtes Feld heißt ja (geschlossen)."""
    c = a.get("context") if isinstance(a, dict) else None
    return c is not None and (not isinstance(c, dict) or c.get("required", False) is not False)


def problems(a):
    """Die Sätze von oaap.ai.assistants, dazu: als Kontext nur ein Team."""
    errs = check(a)
    v = a.get("visibility") if isinstance(a, dict) else None
    if not errs and v.get("scope") == "context" and set(v["context"]) != {CONTEXT_FIELD}:
        errs.append(f"visibility: als Kontext gibt es nur {CONTEXT_FIELD} "
                    f"(z. B. {{\"{CONTEXT_FIELD}\": \"service\"}}).")
    return errs
