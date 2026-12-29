"""Chat -- der Plattform-Chat (RFC-0074 Stufen 2 und 3, I-41 Schritt 4).

Assistenten (oaap.ai.assistants 0.1) mit den Werkzeugen je einer Sicht des
MCP-Gateways, ein Modell über das KI-Gateway, der Verlauf als Datei.

    Browser --Sitzung--> Chat               (die Plattform gibt die Zusicherung an DIESE Instanz)
    Chat --via-Tür auf der eigenen Seite--> MCP-Gateway --> App      (als die Person, Verfahren A)
    Chat --Destination ki--> KI-Gateway --> Modell                   (der Schlüssel bleibt auf der Plattform)
    Chat --via-Tür /platform/ai/via/<gw>/--> KI-Gateway --> Modell  (0.16.0, RFC-0104 §4: ohne Destination,
                                                                     Client-Schlüssel + Zusicherung der Person)

- Ein Assistent hat keine Rechte (D1): jeder Werkzeugaufruf läuft als die
  Person, die gerade schreibt; die Sicht begrenzt die Werkzeuge, die App die Daten.
- Wer welchen Assistenten sieht und pflegt, sagt store.py (D4).
- Der Browser treibt die Schleife (D7): jede Runde ist eine eigene Anfrage
  mit frischer Zusicherung. Die App speichert keine Zusicherung (§5.3) und
  hat keinen Rückfall auf einen eigenen Zugang (§5.2).
- Ein Werkzeug, das nicht liest, läuft erst nach Bestätigung, jedes Mal (D6);
  dem Gateway sagt der Chat das mit `X-OAAP-Confirmed: yes` (§5.6).
- `/name …` holt einen Prompt der Sicht (MCP prompts/get) als Nachricht.
- Antworten werden im Browser als Markdown dargestellt, ```mermaid als Diagramm
  (static/markdown.js, Mermaid mitgeliefert, nichts von außen geladen).
- „Einrichtung prüfen“ (0.3.0) nennt, welches Teil fehlt und was der nächste Schritt ist.
- Ansichten von MCP Apps (0.4.0, RFC-0075): bei Assistenten mit `views: true` zeigt
  der Chat die Ansicht eines Tools über den Sandbox-Proxy auf seiner zweiten
  Herkunft (`/ui-sandbox`, Manifest 0.13); Aufrufe aus der Ansicht laufen über
  dieselben Türen, schreibende nur nach Zustimmung im Chat (D4).
- Der Verlauf liegt unter /data, je Person ein Ordner; nur sie liest ihn.

Nur Standardbibliothek.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import shlex
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs as url_qs, unquote, urlparse as url_parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import authz_client
import bescheid
import board
import codes
import documents
import images
import keep
import kipunkte
import loop
import panel
import place
import qr
import reader
import store
import wait
import workspace
from sameorigin import OriginGuard

VERSION = "0.58.0"
PORT = int(os.environ.get("PORT", "8000"))
DATA = os.environ.get("CHAT_DATA_DIR", "/data")
CLIENT_KEY = (os.environ.get("OAAP_MCP_CLIENT_KEY") or "").strip()
CLIENT_URL = (os.environ.get("OAAP_MCP_CLIENT_URL") or "").strip()
KI_URL = (os.environ.get("OAAP_DESTINATION_KI_URL") or "").strip()
# 0.16.0 (RFC-0104 §4, Manifest 0.18 `ai_client`): ohne Destination ki erreicht der Chat
# das KI-Gateway seines Mandanten über eine via-Tür auf der eigenen Seite -- wie das
# MCP-Gateway (Verfahren A): Client-Schlüssel und Zusicherung der Person, beide nötig.
AI_CLIENT_KEY = (os.environ.get("OAAP_AI_CLIENT_KEY") or "").strip()
AI_CLIENT_URL = (os.environ.get("OAAP_AI_CLIENT_URL") or "").strip()
AI_GATEWAY = (os.environ.get("CHAT_AI_GATEWAY") or "").strip()
# 0.55.0 (RFC-0166 §6): der Ereignisdienst des Mandanten; ohne ihn bietet der Chat kein Bescheidgeben an
EVENTS = {k: (os.environ.get("OAAP_EVENTS_" + k) or "").strip() for k in ("URL", "KEY", "SECRET")}
EVENTS_PATH = "/oaap/events"
SANDBOX_ORIGINS = [o.strip() for o in (os.environ.get("OAAP_UI_SANDBOX_ORIGINS") or "").split(",")
                   if o.strip()]
OWN_ORIGINS = [o.strip() for o in (os.environ.get("OAAP_INSTANCE_NAMES") or "").split(",") if o.strip()]
# Hinter einem Edge nennt die Plattform die Namen mit http (so bedient sie der Knoten);
# der Browser sieht sie mit https. Erlaubte Eltern der Sandbox sind beide Formen.
OWN_ORIGINS = list(dict.fromkeys(OWN_ORIGINS + ["https://" + o[7:] for o in OWN_ORIGINS
                                                if o.startswith("http://")]))
UI_EXTENSION = "io.modelcontextprotocol/ui"
UI_MIME = "text/html;profile=mcp-app"
MODEL_TIMEOUT = int(os.environ.get("CHAT_MODEL_TIMEOUT", "240"))
ASSERTION = "X-OAAP-User-Assertion"
NO_ASSERTION = ("Keine Zusicherung der Plattform für diese Anfrage. Entweder kommt sie "
                "nicht aus einer Anmeldung (ein Schlüssel statt einer Sitzung), oder dem "
                "Knoten fehlt sein Zusicherungsschlüssel -- das sieht der Betreiber mit "
                "'oaap status' und behebt es mit 'oaap update'.")
ACT_ASSERTION = "X-OAAP-Act-Assertion"
MCP_VERSION = "2025-11-25"
# 0.36.3: die Regel des Sandbox-Proxys als Kopfzeile -- die Ansicht im inneren iframe
# erbt sie, ohne dass ihr eigener Text etwas daran ändert. Dieselbe Regel wie strictCsp()
# in static/sandbox.html; test_chat.py vergleicht beide.
SANDBOX_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
               "img-src data: blob:; font-src data:; media-src data: blob:; connect-src 'none'; "
               "frame-src 'none'; child-src 'none'; worker-src 'none'; object-src 'none'; "
               "base-uri 'none'; form-action 'none'")
MAX_BODY = 64_000
MAX_TEXT = 4_000
PERSON = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
CONV = re.compile(r"^[a-z0-9]{12}$")
COMMAND = re.compile(r"^/([A-Za-z0-9_.-]{1,64})(?:\s+(.*))?$", re.S)
WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")

# Was ein Assistent aus der Konfiguration erbt, wenn CHAT_ASSISTANT es nicht nennt.
DEFAULTS = {
    "id": "assistent", "title": "Assistent",
    "greeting": "Hallo! Ich kann für dich in den angebundenen Anwendungen nachsehen.",
    "system": ("Du bist der Assistent eines kleinen Betriebs. Antworte kurz und auf Deutsch. "
               "Daten kennst du nur aus den Werkzeugen -- erfinde nichts. Fehlt für ein "
               "Werkzeug eine Angabe, frag nach, statt sie zu raten."),
    "model": "standard", "visibility": {"scope": "tenant"}, "owner": "tenant", "commands": False,
}


def configured_assistant():
    """(Assistent, Fehler) aus CHAT_ASSISTANT -- oder None, wenn nichts gesetzt ist."""
    raw = (os.environ.get("CHAT_ASSISTANT") or "").strip()
    if not raw:
        return None
    try:
        a = dict(DEFAULTS, **json.loads(raw))
    except (ValueError, TypeError):
        return dict(DEFAULTS), ["CHAT_ASSISTANT ist kein JSON-Objekt."]
    return a, store.problems(a)


CONFIGURED = configured_assistant()
SETUP_ERRORS = list(CONFIGURED[1]) if CONFIGURED else []
try:
    MODEL_EXTRA = json.loads(os.environ.get("CHAT_MODEL_EXTRA") or "{}")
    assert isinstance(MODEL_EXTRA, dict)
except (ValueError, AssertionError):
    MODEL_EXTRA = {}
    SETUP_ERRORS.append("CHAT_MODEL_EXTRA ist kein JSON-Objekt.")
# 0.8.0 (RFC-0101 §2, W1): die Ampel des Gesprächs. Die Person sagt, was sie eingeben
# wird; der Chat nimmt nur Modelle und Sichten bis zu dieser Farbe und schickt sie als
# X-OAAP-Light an beide Gateways, die dann ebenfalls ablehnen. Sie verschärft die
# Decke des Schlüssels, lockert sie nie -- ein Schutz vor Versehen, keine Kontrolle.
LIGHTS = ("green", "yellow", "red")
LIGHT_RANK = {x: i for i, x in enumerate(LIGHTS)}
LIGHT_WORDS = {"green": "grün", "yellow": "gelb", "red": "rot"}
LIGHT_HEADER = "X-OAAP-Light"
_DL = (os.environ.get("CHAT_DEFAULT_LIGHT") or "").strip().lower()
# D5: grün ist die Vorgabe; der Mandant darf gelb vorgeben (Demo, Schulung), rot nie.
DEFAULT_LIGHT = _DL if _DL in ("green", "yellow") else "green"


def templates_url():
    """0.19.0 (RFC-0117 §3.5): die Seite „Assistenten“ des Portals (aus OAAP_PORTAL_URL,
    runtime 2.38) -- dort legt der tenant_admin Assistenten aus Vorlagen an. '' ohne."""
    from urllib.parse import urlsplit
    u = urlsplit((os.environ.get("OAAP_PORTAL_URL") or "").strip())
    return f"{u.scheme}://{u.netloc}/assistenten" if u.scheme in ("https", "http") and u.netloc else ""
if _DL and _DL not in ("green", "yellow"):
    SETUP_ERRORS.append(f"CHAT_DEFAULT_LIGHT kennt nur green oder yellow, nicht „{_DL[:20]}“ "
                        "(rot ist nie die Vorgabe) -- es gilt grün.")
# 0.40.0 (RFC-0102 D13): was in diesem Chat überhaupt in eine Nachricht darf. Leer = alle Arten;
# sonst nur die genannten, „none“ = keine. Ein Tippfehler öffnet nichts.
_IN = [x.strip().lower() for x in (os.environ.get("CHAT_INPUTS") or "").split(",") if x.strip()]
INPUTS_ALLOWED = set(store.assistants.INPUTS) & set(_IN) if _IN else set(store.assistants.INPUTS)
if set(_IN) - set(store.assistants.INPUTS) - {"none"}:
    SETUP_ERRORS.append("CHAT_INPUTS kennt nur " + ", ".join(store.assistants.INPUTS)
                        + " oder none. Was es nicht kennt, erlaubt es nicht.")


# 0.41.0 (D11): so viel Platz haben die Bilder einer Person, in MB. Unlesbar oder 0 = die Vorgabe.
_MB = (os.environ.get("CHAT_FILES_MB") or "").strip()
_MB_OK = _MB.isdigit() and 0 < int(_MB) <= 100_000
FILES_QUOTA = (int(_MB) if _MB_OK else 200) * 1_000_000
if _MB and not _MB_OK:
    SETUP_ERRORS.append("CHAT_FILES_MB ist eine ganze Zahl ab 1 -- es gelten 200 MB.")


def may_input(a, kind):
    """Der Assistent erlaubt es UND der Mandant hat es nicht abgeschaltet."""
    return kind in INPUTS_ALLOWED and store.assistants.allows(a, kind)


STORE = store.Store(os.path.join(DATA, "assistants.json"), CONFIGURED)
AUTHZ = authz_client.Authz(app=None)


class Stop(Exception):
    """Eine Runde endet mit einem Satz für die Person; das Gespräch bleibt, wie es war."""

    def __init__(self, text, status=502):
        super().__init__(text)
        self.text, self.status = text, status


# ------------------------------------------------------------------ Verlauf

_LOCKS, _LOCKS_GUARD = {}, threading.Lock()


def conv_lock(person, cid):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault((person, cid), threading.Lock())


def person_dir(person):
    return os.path.join(DATA, "people", person)


def conv_path(person, cid):
    return os.path.join(person_dir(person), cid + ".json")


# 0.26.0: Launchpad -- jede Person ordnet ihre Assistenten und Arbeitsräume selbst (Symbol aus
# einer festen Auswahl, Farbe aus einer festen Palette, Gruppe als freier Name). Liegt im Chat je
# Person (people/<p>/launchpad.json; der Name passt nicht auf CONV, ist also kein Gespräch).
LP_ICONS = store.assistants.PANEL_ICONS      # 0.39.0: dieselbe Auswahl wie im Bedienfeld (RFC-0160)
LP_COLORS = store.assistants.PANEL_COLORS
LP_KINDS = ("assistants", "workspaces")
LP_MAX = 300                     # Einträge je Art
LP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def launchpad_path(person):
    return os.path.join(person_dir(person), "launchpad.json")


def load_launchpad(person):
    try:
        with open(launchpad_path(person), encoding="utf-8") as f:
            doc = json.load(f)
    except (FileNotFoundError, ValueError):
        doc = {}
    return {k: doc.get(k) if isinstance(doc.get(k), dict) else {} for k in LP_KINDS}


def set_launchpad(person, kind, item, icon=None, color=None, group=None):
    """Setzt Symbol, Farbe und Gruppe eines Eintrags; leere Werte nehmen ihn heraus. Wirft
    ValueError mit einem Satz. Gibt das ganze Launchpad zurück."""
    if kind not in LP_KINDS:
        raise ValueError("Art: assistants oder workspaces.")
    item = str(item or "").strip()
    if not LP_ID.match(item):
        raise ValueError("Unbekannte Kennung.")
    icon = str(icon or "").strip()
    color = str(color or "").strip()
    group = " ".join(str(group or "").split())[:40]
    if icon and icon not in LP_ICONS:
        raise ValueError("Dieses Symbol gibt es nicht.")
    if color and color not in LP_COLORS:
        raise ValueError("Diese Farbe gibt es nicht.")
    lp = load_launchpad(person)
    entry = {k: v for k, v in (("icon", icon), ("color", color), ("group", group)) if v}
    if entry:
        if item not in lp[kind] and len(lp[kind]) >= LP_MAX:
            raise ValueError(f"Höchstens {LP_MAX} Einträge.")
        lp[kind][item] = entry
    else:
        lp[kind].pop(item, None)
    os.makedirs(person_dir(person), exist_ok=True)
    path = launchpad_path(person)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(lp, f, ensure_ascii=False)
    os.replace(tmp, path)
    return lp


# 0.30.0: Freigaben (Jörg, D1-D4) -- statt jeden schreibenden Aufruf einzeln zu bestätigen,
# erlaubt die Person EIN Werkzeug in einer Reichweite: dieses Gespräch, dieser Assistent, dieser
# Arbeitsraum. Löschende Werkzeuge (destructiveHint) nur für das Gespräch. Bis zum Widerruf; jede
# Freigabe ist am Aufruf zu sehen und in der Liste zu pausieren oder zu löschen.
GRANT_SCOPES = ("conversation", "assistant", "workspace")
GRANT_MAX = 200
TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


def grants_path(person):
    return os.path.join(person_dir(person), "grants.json")


def load_grants(person):
    try:
        with open(grants_path(person), encoding="utf-8") as f:
            doc = json.load(f)
    except (FileNotFoundError, ValueError):
        doc = {}
    return [g for g in doc.get("grants") or [] if isinstance(g, dict) and g.get("scope") in ("assistant", "workspace")]


def save_grants(person, grants):
    os.makedirs(person_dir(person), exist_ok=True)
    path = grants_path(person)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"grants": grants[-GRANT_MAX:]}, f, ensure_ascii=False)
    os.replace(tmp, path)


def find_grant(person, conv, tool, destructive):
    """Die Freigabe, unter der dieses Werkzeug in diesem Gespräch ohne Klick läuft, oder None."""
    for g in conv.get("grants") or []:
        if g.get("tool") == tool and not g.get("paused"):
            return dict(g, scope="conversation")
    if destructive or conv.get("card"):
        return None                     # D2: Löschen höchstens für das Gespräch; RFC-0164 D8: an einem Ort ebenso
    ws = (conv.get("workspace") or {}).get("id")
    for g in load_grants(person):
        if g.get("tool") != tool or g.get("paused"):
            continue
        if g["scope"] == "assistant" and g.get("target") == conv.get("assistant"):
            return g
        if g["scope"] == "workspace" and ws and g.get("target") == ws:
            return g
    return None


def add_grant(person, conv, tool, scope, destructive, assistant_title=""):
    """Legt eine Freigabe an (oder findet die gleiche). Gibt sie zurück oder None, wenn die
    Reichweite hier nicht geht (Arbeitsraum ohne Arbeitsraum, Löschen über das Gespräch hinaus)."""
    if scope not in GRANT_SCOPES or not TOOL_RE.match(tool or ""):
        return None
    if (destructive or conv.get("card")) and scope != "conversation":
        return None
    ws = conv.get("workspace") or {}
    if scope == "workspace" and not ws.get("id"):
        return None
    new = {"id": "g" + secrets.token_hex(6), "tool": tool, "created": now(), "paused": False}
    if scope == "conversation":
        have = [g for g in conv.setdefault("grants", []) if g.get("tool") == tool]
        if have:
            have[0]["paused"] = False
            return dict(have[0], scope="conversation")
        conv["grants"].append(new)
        return dict(new, scope="conversation")
    target = conv.get("assistant") if scope == "assistant" else ws["id"]
    title = assistant_title if scope == "assistant" else (ws.get("title") or ws["id"])
    grants = load_grants(person)
    for g in grants:
        if g["scope"] == scope and g.get("target") == target and g.get("tool") == tool:
            g["paused"] = False
            save_grants(person, grants)
            return g
    new.update(scope=scope, target=target, title=str(title)[:120])
    grants.append(new)
    save_grants(person, grants)
    return new


def load_conv(person, cid):
    try:
        with open(conv_path(person, cid), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def save_conv(person, conv, touch=True):
    os.makedirs(person_dir(person), exist_ok=True)
    if touch:
        conv["updated"] = now()
    path = conv_path(person, conv["id"])
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(conv, f, ensure_ascii=False)
    os.replace(tmp, path)


# 0.27.0: Status je Gespräch -- setzt nur die Person (Jörg, D1); fehlt er, gilt „open“
STATUSES = ("open", "question", "waiting", "done")


def conv_status(c):
    s = c.get("status")
    return s if s in STATUSES else "open"


def active_hours(c, limit=400):
    """Die Stunden (UTC, „YYYY-MM-DDTHH“), in denen im Gespräch geschrieben wurde -- für den
    Kalender (an jedem aktiven Tag, D: Jörg); der Browser rechnet sie in seine Zeitzone um."""
    seen = []
    for at in [c.get("created")] + [m.get("at") for m in c.get("messages") or [] if isinstance(m, dict)]:
        h = str(at or "")[:13]
        if len(h) == 13 and h not in seen:
            seen.append(h)
    return seen[-limit:]


def list_convs(person):
    out = []
    try:
        names = os.listdir(person_dir(person))
    except FileNotFoundError:
        return out
    for n in names:
        if n.endswith(".json") and CONV.match(n[:-5]):
            c = load_conv(person, n[:-5])
            if c:
                out.append({"id": c["id"], "title": c.get("title") or "Neues Gespräch",
                            "assistant": c.get("assistant"), "updated": c.get("updated", ""),
                            "created": c.get("created", ""), "workspace": c.get("workspace"),
                            "private": bool(c.get("private")), "status": conv_status(c),
                            "card": {k: c["card"][k] for k in ("id", "title")} if c.get("card") else None,
                            "news": bool(c.get("news")),
                            "hours": active_hours(c)})
    return sorted(out, key=lambda c: c["updated"], reverse=True)


def deliver_notice(person, cid, text):
    """0.55.0 (RFC-0166 §6): der feste Satz und die Markierung. Läuft gerade eine Runde, später noch einmal."""
    lock = conv_lock(person, cid)
    if not lock.acquire(blocking=False):
        return False
    try:
        conv = load_conv(person, cid)
        if conv is None:
            return None
        conv["notices"] = (conv.get("notices") or [])[-49:] + [{"text": text, "at": now(), "after": len(conv["messages"]) - 1}]
        conv["news"] = True
        save_conv(person, conv)
        return True
    finally:
        lock.release()


def seen_news(person, cid):
    """Die Person hat das Gespräch geöffnet: Die Markierung geht weg, die Reihenfolge der Leiste bleibt."""
    lock = conv_lock(person, cid)
    if lock.acquire(timeout=2):
        try:
            conv = load_conv(person, cid)
            if conv and conv.pop("news", None):
                save_conv(person, conv, touch=False)
        finally:
            lock.release()


NOTES = bescheid.Post(os.path.join(DATA, "bescheide.json"), EVENTS["URL"], EVENTS["KEY"], EVENTS["SECRET"], deliver_notice)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------- MCP über die via-Tür

_MCP, _MCP_GUARD = {}, threading.Lock()     # (Person, Gateway, Sicht) -> Sitzungs-ID, nie eine Zusicherung


def gateway_for(name):
    gws = gateway_list()
    hit = [g for g in gws if g.get("name") == name] if name else (gws if len(gws) == 1 else [])
    if not hit:
        raise Stop(f"Gateway {name or '(keins genannt)'} ist nicht in der Liste des Mandanten: "
                   + (", ".join(g.get("name", "?") for g in gws) or "die Liste ist leer") + ".")
    return hit[0]


def gateway_list():
    """Die MCP-Gateways des Mandanten, wie die Plattform sie dieser Instanz nennt."""
    if not (CLIENT_KEY and CLIENT_URL):
        raise Stop("Diese Instanz ist kein MCP-Client (Manifest ohne mcp_client, oder eine "
                   "Generalprobe).")
    req = urllib.request.Request(CLIENT_URL, headers={"Authorization": "Bearer " + CLIENT_KEY})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            doc = json.loads(r.read(1_000_000))
    except urllib.error.HTTPError as exc:
        raise Stop(f"Die Plattform antwortete {exc.code} auf die Gateway-Liste.") from None
    except (OSError, ValueError) as exc:
        raise Stop(f"Gateway-Liste nicht gelesen: {type(exc).__name__}") from None
    if not isinstance(doc, dict) or doc.get("v") != 1 or not isinstance(doc.get("gateways"), list):
        raise Stop("Die Gateway-Liste hat eine unbekannte Form.")
    return [g for g in doc["gateways"] if isinstance(g, dict) and g.get("name")]


def mcp_post(url, msg, session, assertion, assistant_id, confirmed=False, light="", ws="", board_read=False):
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "Authorization": "Bearer " + CLIENT_KEY, ACT_ASSERTION: assertion,
               "X-OAAP-Assistant": assistant_id}
    if light:
        headers[LIGHT_HEADER] = light
    if ws:
        headers[workspace.WS_HEADER] = ws      # 0.22.0 (RFC-0121): die Ablagetür des Gateways
    if confirmed:
        headers["X-OAAP-Confirmed"] = "yes"
        if isinstance(confirmed, str):
            headers["X-OAAP-Consent"] = confirmed     # 0.30.0: click | grant:<Reichweite>
    if board_read:
        headers["X-OAAP-Board"] = "yes"           # 0.50.0 (RFC-0165 §4.1): das Gateway zählt ohne Person
    if session:
        headers["Mcp-Session-Id"] = session
        headers["MCP-Protocol-Version"] = MCP_VERSION
    req = urllib.request.Request(url, data=json.dumps(msg).encode(), headers=headers,
                                 method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as exc:
        resp = exc
    except OSError as exc:
        raise Stop(f"Die Tür zum MCP-Gateway ist nicht erreichbar ({type(exc).__name__}).") from None
    raw = resp.read(4_000_000)
    msgs = []
    if resp.headers.get("Content-Type", "").startswith("text/event-stream"):
        for block in raw.decode("utf-8", "replace").split("\n\n"):
            data = [ln[6:] for ln in block.split("\n") if ln.startswith("data: ")]
            if data:
                try:
                    msgs.append(json.loads("\n".join(data)))
                except ValueError:
                    pass
    elif raw.strip():
        try:
            msgs.append(json.loads(raw))
        except ValueError:
            pass
    return resp.status, resp.headers.get("Mcp-Session-Id") or session, msgs


class McpWay:
    """Die Sicht eines Assistenten, als die Person dieser Anfrage."""

    def __init__(self, person, assertion, assistant, light="", ws=""):
        if not assistant.get("view"):
            # 0.18.0 (RFC-0116 D9): ein Satz statt eines KeyError, an jeder Tür
            raise Stop("Dieser Assistent hat keine Sicht und darum keine Werkzeuge, "
                       "Befehle oder Ansichten.", 400)
        self.light = light if light in LIGHT_RANK else ""
        self.ws = ws if workspace.WS_ID.match(ws or "") else ""
        self.views = bool(assistant.get("views"))
        gw = gateway_for(assistant.get("gateway") or "")
        self.url = f'{gw["via"]}/{assistant["view"]}'
        # 0.7.0: ob die Sitzung Ansichten (MCP Apps) angesagt hat, gehört zum Schlüssel --
        # sonst erbte ein Assistent mit Ansichten die Sitzung eines ohne auf derselben Sicht.
        self.key = (person, gw["name"], assistant["view"], self.views, self.ws)
        self.assertion = assertion
        # 0.9.0 (RFC-0097): die Revision, die spricht, steht in der Messzeile des Gateways.
        self.aid = assistant["id"] + (f'@{assistant["rev"]}' if assistant.get("rev") else "")

    def _open(self):
        status, sess, msgs = mcp_post(self.url, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": MCP_VERSION,
                       "capabilities": ({"extensions": {UI_EXTENSION: {"mimeTypes": [UI_MIME]}}}
                                        if self.views else {}),
                       "clientInfo": {"name": "oaap-chat", "version": VERSION}}},
            "", self.assertion, self.aid, light=self.light, ws=self.ws)
        if status == 401:
            raise Stop("Die Plattform hat dich am MCP-Gateway nicht erkannt (401). Lade die "
                       "Seite neu und versuche es noch einmal.", 401)
        if status != 200 or not sess:
            # Ab Gateway 0.7.3 nennt die 403 den Grund (Profil, Zugang, Ampel) -- weitergeben.
            said = next((str((m.get("error") or {}).get("message") or "") for m in msgs
                         if isinstance(m, dict) and m.get("error")), "")
            raise Stop(f"Das MCP-Gateway hat keine Sitzung eröffnet ({status})"
                       + (f": {said}" if said else "."))
        mcp_post(self.url, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sess,
                 self.assertion, self.aid, light=self.light, ws=self.ws)
        with _MCP_GUARD:
            _MCP[self.key] = sess
        return sess

    def rpc(self, method, params, confirmed=False, board_read=False):
        with _MCP_GUARD:
            sess = _MCP.get(self.key)
        for attempt in (0, 1):
            sess = sess or self._open()
            status, _, msgs = mcp_post(self.url, {"jsonrpc": "2.0", "id": 2, "method": method,
                                                  "params": params}, sess, self.assertion,
                                       self.aid, confirmed, light=self.light, ws=self.ws,
                                       board_read=board_read)
            if status in (400, 404) and attempt == 0:     # Sitzung unbekannt oder abgelaufen
                sess = None
                continue
            if status == 401:
                raise Stop("Die Plattform hat dich am MCP-Gateway nicht erkannt (401).", 401)
            if status != 200:
                # 0.8.0: eine 403 nennt den Grund (z. B. die Ampel des Gesprächs) -- weitergeben.
                said = next((str((m.get("error") or {}).get("message") or "") for m in msgs
                             if isinstance(m, dict) and m.get("error")), "")
                raise Stop(f"Das MCP-Gateway antwortete {status} auf {method}"
                           + (f": {said}" if said else "."))
            return msgs
        raise Stop("Das MCP-Gateway hat die Sitzung zweimal nicht angenommen.")

    def result(self, method, field):
        for m in self.rpc(method, {}):
            if isinstance(m.get("result"), dict):
                return m["result"].get(field) or []
            if "error" in m:
                raise Stop(f"Das MCP-Gateway lehnte {method} ab: "
                           + str((m["error"] or {}).get("message", "")))
        raise Stop(f"Das MCP-Gateway hat auf {method} nicht geantwortet.")

    def tools(self):
        return self.result("tools/list", "tools")

    def prompts(self):
        return self.result("prompts/list", "prompts")

    def call(self, name, args, confirmed=False):
        return loop.result_text(self.rpc("tools/call", {"name": name, "arguments": args},
                                         confirmed))

    def call_raw(self, name, args, confirmed=False, limit=loop.MAX_RAW):
        """(Text für das Modell, CallToolResult für eine Ansicht)."""
        msgs = self.rpc("tools/call", {"name": name, "arguments": args}, confirmed)
        return loop.result_text(msgs), loop.raw_result(msgs, limit)

    def look(self, name, args):
        """Ein lesender Aufruf für eine Tafel (0.50.0): nie bestätigt, vom Gateway ohne Person gezählt."""
        return loop.raw_result(self.rpc("tools/call", {"name": name, "arguments": args}, board_read=True))

    def read(self, uri):
        """resources/read als die Person -- das Gateway liefert nur Freigegebenes."""
        for m in self.rpc("resources/read", {"uri": uri}):
            if isinstance(m.get("result"), dict):
                return m["result"]
            if "error" in m:
                raise Stop(f"{uri}: " + str((m["error"] or {}).get("message", "abgelehnt")), 403)
        raise Stop(f"{uri}: keine Antwort.")

    def prompt(self, name, args):
        for m in self.rpc("prompts/get", {"name": name, "arguments": args}):
            if isinstance(m.get("result"), dict):
                return m["result"].get("messages") or []
            if "error" in m:
                raise Stop(f"/{name}: " + str((m["error"] or {}).get("message", "abgelehnt")))
        raise Stop(f"/{name}: keine Antwort.")


# --------------------------------------------------------------- das Modell

NO_MODEL_WAY = ("Keine Destination ki zugeordnet und kein KI-Gateway über die Plattform erreichbar -- "
                "der Chat erreicht kein Modell. (Portal: Seite der Instanz, Reiter Netz & Adressen, "
                "Destinationen, „Zuordnen“; oder ein KI-Gateway im Mandanten installieren, ab Plattform "
                "mit Manifest 0.18)")
NO_GRANT = "im KI-Gateway fehlt die Freigabe für diesen Chat"


class ModelWay:
    """Wohin die Fragen an das Modell gehen (RFC-0104 §4): `destination` (die Destination ki,
    wie bis 0.15.0) oder `gateway` (die via-Tür eines KI-Gateways des Mandanten)."""

    def __init__(self, kind, base, name, headers=None):
        self.kind, self.base, self.name, self.headers = kind, base.rstrip("/"), name, dict(headers or {})

    @property
    def label(self):
        return ("Destination ki" if self.kind == "destination"
                else f"KI-Gateway {self.name} (via-Tür, ohne Schlüssel)")

    def request(self, path, data=None, headers=None, method=None):
        h = dict(self.headers)
        h.update(headers or {})
        return urllib.request.Request(self.base + path, data=data, headers=h, method=method)

    def refused(self, code):
        """Der Satz zu einer Ablehnung (401/403) -- je nach Weg ein anderer Grund."""
        if self.kind == "destination":
            return "der Schlüssel der Destination ki ist ungültig oder widerrufen"
        if code == 403:
            return NO_GRANT
        return ("die Plattform ließ den Ruf nicht durch: die Anmeldung ist älter als fünf Minuten "
                "(Seite neu laden) oder der Client-Schlüssel der Instanz fehlt")


def ai_gateways():
    """Die KI-Gateways des Mandanten (GET OAAP_AI_CLIENT_URL), oder Stop."""
    req = urllib.request.Request(AI_CLIENT_URL, headers={"Authorization": "Bearer " + AI_CLIENT_KEY,
                                                         "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            doc = json.loads(r.read(1_000_000))
    except urllib.error.HTTPError as exc:
        raise Stop(f"Die Plattform antwortete {exc.code} auf die Liste der KI-Gateways.") from None
    except (OSError, ValueError) as exc:
        raise Stop(f"Liste der KI-Gateways nicht gelesen: {type(exc).__name__}") from None
    if not isinstance(doc, dict) or doc.get("v") != 1 or not isinstance(doc.get("gateways"), list):
        raise Stop("Die Liste der KI-Gateways hat eine unbekannte Form.")
    return [g for g in doc["gateways"] if isinstance(g, dict) and isinstance(g.get("name"), str)]


def model_way(assertion):
    """Welchen Weg der Chat zum Modell nimmt (RFC-0104 §4), oder Stop mit dem Grund:
    1. eine Destination ki, die der Instanz zugeordnet ist -- wie bisher (eine Wahl von Hand gewinnt);
    2. sonst genau ein KI-Gateway in der Liste des Mandanten -- seine via-Tür;
    3. mehrere -- das nennt CHAT_AI_GATEWAY; ohne den Wert sagt der Chat es."""
    if KI_URL:
        return ModelWay("destination", KI_URL, "ki")
    if not (AI_CLIENT_KEY and AI_CLIENT_URL):
        raise Stop(NO_MODEL_WAY)
    gws = ai_gateways()
    names = ", ".join(g["name"] for g in gws)
    if AI_GATEWAY:
        hit = [g for g in gws if g["name"] == AI_GATEWAY]
        if not hit:
            raise Stop(f"CHAT_AI_GATEWAY nennt das KI-Gateway {AI_GATEWAY}, aber im Mandanten gibt es "
                       + (f"nur: {names}." if gws else "keins."))
    elif len(gws) == 1:
        hit = gws
    elif not gws:
        raise Stop("Keine Destination ki zugeordnet, und im Mandanten ist kein KI-Gateway installiert "
                   "-- der Chat erreicht kein Modell.")
    else:
        raise Stop(f"Im Mandanten gibt es mehrere KI-Gateways ({names}); die Einstellung "
                   "CHAT_AI_GATEWAY der Instanz nennt keins.")
    via = str(hit[0].get("via") or "")
    if not via:
        raise Stop(f"Die Plattform nennt für das KI-Gateway {hit[0]['name']} keine via-Tür.")
    if not assertion:
        raise Stop(NO_ASSERTION, 401)
    return ModelWay("gateway", via, hit[0]["name"],
                    {"Authorization": "Bearer " + AI_CLIENT_KEY, ACT_ASSERTION: assertion})


def model_ready():
    """Hat der Chat überhaupt einen Weg zum Modell (ohne die Liste zu fragen)?"""
    return bool(KI_URL or (AI_CLIENT_KEY and AI_CLIENT_URL))


POINTS_RATE_HEADER = "X-OAAP-Points-Rate"


def ask_model(assistant, person_name, msgs, tools, light="", assertion="", context="", pics=None, docs=None):
    way = model_way(assertion)
    d = datetime.now()
    today = WEEKDAYS[d.weekday()] + d.strftime(", %d.%m.%Y")
    system = (assistant["system"] + f"\n\nHeute ist {today}. Du sprichst mit {person_name}. "
              "Werkzeuge, die etwas ändern, laufen erst, wenn die Person zustimmt.")
    if context:
        system += "\n\n" + context          # 0.22.0 (RFC-0121 §5.2): der Arbeitsraum
    body = dict(MODEL_EXTRA, model=assistant["model"], stream=False,
                messages=[{"role": "system", "content": system}] + loop.for_model(msgs, pics, docs))
    body.setdefault("temperature", 0.2)
    if tools:
        body["tools"] = tools
    headers = {"Content-Type": "application/json"}
    if light in LIGHT_RANK:
        headers[LIGHT_HEADER] = light
    req = way.request("/chat/completions", data=json.dumps(body).encode(), headers=headers, method="POST")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=MODEL_TIMEOUT) as r:
            rate = r.headers.get(POINTS_RATE_HEADER, "")
            reply = json.loads(r.read(4_000_000))
    except urllib.error.HTTPError as exc:
        said = exc.read(2000).decode("utf-8", "replace")
        try:
            said = json.loads(said).get("error", {}).get("message") or said
        except (ValueError, AttributeError):
            pass
        why = f" -- {way.refused(exc.code)}" if way.kind == "gateway" and exc.code in (401, 403) else ""
        raise Stop(f"Das KI-Gateway antwortete {exc.code}: {str(said)[:200]}{why}") from None
    except TimeoutError:
        raise Stop(f"Das Modell hat in {MODEL_TIMEOUT} s nicht geantwortet.") from None
    except (OSError, ValueError) as exc:
        raise Stop(f"Das KI-Gateway ist nicht erreichbar ({type(exc).__name__}).") from None
    try:
        msg = loop.model_message(reply)
    except ValueError as exc:
        raise Stop(str(exc)) from None
    msg["seconds"] = round(time.monotonic() - t0, 1)
    # 0.36.0 (RFC-0155 Stufe 2): was das KI-Gateway über den Verbrauch sagt -- nie geschätzt
    used = kipunkte.usage_of(reply, rate)
    if used:
        msg["usage"] = used
    return msg


# ---------------------------------------------------------------- eine Runde

def command_args(prompt, rest):
    """`/name …` -> Argumente des Prompts: `a=1 b="zwei Worte"`, sonst der Rest für das eine."""
    names = [a.get("name") for a in prompt.get("arguments") or [] if isinstance(a, dict)]
    rest = (rest or "").strip()
    if not rest:
        return {}
    try:
        words = shlex.split(rest)
    except ValueError:
        words = rest.split()
    if all("=" in w for w in words):
        return dict(w.split("=", 1) for w in words)
    if len(names) == 1:
        return {names[0]: rest}
    return dict(zip(names, words))


def run_command(way, assistant, msgs, text):
    """Ein Prompt der Sicht wird zu Nachrichten im Gespräch (MCP prompts/get, lesend)."""
    m = COMMAND.match(text)
    if not assistant.get("commands"):
        raise Stop("Dieser Assistent hat keine /Befehle.", 400)
    prompts = {p.get("name"): p for p in way.prompts() if isinstance(p, dict)}
    if m.group(1) not in prompts:
        raise Stop(f"/{m.group(1)} gibt es in dieser Sicht nicht. Vorhanden: "
                   + (", ".join("/" + n for n in sorted(prompts)) or "keine") + ".", 400)
    p = prompts[m.group(1)]
    args = command_args(p, m.group(2))
    missing = [a["name"] for a in p.get("arguments") or []
               if isinstance(a, dict) and a.get("required") and a.get("name") not in args]
    if missing:
        raise Stop(f"/{p['name']} braucht noch: " + ", ".join(missing) + ".", 400)
    added = 0
    for pm in way.prompt(p["name"], args):
        content = pm.get("content") if isinstance(pm, dict) else None
        if isinstance(content, dict) and content.get("type") == "text" \
                and pm.get("role") in ("user", "assistant"):
            msgs.append({"role": pm["role"], "content": content.get("text", "")[:MAX_TEXT * 4],
                         "command": p["name"], "at": now()})
            added += 1
    if not added:
        raise Stop(f"/{p['name']} lieferte keinen Text.")


def ws_of(conv):
    return (conv.get("workspace") or {}).get("id", "")


def filed_path(call):
    try:
        return json.loads(call["function"]["arguments"]).get("path", "")
    except (ValueError, KeyError, TypeError):
        return ""


def ws_call(way, name, args):
    """Ein lesendes Werkzeug der Ablagetür, als die Person -> dict oder None."""
    msgs = way.rpc("tools/call", {"name": name, "arguments": args})
    for m in msgs:
        res = m.get("result") if isinstance(m, dict) else None
        if isinstance(res, dict):
            if res.get("isError"):
                return None
            if isinstance(res.get("structuredContent"), dict):
                return res["structuredContent"]
            try:
                return json.loads(loop.result_text([m]))
            except ValueError:
                return None
    return None


def workspace_context(way):
    """§5.2: Arbeitsraum, Ablagen, Stand und die letzten Protokolleinträge -- einmal am Anfang."""
    info = ws_call(way, "workspace_info", {})
    if not info:
        return ("Dieses Gespräch läuft in einem Arbeitsraum, den das MCP-Gateway gerade nicht "
                "nennt; die Werkzeuge store_* sagen, was geht.")
    state = ws_call(way, "store_read", {"path": info.get("state")}) if info.get("state") else None
    log = ws_call(way, "store_read", {"path": info.get("log"), "lines": workspace.MAX_LOG_LINES}) \
        if info.get("log") else None
    return workspace.context_text(info, state, log)


def workspace_command(person, person_name, assertion, assistant, conv, text):
    """/stand, /abschluss, /ablegen im Arbeitsraum (RFC-0121 §5.2, §5.3). True = erledigt."""
    m = COMMAND.match(text)
    if not m or m.group(1) not in workspace.OWN or not ws_of(conv):
        return False
    way = McpWay(person, assertion, assistant, conv_light(conv), ws_of(conv))
    info = ws_call(way, "workspace_info", {})
    if not info:
        raise Stop("Das MCP-Gateway nennt diesen Arbeitsraum gerade nicht.", 400)
    msgs = conv["messages"]
    if m.group(1) == "stand":
        msgs.append({"role": "user", "content": workspace.stand_prompt(info), "command": "stand",
                     "at": now()})
    elif m.group(1) == "abschluss":
        msgs.append({"role": "user", "command": "abschluss", "at": now(), "content":
                     workspace.abschluss_prompt(info, conv.get("title") or "Gespräch", person_name,
                                                bool(conv.get("private")))})
    else:
        home = f"{info.get('home')}:{info.get('state', '').split(':', 1)[-1].rsplit('/', 1)[0]}"
        try:
            call, note = workspace.filing(conv, m.group(2), home, assistant.get("title") or "Assistent",
                                          person_name, (conv.get("workspace") or {}).get("title", ""),
                                          sum(1 for x in msgs if x.get("by") == "chat"))
        except workspace.Refused as exc:
            raise Stop(str(exc), 400) from None
        call["note"] = note
        msgs.append({"role": "assistant", "by": "chat", "content": "", "tool_calls": [call],
                     "command": "ablegen", "at": now()})
    return True


def step(person, person_name, assertion, assistant, conv, decision):
    """Eine Runde: erst offene Werkzeugaufrufe (frische Zusicherung), dann ein Modellzug.

    Gibt den Zustand zurück: `confirm` (eine Bestätigung fehlt), `more` (das
    Modell will Werkzeuge -- der Browser fragt die nächste Runde an), `wait` (ein
    Werkzeug wartet, der Browser fragt /wait) oder `done`.
    """
    if conv.get("waiting"):
        return "wait"
    msgs = conv["messages"]
    effects = conv.setdefault("effects", {})
    way = None
    scan = codes.scanned(conv)          # 0.40.0: nach einem Scan fragt der Chat trotz Freigabe
    for c in loop.pending_calls(msgs):
        name = c["function"]["name"]
        args, bad = loop.call_args(c)
        placed = {}
        if not bad and c.get("by") != "chat":       # 0.46.0 (RFC-0164 §5): was der Ort festlegt, setzt der Server ein
            args, placed, bad = place.merge(assistant, conv, name, args)
            c["placed"] = placed
        eff = "write" if c.get("by") == "chat" else effects.get(name)
        destructive = name in (conv.get("destructive") or [])
        decided = bool(decision and decision.get("call") == c["id"])
        grant = (find_grant(person, conv, name, destructive)
                 if eff not in (None, "read") and not bad and c.get("by") != "chat" and not decided
                 and not scan else None)
        if conv.get("tells") and name == bescheid.NAME:
            result, note = "Fehler: " + bad if bad else NOTES.ask(person, conv, args), {}    # 0.55.0: ein Werkzeug des Chats
        elif eff is None:
            result, note = f"Fehler: Ein Werkzeug {name} gibt es in dieser Sicht nicht.", {}
        elif bad:
            result, note = "Fehler: " + bad, {}
        elif eff != "read" and not decided and not grant:
            conv["confirm"] = {"call": c["id"], "name": name, "effect": eff, "arguments": args,
                               "destructive": destructive,
                               "scopes": [] if scan or c.get("by") == "chat" else
                               ["conversation"] if destructive or conv.get("card") else
                               ["conversation", "assistant"] + (["workspace"] if ws_of(conv) else [])}
            if c.get("by") != "chat":
                # 0.33.0 (RFC-0154 §2.2): der Satz der Karte aus Titel, Feldnamen und Argumenten
                conv["confirm"]["says"] = loop.confirm_says((conv.get("says") or {}).get(name), args, placed)
                if scan:
                    conv["confirm"]["scan"] = scan          # "code" oder "image": der Satz der Karte
            if c.get("by") == "chat":
                shown, note = workspace.confirm_view(c, c.get("note", ""))
                conv["confirm"].update(arguments=shown, note=note, by="chat")
            return "confirm"
        elif eff == "read" and name in (conv.get("waits") or {}):
            wait.begin(conv, c["id"], name, args, conv["waits"][name])     # 0.54.0 (RFC-0166 §5)
            return "wait"
        elif eff != "read" and not grant and not decision.get("ok"):
            result, note = loop.REFUSED, {"confirmed": False}
        else:
            made = None
            if eff != "read" and decided and decision.get("grant") and c.get("by") != "chat" and not scan:
                made = add_grant(person, conv, name, str(decision.get("grant")), destructive,
                                 assistant.get("title") or "")
            consent = False if eff == "read" else ("grant:" + grant["scope"] if grant else "click")
            way = way or McpWay(person, assertion, assistant, conv_light(conv), ws_of(conv))
            if assistant.get("views") and name in conv.get("ui", {}):
                result, raw = way.call_raw(name, args, confirmed=consent)
                note = {"view": conv["ui"][name]["resourceUri"], "raw": raw, "arguments": args}
            else:
                result, note = way.call(name, args, confirmed=consent), {}
            if eff != "read":
                note["confirmed"] = True
            g = grant or made
            if g:
                note["grant"] = {"id": g["id"], "scope": g["scope"], "new": bool(made and not grant)}
        msgs.append(dict({"role": "tool", "tool_call_id": c["id"], "name": name,
                          "content": result, "at": now()}, **note))
        conv.pop("confirm", None)
        if c.get("by") == "chat":
            # 0.22.0 (RFC-0121 §5.3): das Ablegen macht der Chat -- kein Modellzug danach
            ok_ = note.get("confirmed") and not str(result).startswith("Fehler")
            msgs.append({"role": "assistant", "by": "chat", "at": now(), "content":
                         ("Abgelegt: " + filed_path(c) + "." if ok_ else
                          "Nicht abgelegt." if note.get("confirmed") is False else
                          "Nicht abgelegt: " + str(result)[:400])})
            return "done"
    if loop.model_turns_since_user(msgs, wait.FREE_TURNS) >= loop.MAX_MODEL_TURNS:
        # 0.29.0 (Jörg): eine Pause, kein Abbruch -- der Satz ist der des Chats (by: chat, geht
        # nie ans Modell); „Weitermachen“ schickt „Mach weiter.“ und gibt die nächsten Schritte frei
        msgs.append({"role": "assistant", "by": "chat", "pause": True, "at": now(), "content":
                     f"Ich habe {loop.MAX_MODEL_TURNS} Schritte gemacht und bin noch nicht fertig. "
                     "Soll ich weitermachen?"})
        return "done"
    if assistant.get("view"):
        way = way or McpWay(person, assertion, assistant, conv_light(conv), ws_of(conv))
        listed = way.tools()
        if ws_of(conv) and "ws_context" not in conv:
            conv["ws_context"] = workspace_context(way)
    else:
        listed = []          # 0.18.0 (RFC-0116 D9): ohne Sicht keine Werkzeuge, kein Gateway
    conv["bound"] = place.bound(assistant, conv.get("card"), listed)
    tools, effects_now = loop.tools_for_model(place.for_round(listed, conv["bound"]))
    conv["tells"] = NOTES.on and bescheid.offered(conv, listed)
    if conv["tells"]:
        tools.append(bescheid.tool([w["subject"] for w in NOTES.of(person, conv["id"])]))
    effects.clear()
    effects.update(effects_now)
    conv["destructive"] = sorted(t["name"] for t in listed if isinstance(t, dict) and isinstance(t.get("name"), str)
                                 and (t.get("annotations") or {}).get("destructiveHint") is True)
    # 0.33.0 (RFC-0154): was die Karte über die nicht lesenden Werkzeuge braucht -- vom Gateway
    conv["says"] = {t["name"]: loop.tool_desc(t) for t in listed if isinstance(t, dict)
                    and isinstance(t.get("name"), str) and effects_now.get(t["name"]) != "read"}
    conv["ui"] = loop.ui_map(listed) if assistant.get("views") else {}
    conv["waits"] = wait.declared(listed)
    model = conv_model(conv, assistant)
    system = (assistant.get("system") or "") + ("\n\n" + place.for_model(conv["card"]) if conv.get("card") else "")
    reply = ask_model(dict(assistant, model=model, system=system), person_name, msgs, tools, conv_light(conv), assertion,
                      conv.get("ws_context", ""), *attachments(person, conv, assistant, model, assertion))
    reply["at"] = now()
    if assistant.get("rev"):
        reply["rev"] = assistant["rev"]       # für Bewertungen (RFC-0101 Stufe 2)
        # 0.10.0: die Umstände dieser Antwort, wie sie damals waren -- ein später geänderter
        # Assistent darf eine alte Bewertung nicht einem anderen Modell zuschreiben.
        reply["light"] = conv_light(conv)
    # 0.36.0: das Modell, das wirklich gefragt wurde (seit dem Spar-Hinweis kann es das des
    # Gesprächs sein, nicht das des Assistenten)
    reply["model"] = model
    for c in reply.get("tool_calls") or []:       # 0.46.0: der Verlauf zeigt gleich, was der Ort dazugibt
        args, bad = loop.call_args(c)
        c["placed"] = {} if bad else place.merge(assistant, conv, c["function"]["name"], args)[1]
    msgs.append(reply)
    if reply.get("usage"):
        try:
            kipunkte.record(person_dir(person), assistant.get("id") or "", assistant.get("title") or "",
                            model, reply["usage"])
        except OSError as exc:
            print(f"Verbrauch nicht geschrieben: {type(exc).__name__}", file=sys.stderr)
        if reply["usage"].get("points") is not None and "saving" not in conv and not reply.get("tool_calls"):
            conv["saving"] = saving_for(conv, assistant, model, assertion, len(msgs) - 1)
    return "more" if reply.get("tool_calls") else "done"


def attachments(person, conv, assistant, model, assertion):
    """(Bilder, Dokumente), die dieser Modellzug mitbekommt (RFC-0102 §4). Gefragt wird jedes
    Mal: Schalter, Mandant und Modell können sich seit dem Hochladen geändert haben."""
    kinds = {k for k in images.KINDS + (documents.KIND,) if may_input(assistant, k)}
    if not kinds or not images.named(conv):
        return {}, {}
    models, _err = ki_models(assertion)
    facts = next((m for m in models if m["id"] == model), {})
    msgs, where = conv["messages"], (person_dir(person), conv["id"])
    return (images.for_model(msgs, *where, kinds) if kinds & set(images.KINDS) and facts.get("vision") is True else {},
            documents.for_model(msgs, *where, documents.limit(facts.get("context"))[1])
            if documents.KIND in kinds else {})


def reads(docs, model, assertion):
    """0.42.0 (D18): "" oder der Satz, warum diese Dokumente nicht zu diesem Modell passen."""
    models, err = ki_models(assertion)
    if err:
        return err
    most = documents.limit(next((m for m in models if m["id"] == model), {}).get("context"))[0]
    chars = sum(d["chars"] for d in docs)
    return "" if chars <= most else (f"Das Modell {model} nimmt höchstens {most} Zeichen aus Dokumenten, das sind {chars}. "
                                     "Es ist nichts abgeschickt.")


def sees(model, assertion):
    """(Versteht das Modell Bilder?, Satz, wenn nicht). Nur ein ausdrückliches Ja des
    KI-Gateways zählt (D4)."""
    models, err = ki_models(assertion)
    if err:
        return None, err
    if next((m for m in models if m["id"] == model), {}).get("vision") is True:
        return True, ""
    return False, f"Das Modell {model} versteht keine Bilder. Es ist nichts abgeschickt."


def conv_model(conv, assistant):
    """0.36.0 (RFC-0155 §7): das Modell dieses Gesprächs -- das des Assistenten, außer die
    Person hat nach dem Spar-Hinweis gewechselt (nur sie; der Chat wechselt nie selbst, D10)."""
    return str(conv.get("model") or assistant.get("model") or "")


def saving_for(conv, assistant, model, assertion, index):
    """Einmal je Gespräch prüfen, ob ein Modell deutlich weniger Punkte kostet und nichts
    aufgibt. Gibt den Hinweis (mit dem Index der Antwort, unter der er steht) oder {}."""
    models, _err = ki_models(assertion)
    hint = kipunkte.saving_hint(models, model, bool(assistant.get("view")), conv_light(conv))
    return dict(hint, index=index) if hint else {}


# -------------------------------------------------------------------- Seite

PAGE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page.html")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
# Nur diese Dateien, nie ein Pfad aus der Anfrage (kein Weg aus dem Ordner hinaus).
# 0.13.0: die Darstellung liegt in static/md, Kopie aus lib/mdview (check-shared.py).
STATIC = {"md/markdown.js": "application/javascript; charset=utf-8",
          "md/view.js": "application/javascript; charset=utf-8",
          "md/mermaid.min.js": "application/javascript; charset=utf-8",
          # 0.40.0 (RFC-0102): Codes lesen, geladen beim ersten Scan
          "scan/worker.js": "application/javascript; charset=utf-8",
          "scan/zxing.js": "application/javascript; charset=utf-8",
          "scan/zxing_reader.wasm": "application/wasm",
          # 0.42.0 (RFC-0102 Stufe 3): Text aus einer PDF, geladen beim ersten Mal
          "doc/worker.js": "application/javascript; charset=utf-8",
          "doc/pdf.min.mjs": "application/javascript; charset=utf-8",
          "doc/pdf.worker.min.mjs": "application/javascript; charset=utf-8",
          # 0.50.0 (RFC-0165): die Seite /ansehen
          "look/look.js": "application/javascript; charset=utf-8",
          "look/lay.js": "application/javascript; charset=utf-8",
          "look/look.css": "text/css; charset=utf-8",
          # 0.17.0: Symbol im Reiter und auf dem Homescreen (iOS braucht PNG ohne Transparenz)
          "favicon.svg": "image/svg+xml", "icon-180.png": "image/png",
          "icon-192.png": "image/png", "icon-512.png": "image/png"}
# 0.17.0: der Name dieses Chats -- Titel des Reiters, Kopf der Leiste und Name auf dem
# Homescreen (Web-App-Manifest, apple-mobile-web-app-title). Vorgabe „Chat“.
TITLE = " ".join((os.environ.get("CHAT_TITLE") or "").split())[:40] or "Chat"


def page_html():
    with open(PAGE_FILE, encoding="utf-8") as f:
        return f.read().replace("__TITLE__", html_escape(TITLE))


# 0.40.0: Der Leser braucht WebAssembly. Ein Worker folgt der Regel SEINER Antwort, also darf es
# nur er; die Regel der Chatseite bleibt, wie sie ist.
SCAN_CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"
# 0.42.0: Der PDF-Leser öffnet fremde Dateien. Er darf rechnen, aber mit niemandem reden.
DOC_CSP = "default-src 'none'; script-src 'self'"
# 0.50.0 (RFC-0165 §5): die Kameraseite lädt nur von hier, spricht nur mit hier und lässt sich nicht einrahmen
LOOK_CSP = ("default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; img-src 'self'%s; "
            "connect-src 'self'%s; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def siblings(names):
    """0.56.0 (RFC-0167): wo die Kameraseite außer hier fragen darf -- bei den Apps desselben Mandanten, für die
    Etiketten aus Assets und (0.57.0) deren Bilder. Der letzte Name ist der automatische, <app>.<mandant>.<knoten>; ohne ihn niemand."""
    m = re.fullmatch(r"(https?)://[a-z0-9-]+((?:\.[a-z0-9-]+)+\.[a-z][a-z0-9-]*)(:\d+)?", names[-1].lower().rstrip("/")) if names else None
    return f" {m[1]}://*{m[2]}{':*' if m[3] else ''}" if m else ""


SEEN = board.Memory(600)            # (Person, Code) -> Fund; gilt nur, solange das Gateway ihn bestätigt
READER = board.Memory(30)           # (Person, Assistent) -> (Assistent, Werkzeuge)
WORKER_CSP = {"scan/worker.js": SCAN_CSP, "doc/worker.js": DOC_CSP}


def page_csp():
    """0.36.2: Auf der Chatseite laufen nur ihre eigenen Skripte -- die Dateien dieser
    Herkunft und der eine Block in page.html, erkannt an seiner Prüfsumme. Ein Skript,
    das je über einen angezeigten Text hineinkäme, startet der Browser nicht. Die Seite
    enthält außer dem Titel keinen fremden Text, die Prüfsumme gilt also nur für uns."""
    sums = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'"
                    for s in re.findall(r"<script>(.*?)</script>", page_html(), re.S))
    return f"script-src 'self' {sums}; object-src 'none'; base-uri 'none'"


def html_escape(t):
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def web_manifest():
    return {"name": TITLE, "short_name": TITLE, "start_url": "./", "scope": "./",
            "display": "standalone", "background_color": "#f7f7f5", "theme_color": "#1d4ed8",
            "icons": [{"src": "static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "static/icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "static/favicon.svg", "sizes": "any", "type": "image/svg+xml"}]}


def own_instance_guess():
    """Der Name dieser Instanz, wie ihn ein Zugangsprofil als @<name> braucht -- geraten.

    Die Plattform nennt der App ihre Adressen (OAAP_INSTANCE_NAMES), nicht ihren
    Namen. Die automatische Adresse ist <app>.<mandant>.<knoten> (im Mandanten
    default <app>.<knoten>); daraus <mandant>-<app>. Nur für einen Hinweis."""
    names = [n.strip() for n in (os.environ.get("OAAP_INSTANCE_NAMES") or "").split(",") if n.strip()]
    for origin in reversed(names):            # die automatischen Adressen stehen hinten
        host = origin.split("://", 1)[-1].split("/")[0].split(":")[0]
        labels = host.split(".")
        if len(labels) >= 4:
            return f"{labels[1]}-{labels[0]}"
    return ""


def _tools_report(person, assertion, a, add):
    """Der MCP-Teil des Einrichtungsberichts; False, wenn danach nichts mehr zu prüfen ist."""
    if not add("client", bool(CLIENT_KEY and CLIENT_URL), "Der Chat darf als MCP-Client handeln",
               "" if CLIENT_KEY and CLIENT_URL else "Die Plattform hat dieser Instanz keinen Client-Schlüssel gegeben.",
               "" if CLIENT_KEY and CLIENT_URL else "Das Manifest erklärt mcp_client; eine Generalprobe bekommt keinen. "
               "Instanz neu ausrollen oder die Plattform aktualisieren (ab 0.1.243)."):
        return False
    try:
        gw = gateway_for(a.get("gateway") or "")
        add("gateway", True, f"Gateway {gw['name']} ist im Mandanten erreichbar")
    except Stop as exc:
        add("gateway", False, "Ein MCP-Gateway im Mandanten", exc.text,
            "Ein MCP-Gateway aus dem Store in diesem Mandanten installieren; nennt der Mandant "
            "mehrere, im Assistenten das Feld gateway setzen.")
        gw = None
    if gw and assertion:
        group = own_instance_guess()
        try:
            n = len(McpWay(person, assertion, a).tools())
            add("view", True, f"Sicht {a['view']} antwortet dir: {n} Werkzeug(e)")
            if not n:
                add("tools", False, "Werkzeuge in der Sicht",
                    "Die Sicht ist leer, oder ihre Werkzeuge liegen über Ampel oder Wirkungsklasse des Profils.",
                    "Auf der Betreiberseite des Gateways: Quelle → „Katalog lesen“, Werkzeuge in die Sicht "
                    "nehmen; die Ampel der Quelle darf nicht über der des Zugangsprofils liegen.")
        except Stop as exc:
            if "Ampel" in exc.text:
                hint = ("Auf der Betreiberseite des Gateways: die Ampel der Quelle senken (Server → "
                        "Ampel) oder beim Zugangsprofil „Ändern“ → Ampel höher.")
            elif "Zugang" in exc.text and "kein Zugangsprofil" not in exc.text:
                hint = (f"Auf der Betreiberseite des Gateways bei der Sicht {a['view']} den Zugang "
                        "„Plattform“ einschalten.")
            elif "403" in exc.text:
                hint = ("Auf der Betreiberseite des Gateways ein Zugangsprofil anlegen oder ändern: Gruppe "
                        + (f"@{group}" if group else "@<Name dieser Instanz>")
                        + (" (vermutet aus der Adresse)" if group else "") + f", Sicht {a['view']}. "
                        f"Die Sicht {a['view']} braucht den Zugang „Plattform“.")
            elif "401" in exc.text:
                hint = "Seite neu laden (die Anmeldung ist älter als fünf Minuten)."
            else:
                hint = f"Gibt es die Sicht {a['view']} im Gateway {gw['name']}?"
            add("view", False, f"Sicht {a['view']} als du", exc.text, hint)
    if gw and assertion:
        doc = gateway_readiness(a.get("gateway") or "", assertion, a["view"])
        if doc and doc.get("state") != "not_for_you":
            for s in doc["servers"]:
                if s.get("state") == "ready":
                    continue
                where = (f"auf „Meine Werkzeuge“ des Gateways ({doc['me']})" if doc.get("me")
                         else "auf „Meine Werkzeuge“ des Gateways (Kachel im Portal)")
                what = ("Der Server hat deinen Zugang abgelehnt." if s["state"] == "credential_rejected"
                        else "Dieser Server braucht deinen eigenen Zugang.")
                add("personal:" + s["server"], False,
                    f"{s['tools']} Werkzeug(e) von {s['server']} noch nicht eingerichtet",
                    what + (" " + s["hint"] if s.get("hint") else ""),
                    ("Den Zugang erneuern " if s["state"] == "credential_rejected" else "Deinen Zugang hinterlegen ")
                    + where + ".")
    elif gw:
        add("view", False, f"Sicht {a['view']} als du", "Keine Zusicherung der Plattform in dieser Anfrage.",
            "Über die Plattform angemeldet öffnen, nicht mit einem Schlüssel.")
    return True


def setup_report(person, assertion, a):
    """Jedes Teil, das dieser Assistent braucht, der Reihe nach -- mit dem nächsten Schritt.

    Prüft echt (eine Runde als die Person, eine Frage an das KI-Gateway), damit der
    Bericht sagt, was IST, nicht was eingestellt sein sollte."""
    items = []

    def add(key, ok, title, detail="", next_=""):
        items.append({"key": key, "ok": ok, "title": title, "detail": detail, "next": next_})
        return ok

    if not a.get("view"):
        # 0.18.0 (RFC-0116 D9): ein Assistent ohne Sicht spricht ohne Werkzeuge
        add("view", True, "Ohne Sicht: dieser Assistent spricht ohne Werkzeuge",
            "Er braucht kein MCP-Gateway und keinen Zugang dort (oaap.ai.assistants 0.7).")
    elif not _tools_report(person, assertion, a, add):
        return items
    if a.get("context") and a.get("manage"):
        # 0.45.0 (RFC-0164): gibt es zu jeder Kartenart eine Karte, die diesen Assistenten öffnet?
        st, doc = gw_cards("GET", "", assertion)
        have = {k["id"]: k for k in doc.get("kinds") or [] if a["id"] in k["assistants"] and k["state"] == "active"}
        kinds = [have[k] for k in a["context"]["kinds"] if k in have]
        bad = [k for k in a["context"]["kinds"] if not any(c["state"] == "active" for c in have.get(k, {}).get("cards", []))]
        add("place", st == 200 and not bad, "Kontextkarten für diesen Assistenten",
            "" if st == 200 and not bad else "Ohne aktive Karte, oder die Kartenart nennt ihn nicht: " + ", ".join(bad)
            if st == 200 else "Das MCP-Gateway nennt keine Karten (ab 0.62.0).",
            "" if st == 200 and not bad else "Unter „Assistenten“ bei „Kontextkarten“ anlegen und den Assistenten dort nennen.")
        if place.binds(a) and a.get("view"):
            # 0.46.0 (§5): ein Werkzeug, dem hier etwas fehlt, bietet der Chat still nicht an -- darum steht es hier
            try:
                bad = place.missing(a, kinds, McpWay(person, assertion, a).tools())
            except Stop as exc:
                bad = [exc.text]
            add("bind", not bad, "Werte des Ortes in Werkzeugen", " ".join(bad[:8]),
                "Im Assistenten unter „Werte des Ortes in Werkzeugen“ oder an der Karte berichtigen; "
                "bis dahin bietet der Chat diese Werkzeuge an solchen Orten nicht an." if bad else "")
        if a.get("board") and a.get("view"):
            # 0.50.0 (RFC-0165): kann die Tafel an jeder Karte lesen?
            try:
                tools = McpWay(person, assertion, a).tools()
                bad = [board.arguments(a, place.keep({"card": {**c, "values": [
                    {"key": x, "title": k["keys"][x]["title"], "value": v} for x, v in c["values"].items()]}, "kind": k}), tools)[1]
                    for k in kinds for c in k["cards"] if c["state"] == "active"]
            except Stop as exc:
                bad = [exc.text]
            bad = list(dict.fromkeys(x for x in bad if x))
            add("board", not bad, "Tafel an der Maschine", " ".join(bad[:5]),
                "Im Assistenten das Feld board oder an der Karte den Wert berichtigen." if bad else "")
    # 0.16.0 (RFC-0104 §4): welcher Weg zum Modell, und was ihm fehlt.
    if not model_ready():
        add("destination", False, "Ein Modell ist angebunden",
            "Dieser Instanz ist keine Destination ki zugeordnet, und die Plattform hat ihr keinen "
            "Zugang zu den KI-Gateways des Mandanten gegeben.",
            "Im Portal: Instanz → Destinationen → beim Bedarf „ki“ eine Destination des Mandanten "
            "zuordnen. Hat der Mandant keine, legt der Betreiber des Knotens eine an (Ziel: ein KI-Gateway, "
            "mit einem Schlüssel nur für den Modellnamen -- Portal → Destinationen, ab Plattform 0.1.244; "
            "sonst oaap destination add). Ohne Destination: ein KI-Gateway im Mandanten installieren und "
            "den Chat neu ausrollen (Manifest 0.18, ai_client).")
        return items
    try:
        way = model_way(assertion)
    except Stop as exc:
        if exc.status == 401:
            add("ai_gateway", False, "Modell über das KI-Gateway des Mandanten", exc.text,
                "Über die Plattform angemeldet öffnen, nicht mit einem Schlüssel.")
        else:
            add("ai_gateway", False, "Modell über das KI-Gateway des Mandanten", exc.text,
                "Mehrere KI-Gateways: in der Konfiguration der Instanz CHAT_AI_GATEWAY auf den Namen "
                "eines davon setzen. Keins: ein KI-Gateway aus dem Store in diesem Mandanten installieren. "
                "Oder im Portal eine Destination ki zuordnen -- die geht immer vor.")
        return items
    if way.kind == "destination":
        add("destination", True, "Ein Modell ist angebunden (Destination ki)",
            "Die Destination ki geht vor; KI-Gateways des Mandanten fragt der Chat dann nicht."
            if AI_CLIENT_KEY and AI_CLIENT_URL else "")
    else:
        add("ai_gateway", True, f"Ein Modell ist angebunden: {way.label}",
            "Der Chat ruft das KI-Gateway über die Plattform, mit seinem Client-Schlüssel und deiner "
            "Zusicherung; einen Schlüssel des KI-Gateways braucht er nicht.")
    req = way.request("/models", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            ids = [m.get("id") for m in (json.loads(r.read(1_000_000)).get("data") or []) if isinstance(m, dict)]
        whose = "der Schlüssel der Destination" if way.kind == "destination" else "dieser Chat"
        add("model", a["model"] in ids, f"Modellname {a['model']} ist am KI-Gateway freigegeben",
            "" if a["model"] in ids else f"Am KI-Gateway erreicht {whose}: " + (", ".join(ids) or "nichts") + ".",
            "" if a["model"] in ids else f"Auf der Seite des KI-Gateways den Modellnamen {a['model']} anlegen "
            + ("und dem Schlüssel der Destination erlauben" if way.kind == "destination"
               else "und der Freigabe dieses Chats (Art client) erlauben")
            + " -- oder im Assistenten einen vorhandenen Namen wählen.")
    except urllib.error.HTTPError as exc:
        if way.kind == "destination":
            add("model", False, "Das KI-Gateway antwortet", f"Antwort {exc.code}.",
                "Der Schlüssel der Destination ist ungültig oder widerrufen: neuen Schlüssel ausstellen und "
                "bei der Destination hinterlegen." if exc.code in (401, 403) else "Läuft das KI-Gateway?")
        elif exc.code == 403:
            group = own_instance_guess()
            add("model", False, f"Das KI-Gateway {way.name} antwortet",
                f"Antwort 403: {NO_GRANT}.",
                "Auf der Seite des KI-Gateways unter Schlüssel eine Freigabe der Art „client“ für diese "
                "Instanz anlegen (" + (f"Name {group}, vermutet aus der Adresse" if group
                                       else "Name dieser Instanz") + ") und ihr die Modellnamen erlauben "
                "-- oder den Aufbau aus dem Profil laufen lassen, der sie anlegt.")
        elif exc.code == 401:
            add("model", False, f"Das KI-Gateway {way.name} antwortet", f"Antwort 401: {way.refused(401)}.",
                "Seite neu laden; hilft das nicht, die Instanz neu ausrollen (Client-Schlüssel).")
        else:
            add("model", False, f"Das KI-Gateway {way.name} antwortet", f"Antwort {exc.code}.",
                "Läuft das KI-Gateway, und kennt es Aufrufe über die via-Tür (RFC-0104)?")
    except (OSError, ValueError) as exc:
        add("model", False, "Das KI-Gateway antwortet", f"Nicht erreicht ({type(exc).__name__}).",
            "Läuft das KI-Gateway, und stimmt das Ziel der Destination?" if way.kind == "destination"
            else f"Läuft das KI-Gateway {way.name}?")
    return items
def ki_models(assertion=""):
    """Die Modellnamen, die der Schlüssel der Destination ki erreicht (0.6.0, L27) --
    oder, ohne Destination, dieser Chat über die via-Tür (0.16.0, RFC-0104 §4).

    Das Formular „Assistent“ bietet nur diese an: ein frei getippter Name
    scheiterte erst beim ersten Gespräch (bec, 18.11.: „chat-default“ war
    angelegt, aber dem Schlüssel nicht erlaubt). Gibt (Liste, Fehlersatz).
    """
    if not model_ready():
        return [], "Dieser Instanz ist keine Destination ki zugeordnet (und kein KI-Gateway über die Plattform)."
    try:
        way = model_way(assertion)
    except Stop as exc:
        return [], exc.text
    req = way.request("/models", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read(1_000_000)).get("data") or []
    except urllib.error.HTTPError as exc:
        return [], (f"Das KI-Gateway lehnt ab (HTTP {exc.code}): {way.refused(exc.code)}."
                    if exc.code in (401, 403) else f"Das KI-Gateway antwortet {exc.code}.")
    except (OSError, ValueError) as exc:
        return [], f"Das KI-Gateway ist nicht erreichbar ({type(exc).__name__})."
    # 0.36.0 (RFC-0155 Stufe 2): dazu die Punkte (Spanne, typische Antwort) und Werkzeuge/Kontext
    out = [dict({"id": m["id"], "light": m.get("oaap_light", ""), "meaning": m.get("oaap_light_meaning", "")},
                **kipunkte.model_entry(m))
           for m in data if isinstance(m, dict) and isinstance(m.get("id"), str)]
    return out, ""


def gateway_views(gateway, assertion):
    """Die Sichten, die die Person aus diesem Chat öffnen kann (0.6.1) -- die
    Suchhilfe im Formular „Assistent“. Fragt das Gateway über die via-Tür
    (GET …/_views, MCP-Gateway ab 0.14.0); die Verwaltung des Mandanten
    bekommt dort auch die übrigen Sichten mit Grund. Gibt (Gateway, Liste, alle?, Fehlersatz)."""
    try:
        gw = gateway_for(gateway or "")
    except Stop as exc:
        return "", [], False, exc.text
    if not assertion:
        return gw["name"], [], False, "Keine Zusicherung der Plattform in dieser Anfrage -- über die Plattform angemeldet öffnen."
    req = urllib.request.Request(gw["via"] + "/_views", headers={
        "Accept": "application/json", "Authorization": "Bearer " + CLIENT_KEY, ACT_ASSERTION: assertion})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            doc = json.loads(r.read(1_000_000))
    except urllib.error.HTTPError as exc:
        return gw["name"], [], False, (f"Das Gateway {gw['name']} kennt die Sichtenliste nicht "
                                       "(MCP-Gateway vor 0.14.0?)." if exc.code in (401, 404, 405)
                                       else f"Das Gateway {gw['name']} antwortet {exc.code}.")
    except (OSError, ValueError) as exc:
        return gw["name"], [], False, f"Das Gateway {gw['name']} ist nicht erreichbar ({type(exc).__name__})."
    rows = [v for v in (doc.get("views") or []) if isinstance(v, dict) and isinstance(v.get("name"), str)]
    return gw["name"], rows, bool(doc.get("all")), ""


# ------------------------------------------------- Lesen ohne Modell (I-97 Teil 2)

READ_TTL = 120                          # so lange gelten die gefundenen Quellen einer Person
READ_AID = "chat-lesen"                 # so steht die Lesesicht in der Messzeile des Gateways
_READ = {}
_READ_GUARD = threading.Lock()


def read_sources(person, assertion, fresh=False):
    """(Quellen, Fehlersatz): Hilfe und Wikis, die die Person über ihre Sichten erreicht.

    Fragt jedes Gateway nach den Sichten der Person (/_views) und jede davon nach ihren
    Werkzeugen (tools/list, als die Person). Gemerkt je Person für READ_TTL Sekunden --
    die Lesesicht blättert, und jedes Blättern soll nicht alle Sichten neu fragen."""
    with _READ_GUARD:
        hit = _READ.get(person)
    if hit and not fresh and time.time() - hit[0] < READ_TTL:
        return hit[1], hit[2]
    if not assertion:
        return {"help": None, "wiki": []}, NO_ASSERTION
    try:
        gws = gateway_list()
    except Stop as exc:
        return {"help": None, "wiki": []}, exc.text
    pairs, errs = [], []
    for gw in gws[:4]:
        _g, rows, _all, err = gateway_views(gw["name"], assertion)
        if err:
            errs.append(err)
            continue
        for v in [r for r in rows if r.get("ok") and r.get("tools")][:reader.MAX_VIEWS]:
            try:
                tools = McpWay(person, assertion, {"id": READ_AID, "view": v["name"],
                                                   "gateway": gw["name"]}).tools()
            except Stop as exc:
                errs.append(f"Sicht {v['name']}: {exc.text}")
                continue
            pairs.append((gw["name"], v["name"], [t.get("name") for t in tools if isinstance(t, dict)]))
    srcs = reader.sources(pairs)
    err = "" if (srcs["help"] or srcs["wiki"]) else (" ".join(errs[:2]) or
          "Über deine Sichten erreichst du weder die Hilfe noch ein Wiki. Die Verwaltung des "
          "Mandanten gibt sie frei: die Hilfe kommt von selbst in jede Sicht mit dem Zugang "
          "„Plattform“, ein Wiki mit seinen lesenden Werkzeugen (stores_*).")
    with _READ_GUARD:
        _READ[person] = (time.time(), srcs, err)
    return srcs, err


def read_call(person, assertion, sid, op, args):
    """Ein lesender Aufruf der Lesesicht, als die Person. Gibt die Daten oder Stop."""
    srcs, err = read_sources(person, assertion)
    try:
        kind, src = reader.find(srcs, sid)
        name, clean = reader.call_of(kind, src, op, args)
    except reader.Refused as exc:
        raise Stop(str(exc), 404) from None
    way = McpWay(person, assertion, {"id": READ_AID, "view": src["view"], "gateway": src["gateway"]})
    data, why = reader.result_doc(way.rpc("tools/call", {"name": name, "arguments": clean}))
    if data is None:
        raise Stop(why, 422)
    return reader.tidy(kind, op, data)


def gateway_readiness(gateway, assertion, view):
    """Ist die Sicht dieses Assistenten für die Person eingerichtet? (0.7.0, RFC-0095 §5)

    Fragt das Gateway über die via-Tür (GET …/_readiness, MCP-Gateway ab 0.17.0). Das Gateway
    kennt keine Assistenten; die Zuordnung Assistent → Sicht macht der Chat (D9). Gibt das
    Dokument des Gateways oder None, wenn es die Frage nicht kennt (älteres Gateway)."""
    try:
        gw = gateway_for(gateway or "")
    except Stop:
        return None
    if not assertion:
        return None
    from urllib.parse import quote
    req = urllib.request.Request(gw["via"] + "/_readiness?view=" + quote(view or ""), headers={
        "Accept": "application/json", "Authorization": "Bearer " + CLIENT_KEY, ACT_ASSERTION: assertion})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            doc = json.loads(r.read(1_000_000))
    except (urllib.error.HTTPError, OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and isinstance(doc.get("servers"), list) else None


def conv_light(conv):
    """Die Ampel eines Gesprächs. Ein Gespräch von vor 0.8.0 hat keine: es gilt die Vorgabe."""
    x = (conv or {}).get("light")
    return x if x in LIGHT_RANK else DEFAULT_LIGHT


def ki_ceiling(assertion=""):
    """Die Decke des Schlüssels der Destination ki (GET /v1/usage des KI-Gateways), oder ''.
    Ohne Destination dieselbe Frage über die via-Tür (die Decke der Freigabe des Chats)."""
    try:
        way = model_way(assertion) if model_ready() else None
    except Stop:
        way = None
    if way is None:
        return ""
    req = way.request("/usage", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            c = json.loads(r.read(1_000_000)).get("ceiling")
    except (urllib.error.HTTPError, OSError, ValueError, AttributeError):
        return ""
    return c if c in LIGHT_RANK else ""


def light_report(a, assertion):
    """Wie grün ist dieser Assistent? (RFC-0101 §2.2) Modell und Sicht je mit ihrer Farbe,
    die Farbe, die er braucht (die schlechtere), und die Decke des Schlüssels.

    Die Farben sagen die Gateways selbst: das KI-Gateway je Modellname für den Schlüssel des
    Chats (/v1/models), das MCP-Gateway je Sicht für die Person (/_views). Was dort fehlt,
    bleibt leer -- dann sagt `said`, warum, und die Gateways entscheiden beim Aufruf."""
    models, merr = ki_models(assertion)
    m = next((x for x in models if x["id"] == a.get("model")), None)
    mlight = m["light"] if m and m.get("light") in LIGHT_RANK else ""
    if a.get("view"):
        _gw, rows, _all, verr = gateway_views(a.get("gateway") or "", assertion)
    else:
        rows, verr = [], ""     # ohne Sicht zählt nur das Modell (RFC-0116 D9)
    v = next((x for x in rows if x.get("name") == a.get("view")), None)
    vlight = v.get("light") if v and v.get("light") in LIGHT_RANK else ""
    known = [x for x in (mlight, vlight) if x]
    needs = max(known, key=LIGHT_RANK.get) if known else ""
    ceiling = ki_ceiling(assertion) or max((x["light"] for x in models if x.get("light") in LIGHT_RANK),
                                  key=LIGHT_RANK.get, default="")
    said = merr or verr or ("" if m else f"Der Modellname {a.get('model')} ist für den Schlüssel "
                            "des Chats nicht erreichbar.") or ("" if v else
                            f"Die Sicht {a.get('view')} kennt das Gateway für dich nicht."
                            if a.get("view") else "")
    # 0.41.0 (RFC-0102 §1a): sieht das Modell Bilder, und wenn nicht: welches täte es, höchstens in
    # der Farbe, die dieser Assistent ohnehin braucht
    top = LIGHT_RANK.get(needs, 0)
    other = next((x["id"] for x in models if x.get("vision") is True
                  and LIGHT_RANK.get(x.get("light"), 9) <= top), "")
    return {"model": {"id": a.get("model"), "light": mlight, "vision": (m or {}).get("vision"),
                      "sees": "" if (m or {}).get("vision") is True else other,
                      "docs": documents.limit((m or {}).get("context"))[0]},      # 0.42.0 (D18): Zeichen je Nachricht
            # 0.32.1 (V24): the gateway (from 0.55.1) names the sources that decide the light
            "view": {"name": a.get("view"), "light": vlight,
                     "light_by": [str(x) for x in (v.get("light_by") or [])][:5] if v else []},
            "needs": needs, "ceiling": ceiling, "default": DEFAULT_LIGHT, "said": said}


def light_change_refused(old, new, sure):
    """None, wenn der Wechsel gilt -- sonst (Status, Dokument)."""
    if new not in LIGHT_RANK:
        return 400, {"error": "Eine Ampel ist green, yellow oder red."}
    if LIGHT_RANK[new] > LIGHT_RANK[old] and sure is not True:
        # §2.1: ins Rote nur bewusst -- ein Satz, ein Klick.
        return 409, {"error": "Ein Wechsel zu einer schlechteren Farbe braucht deine Bestätigung.",
                     "confirm": CONFIRM_SAYS[new]}
    return None


CONFIRM_SAYS = {"yellow": "Ich gebe in diesem Gespräch nichts Sensibles ein.",
                "red": "Ich gebe in diesem Gespräch nur Öffentliches ein.", "green": ""}


PUBLIC = ("id", "title", "greeting", "model", "view", "gateway", "visibility", "commands",
          # 0.21.0 (RFC-0119 §6): das Gateway sagt, ob die Werkzeuge von einer entfernten App kamen
          "tools_gone")
TOOLS_GONE_TEXT = ("Die Werkzeuge dieses Assistenten gibt es nicht mehr – die App dahinter wurde "
                   "entfernt. Wer ihn pflegt, kann ihn löschen oder ihm eine andere Sicht geben.")


def public(a, origin, who):
    manage = (origin == "chat" and store.can_manage(a, who)) or (origin == "gateway" and a.get("manage") is True)
    return dict({k: a.get(k) for k in PUBLIC + ("views",)}, origin=origin, manage=manage,
                panel=bool(a.get("panel") and a.get("view")),      # 0.39.0 (RFC-0160)
                board=bool(a.get("board") and a.get("view")),      # 0.50.0 (RFC-0165)
                inputs={k: may_input(a, k) for k in ("codes",) + images.KINDS + (documents.KIND,)},   # 0.40.0 (RFC-0102): was gilt
                place=place.hint(a),                               # 0.45.0 (RFC-0164)
                rev=a.get("rev"), state=a.get("state") or "active")


# ---------------------------------------------- Assistenten im MCP-Gateway (0.9.0)
# RFC-0097 Stufe 1: Die Beschreibung eines Assistenten liegt im MCP-Gateway, neben
# der Sicht, die er nennt -- mit Revisionen. Der Chat bleibt die Laufzeit. Heimat
# ist das Standard-Gateway des Mandanten (gateway_for("")). Solange die alte Datei
# des Chats noch Assistenten hat, bleiben sie hier, bis ein tenant_admin sie
# übernimmt ("Übernehmen"); ein Gateway vor 0.22 kennt keine Assistenten, dann
# bleibt alles wie bisher. Ein Assistent aus CHAT_ASSISTANT bleibt immer (D7).
ASSISTANTS_ONLY = [x.strip() for x in (os.environ.get("CHAT_ASSISTANTS_ONLY") or "").split(",") if x.strip()]
# Hat der Chat einmal gesehen, dass seine Assistenten im Gateway liegen, merkt er es
# sich -- danach fällt er nie mehr still auf die Datei zurück (ein kurz nicht
# erreichbares Gateway darf nicht dazu führen, dass Speichern in der Datei landet).
HOME_MARK = os.path.join(DATA, "assistants.home")
RECORD_FIELDS = ("rev", "state", "manage", "changed_at", "current", "created", "changed_by",
                 "origin")


def clean(a):
    """Ein Assistent im Austauschformat -- ohne die Felder, die das Gateway führt."""
    return {k: v for k, v in a.items() if k not in RECORD_FIELDS}


def gw_assist(method, path, assertion, body=None, base="/_assistants"):
    """(Status, Dokument) von …/_assistants<path> des Standard-Gateways, als die Person.
    Status 0: kein Gateway, keine Zusicherung oder nicht erreichbar."""
    try:
        gw = gateway_for("")
    except Stop:
        return 0, {}
    if not assertion:
        return 0, {}
    req = urllib.request.Request(gw["via"] + base + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Accept": "application/json", "Content-Type": "application/json",
                                          "Authorization": "Bearer " + CLIENT_KEY, ACT_ASSERTION: assertion})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read(4_000_000) or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(200_000) or b"{}")
        except ValueError:
            return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


def gw_ws(method, path, assertion, body=None):
    """(Status, Dokument) von …/_workspaces<path> des Standard-Gateways, als die Person
    (RFC-0121, oaap.work.workspaces §3.1). Status 0: kein Gateway oder nicht erreichbar."""
    try:
        gw = gateway_for("")
    except Stop:
        return 0, {}
    if not assertion:
        return 0, {}
    req = urllib.request.Request(gw["via"] + "/_workspaces" + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Accept": "application/json", "Content-Type": "application/json",
                                          "Authorization": "Bearer " + CLIENT_KEY, ACT_ASSERTION: assertion})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read(4_000_000) or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(200_000) or b"{}")
        except ValueError:
            return exc.code, {}
    except (OSError, ValueError):
        return 0, {}


UNKNOWN_CODE = "Diesen Code kennt der Chat nicht, oder er gilt gerade nicht für dich."


def gw_cards(method, path, assertion, body=None):
    """(Status, Dokument) von …/_cards<path> des Standard-Gateways (RFC-0164). Dort liegen auch die Assistenten."""
    return gw_assist(method, path, assertion, body, "/_cards")


def gw_errors(st, doc):
    if st == 200:
        return []
    errs = doc.get("errors") if isinstance(doc.get("errors"), list) else []
    if not errs and doc.get("error"):
        errs = [str(doc["error"])]
    return errs or [f"Das MCP-Gateway antwortete {st or 'nicht'}."]


def mark_home():
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(HOME_MARK, "w", encoding="utf-8") as f:
            f.write("gateway\n")
    except OSError:
        pass


class Home:
    """Wo die Assistenten dieser Anfrage liegen: im Gateway oder (noch) im Chat."""

    def __init__(self, assertion):
        self.assertion = assertion
        self.local = STORE._read()
        self.mode, self.items, self.grants_known, self.error = "chat", [], None, ""
        marked = os.path.exists(HOME_MARK)
        if marked or (CLIENT_KEY and CLIENT_URL and assertion and not self.local):
            st, doc = gw_assist("GET", "", assertion)
            if st == 200 and isinstance(doc.get("assistants"), list):
                self.mode = "gateway"
                self.items = [a for a in doc["assistants"] if isinstance(a, dict) and a.get("id")]
                self.grants_known = doc.get("grants_known")
                if not marked:
                    mark_home()
            elif marked:
                self.mode = "gateway"
                self.error = ("Die Assistenten liegen im MCP-Gateway, das gerade nicht antwortet"
                              f" ({st or 'nicht erreichbar'}). Es bleibt nur der aus der Konfiguration.")

    def all(self, who):
        """(Assistent, Herkunft config|chat|gateway), die diese Person sieht."""
        out = []
        if CONFIGURED and not CONFIGURED[1]:
            out.append((CONFIGURED[0], "config"))
        ids = {a["id"] for a, _ in out}
        if self.mode == "gateway":
            out += [(a, "gateway") for a in self.items if a["id"] not in ids]
        else:
            out += [(a, o) for a, o in STORE.all() if o == "chat" and a["id"] not in ids
                    and store.can_see(a, who)]
        if ASSISTANTS_ONLY:
            out = [(a, o) for a, o in out if a["id"] in ASSISTANTS_ONLY]
        return out

    def find(self, aid, who):
        return next(((a, o) for a, o in self.all(who) if a["id"] == aid), (None, None))

    def migration_pending(self):
        """Wie viele Assistenten noch in der Datei liegen, wenn das Gateway sie nehmen kann."""
        if not self.local or not (CLIENT_KEY and CLIENT_URL):
            return 0
        st, doc = gw_assist("GET", "", self.assertion)
        return len(self.local) if st == 200 and isinstance(doc.get("assistants"), list) else 0


def rateable(m):
    """Eine Antwort, die man bewerten kann: der Schlusstext einer Runde, von einem Assistenten
    mit Revision (RFC-0101 D8 -- ohne Revision misst ein Stern nichts)."""
    return (m.get("role") == "assistant" and bool(m.get("content")) and not m.get("tool_calls")
            and bool(m.get("rev")))


def stamp_ms(a, b):
    try:
        t = [datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ") for x in (a, b)]
    except (TypeError, ValueError):
        return 0
    return max(0, int((t[1] - t[0]).total_seconds() * 1000))


def tool_lines(conv, msgs):
    """Je Werkzeugaufruf Name, Wirkung, Ausgang -- nie Argumente oder Ergebnisse (§3.2)."""
    effects = conv.get("effects") or {}
    out = []
    for m in msgs:
        if m.get("role") != "tool" or m.get("by") == "person":      # 0.39.0: nicht der Assistent
            continue
        content = str(m.get("content") or "")
        outcome = ("refused" if m.get("confirmed") is False else
                   "error" if content.startswith("Fehler") else "ok")
        eff = effects.get(m.get("name")) or ("read" if "confirmed" not in m else "write")
        out.append({"name": str(m.get("name") or "")[:100], "effect": eff, "outcome": outcome})
    return out[:100]


def rating_body(conv, index, stars, share):
    """(Assistent, Körper für POST …/ratings) oder (None, Satz). `index` None = das Gespräch."""
    msgs = conv["messages"]
    if index is None:
        answers = [i for i, m in enumerate(msgs) if rateable(m)]
        if not answers:
            return None, "In diesem Gespräch gibt es noch keine Antwort, die man bewerten kann."
        i, u = answers[-1], 0
        body = {"scope": "conversation", "round": sum(1 for m in msgs if m.get("role") == "user"),
                "tools": tool_lines(conv, msgs),
                "ms": stamp_ms(msgs[0].get("at"), msgs[-1].get("at"))}
    else:
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(msgs):
            return None, "Diese Antwort gibt es in diesem Gespräch nicht."
        i = index
        if not rateable(msgs[i]):
            return None, ("Sterne gibt es nur für Antworten eines Assistenten mit Revisionen im "
                          "MCP-Gateway (RFC-0101 D8).")
        u = max((k for k in range(i) if msgs[k].get("role") == "user"), default=0)
        body = {"scope": "answer",
                "round": sum(1 for m in msgs[:i] if m.get("role") == "user"),
                "tools": tool_lines(conv, msgs[u:i]),
                "ms": stamp_ms(msgs[u].get("at"), msgs[i].get("at"))}
    ans = msgs[i]
    body.update(rev=ans["rev"], stars=stars, conversation=conv["id"],
                model=ans.get("model") or "", light=ans.get("light") or "")
    if share and stars is not None:
        q = next((codes.said(msgs[k]) for k in range(i, -1, -1) if msgs[k].get("role") == "user"), "")
        body["text"] = {"question": str(q or "")[:8000], "answer": str(ans.get("content") or "")[:8000]}
    return conv.get("assistant") or "", body


# ------------------------------------------------ 0.11.0: Nicht zufrieden (RFC-0101 Stufe 3)
# Der Chat baut den Vorgang, der Browser schickt ihn an /platform/feedback seiner eigenen
# Herkunft -- dort bezeugt die Plattform die Person (§4.3). Der Chat hält keinen Schlüssel
# für Vorgänge und legt nie selbst einen an.
CASE_NUMBER = re.compile(r"^V-\d{4}-\d{4,6}$")
CASE_OUTCOMES = ("accepted", "reopened")      # 0.14.0: was die Person zur Antwort sagt
LINK = re.compile(r"\[([^\]\n]{1,200})\]\((https?://[^)\s]{1,500})\)")
UNHAPPY_Q, UNHAPPY_A, UNHAPPY_E = 4000, 4000, 1500
NO_CALL_IDS = ("Aufruf-Kennungen gehen nicht mit: dieser Mandant führt sie noch nicht (RFC-0098 "
               "Stufe 3). Zeit, Assistent und Revision grenzen die Protokollzeilen ein.")


def final_answer(m):
    return (m.get("role") == "assistant" and bool(m.get("content")) and not m.get("tool_calls")
            and m.get("by") != "chat")


def unhappy_round(conv, index):
    """(i, u) = Antwort und Frage ihrer Runde -- oder (None, Satz). `index` None = die letzte."""
    msgs = conv["messages"]
    if index is None:
        answers = [k for k, m in enumerate(msgs) if final_answer(m)]
        if not answers:
            return None, "In diesem Gespräch gibt es noch keine Antwort."
        i = answers[-1]
    else:
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(msgs) \
                or not final_answer(msgs[index]):
            return None, "Diese Antwort gibt es in diesem Gespräch nicht."
        i = index
    u = max((k for k in range(i) if msgs[k].get("role") == "user"), default=0)
    return i, u


def round_tools(conv, msgs):
    """Je Werkzeugaufruf der Runde: Name, Wirkung, Ausgang -- und, nur für den Dialog der
    Person, Argumente und Ergebnis (D10: sie gehen nur mit Haken je Karte mit)."""
    args = {}
    for m in msgs:
        for c in m.get("tool_calls") or []:
            args[c.get("id")] = loop.full_args(c)
    lines = tool_lines(conv, msgs)
    out, k = [], 0
    for m in msgs:
        if m.get("role") != "tool" or m.get("by") == "person":
            continue
        if k >= len(lines):
            break
        out.append(dict(lines[k], id=str(m.get("tool_call_id") or k),
                        arguments=args.get(m.get("tool_call_id")) or {},
                        result=str(m.get("content") or "")[:3000]))
        k += 1
    return out


def doc_pages(answer, msgs):
    """Hilfeseiten, die die Antwort verlinkt und die ein Hilfe-Werkzeug der Runde geliefert
    hat (help 0.5 `link`) -- was gelesen wurde und nicht gereicht hat."""
    found = "\n".join(str(m.get("content") or "") for m in msgs
                      if m.get("role") == "tool" and "help" in str(m.get("name") or ""))
    out, seen = [], set()
    for title, url in LINK.findall(answer or ""):
        base = url.split("#")[0]
        if base in found and url not in seen:
            seen.add(url)
            out.append({"title": title.strip(), "url": url})
    return out[:20]


def round_files(conv, rnd, base):
    """0.43.0 (RFC-0102 §7): die Anlagen, die die Person mit der Frage der Runde schickte. Von einem
    Dokument gibt es hier nur den Text (D23), und so heißt es dann auch.
    0.44.0 (§5, §6): dazu, was sie aus der Antwort gespeichert hat, und die Ansichten der Runde."""
    m, ans = rnd[0], rnd[-1]
    out, seen = [], set()
    for p in m.get("images") or []:
        out.append({"id": p["id"], "name": p["name"], "type": p["type"], "kind": "image", "size": p["size"]})
    for d in m.get("documents") or []:
        text = documents.get(base, conv["id"], d["id"])
        if text is None:
            continue
        cut = d["total"] > d["chars"]
        note = " (" + ("Text" if d["type"] == "pdf" else "") + (", " if d["type"] == "pdf" and cut else "") \
               + ("Auszug" if cut else "") + ")" if d["type"] == "pdf" or cut else ""
        out.append({"id": d["id"], "name": d["name"][:180] + note, "type": file_type(d["type"], text),
                    "kind": "document", "size": len(text.encode("utf-8"))})
    who = str(conv.get("assistant") or "") + (f"@{ans['rev']}" if ans.get("rev") else "")
    for d in ans.get("kept") or []:
        text = documents.get(base, conv["id"], d["id"])
        if text is not None:
            out.append({"id": d["id"], "name": d["name"], "type": file_type(d["type"], text), "kind": "document",
                        "size": len(text.encode("utf-8")), "origin": "ai", "by": who})
    for x in rnd:
        if x.get("role") == "tool" and x.get("view"):
            e = keep.view_entry(x, False)
            f = {"id": "sha256:" + e["sha256"], "name": f"Ansicht {x.get('name') or ''}.json", "type": keep.VIEW_TYPE,
                 "kind": "view", "size": e["size"], "origin": "view", "call": x.get("tool_call_id")}
            if x.get("arguments"):
                e = keep.view_entry(x, True)
                f["with_args"] = {"id": "sha256:" + e["sha256"], "size": e["size"]}
            out.append(f)
    return [f for f in out if not (f["id"] in seen or seen.add(f["id"]))]


FILE_TYPES = {"text": "text/plain", "pdf": "text/plain", "markdown": "text/markdown", "csv": "text/csv",
              "json": "application/json"}


def file_type(typ, text):
    """Der Typ, zu dem auch die App Vorgänge kommt: „.json“ ohne lesbares JSON ist Text."""
    if typ == "json":
        try:
            json.loads(text)
        except (ValueError, RecursionError):
            typ = "text"
    return FILE_TYPES[typ]


def keep_block(conv, body, base, quota):
    """0.44.0 (RFC-0102 §5): legt einen Block einer Antwort als Datei ab oder nimmt sie wieder weg.
    Der Browser nennt nur Antwort und Nummer; der Inhalt kommt aus der Antwort selbst. -> Satz"""
    i, n, msgs = body.get("index"), body.get("block"), conv["messages"]
    if type(i) is not int or not 0 <= i < len(msgs) or not final_answer(msgs[i]):
        return "Diese Antwort gibt es in diesem Gespräch nicht."
    kept = msgs[i].get("kept") or []
    if body.get("remove") is True:
        msgs[i]["kept"] = [k for k in kept if k["block"] != n]
        return ""
    found = keep.blocks(str(msgs[i]["content"]))
    if type(n) is not int or not 0 <= n < len(found):
        return "Diesen Block gibt es in der Antwort nicht."
    if any(k["block"] == n for k in kept):
        return ""
    if sum(len(m.get("kept") or []) for m in msgs) >= keep.MAX_KEPT:
        return f"Ein Gespräch trägt höchstens {keep.MAX_KEPT} gespeicherte Dateien. Entferne eine, die du nicht mehr brauchst."
    name, typ, text = keep.file_of(*found[n])
    text = documents.clean(text)
    if not text:
        return "In diesem Block steht kein Text."
    raw = text.encode("utf-8")
    sha = hashlib.sha256(raw).hexdigest()
    images.store(base, conv["id"], sha + ".txt", raw, quota)
    names = {k["name"] for m in msgs for k in m.get("kept") or []}
    stem, end = name.rsplit(".", 1)
    name = next(x for x in [name] + [f"{stem} {c}.{end}" for c in range(2, keep.MAX_KEPT + 2)] if x not in names)
    msgs[i]["kept"] = kept + [{"id": "sha256:" + sha, "name": name, "type": typ, "block": n, "at": now()}]
    return ""


def unhappy_prefill(conv, index, base):
    """Was der Dialog vorbelegt: Frage, Antwort, Werkzeuge, Hilfeseiten, Umstände."""
    got = unhappy_round(conv, index)
    if got[0] is None:
        return None, got[1]
    i, u = got
    msgs = conv["messages"]
    ans = msgs[i]
    rnd = msgs[u:i + 1]
    return {"index": i, "round": sum(1 for m in msgs[:i] if m.get("role") == "user"),
            "question": codes.said(msgs[u]) if msgs[u].get("role") == "user" else "",
            "answer": str(ans.get("content") or ""),
            "files": round_files(conv, rnd, base),
            "tools": round_tools(conv, rnd), "doc_pages": doc_pages(ans.get("content"), rnd),
            "rev": ans.get("rev") or None, "model": ans.get("model") or "",
            "light": ans.get("light") or conv_light(conv),
            "from": msgs[u].get("at") or "", "to": ans.get("at") or "",
            "ms": stamp_ms(msgs[u].get("at"), ans.get("at")), "call_ids": None,
            "call_ids_note": NO_CALL_IDS}, ""


def unhappy_case(conv, a, gw_name, body, base):
    """(Dokument für POST /platform/feedback, None) -- oder (None, Satz)."""
    pre, err = unhappy_prefill(conv, body.get("index"), base)
    if pre is None:
        return None, err
    q = str(body.get("question") or "").strip()
    ans = str(body.get("answer") or "").strip()
    exp = str(body.get("expected") or "").strip()
    if not exp:
        return None, "Bitte schreib, was du erwartet hättest."
    if not q and not ans:
        return None, "Frage oder Antwort braucht der Support, mindestens eins."
    if len(q) > UNHAPPY_Q or len(ans) > UNHAPPY_A or len(exp) > UNHAPPY_E:
        return None, (f"Frage und Antwort höchstens je {UNHAPPY_Q} Zeichen, die Erwartung "
                      f"höchstens {UNHAPPY_E}. Bitte kürzen.")
    share = body.get("share_tools") if isinstance(body.get("share_tools"), list) else []
    share = {str(x) for x in share}
    tools = []
    for t in pre["tools"]:
        x = {"name": t["name"], "effect": t["effect"], "outcome": t["outcome"]}
        if t["id"] in share:
            x["arguments"] = t["arguments"]
            x["result"] = t["result"]
        tools.append(x)
    # §7: ohne Haken geht keine Anlage mit; wie viele fehlen, steht im Vorgang, welche nicht
    ticked = {str(x) for x in body["share_files"]} if isinstance(body.get("share_files"), list) else set()
    # §6: die Argumente einer Ansicht nur mit eigenem Haken
    wide = {str(x) for x in body["share_view_args"]} if isinstance(body.get("share_view_args"), list) else set()
    files = []
    for f in pre["files"]:
        if f["id"] in ticked:
            g = f["with_args"] if f["id"] in wide and f.get("with_args") else f
            files.append({"name": f["name"], "type": f["type"], "size": g["size"], "sha256": g["id"][7:],
                          **{k: f[k] for k in ("origin", "by") if f.get(k)}})
    gap = body.get("doc_gap") is True
    fields = {"assistant": a["id"], "rev": pre["rev"], "model": pre["model"], "light": pre["light"],
              "view": a.get("view") or "", "gateway": gw_name, "scope": "answer",
              "round": pre["round"], "from": pre["from"], "to": pre["to"], "ms": pre["ms"],
              "tools": tools, "expected": exp, "doc_gap": gap,
              "doc_pages": pre["doc_pages"] if gap else [],
              "call_ids_note": NO_CALL_IDS, "chat": VERSION}
    # Obergrenze der App Vorgänge (40000 Bytes): zuerst die Ergebnisse kürzen, nie die Namen
    for t in reversed(tools):
        if len(json.dumps(fields, ensure_ascii=False).encode()) <= 36000:
            break
        if "result" in t:
            t["result"] = "(für den Vorgang zu lang, weggelassen)"
    if len(json.dumps(fields, ensure_ascii=False).encode()) > 36000:
        return None, "Die mitgegebenen Werkzeugdaten sind zu groß. Bitte weniger Karten ankreuzen."
    title = f"Nicht zufrieden: {a.get('title') or a['id']} (Runde {pre['round']})"[:200]
    text = (f"Frage:\n{q or '(weggelassen)'}\n\nAntwort:\n{ans or '(weggelassen)'}\n\n"
            f"Erwartet:\n{exp}")
    if pre["files"]:
        text += f"\n\nAnlagen der Runde: {len(files)} mitgegeben, {len(pre['files']) - len(files)} zurückgehalten."
    doc = {"kind": "question", "subkind": "chat-answer", "title": title, "body": text,
           "object": {"kind": "conversation", "id": conv["id"]}, "fields": fields}
    if files:
        doc["attachments"] = files
    if a.get("support_queue"):
        doc["queue"] = a["support_queue"]
    return doc, None


# ------------------------------------------------ 0.39.0: Kacheln und Formulare (RFC-0160)

def panel_view(person, assertion, a, conv=None, light="", doc=None, card=None):
    """{groups} -- oder {groups: [], error}. Verglichen mit den Werkzeugen, die das Gateway jetzt nennt."""
    doc = a.get("panel") if doc is None else doc
    if not doc or not a.get("view"):
        return {"groups": []}
    try:
        tools = McpWay(person, assertion, a, conv_light(conv) if conv else light, ws_of(conv or {})).tools()
    except Stop as exc:
        return {"groups": [], "error": exc.text}
    return {"groups": panel.view(doc, tools, place.bound(a, (conv or {}).get("card") or card, tools))}


def panel_choices(way, a, wanted, tools, card=None):
    """{Feld: {options, more} | {error}} für die Suchhilfen eines Formulars (0.51.0, Stufe 3): die lesenden
    Werkzeuge der Sicht, als die Person. `wanted` ist [(Feld aus panel.split, Auswahl)]. Gleiche Aufrufe laufen einmal."""
    bound, done, out = place.bound(a, card, tools), {}, {}
    for f, c in wanted:
        tool, args, why = panel.choice_tool(c, tools, bound)
        if why:
            out[f["name"]] = {"error": why}
            continue
        key = json.dumps([c["tool"], args], sort_keys=True)
        if key not in done:
            try:
                done[key] = loop.raw_result(way.rpc("tools/call", {"name": c["tool"], "arguments": args}), loop.MAX_RAW_CALL)
            except Stop as exc:
                done[key] = {"isError": True, "content": [{"type": "text", "text": exc.text}]}
        out[f["name"]] = panel.options(c, f, done[key])
    return out


def press(person, assertion, a, conv, body):
    """Ein Druck auf eine Kachel: (Status, Antwort). Kein Modellzug, kein Seiteneingang --
    dieselbe Sicht, dieselbe Person, dieselbe Ampel, dieselbe Zustimmung.

    Der Browser nennt die Kachel, die Werte der offenen Felder und die Prüfsumme dessen, was
    er zeigte. Ein Formular ist selbst die Karte (D3); ein Knopf, der etwas ändert, bekommt
    409 mit der Karte und läuft nach dem Klick oder unter einer Freigabe."""
    if loop.pending_calls(conv["messages"]):
        return 409, {"error": "Erst den offenen Werkzeugaufruf bestätigen oder ablehnen."}
    way = McpWay(person, assertion, a, conv_light(conv), ws_of(conv))
    tools = way.tools()
    t, tool = panel.find(a.get("panel"), tools, str(body.get("tile") or ""))
    if t is None:
        return 409, {"error": "Diese Kachel gibt es nicht mehr.", "stale": True}
    here = place.bound(a, conv.get("card"), tools).get(t["tool"])
    shown, placed = panel.tile_of(t, tool, here), (here or {}).get("values") or {}
    if shown["kind"] == "off":
        return 409, {"error": shown["why"], "stale": True}
    if body.get("digest") != shown["digest"]:
        return 409, {"error": "Das Bedienfeld oder das Werkzeug wurde inzwischen geändert. "
                              "Schau noch einmal hin, bevor du es auslöst.", "stale": True}
    args, errs = panel.arguments(t, shown, body.get("values"), placed)
    if errs:
        return 400, {"errors": errs}
    name, eff, destructive = t["tool"], shown["effect"], shown["destructive"]
    desc = loop.tool_desc(tool)
    consent, grant, made = False, None, None
    if eff != "read" and shown["kind"] == "form":
        consent = "form"
    elif eff != "read":
        grant = find_grant(person, conv, name, destructive)
        if grant:
            consent = "grant:" + grant["scope"]
        elif body.get("ok") is True:
            consent = "click"
            if body.get("grant"):
                made = add_grant(person, conv, name, str(body["grant"]), destructive, a.get("title") or "")
        else:
            return 409, {"confirm": {
                "name": name, "effect": eff, "arguments": args, "destructive": destructive,
                "says": loop.confirm_says(desc, args, placed),
                "scopes": ["conversation"] if destructive or conv.get("card") else
                ["conversation", "assistant"] + (["workspace"] if ws_of(conv) else [])}}
    cid = "p" + secrets.token_hex(4)          # neun Zeichen: manche Anbieter nehmen nur solche Kennungen
    note = {}
    says = loop.confirm_says(desc, args, placed)
    pressed = {"role": "assistant", "by": "person", "content": "", "at": now(),
               "press": {"label": shown["label"], "fields": says["fields"] + [[k + " (von diesem Ort)", v] for k, v in says.get("place", [])], "more": says["more"],
                         "say": panel.sentence(t, tool, args)},
               # das Modell liest den Aufruf ohne die Werte des Ortes, sonst ahmt es das Feld nach
               "tool_calls": [dict({"id": cid, "type": "function", "function": {
                   "name": name, "arguments": json.dumps({k: v for k, v in args.items() if k not in placed}, ensure_ascii=False)}},
                   **({"placed": placed} if placed else {}))]}
    if not conv.get("title"):
        conv["title"], conv["title_from"] = shown["label"], "press"     # bis zur ersten Nachricht
    waits = wait.declared([tool]).get(name)
    if waits:                                 # 0.54.0: auch eine Kachel wartet zu Ende
        conv["messages"].append(pressed)
        wait.begin(conv, cid, name, args, waits)
        save_conv(person, conv)
        return 200, dict(view_of(conv), state="wait")
    try:
        msgs = way.rpc("tools/call", {"name": name, "arguments": args}, consent)
        result, raw = loop.result_text(msgs), loop.raw_result(msgs, loop.MAX_RAW_CALL)
        blocks = panel.readable(raw)
        if blocks:
            note["shown"] = blocks
        ui = loop.tool_ui(tool)
        if a.get("views") and ui:
            note.update(view=ui["resourceUri"], raw=loop.raw_result(msgs), arguments=args)
    except Stop as exc:
        # Der Aufruf ging hinaus: Er steht im Verlauf, auch wenn die Antwort ausblieb.
        result = "Fehler: " + exc.text + ("" if eff == "read" else
                                          " Ob die Aktion angekommen ist, ist offen -- bitte nachsehen.")
    if eff != "read":
        note["confirmed"] = True
    g = grant or made
    if g:
        note["grant"] = {"id": g["id"], "scope": g["scope"], "new": bool(made)}
    conv["messages"] += [pressed, dict({"role": "tool", "by": "person", "tool_call_id": cid, "name": name, "content": result,
                                        "at": now()}, **note)]
    save_conv(person, conv)
    return 200, dict(view_of(conv), pressed=not result.startswith("Fehler"))


def unfinished(conv):
    """0.54.0: Dem Modell fehlt ein Zug, und niemand ist am Zug -- die Seite ging mittendrin zu."""
    if conv.get("confirm") or conv.get("waiting") or not conv["messages"]:
        return False
    m = conv["messages"][-1]
    return m.get("role") == "user" or (m.get("role") == "tool" and m.get("by") != "person") or bool(loop.pending_calls(conv["messages"]))


def view_of(conv):
    """Was der Browser zeigt -- ohne eigene Vermerke, die er nicht braucht."""
    shown = []
    used = kipunkte.per_answer(conv["messages"])
    for i, m in enumerate(conv["messages"]):
        x = {k: m[k] for k in ("role", "content", "name", "confirmed", "seconds", "at", "command",
                               "tool_call_id", "stars", "codes", "images", "documents", "kept", "waited") if k in m}
        if rateable(m):
            x["rate"] = True
        if m.get("view"):
            x["view"] = m["view"]
        if m.get("tool_calls"):
            x["calls"] = [{"name": c["function"]["name"],
                           # das Ablegen trägt das ganze Gespräch -- gezeigt wird Ziel und Umfang
                           "arguments": workspace.confirm_view(c, "")[0] if c.get("by") == "chat"
                           else loop.full_args(c), "placed": list(c.get("placed") or {})} for c in m["tool_calls"]]
        if m.get("by") in ("chat", "person"):
            x["by"] = m["by"]
        for k in ("press", "shown"):          # 0.39.0: Druck auf eine Kachel, lesbares Ergebnis
            if m.get(k):
                x[k] = m[k]
        if m.get("pause"):
            x["pause"] = True
        if m.get("grant"):
            x["grant"] = m["grant"]
        if i in used:
            x["usage"] = used[i]
        shown.append(x)
    saving = conv.get("saving") or {}
    return {"id": conv["id"], "title": conv.get("title") or "Neues Gespräch",
            # 0.36.0 (RFC-0155 §7): Punkte des Gesprächs, gewähltes Modell, Spar-Hinweis (einmal)
            "usage": kipunkte.of_conversation(conv["messages"]), "model": conv.get("model") or "",
            "saving": saving if saving.get("model") and not saving.get("dismissed") else None,
            "assistant": conv.get("assistant"), "messages": shown, "confirm": conv.get("confirm"),
            "notices": conv.get("notices") or [], "watching": NOTES.of(None, conv["id"]), "waiting": wait.shown(conv), "unfinished": unfinished(conv),
            "light": conv_light(conv), "stars": conv.get("stars"),
            "rateable": any(rateable(m) for m in conv["messages"]),
            "cases": conv.get("cases") or [],
            "workspace": conv.get("workspace"), "private": bool(conv.get("private")), "status": conv_status(conv),
            "card": dict(place.shown(conv["card"]), expired=place.expired(conv["card"])) if conv.get("card") else None,
            "answered": any(final_answer(m) for m in conv["messages"])}


NOT_ALLOWED = {"images": "Bilder sind bei diesem Assistenten nicht erlaubt.",
               "photos": "Fotos sind bei diesem Assistenten nicht erlaubt.",
               "documents": "Dokumente sind bei diesem Assistenten nicht erlaubt."}


class Handler(OriginGuard, BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # Eine Zeile je Anfrage, nie Kopfzeilen (darin stünde die Zusicherung).
        sys.stderr.write("%s %s %s\n" % (self.command, self.path.split("?")[0], args[1]
                                         if len(args) > 1 else ""))

    def send(self, status, ctype, body, extra=(), cache="no-store"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, doc, extra=()):
        self.send(status, "application/json; charset=utf-8", json.dumps(doc, ensure_ascii=False),
                  extra)

    def person(self):
        pid = self.headers.get("X-OAAP-User-Id", "").strip()
        return pid if PERSON.match(pid) else ""

    def who(self):
        uid = self.person()
        roles = {r.strip() for r in self.headers.get("X-OAAP-Roles", "").split(",") if r.strip()}
        return store.Who(uid, roles, AUTHZ.grants(uid) if uid else None)

    def person_name(self):
        # 0.13.0: Der Anzeigename kommt prozentkodiert, sobald er mehr als ASCII enthält
        # (oaap.core.identity, RFC-0040 D4: immer dekodieren) -- sonst stand
        # „J%C3%B6rg“ im Prompt.
        return unquote(self.headers.get("X-OAAP-Display-Name") or self.headers.get("X-OAAP-User")
                       or "der angemeldeten Person").strip()[:80]

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if 0 < n <= MAX_BODY else {}
        if not isinstance(body, dict):
            raise ValueError
        return body

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self.send(200, "text/plain", "ok")
        if path == "/":
            return self.send(200, "text/html; charset=utf-8", page_html(),
                             # 0.45.0: ?karte=, ?frage= und ?login_hint= gingen sonst als Referer der
                             # Skripte ins Protokoll des Gateways (gemessen auf oaap-test)
                             [("Content-Security-Policy", page_csp()), ("Referrer-Policy", "strict-origin")])
        at = re.match(r"^/api/board/at/([0-9A-Za-z]{1,20})$", path)
        if at:
            return self.board_at(at[1].upper())
        if path == "/manifest.webmanifest":
            return self.send(200, "application/manifest+json; charset=utf-8",
                             json.dumps(web_manifest(), ensure_ascii=False))
        if path == "/ui-sandbox":
            # Der Sandbox-Proxy (RFC-0075 D6) -- auf der zweiten Herkunft ohne Person.
            # Er spricht nur mit den eigenen Adressen dieser Instanz.
            with open(os.path.join(STATIC_DIR, "sandbox.html"), encoding="utf-8") as f:
                page = f.read().replace("__HOSTS__", json.dumps(OWN_ORIGINS))
            return self.send(200, "text/html; charset=utf-8", page,
                             [("Content-Security-Policy", SANDBOX_CSP)])
        if path.startswith("/static/") and path[8:] in STATIC:
            with open(os.path.join(STATIC_DIR, path[8:]), "rb") as f:
                return self.send(200, STATIC[path[8:]], f.read(),
                                 [("Content-Security-Policy", WORKER_CSP[path[8:]])] if path[8:] in WORKER_CSP else (),
                                 cache="private, max-age=3600")
        person = self.person()
        if not person:
            return self.json(401, {"error": "Keine angemeldete Person."})
        if path == "/ansehen":
            with open(os.path.join(STATIC_DIR, "look", "ansehen.html"), encoding="utf-8") as f:
                page = f.read().replace("__NAME__", html_escape(self.person_name()))
            return self.send(200, "text/html; charset=utf-8", page,
                             [("Content-Security-Policy", LOOK_CSP % ((siblings(OWN_ORIGINS),) * 2)), ("Referrer-Policy", "no-referrer"),
                              ("X-Content-Type-Options", "nosniff"),
                              ("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")])
        who = self.who()
        home = Home(self.headers.get(ASSERTION, "").strip())
        mi = re.match(r"^/api/conv/([a-z0-9]{12})/image/([0-9a-f]{64})$", path)
        if mi:
            # 0.41.0 (RFC-0102 §3): ein Bild des eigenen Gesprächs -- der Pfad beginnt bei der Person
            hit = (images.get(person_dir(person), mi.group(1), "sha256:" + mi.group(2))
                   if load_conv(person, mi.group(1)) else None)
            if hit is None:
                return self.json(404, {"error": "Dieses Bild gibt es nicht."})
            return self.send(200, hit[1], hit[0],
                             [("Content-Security-Policy", "default-src 'none'; sandbox"),
                              ("X-Content-Type-Options", "nosniff")], cache="private, max-age=3600")
        mi = re.match(r"^/api/conv/([a-z0-9]{12})/document/([0-9a-f]{64})$", path)
        if mi:
            # 0.42.0: der Text eines eigenen Dokuments, genau wie das Modell ihn liest
            text = (documents.get(person_dir(person), mi.group(1), "sha256:" + mi.group(2))
                    if load_conv(person, mi.group(1)) else None)
            if text is None:
                return self.json(404, {"error": "Dieses Dokument gibt es nicht."})
            return self.send(200, "text/plain; charset=utf-8", text,
                             [("Content-Security-Policy", "default-src 'none'; sandbox"),
                              ("X-Content-Type-Options", "nosniff")], cache="private, max-age=3600")
        if path == "/api/qr":
            # 0.28.0: QR-Code der Chat-Adresse fürs Handy (Profilmenü) -- als SVG, ohne Fremdbibliothek
            text = url_qs(url_parse(self.path).query).get("text", [""])[0]
            if not (text.startswith("https://") or text.startswith("http://")) or len(text) > qr.MAX_BYTES                     or any(ord(ch) < 32 for ch in text):
                return self.json(400, {"error": "Nur eine Adresse (http/https), höchstens 213 Zeichen."})
            return self.send(200, "image/svg+xml", qr.svg(qr.encode(text)).encode("utf-8"), cache="no-store")
        if path == "/api/grants":
            # 0.30.0: alle Freigaben der Person, dazu die des offenen Gesprächs
            cid = url_qs(url_parse(self.path).query).get("conv", [""])[0]
            out = [dict(g) for g in load_grants(person)]
            if CONV.match(cid or ""):
                conv = load_conv(person, cid)
                for g in (conv or {}).get("grants") or []:
                    out.append(dict(g, scope="conversation", target=cid, title=(conv or {}).get("title") or ""))
            return self.json(200, {"grants": out})
        if path == "/api/cards":
            # 0.45.0 (RFC-0164): Kartenarten und Karten, die diese Person pflegt -- mit Codes, fürs Drucken
            st, doc = gw_cards("GET", "", self.headers.get(ASSERTION, "").strip())
            return self.json(200, {"kinds": doc.get("kinds") or [] if st == 200 else [],
                                   "error": "" if st in (200, 404, 405) else " ".join(gw_errors(st, doc)),
                                   "known": st == 200})
        if path == "/api/launchpad":
            # 0.26.0: die eigene Anordnung (Symbol, Farbe, Gruppe) und was zur Wahl steht
            return self.json(200, {**load_launchpad(person), "icons": list(LP_ICONS), "colors": list(LP_COLORS)})
        if path == "/api/state":
            return self.json(200, {
                "user": self.headers.get("X-OAAP-User", ""), "version": VERSION,
                "assistants": [public(a, o, who) for a, o in home.all(who)],
                "home": home.mode,
                "migration": home.migration_pending() if "tenant_admin" in who.roles else 0,
                "errors": SETUP_ERRORS + ([home.error] if home.error else []),
                "tenant_admin": "tenant_admin" in who.roles,
                "templates_url": templates_url() if "tenant_admin" in who.roles else "",
                "teams_known": (home.grants_known is not False) if home.mode == "gateway"
                else who.grants is not None,
                "client": bool(CLIENT_KEY and CLIENT_URL), "model": model_ready(),
                "sandbox_origins": SANDBOX_ORIGINS, "default_light": DEFAULT_LIGHT,
                "watching": len(NOTES.of(person)), "conversations": list_convs(person)})
        if path == "/api/news":
            # 0.55.0: für die offene Seite -- in welchen Gesprächen gibt es etwas Neues?
            return self.json(200, {"news": [c["id"] for c in list_convs(person) if c["news"]], "watching": len(NOTES.of(person))})
        if path == "/api/models":
            models, err = ki_models(self.headers.get(ASSERTION, "").strip())
            return self.json(200, {"models": models, "error": err})
        if path == "/api/usage":
            # 0.36.0 (RFC-0155 §7, §9, D8): „Mein Verbrauch“ -- nur der eigene; keine Tür nennt
            # eine andere Person, auch nicht für tenant_admin
            return self.json(200, kipunkte.report(person_dir(person)))
        if path == "/api/read/sources":
            # 0.35.0 (I-97 Teil 2): was die Lesesicht anbietet -- ohne Sicht und Werkzeugnamen
            fresh = "fresh=1" in (self.path.split("?", 1) + [""])[1]
            srcs, err = read_sources(person, self.headers.get(ASSERTION, "").strip(), fresh)
            return self.json(200, {"sources": reader.public(srcs), "error": err})
        if path == "/api/views":
            from urllib.parse import parse_qs, urlparse
            gname = (parse_qs(urlparse(self.path).query).get("gateway") or [""])[0]
            gw, rows, all_, err = gateway_views(gname, self.headers.get(ASSERTION, "").strip())
            return self.json(200, {"gateway": gw, "views": rows, "all": all_, "error": err})
        if path == "/api/panel":
            # 0.39.0 (RFC-0160): die Kacheln des Assistenten, eines Gesprächs oder eines Entwurfs
            q = url_qs(url_parse(self.path).query)
            cid, conv = (q.get("conv") or [""])[0], None
            if cid:
                conv = load_conv(person, cid) if CONV.match(cid) else None
                if conv is None:
                    return self.json(404, {"error": "Kein solches Gespräch."})
            a = self.assistant_for(conv or {"assistant": (q.get("assistant") or [""])[0]}, who)
            if isinstance(a, str):
                return self.json(403, {"error": a})
            if not home.assertion:
                return self.json(401, {"error": NO_ASSERTION})
            return self.json(200, panel_view(person, home.assertion, a, conv,
                                             (q.get("light") or [DEFAULT_LIGHT])[0]))
        if path == "/api/light":
            # 0.8.0 (RFC-0101 §2): Ampel des Gesprächs (oder die Vorgabe für einen Entwurf)
            # und wie grün der Assistent ist.
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query)
            conv = None
            cid = (q.get("conv") or [""])[0]
            if cid:
                conv = load_conv(person, cid) if CONV.match(cid) else None
                if conv is None:
                    return self.json(404, {"error": "Kein solches Gespräch."})
            aid = conv["assistant"] if conv else (q.get("assistant") or [""])[0]
            a, _ = home.find(aid, who)
            if a is None:
                return self.json(404, {"error": "Kein solcher Assistent."})
            # 0.36.0: hat die Person im Gespräch das Modell gewechselt, zählt dessen Farbe
            rep_ = light_report(dict(a, model=conv_model(conv, a)) if conv else a,
                                self.headers.get(ASSERTION, "").strip())
            light = conv_light(conv) if conv else DEFAULT_LIGHT
            rep_["light"] = light
            rep_["ok"] = not rep_["needs"] or LIGHT_RANK[rep_["needs"]] <= LIGHT_RANK[light]
            return self.json(200, rep_)
        if path == "/api/readiness":
            # 0.7.0: je sichtbarem Assistenten, ob seine Werkzeuge für dich eingerichtet sind.
            assertion = self.headers.get(ASSERTION, "").strip()
            seen, out = {}, {}
            for a, _o in home.all(who):
                if not a.get("view"):
                    continue        # ohne Sicht fehlt nie ein Werkzeug (RFC-0116 D9)
                k = (a.get("gateway") or "", a.get("view") or "")
                if k not in seen:
                    seen[k] = gateway_readiness(k[0], assertion, k[1])
                doc = seen[k]
                if doc and doc.get("state") != "not_for_you":
                    out[a["id"]] = {"missing_tools": doc.get("missing_tools", 0),
                                    "ready": bool(doc.get("ready")), "me": doc.get("me", "")}
            return self.json(200, {"assistants": out})
        if path == "/api/setup":
            aid = (self.path.split("assistant=", 1)[1].split("&")[0] if "assistant=" in self.path else "")
            a, _ = home.find(aid, who)
            if a is None:
                return self.json(404, {"error": "Kein solcher Assistent."})
            errs = store.problems(clean(a))
            if errs:
                return self.json(200, {"assistant": aid, "items": [
                    {"key": "assistant", "ok": False, "title": "Der Assistent ist gültig",
                     "detail": " ".join(errs), "next": "Den Assistenten unter „Assistenten …“ korrigieren."}]})
            return self.json(200, {"assistant": aid, "items": setup_report(
                person, self.headers.get(ASSERTION, "").strip(), a)})
        if path == "/api/assistants/export":
            doc = (STORE.export(who) if home.mode == "chat" else
                   {"v": 1, "assistants": [clean(a) for a, o in home.all(who) if o == "gateway" and a.get("manage")]})
            return self.json(200, doc, [("Content-Disposition", 'attachment; filename="assistenten.json"')])
        m = re.match(r"^/api/assistants/([a-z0-9-]{1,48})/(evaluation|diff)$", path)
        if m:
            # 0.12.0 (RFC-0097 Stufe 2, RFC-0101 Stufe 4): die Auswertung je Revision und der
            # Vergleich zweier Revisionen -- vom MCP-Gateway, als die Person; es entscheidet.
            if home.mode != "gateway":
                return self.json(404, {"error": "Auswertungen gibt es für Assistenten im MCP-Gateway."})
            q = ""
            if m.group(2) == "diff":
                from urllib.parse import parse_qs, urlparse
                qs = parse_qs(urlparse(self.path).query)
                a_, b_ = (qs.get("a") or [""])[0], (qs.get("b") or [""])[0]
                if not (a_.isdigit() and b_.isdigit()):
                    return self.json(400, {"error": "a und b sind Revisionsnummern."})
                q = f"?a={a_}&b={b_}"
            st, doc = gw_assist("GET", f"/{m.group(1)}/{m.group(2)}{q}", home.assertion)
            if st == 200:
                return self.json(200, doc)
            return self.json(st if st in (400, 403, 404) else 502, {"error": " ".join(gw_errors(st, doc))})
        m = re.match(r"^/api/assistants/([a-z0-9-]{1,48})$", path)
        if m:
            a, origin = home.find(m.group(1), who)
            if a is None:
                return self.json(404, {"error": "Kein solcher Assistent."})
            return self.json(200, dict(a, origin=origin, manage=public(a, origin, who)["manage"]))
        if path in ("/api/workspaces", "/api/workspaces/pick"):
            # 0.22.0 (RFC-0121): Arbeitsräume und die Auswahl der Ablagen, als die Person
            q = self.path.partition("?")[2] if path.endswith("/pick") else ""
            st, doc = gw_ws("GET", "/_pick?" + q if q or path.endswith("/pick") else "", home.assertion)
            if st == 200:
                return self.json(200, doc)
            return self.json(st if st in (400, 403, 404) else 502,
                             {"error": (doc or {}).get("error") or " ".join(gw_errors(st, doc))})
        m = re.match(r"^/api/conv/([a-z0-9]{12})/view-data$", path)
        if m:
            # 0.44.0 (RFC-0102 §6): eine Ansicht des eigenen Gesprächs als Daten, wie sie in einen Vorgang geht
            q = url_qs(url_parse(self.path).query)
            call = (q.get("call") or [""])[0]
            hit = next((x for x in (load_conv(person, m.group(1)) or {}).get("messages") or []
                        if call and x.get("role") == "tool" and x.get("view") and x.get("tool_call_id") == call), None)
            if hit is None:
                return self.json(404, {"error": "Diese Ansicht gibt es nicht."})
            return self.send(200, "text/plain; charset=utf-8", keep.view_file(hit, q.get("args") == ["1"]),
                             [("Content-Security-Policy", "default-src 'none'; sandbox"),
                              ("X-Content-Type-Options", "nosniff")])
        m = re.match(r"^/api/conv/([a-z0-9]{12})(/commands|/view|/unhappy)?$", path)
        if m:
            conv = load_conv(person, m.group(1))
            if not conv:
                return self.json(404, {"error": "Kein solches Gespräch."})
            if not m.group(2):
                if conv.get("news"):
                    seen_news(person, m.group(1))
                return self.json(200, view_of(conv))
            if m.group(2) == "/unhappy":
                raw = (self.path.split("index=", 1)[1].split("&")[0] if "index=" in self.path else "")
                pre, err = unhappy_prefill(conv, int(raw) if raw.isdigit() else None, person_dir(person))
                if pre is None:
                    return self.json(400, {"error": err})
                a, _ = home.find(conv.get("assistant") or "", who)
                pre["assistant"] = {"id": conv.get("assistant"), "title": (a or {}).get("title") or conv.get("assistant"),
                                    "queue": (a or {}).get("support_queue") or ""}
                return self.json(200, pre)
            if m.group(2) == "/view":
                return self.view_doc(person, who, conv)
            return self.commands(person, who, conv)
        return self.send(404, "text/plain", "nicht hier")

    def commands(self, person, who, conv):
        a = self.assistant_for(conv, who)
        if isinstance(a, str):
            return self.json(403, {"error": a})
        if not a.get("commands"):
            return self.json(200, {"commands": []})
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            return self.json(401, {"error": "Keine Zusicherung der Plattform für diese Anfrage."})
        try:
            ps = McpWay(person, assertion, a, conv_light(conv)).prompts()
        except Stop as exc:
            return self.json(200, {"commands": [], "said": exc.text})
        return self.json(200, {"commands": [
            {"name": p.get("name"), "description": p.get("description", ""),
             "arguments": [{"name": x.get("name"), "required": bool(x.get("required"))}
                           for x in p.get("arguments") or [] if isinstance(x, dict)]}
            for p in ps if isinstance(p, dict)]})

    # ---- Ansichten (MCP Apps, RFC-0075)
    def view_doc(self, person, who, conv):
        """Die Ansicht zu einem Werkzeugergebnis: HTML (vom Gateway, festgehalten), Aufruf, Ergebnis."""
        a = self.assistant_for(conv, who)
        if isinstance(a, str):
            return self.json(403, {"error": a})
        if not a.get("views"):
            return self.json(403, {"error": "Dieser Assistent zeigt keine Ansichten."})
        call = (self.path.split("call=", 1)[1].split("&")[0] if "call=" in self.path else "")
        msg = next((x for x in conv["messages"] if x.get("role") == "tool"
                    and x.get("tool_call_id") == call and x.get("view")), None)
        if msg is None:
            return self.json(404, {"error": "Zu diesem Aufruf gibt es keine Ansicht."})
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            return self.json(401, {"error": "Keine Zusicherung der Plattform für diese Anfrage."})
        try:
            res = McpWay(person, assertion, a, conv_light(conv)).read(msg["view"])
        except Stop as exc:
            return self.json(exc.status if exc.status in (400, 401, 403) else 502, {"error": exc.text})
        c = next((x for x in res.get("contents") or [] if isinstance(x, dict)), {})
        if (c.get("mimeType") or "").replace(" ", "") != UI_MIME or not isinstance(c.get("text"), str):
            return self.json(502, {"error": "Die Ansicht hat keine Form, die der Chat zeigen kann."})
        meta = (c.get("_meta") or {}).get("ui") if isinstance(c.get("_meta"), dict) else {}
        return self.json(200, {
            "html": c["text"], "uri": msg["view"], "tool": {"name": msg.get("name")},
            "arguments": msg.get("arguments") or {}, "result": msg.get("raw") or {},
            # Stufe 2: keine fremden Domains, egal was die Ansicht erklärt (RFC-0075 §2.3).
            "csp": {}, "permissions": {}, "prefersBorder": bool((meta or {}).get("prefersBorder")),
            "sandbox": next((o for o in SANDBOX_ORIGINS), "")})

    def view_call(self, person, who, conv, body):
        """tools/call oder resources/read aus einer Ansicht -- als die Person, durch dieselbe Tür.

        Nur Tools der Sicht, deren visibility "app" enthält; was nicht liest, nur mit
        `confirmed: true` -- die Karte im Chat fragt, nicht die Ansicht (D4)."""
        a = self.assistant_for(conv, who)
        if isinstance(a, str):
            return self.json(403, {"error": a})
        if not a.get("views"):
            return self.json(403, {"error": "Dieser Assistent zeigt keine Ansichten."})
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            return self.json(401, {"error": "Keine Zusicherung der Plattform für diese Anfrage."})
        try:
            way = McpWay(person, assertion, a, conv_light(conv))
            if body.get("method") == "resources/read":
                return self.json(200, {"result": way.read(str(body.get("uri") or ""))})
            name = str(body.get("name") or "")
            args = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
            listed = {t.get("name"): t for t in way.tools() if isinstance(t, dict)}
            if name not in listed:
                return self.json(403, {"error": f"Ein Werkzeug {name} gibt es in dieser Sicht nicht."})
            ui = loop.tool_ui(listed[name])
            if ui is not None and "app" not in ui["visibility"]:
                return self.json(403, {"error": f"{name} ist nicht für Ansichten freigegeben."})
            eff = loop.effect_of(listed[name])
            here, placed = place.bound(a, conv.get("card"), [listed[name]]).get(name), {}
            if here:
                args, bad = place.merge_view(here, args)
                if bad:
                    return self.json(403, {"error": bad})
                placed = here["values"]
            if eff != "read" and body.get("confirmed") is not True:
                # 0.33.0 (RFC-0154 D1): dieselbe Karte wie für den Assistenten, kein Popup
                return self.json(409, {"error": "Zustimmung fehlt.", "confirm": {
                    "name": name, "effect": eff, "arguments": args,
                    "destructive": (listed[name].get("annotations") or {}).get("destructiveHint") is True,
                    "says": loop.confirm_says(loop.tool_desc(listed[name]), args, placed)}})
            # 0.38.0: das Ergebnis geht nur an die Ansicht, weder ans Modell noch ins Gespräch
            _text, raw = way.call_raw(name, args, confirmed=eff != "read", limit=loop.MAX_RAW_CALL)
            return self.json(200, {"result": raw})
        except Stop as exc:
            return self.json(exc.status if exc.status in (400, 401, 403) else 502, {"error": exc.text})

    def assistant_for(self, conv, who):
        """Der Assistent des Gesprächs (geltende Revision) -- oder ein Satz, warum nicht (mehr)."""
        a, _ = Home(self.headers.get(ASSERTION, "").strip()).find(conv.get("assistant") or "", who)
        if a is None:
            return "Den Assistenten dieses Gesprächs gibt es für dich nicht (mehr)."
        if a.get("state") == "inactive":
            return "Dieser Assistent ist gerade deaktiviert."
        if a.get("tools_gone") == "all":
            return TOOLS_GONE_TEXT
        errs = store.problems(clean(a))
        if errs:
            return "Der Assistent ist ungültig: " + " ".join(errs)
        return (self.place_problem(conv, a) if conv.get("id") else "") or a

    def place_problem(self, conv, a):
        """0.45.0 (RFC-0164): warum dieses Gespräch gerade nicht weitergeht, oder ''. Gefragt wird vor
        jeder Runde, denn eine Karte kann inzwischen abgeschaltet sein."""
        card = conv.get("card")
        if not card:
            return place.NEEDED if store.assistants.needs_card(a) else ""
        if place.expired(card):
            return place.EXPIRED
        st, doc = gw_cards("POST", "/_check", self.headers.get(ASSERTION, "").strip(),
                           {"id": card["id"], "assistant": a["id"]})
        return "" if st == 200 and doc.get("ok") is True else place.GONE if st == 200 else place.UNSURE

    def place_scan(self, body, assertion, count):
        """(Treffer, None) oder (None, (Status, Antwort))."""
        code = str(body.get("card") or "").strip().upper()
        if not place.CODE.match(code):
            return None, (404, {"error": UNKNOWN_CODE})
        st, doc = gw_cards("POST", "/_scan", assertion, {"code": code, "count": count})
        if st == 200:
            return doc, None
        return None, (st if st in (404, 429) else 502,
                      {"error": doc.get("error") if st in (404, 429) and doc.get("error") else
                       "Das MCP-Gateway kann den Code gerade nicht nachschlagen."})

    def panel_choices(self, body, person, who, assertion):
        """0.51.0 (RFC-0160 Stufe 3): die Suchhilfen einer Kachel -- im Gespräch, im Entwurf oder (mit `try`)
        eine einzelne aus dem Editor, bevor sie gespeichert ist."""
        if not assertion:
            return self.json(401, {"error": NO_ASSERTION})
        conv = card = None
        t = body.get("try")
        if t is not None:
            a = {"id": "chat-bedienfeld", "view": str(body.get("view") or ""), "gateway": str(body.get("gateway") or "")}
            t = t if isinstance(t, dict) else {}
            errs = [] if store.assistants.ID.match(a["view"]) else ["Dieser Assistent hat keine Sicht."]
            errs = errs or store.assistants.check_tile(t, "Kachel")
            if errs:
                return self.json(400, {"error": " ".join(errs)})
        else:
            cid = str(body.get("conv") or "")
            if cid:
                conv = load_conv(person, cid) if CONV.match(cid) else None
                if conv is None:
                    return self.json(404, {"error": "Kein solches Gespräch."})
            a = self.assistant_for(conv or {"assistant": str(body.get("assistant") or "")}, who)
            if isinstance(a, str):
                return self.json(403, {"error": a})
            card = (conv or {}).get("card")
            if not conv and body.get("card"):
                hit, bad = self.place_scan(body, assertion, False)
                if bad:
                    return self.json(*bad)
                if a["id"] not in [x["id"] for x in hit["assistants"]]:
                    return self.json(409, {"error": "Dieser Code gehört nicht zu diesem Assistenten."})
                card = place.keep(hit)
            if not card and store.assistants.needs_card(a):
                return self.json(409, {"error": place.NEEDED})
        way = McpWay(person, assertion, a, conv_light(conv) if conv else str(body.get("light") or DEFAULT_LIGHT), ws_of(conv or {}))
        try:
            tools = way.tools()
        except Stop as exc:
            return self.json(200, {"fields": {}, "error": exc.text})
        if body.get("try") is None:
            t, tool = panel.find(a.get("panel"), tools, str(body.get("tile") or ""))
        else:
            tool = next((x for x in tools if isinstance(x, dict) and x.get("name") == t["tool"]), None)
        if t is None or tool is None:
            return self.json(409, {"error": "Diese Kachel gibt es nicht mehr."})
        wanted = [(f, t["choices"][f["name"]]) for f in panel.split(tool)[0]
                  if f["name"] in (t.get("choices") or {}) and f["type"] in panel.CHOOSABLE]
        return self.json(200, {"fields": panel_choices(way, a, wanted, tools, card)})

    def board_find(self, body, who, assertion):
        """0.50.0 (RFC-0165 §4): ein Etikett nachschlagen, einmal je geöffneter Seite."""
        hit, bad = self.place_scan(body, assertion, body.get("seen") is not True)
        if bad:
            return self.json(*bad)
        boards = self.boards_of(hit, who, assertion)
        if boards is None:              # klingt wie ein unbekannter Code
            return self.json(404, {"error": UNKNOWN_CODE})
        SEEN.put((who.uid, str(body.get("card") or "").strip().upper()), hit)
        return self.json(200, {"title": hit["card"]["title"], "boards": boards})

    def boards_of(self, hit, who, assertion):
        """Die Tafeln der Assistenten einer Karte; None, wenn die Person keinen davon benutzen darf."""
        home = Home(assertion)
        mine = [a for a in (home.find(x["id"], who)[0] for x in hit["assistants"]) if a]
        return [{"id": a["id"], "title": a["title"], "refresh_s": board.refresh(a)}
                for a in mine if a.get("board") and a.get("view") and not store.problems(clean(a))] if mine else None

    def board_doc(self, body, person, who, assertion):
        """(Status, Antwort): die Werte einer Tafel. Aus der Anfrage zählen nur Code und Assistent, sonst nichts."""
        code, aid = str(body.get("card") or "").strip().upper(), str(body.get("assistant") or "")[:48]
        key, over = (who.uid, code), (404, {"error": UNKNOWN_CODE, "ended": True})
        hit = SEEN.get(key)
        if hit:                         # gilt die Karte noch, mit diesem Code und dieser Fassung?
            st, doc = gw_cards("POST", "/_check", assertion, {"id": hit["card"]["id"], "assistant": aid, "code": code})
            if st != 200:
                return 502, {"error": place.UNSURE.replace("dieses Gesprächs ", "")}
            if doc.get("ok") is not True:
                SEEN.drop(key)
                return over
            if doc.get("rev", hit["card"]["rev"]) != hit["card"]["rev"]:
                hit = None
        if not hit:
            hit, bad = self.place_scan(body, assertion, False)
            if bad:
                return over if bad[0] == 404 else bad
            SEEN.put(key, hit)
        if aid not in [x["id"] for x in hit["assistants"]]:
            return over
        try:
            known = READER.get((who.uid, aid))
            if not known:
                a = self.assistant_for({"assistant": aid}, who)
                if isinstance(a, str) or not a.get("board") or not a.get("view"):
                    return over
                known = READER.put((who.uid, aid), (a, McpWay(person, assertion, a).tools()))
            a, tools = known
            args, why = board.arguments(a, place.keep(hit), tools)
            if why:
                return 409, {"error": why}
            result = McpWay(person, assertion, a).look(a["board"]["tool"], args)
        except Stop as exc:
            return 502, {"error": loop._plain(exc.text, 200)}
        if result.get("isError"):
            text = next((c.get("text") for c in result.get("content") or [] if isinstance(c, dict) and c.get("type") == "text"), "")
            return 502, {"error": loop._plain(text or "Das Werkzeug meldet einen Fehler.", 200)}
        return 200, {"values": board.values(a, result)}

    def board_at(self, code):
        """0.58.0 (RFC-0167 §5): Die Raumansicht einer App desselben Mandanten fragt mit der Anmeldung der Person nach den Werten
        eines Ortes. Dieselben Regeln wie auf /ansehen; der Scan zählt dort, wo gescannt wurde. Fremde Seiten erfahren nichts."""
        asks = (self.headers.get("Origin") or "").strip().lower()
        if not board.beside(OWN_ORIGINS, asks):
            return self.json(404, {"error": UNKNOWN_CODE})
        person, who, assertion = self.person(), self.who(), self.headers.get(ASSERTION, "").strip()
        said = [("Access-Control-Allow-Origin", asks), ("Access-Control-Allow-Credentials", "true"), ("Vary", "Origin")]
        if not person or not assertion:
            return self.json(401, {"error": NO_ASSERTION}, said)
        aid, more = (url_qs(url_parse(self.path).query).get("a") or [""])[0], {}
        if not aid:
            key = (who.uid, code)
            hit = SEEN.get(key)
            if not hit:
                hit, bad = self.place_scan({"card": code}, assertion, False)
                if bad:
                    return self.json(*bad, said)
                SEEN.put(key, hit)
            boards = self.boards_of(hit, who, assertion)
            if not boards:              # ohne Assistenten klingt es wie ein unbekannter Code
                return self.json(404, {"error": UNKNOWN_CODE if boards is None else "Zu diesem Ort gibt es keine Tafel."}, said)
            aid, more = boards[0]["id"], {"assistant": boards[0]["id"], "refresh_s": boards[0]["refresh_s"]}
        st, doc = self.board_doc({"card": code, "assistant": aid}, person, who, assertion)
        return self.json(st, {**doc, **more}, said)

    def cards_post(self, path, body, assertion):
        """Pflege der Kontextkarten: durchgereicht, das Gateway entscheidet, wer darf."""
        verb = path[len("/api/cards/"):]
        if verb not in ("kind", "card", "import", "state", "code"):
            return self.json(404, {"error": "nicht hier"})
        st, doc = gw_cards("POST", "/_" + verb, assertion, body)
        errs = gw_errors(st, doc)
        return self.json(st if st in (400, 403, 404) else 502, {"errors": errs}) if errs else self.json(200, doc)

    def assistants_post(self, path, body, who, home):
        """Speichern, Importieren, Löschen, (de)aktivieren, Übernehmen -- im Gateway oder hier."""
        def out(errs, ok):
            return self.json(400 if errs else 200, {"errors": errs} if errs else ok)
        conf = CONFIGURED[0]["id"] if CONFIGURED and not CONFIGURED[1] else None
        if path == "/api/assistants/migrate":
            # RFC-0097 §2.2: die alte Datei ins Gateway, Besitzer bleiben; die Datei wird
            # umbenannt, nicht gelöscht.
            if "tenant_admin" not in who.roles:
                return self.json(403, {"error": "Die Assistenten dieses Chats übernimmt der tenant_admin."})
            if not home.local:
                return self.json(400, {"error": "In diesem Chat liegen keine Assistenten mehr."})
            st, doc = gw_assist("POST", "/_migrate", home.assertion,
                                {"v": 1, "assistants": home.local})
            errs = gw_errors(st, doc)
            if not errs:
                mark_home()
                os.replace(STORE.path, STORE.path + ".migrated-" + datetime.now(timezone.utc)
                           .strftime("%Y%m%dT%H%M%SZ"))
            return out(errs, {"migrated": len(home.local)})
        if home.mode == "chat":
            if path == "/api/assistants":
                errs = STORE.save(body, who)
                return out(errs, {"saved": body.get("id")})
            if path == "/api/assistants/import":
                errs = STORE.import_document(body, who)
                return out(errs, {"imported": len(body.get("assistants") or [])})
            m = re.match(r"^/api/assistants/([a-z0-9-]{1,48})/delete$", path)
            if m:
                errs = STORE.delete(m.group(1), who)
                return out(errs, {"deleted": m.group(1)})
            return self.json(404, {"error": "Das geht erst, wenn die Assistenten im MCP-Gateway liegen."})
        if path == "/api/assistants":
            if body.get("id") == conf:
                return out(["Diesen Assistenten pflegt der Betreiber in der Konfiguration (CHAT_ASSISTANT)."], {})
            st, doc = gw_assist("POST", "", home.assertion, clean(body))
            return out(gw_errors(st, doc), {"saved": body.get("id"), "rev": doc.get("rev")})
        if path == "/api/assistants/import":
            st, doc = gw_assist("POST", "/_import", home.assertion, body)
            return out(gw_errors(st, doc), {"imported": doc.get("imported")})
        m = re.match(r"^/api/assistants/([a-z0-9-]{1,48})/(delete|state)$", path)
        if m:
            if m.group(1) == conf:
                return out(["Diesen Assistenten pflegt der Betreiber in der Konfiguration."], {})
            state = "deleted" if m.group(2) == "delete" else str(body.get("state") or "")
            st, doc = gw_assist("POST", f"/{m.group(1)}/state", home.assertion, {"state": state})
            return out(gw_errors(st, doc), {"id": m.group(1), "state": state})
        return self.json(404, {"error": "nicht hier"})

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == EVENTS_PATH:
            return self.event_push()
        person = self.person()
        if not person:
            return self.json(401, {"error": "Keine angemeldete Person."})
        mi = re.match(r"^/api/conv/([a-z0-9]{12})/(image|document)$", path)
        if mi:
            return self.image_post(person, mi.group(1), doc=mi.group(2) == "document")
        try:
            body = self.body()
        except ValueError:
            return self.json(400, {"error": "Kein JSON-Objekt."})
        who = self.who()
        assertion = self.headers.get(ASSERTION, "").strip()
        if path == "/api/read/call":
            # 0.35.0 (I-97 Teil 2): Hilfe oder Wiki lesen -- nur lesende Werkzeuge, als du
            args = body.get("args") if isinstance(body.get("args"), dict) else {}
            try:
                data = read_call(person, assertion, str(body.get("source") or ""),
                                 str(body.get("op") or ""), args)
            except Stop as exc:
                return self.json(exc.status if exc.status in (401, 403, 404, 422) else 502,
                                 {"error": exc.text})
            return self.json(200, {"data": data})
        mg = re.match(r"^/api/grants/(g[0-9a-f]{12})/(delete|pause|resume)$", path)
        if mg:
            # 0.30.0: eine Freigabe löschen, pausieren oder wieder aktivieren
            gid, act = mg.groups()
            cid = str(body.get("conv") or "")
            if CONV.match(cid):
                lock = conv_lock(person, cid)
                if not lock.acquire(timeout=5):
                    return self.json(409, {"error": "In diesem Gespräch läuft gerade eine Runde; gleich noch einmal."})
                try:
                    conv = load_conv(person, cid)
                    hit = [g for g in (conv or {}).get("grants") or [] if g.get("id") == gid]
                    if hit:
                        if act == "delete":
                            conv["grants"] = [g for g in conv["grants"] if g.get("id") != gid]
                        else:
                            hit[0]["paused"] = act == "pause"
                        save_conv(person, conv, touch=False)
                        return self.json(200, {"ok": True})
                finally:
                    lock.release()
            grants = load_grants(person)
            hit = [g for g in grants if g.get("id") == gid]
            if not hit:
                return self.json(404, {"error": "Diese Freigabe gibt es nicht (mehr)."})
            if act == "delete":
                grants = [g for g in grants if g.get("id") != gid]
            else:
                hit[0]["paused"] = act == "pause"
            save_grants(person, grants)
            return self.json(200, {"ok": True})
        if path == "/api/panel/check":
            # 0.39.0 (RFC-0160 §2): der Editor fragt, was aus einem Bedienfeld würde -- dieselbe
            # Regel wie beim Öffnen; dazu die Werkzeuge der Sicht mit ihren Feldern
            doc = body.get("panel") if isinstance(body.get("panel"), dict) else {}
            a = {"id": "chat-bedienfeld", "view": str(body.get("view") or ""), "gateway": str(body.get("gateway") or "")}
            if not store.assistants.ID.match(a["view"]):
                return self.json(400, {"error": "Dieser Assistent hat keine Sicht und darum keine Werkzeuge."})
            if not assertion:
                return self.json(401, {"error": NO_ASSERTION})
            try:
                tools = McpWay(person, assertion, a).tools()
            except Stop as exc:
                return self.json(200, {"tools": [], "error": exc.text})
            errs = store.assistants.check_panel(doc)
            errs = errs or panel.choice_problems(doc, tools)         # 0.51.0
            ctx = body.get("context")
            if isinstance(ctx, dict) and ctx.get("bind"):       # 0.46.0: was der Ort füllt, wie bei einem nötigen Scan
                errs = errs or store.assistants.check_bind(ctx["bind"], dict(a, panel=doc))
                a["context"] = {} if errs else dict(ctx, required=True)
            return self.json(200, {
                "tools": [dict(panel.tile_of({"id": "x", "tool": t["name"], "label": t["name"]}, t),
                               bound=list(place.binds(a).get(t["name"]) or {}),
                               all_fields=panel.split(t)[0], lists=panel.split(t)[1] + panel.split(t)[2])
                          for t in tools if isinstance(t, dict) and isinstance(t.get("name"), str)
                          and loop.visible_to_model(t)],
                "errors": errs, "groups": [] if errs else panel.view(doc, tools, place.bound(a, None, tools))})
        if path == "/api/launchpad":
            # 0.26.0: einen Eintrag der eigenen Anordnung setzen (leer = herausnehmen)
            try:
                lp = set_launchpad(person, body.get("kind"), body.get("id"), body.get("icon"),
                                   body.get("color"), body.get("group"))
            except ValueError as exc:
                return self.json(400, {"error": str(exc)})
            return self.json(200, lp)
        if path.startswith("/api/assistants"):
            return self.assistants_post(path, body, who, Home(assertion))
        mw = re.match(r"^/api/workspaces(?:/([a-z0-9][a-z0-9-]{1,47})/delete)?$", path)
        if mw:
            st, doc = gw_ws("POST", f"/{mw.group(1)}/delete" if mw.group(1) else "", assertion,
                            None if mw.group(1) else body)
            if st == 200:
                return self.json(200, doc)
            return self.json(st if st in (400, 403, 404) else 502,
                             {"error": (doc or {}).get("error") or " ".join(gw_errors(st, doc))})
        if path == "/api/workspaces/pick":
            # 0.23.0 (RFC-0121 §5.1): eine neue Ablage aus der Auswahl, als die Person
            want = {k: str(body.get(k) or "")[:100] for k in ("system", "title", "area") if body.get(k)}
            st, doc = gw_ws("POST", "/_pick", assertion, want)
            if st == 200:
                return self.json(200, doc)
            return self.json(st if st in (400, 403, 404) else 502,
                             {"error": (doc or {}).get("error") or " ".join(gw_errors(st, doc))})
        if path.startswith("/api/cards/"):
            return self.cards_post(path, body, assertion)
        if path == "/api/panel/choices":
            return self.panel_choices(body, person, who, assertion)
        if path == "/api/panel":
            # 0.46.0 (RFC-0164 §5): das Bedienfeld eines Entwurfs, dessen Ort schon gescannt ist
            a = self.assistant_for({"assistant": str(body.get("assistant") or "")}, who)
            if isinstance(a, str):
                return self.json(403, {"error": a})
            hit, bad = self.place_scan(body, assertion, False)
            if bad:
                return self.json(*bad)
            if a["id"] not in [x["id"] for x in hit["assistants"]]:
                return self.json(409, {"error": "Dieser Code gehört nicht zu diesem Assistenten."})
            return self.json(200, panel_view(person, assertion, a, None, str(body.get("light") or DEFAULT_LIGHT),
                                             card=place.keep(hit)))
        if path == "/api/board/find":
            return self.board_find(body, who, assertion)
        if path == "/api/board/read":
            return self.json(*self.board_doc(body, person, who, assertion))
        if path == "/api/place":
            # 0.45.0 (RFC-0164 §3): ein Etikett nachschlagen -- was sich damit öffnen lässt, und das
            # letzte eigene Gespräch an diesem Ort
            # 0.50.0: von der Kameraseite kommt ein Etikett, dessen Scan schon zählte
            hit, bad = self.place_scan(body, assertion, body.get("seen") is not True)
            if bad:
                return self.json(*bad)
            home = Home(assertion)
            opens = [x for x in hit["assistants"] if home.find(x["id"], who)[0]]
            if not opens:
                return self.json(404, {"error": "Mit diesem Code lässt sich hier kein Assistent öffnen."})
            ids = {x["id"] for x in opens}
            last = next((c for c in list_convs(person) if (c["card"] or {}).get("id") == hit["card"]["id"]
                         and c["assistant"] in ids and c["status"] != "done"), None)
            return self.json(200, {"card": place.shown(place.keep(hit)), "assistants": opens,
                                   "last": {k: last[k] for k in ("id", "title", "updated")} if last else None})
        if path == "/api/conv":
            a, _ = Home(assertion).find(str(body.get("assistant") or ""), who)
            if a is None:
                return self.json(404, {"error": "Diesen Assistenten gibt es für dich nicht."})
            if a.get("state") == "inactive":
                return self.json(409, {"error": "Dieser Assistent ist gerade deaktiviert."})
            if a.get("tools_gone") == "all":
                return self.json(409, {"error": TOOLS_GONE_TEXT})
            light = body.get("light") or DEFAULT_LIGHT
            refused = light_change_refused(DEFAULT_LIGHT, light, body.get("sure"))
            if refused:
                return self.json(*refused)
            conv = {"id": secrets.token_hex(6), "assistant": a["id"], "created": now(),
                    "messages": [], "light": light, "lights": [{"at": now(), "light": light}]}
            if body.get("card"):
                # 0.45.0: die Karte kommt vom Gateway, nie aus der Seite; gezählt wurde sie beim Scan
                hit, bad = self.place_scan(body, assertion, False)
                if bad:
                    return self.json(*bad)
                if a["id"] not in [x["id"] for x in hit["assistants"]]:
                    return self.json(409, {"error": "Dieser Code gehört nicht zu diesem Assistenten."})
                conv["card"] = place.keep(hit)
            elif store.assistants.needs_card(a):
                return self.json(409, {"error": place.NEEDED})
            wid = str(body.get("workspace") or "")
            if wid:
                # 0.22.0 (RFC-0121 §5.1): im Arbeitsraum -- er muss der Person gehören, und der
                # Assistent braucht eine Sicht (die Ablagetür kommt zu ihr dazu)
                if not a.get("view"):
                    return self.json(400, {"error": "Ein Gespräch im Arbeitsraum braucht einen "
                                                    "Assistenten mit Sicht."})
                st, doc = gw_ws("GET", "", assertion)
                hit = [w for w in (doc.get("workspaces") or []) if w.get("id") == wid] if st == 200 else []
                if not hit:
                    return self.json(404, {"error": "Diesen Arbeitsraum gibt es für dich nicht."
                                           if st == 200 else " ".join(gw_errors(st, doc))})
                wl = hit[0].get("light") or "red"
                if LIGHT_RANK.get(wl, 2) > LIGHT_RANK.get(light, 0):
                    # gemessen 23.11.: sonst lehnt die Ablagetür jeden Zugriff ab, und die
                    # Person erfährt es erst aus einer Antwort des Modells
                    return self.json(409, {"error": f"Der Arbeitsraum ist {LIGHT_WORDS.get(wl, wl)} "
                                           f"eingestuft, das Gespräch {LIGHT_WORDS.get(light, light)}: "
                                           "stell die Ampel des Gesprächs mindestens auf "
                                           f"{LIGHT_WORDS.get(wl, wl)}.", "needs_light": wl})
                conv["workspace"] = {"id": wid, "title": hit[0].get("title") or wid}
                conv["private"] = bool(body.get("private"))
            save_conv(person, conv)
            return self.json(200, view_of(conv))
        m = re.match(r"^/api/conv/([a-z0-9]{12})/view-call$", path)
        if m:
            conv = load_conv(person, m.group(1))
            if conv is None:
                return self.json(404, {"error": "Kein solches Gespräch."})
            return self.view_call(person, who, conv, body)
        m = re.match(r"^/api/conv/([a-z0-9]{12})/unhappy$", path)
        if m:
            conv = load_conv(person, m.group(1))
            if conv is None:
                return self.json(404, {"error": "Kein solches Gespräch."})
            a, _ = Home(assertion).find(conv.get("assistant") or "", who)
            if a is None:
                return self.json(404, {"error": "Den Assistenten dieses Gesprächs gibt es für dich nicht (mehr)."})
            try:
                gw_name = gateway_for(a.get("gateway") or "")["name"]
            except Stop:
                gw_name = ""
            doc, err = unhappy_case(conv, a, gw_name, body, person_dir(person))
            return self.json(400, {"error": err}) if doc is None else self.json(200, {"case": doc})
        m = re.match(r"^/api/conv/([a-z0-9]{12})/(send|step|press|delete|rename|light|rate|keep|case|status|model|place|wait|stop|quiet)$", path)
        if not m:
            return self.send(404, "text/plain", "nicht hier")
        cid, action = m.groups()
        if action == "wait":
            return self.wait_round(person, who, cid, body)
        if action == "quiet":                   # 0.55.0: kein Bescheid mehr zu diesem Vorgang
            NOTES.drop(person, cid, str(body.get("subject") or ""))
            return self.json(200, {"watching": NOTES.of(person, cid)})
        lock = conv_lock(person, cid)
        if not (lock.acquire(timeout=5) if action == "stop" else lock.acquire(blocking=False)):
            return self.json(409, {"error": "In diesem Gespräch läuft schon eine Runde."})
        try:
            conv = load_conv(person, cid)
            if conv is None:
                return self.json(404, {"error": "Kein solches Gespräch."})
            conv.pop("news", None)              # wer hier etwas tut, hat es gesehen
            if action == "delete":
                os.remove(conv_path(person, cid))
                images.drop(person_dir(person), cid)
                NOTES.drop(person, cid)
                return self.json(200, {"deleted": cid})
            if action == "status":
                # 0.27.0: nur die Person setzt ihn; „letzte Änderung“ bleibt die letzte Arbeit
                st = str(body.get("status") or "")
                if st not in STATUSES:
                    return self.json(400, {"error": "Status: open, question, waiting oder done."})
                conv["status"] = st
                save_conv(person, conv, touch=False)
                return self.json(200, view_of(conv))
            if action == "rename":
                title = " ".join(str(body.get("title") or "").split())[:80]
                if not title:
                    return self.json(400, {"error": "Ein Titel hat 1 bis 80 Zeichen."})
                conv["title"] = title
                conv.pop("title_from", None)
                save_conv(person, conv)
                return self.json(200, view_of(conv))
            if action == "light":
                new = str(body.get("light") or "")
                refused = light_change_refused(conv_light(conv), new, body.get("sure"))
                if refused:
                    return self.json(*refused)
                if new != conv_light(conv):
                    conv["light"] = new
                    # Im eigenen Verlauf der Person: wann sie welche Farbe gewählt hat.
                    conv.setdefault("lights", []).append({"at": now(), "light": new})
                    save_conv(person, conv)
                return self.json(200, view_of(conv))
            if action == "place":
                # 0.45.0 (D11): derselbe Ort, noch einmal gescannt -- ein anderer beginnt ein neues Gespräch
                hit, bad = self.place_scan(body, assertion, False)
                if bad:
                    return self.json(*bad)
                if not conv.get("card") or hit["card"]["id"] != conv["card"]["id"]:
                    return self.json(409, {"error": place.OTHER})
                conv["card"]["at"] = place.keep(hit)["at"]
                save_conv(person, conv)
                return self.json(200, view_of(conv))
            if action == "rate":
                return self.rate(person, who, conv, body)
            if action == "keep":
                try:
                    err = keep_block(conv, body, person_dir(person), FILES_QUOTA)
                except images.Refused as exc:
                    err = str(exc)
                if err:
                    return self.json(400, {"error": err})
                save_conv(person, conv)
                return self.json(200, view_of(conv))
            if action == "stop":                # 0.54.0: Abbrechen -- kein Modellzug, die Person ist dran
                if conv.get("waiting") and not wait.stop(conv, now()):
                    conv["messages"].append({"role": "assistant", "by": "chat", "at": now(), "content": "Warten beendet."})
                save_conv(person, conv)
                return self.json(200, dict(view_of(conv), state="done"))
            if action == "model":
                return self.set_model(person, conv, assertion, body)
            if action == "case":
                # 0.11.0: die Nummer, die /platform/feedback der Person genannt hat -- nur ein
                # Zeiger im eigenen Verlauf; den Status liest die Seite als die Person (D11).
                number = str(body.get("number") or "")
                index = body.get("index")
                if body.get("outcome") is not None:
                    return self.case_outcome(person, conv, assertion, number, body.get("outcome"))
                if not CASE_NUMBER.match(number) or unhappy_round(conv, index)[0] is None:
                    return self.json(400, {"error": "Vorgangsnummer und Antwort passen nicht."})
                cases = conv.setdefault("cases", [])
                counted = False
                if not any(c["number"] == number for c in cases):
                    cases.append({"number": number, "index": index, "at": now()})
                    del cases[:-50]
                    # 0.12.0 (RFC-0101 Stufe 4): dem Gateway sagen, dass zu assistant@rev ein
                    # Vorgang ging -- gezählt, ohne Inhalt. Scheitert das, bleibt der Vorgang.
                    rev = conv["messages"][unhappy_round(conv, index)[0]].get("rev")
                    if rev:
                        st, said = gw_assist("POST", f"/{conv.get('assistant')}/cases", assertion,
                                             {"rev": rev, "number": number})
                        counted = st == 200
                save_conv(person, conv)
                return self.json(200, dict(view_of(conv), counted=counted))
            return self.round(person, who, conv, action, body)
        finally:
            lock.release()

    def event_push(self):
        """0.55.0 (RFC-0127 §7): der Push der Plattform, signiert, ohne Person. Angenommen heißt aufgeschrieben;
        ins Gespräch kommt es gleich danach."""
        length = self.headers.get("Content-Length") or ""
        body = self.rfile.read(min(int(length), 256 * 1024)) if length.isdigit() else b""
        if not NOTES.signed(self.headers.get("X-OAAP-Signature"), body):
            return self.json(401, {"error": "Signatur fehlt oder passt nicht."})
        try:
            ev = json.loads(body)
        except ValueError:
            return self.json(400, {"error": "Ein Ereignis als JSON erwartet."})
        NOTES.take(ev)
        return self.json(200, {"ok": True})

    def image_post(self, person, cid, doc=False):
        """0.41.0 (RFC-0102 §3): ein Bild als rohe Bytes, seit 0.42.0 auch der Text eines Dokuments
        (UTF-8). Es liegt danach im Gespräch, aber in keiner Nachricht; das macht erst `send`. Zu
        Großes wird abgelehnt, ohne es zu lesen."""
        kind = documents.KIND if doc else url_qs(url_parse(self.path).query).get("kind", [""])[0]
        n = self.headers.get("Content-Length") or ""
        if not n.isdigit() or not 0 < int(n) <= (documents.MAX_BYTES if doc else images.MAX_BYTES):
            self.close_connection = True
            return self.json(413 if n.isdigit() and int(n) else 411, {
                "error": f"Eine Nachricht trägt höchstens {documents.MAX_CHARS} Zeichen aus Dokumenten." if doc else
                         f"Ein Bild hat höchstens {images.MAX_BYTES / 1e6:.2f} MB.".replace(".", ",", 1)})
        data = self.rfile.read(int(n))
        if not doc and kind not in images.KINDS:
            return self.json(400, {"error": "kind: " + " oder ".join(images.KINDS) + "."})
        lock = conv_lock(person, cid)
        if not lock.acquire(timeout=10):
            return self.json(409, {"error": "In diesem Gespräch läuft schon eine Runde."})
        try:
            conv = load_conv(person, cid)
            if conv is None:
                return self.json(404, {"error": "Kein solches Gespräch."})
            a = self.assistant_for(conv, self.who())
            if isinstance(a, str):
                return self.json(403, {"error": a})
            if not may_input(a, kind):
                return self.json(403, {"error": NOT_ALLOWED[kind]})
            images.sweep(person_dir(person), cid, conv)
            try:
                if doc:
                    ident, chars = documents.put(person_dir(person), cid, data, FILES_QUOTA)
                    return self.json(200, {"id": ident, "chars": chars})
                return self.json(200, {"id": images.put(person_dir(person), cid, data, FILES_QUOTA)})
            except images.Refused as exc:
                return self.json(400, {"error": str(exc)})
        finally:
            lock.release()

    def case_outcome(self, person, conv, assertion, number, outcome):
        """0.14.0 (RFC-0103 D10): die Person hat bei den Vorgängen „Lösung passt“ oder „Passt
        nicht“ gesagt (als sie, über /platform/feedback/mine/…). Hier nur: im eigenen Verlauf
        vermerken und dem Gateway das Wort sagen, damit die Auswertung der Revision es zählt.
        Entschieden hat der Chat damit nichts -- er hält keinen Schlüssel der Vorgänge."""
        if outcome not in CASE_OUTCOMES:
            return self.json(400, {"error": "outcome ist accepted oder reopened."})
        k = next((c for c in conv.get("cases") or [] if c.get("number") == number), None)
        if k is None:
            return self.json(400, {"error": "Diesen Vorgang kennt dieses Gespräch nicht."})
        k["outcome"], k["outcome_at"] = outcome, now()
        counted = False
        i = unhappy_round(conv, k.get("index"))[0]
        rev = conv["messages"][i].get("rev") if i is not None else None
        if rev:
            st, _said = gw_assist("POST", f"/{conv.get('assistant')}/cases", assertion,
                                  {"rev": rev, "number": number, "outcome": outcome})
            counted = st == 200
        save_conv(person, conv)
        return self.json(200, dict(view_of(conv), counted=counted))

    def set_model(self, person, conv, assertion, body):
        """0.36.0 (RFC-0155 §7, D10): das Modell dieses Gesprächs -- ein Klick der Person.
        `model: ""` geht zurück zum Modell des Assistenten, `dismiss: true` blendet den
        Spar-Hinweis aus. Ein Modell, das der Chat nicht erreicht oder dessen Ampel über der
        des Gesprächs liegt, nimmt er nicht (das Gateway lehnte es ohnehin ab)."""
        if body.get("dismiss") is True:
            if conv.get("saving"):
                conv["saving"]["dismissed"] = True
            save_conv(person, conv, touch=False)
            return self.json(200, view_of(conv))
        want = body.get("model")
        if not isinstance(want, str) or len(want) > 120:
            return self.json(400, {"error": "model: ein Modellname oder leer."})
        if want:
            models, err = ki_models(assertion)
            hit = next((m for m in models if m["id"] == want), None)
            if hit is None:
                return self.json(400, {"error": err or f"Das Modell {want} erreicht dieser Chat nicht."})
            if LIGHT_RANK.get(hit.get("light"), 9) > LIGHT_RANK[conv_light(conv)]:
                return self.json(409, {"error": f"Das Modell {want} passt nicht zur Ampel dieses Gesprächs."})
            conv["model"] = want
        else:
            conv.pop("model", None)
        if conv.get("saving"):
            conv["saving"]["dismissed"] = True
        save_conv(person, conv, touch=False)
        return self.json(200, view_of(conv))

    def rate(self, person, who, conv, body):
        """0.10.0 (RFC-0101 Stufe 2): Sterne an eine Antwort (`index`) oder das Gespräch.
        Gespeichert wird im MCP-Gateway, als die Person; hier nur, was sie gegeben hat --
        damit ihr Verlauf es zeigt. `stars: null` zieht zurück."""
        stars = body.get("stars")
        if stars is not None and (not isinstance(stars, int) or isinstance(stars, bool) or not 0 <= stars <= 5):
            return self.json(400, {"error": "0 bis 5 Sterne."})
        index = body.get("index")
        aid, doc = rating_body(conv, index, stars, body.get("share") is True)
        if aid is None:
            return self.json(400, {"error": doc})
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            return self.json(401, {"error": NO_ASSERTION})
        a, origin = Home(assertion).find(aid, who)
        if a is None or origin != "gateway":
            return self.json(404, {"error": "Diesen Assistenten gibt es für dich nicht (mehr) im MCP-Gateway."})
        doc["view"] = a.get("view") or ""
        try:
            doc["gateway"] = gateway_for(a.get("gateway") or "")["name"]
        except Stop:
            doc["gateway"] = ""
        models, _err = ki_models(assertion)
        ml = next((x.get("light") for x in models if x["id"] == doc["model"]), "")
        doc["model_light"] = ml if ml in LIGHT_RANK else ""
        st, said = gw_assist("POST", f"/{aid}/ratings", assertion, doc)
        errs = gw_errors(st, said)
        if errs:
            return self.json(502 if st in (0, 500, 502) else 400, {"error": " ".join(errs)})
        target = conv if index is None else conv["messages"][index]
        if stars is None:
            target.pop("stars", None)
        else:
            target["stars"] = stars
        save_conv(person, conv)
        return self.json(200, dict(view_of(conv), rated={"index": index, "stars": stars,
                                                        "text": "text" in doc}))

    def wait_round(self, person, who, cid, body):
        """0.54.0 (RFC-0166 §5): ein wartender Aufruf, ohne Modell. Das Gespräch ist währenddessen nicht
        gesperrt, sonst könnten Abbrechen und eine neue Nachricht erst nach dem Aufruf wirken. Darum wird
        danach neu gelesen: Ist das Warten inzwischen vorbei, verfällt diese Antwort."""
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            return self.json(401, {"error": NO_ASSERTION})
        lock, call = conv_lock(person, cid), str(body.get("call") or "")

        def waiting():
            conv = load_conv(person, cid)
            return conv, (conv or {}).get("waiting") if ((conv or {}).get("waiting") or {}).get("call") == call else None
        conv, w = waiting()
        if conv is None:
            return self.json(404, {"error": "Kein solches Gespräch."})
        if w is None:
            return self.json(200, dict(view_of(conv), state="gone"))
        a = self.assistant_for(conv, who)
        if isinstance(a, str):
            return self.json(403, {"error": a})
        began = time.monotonic()
        try:
            msgs = McpWay(person, assertion, a, conv_light(conv), ws_of(conv)).rpc("tools/call", {"name": w["name"], "arguments": w["args"]})
        except Stop as exc:
            return self.json(200, dict(view_of(conv), state="error", said=exc.text))
        text, raw = loop.result_text(msgs), loop.raw_result(msgs, loop.MAX_RAW_CALL)
        if not lock.acquire(timeout=10):
            return self.json(409, {"error": "In diesem Gespräch läuft schon eine Runde."})
        try:
            conv, w = waiting()
            if conv is None:
                return self.json(404, {"error": "Kein solches Gespräch."})
            if w is None:
                return self.json(200, dict(view_of(conv), state="gone"))
            on = wait.goes_on(w, raw)
            if on and wait.seconds(w) < w["max"]:
                w["last"] = text
                save_conv(person, conv, touch=False)
                return self.json(200, dict(view_of(conv), state="wait", pause=0 if time.monotonic() - began > 2 else 2))
            note, by_person = {}, conv["messages"][-1].get("by") == "person"
            if by_person and panel.readable(raw):
                note["shown"] = panel.readable(raw)
            if a.get("views") and w["name"] in (conv.get("ui") or {}):
                note.update(view=conv["ui"][w["name"]]["resourceUri"], raw=loop.raw_result(msgs), arguments=w["args"])
            wait.finish(conv, text, now(), late=on, **note)
            save_conv(person, conv)
            return self.json(200, dict(view_of(conv), state="done" if by_person else "more"))
        finally:
            lock.release()

    def round(self, person, who, conv, action, body):
        # §5.2: ohne Zusicherung keine Runde -- nie ein Rückfall auf die App selbst.
        assertion = self.headers.get(ASSERTION, "").strip()
        if not assertion:
            # 0.5.2 (L18): the app cannot tell the two causes apart, so it
            # names both -- and the second one is the operator's to fix.
            return self.json(401, {"error": NO_ASSERTION})
        a = self.assistant_for(conv, who)
        if isinstance(a, str):
            return self.json(403, {"error": a})
        if action == "press":               # 0.39.0 (RFC-0160): ohne Modell, also auch ohne dessen Einrichtung
            try:
                return self.json(*press(person, assertion, a, conv, body))
            except Stop as exc:
                return self.json(exc.status if exc.status in (400, 401, 403) else 502, {"error": exc.text})
        if "CHAT_MODEL_EXTRA ist kein JSON-Objekt." in SETUP_ERRORS:
            return self.json(400, {"error": "CHAT_MODEL_EXTRA ist kein JSON-Objekt."})
        try:
            if action == "send":
                text = str(body.get("text") or "").strip()
                got, bad = codes.read(body.get("codes"))
                if bad:
                    return self.json(400, {"error": bad})
                if any(place.LABEL.search(c["text"]) for c in got):
                    return self.json(400, {"error": "Das ist das Etikett eines Ortes. Öffne es über „Ort scannen“."})
                if got and not may_input(a, "codes"):          # der Server entscheidet, nicht der Knopf
                    return self.json(403, {"error": "Codes sind bei diesem Assistenten nicht erlaubt."})
                if got and COMMAND.match(text):
                    return self.json(400, {"error": "Ein Befehl nimmt keine Codes mit. Sende sie einzeln."})
                pics, bad = images.attach(body.get("images"), person_dir(person), conv["id"], conv_light(conv))
                if bad:
                    return self.json(400, {"error": bad})
                for p in pics:
                    if not may_input(a, p["kind"]):
                        return self.json(403, {"error": NOT_ALLOWED[p["kind"]]})
                if pics and COMMAND.match(text):
                    return self.json(400, {"error": "Ein Befehl nimmt keine Bilder mit. Sende sie einzeln."})
                docs, bad = documents.attach(body.get("documents"), person_dir(person), conv["id"], conv_light(conv))
                if bad:
                    return self.json(400, {"error": bad})
                if docs and not may_input(a, documents.KIND):
                    return self.json(403, {"error": NOT_ALLOWED[documents.KIND]})
                if docs and COMMAND.match(text):
                    return self.json(400, {"error": "Ein Befehl nimmt keine Dokumente mit. Sende sie einzeln."})
                if len(text) > MAX_TEXT or not (text or got or pics or docs):
                    return self.json(400, {"error": f"Eine Nachricht hat 1 bis {MAX_TEXT} Zeichen."})
                if conv.get("waiting"):
                    wait.stop(conv, now())              # wer schreibt, wartet nicht mehr
                if loop.pending_calls(conv["messages"]):
                    return self.json(409, {"error": "Erst den offenen Werkzeugaufruf bestätigen "
                                                    "oder ablehnen."})
                if pics:
                    ok_, why = sees(conv_model(conv, a), assertion)     # vor dem Senden, nicht danach
                    if not ok_:
                        return self.json(409, {"error": why})
                if docs:
                    why = reads(docs, conv_model(conv, a), assertion)
                    if why:
                        return self.json(409, {"error": why})
                if workspace_command(person, self.person_name(), assertion, a, conv, text):
                    pass
                elif COMMAND.match(text):
                    run_command(McpWay(person, assertion, a, conv_light(conv), ws_of(conv)), a,
                                conv["messages"], text)
                else:
                    conv["messages"].append(dict({"role": "user", "content": text, "at": now()},
                                                 **({"codes": got} if got else {}),
                                                 **({"images": pics} if pics else {}),
                                                 **({"documents": docs} if docs else {})))
                if conv.pop("title_from", None) or not conv.get("title"):
                    conv["title"] = (text or codes.said({"codes": got, "images": pics, "documents": docs}).replace("\n", " "))[:60]
                save_conv(person, conv)
            decision = body.get("decision") if isinstance(body.get("decision"), dict) else None
            state = step(person, self.person_name(), assertion, a, conv, decision)
        except Stop as exc:
            save_conv(person, conv)
            if exc.status == 400:
                return self.json(400, {"error": exc.text})
            return self.json(200, dict(view_of(conv), state="error", said=exc.text))
        save_conv(person, conv)
        return self.json(200, dict(view_of(conv), state=state))


def sweep_files():
    """0.41.0 (D11): beim Start räumen, was kein Gespräch und keine Nachricht mehr nennt."""
    people = os.path.join(DATA, "people")
    for person in os.listdir(people) if os.path.isdir(people) else ():
        where = os.path.join(people, person, "files")
        for cid in os.listdir(where) if os.path.isdir(where) else ():
            if CONV.match(cid):
                try:
                    images.sweep(person_dir(person), cid, load_conv(person, cid))
                except (OSError, ValueError) as exc:
                    print(f"Bilder nicht aufgeräumt: {type(exc).__name__}", file=sys.stderr)


def main():
    os.makedirs(DATA, exist_ok=True)
    sweep_files()
    if NOTES.on:
        threading.Thread(target=NOTES.run, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"oaap-chat {VERSION} auf {PORT}; MCP-Client: {'ja' if CLIENT_KEY and CLIENT_URL else 'nein'}; "
          f"Modell: {'Destination ki' if KI_URL else ('KI-Gateway über die Plattform' + (' ' + AI_GATEWAY if AI_GATEWAY else '') if model_ready() else 'nein')}; Berechtigungen: "
          f"{'ja' if AUTHZ.url else 'nein (Team-Assistenten unsichtbar)'}; Assistenten "
          f"in der Datei {len(STORE.all())}" + (f"; FEHLER: {' '.join(SETUP_ERRORS)}" if SETUP_ERRORS else ""),
          flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
