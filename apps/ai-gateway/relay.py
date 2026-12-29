"""Die Weiterleitung — durchreichen, nicht vermitteln (RFC-0023 A1).

Der Verkehr fließt durch jede Schicht, weil jede Schicht protokolliert
und misst; eine Schicht, die den Verkehr nicht sieht, kann beides
nicht. Der Preis (Latenz, ein Ausfallpunkt mehr) ist bewusst genommen,
und die Gegenleistung ist, dass jedes Gateway ohne Rückfrage sagen
kann, was ein Schlüssel verbraucht hat.

Zwei Eigenschaften, die hier in der Bauform stecken:

- **Zugangsdaten verlassen dieses Modul nie.** Sie gehen in den
  Authorization-Header der ausgehenden Anfrage und in keine Antwort,
  keine Fehlermeldung und keine Messzeile (Spec §4).
- **Inhalte werden nicht angefasst.** Es wird durchgeschrieben und
  ausschließlich nach dem `usage`-Feld gesehen. Kein Puffern des
  Gesprächs, kein Protokollieren, keine Auswertung (Spec §6).
"""
import json
import time
import urllib.error
import urllib.request

import props

# Wie lange auf ein Modell gewartet wird. Ein großes Modell mit langem
# Kontext braucht Minuten; ein zu kurzer Wert erzeugt Abbrüche, die wie
# ein Fehler der Bezugsquelle aussehen, aber unsere Ungeduld sind.
CONNECT_TIMEOUT = 20
READ_TIMEOUT = 600


class Upstream:
    """Antwort einer Bezugsquelle. `resp` ist offen, solange gestreamt wird."""

    def __init__(self, status, content_type="", body=b"", resp=None, error=""):
        self.status = status
        self.content_type = content_type
        self.body = body
        self.resp = resp
        self.error = error

    def close(self):
        if self.resp is not None:
            try:
                self.resp.close()
            except Exception:
                pass


def upstream_url(base, path):
    """Adresse bei der Quelle: Basis + Pfad, ohne `/v1` doppelt.

    Eine Quelle wird mit ihrer OpenAI-Basis eingetragen, also bis `/v1`
    (`https://api.groq.com/openai/v1`); der Pfad des Verbrauchers beginnt
    ebenfalls mit `/v1`. Bis 0.4.0 wurden beide einfach aneinandergehängt
    — `…/v1/v1/chat/completions`, eine 404 bei jeder echten Quelle, gefunden
    erst am Knoten (RFC-0064 §12). Eine Basis ohne `/v1` (die Umgehung,
    die jemand eingetragen haben könnte) bekommt den Pfad unverändert.
    """
    if base.endswith("/v1") and path.startswith("/v1/"):
        return base + path[3:]
    return base + path


# Was an eine Quelle weitergeht (Spec §4.3): bekannte Felder, sonst nichts. Manche Quellen
# lesen in der Anfrage, WOHIN sie geht (`models`, `provider`, `route`, `fallbacks`, `api_base`);
# damit wählte der Aufrufer Modell und Anbieter selbst, an Freigabe und Ampel vorbei (CS 1299).
FIELDS = frozenset("""
    model messages prompt suffix input stream stream_options n stop seed user metadata store modalities
    temperature top_p top_k min_p top_a typical_p presence_penalty frequency_penalty repetition_penalty
    repeat_penalty repeat_last_n mirostat mirostat_eta mirostat_tau logit_bias logprobs top_logprobs
    max_tokens max_completion_tokens min_tokens ignore_eos stop_token_ids skip_special_tokens
    tools tool_choice parallel_tool_calls functions function_call response_format prediction
    grammar json_schema structured_outputs guided_json guided_regex guided_choice guided_grammar
    reasoning reasoning_effort reasoning_format include_reasoning thinking think enable_thinking
    thinking_budget chat_template_kwargs verbosity cache_control prompt_cache_key cache_prompt
    safety_identifier keep_alive options audio dimensions encoding_format truncate
    """.split())


# Werkzeuge, die der AUFRUFER ausführt. Jede andere Art läuft beim Anbieter: eine Websuche, ein
# fremder MCP-Server, ein Dateispeicher. Damit gingen Inhalte an Dritte, die weder in der Freigabe
# noch in der Ampel der Quelle vorkommen (CS 1304).
CALLER_TOOLS = ("function", "custom")


def _tool_kind(tool):
    """Die Art eines Werkzeugs; ohne `type` zählt, ob es eine Funktion beschreibt."""
    if not isinstance(tool, dict):
        return "?"
    if "type" in tool:
        return tool["type"] if isinstance(tool["type"], str) else "?"
    return "function" if isinstance(tool.get("function"), dict) else "?"


def known_fields(payload):
    """(was weitergeht, Namen dessen, was wegfällt)"""
    out = {k: v for k, v in payload.items() if k in FIELDS}
    gone = sorted(k for k in payload if k not in FIELDS)
    if out.get("tools"):
        given = out["tools"] if isinstance(out["tools"], list) else [None]
        mine = [t for t in given if _tool_kind(t) in CALLER_TOOLS]
        gone += ["tools:" + _tool_kind(t) for t in given if _tool_kind(t) not in CALLER_TOOLS]
        if mine:
            out["tools"] = mine
        else:                          # eine Wahl ohne Werkzeuge lehnen Quellen ab
            for k in ("tools", "tool_choice", "parallel_tool_calls"):
                out.pop(k, None)
    choice = out.get("tool_choice")
    if isinstance(choice, dict) and choice.get("type") == "allowed_tools":
        listed = choice.get("allowed_tools") if isinstance(choice.get("allowed_tools"), dict) else choice
        bad = [t for t in listed.get("tools") or [] if _tool_kind(t) not in CALLER_TOOLS]
    else:
        bad = isinstance(choice, dict) and _tool_kind(choice) not in CALLER_TOOLS
    if bad:
        del out["tool_choice"]
        gone.append("tool_choice")
    return out, gone


class _Stay(urllib.request.HTTPRedirectHandler):
    """Keine Umleitung: die Zugangsdaten gelten der eingetragenen Adresse, keiner anderen."""

    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_Stay)
# Sagen, wer fragt: die Kennung „Python-urllib“ weist der Vorfilter mancher Anbieter ab (Groq: 403, 24.12.2026).
_OPENER.addheaders = [("User-Agent", "oaap-ai-gateway")]
MOVED = "die Bezugsquelle leitet um (HTTP {}); bitte ihre endgültige Adresse eintragen"


def _open(req, timeout):
    return _OPENER.open(req, timeout=timeout)


SAMPLING = ("temperature", "top_p", "top_k")


def is_anthropic(url):
    """Die OpenAI-kompatible Tür von Anthropic (api.anthropic.com/v1)."""
    return "//api.anthropic.com" in (url or "")


def outgoing(supplier, payload):
    """Was die Quelle bekommt: ohne Sampling-Parameter, wenn sie sie ablehnt.

    Neuere Claude-Modelle antworten auf `temperature` (außer 1) und `top_p`
    mit 400 — viele Clients (LM Studio, IDE-Plugins, n8n) schicken sie
    trotzdem mit. Weggelassen wird nur, was die Quelle ablehnt; den Inhalt
    fasst das nicht an (Spec §6).
    """
    if not (supplier.get("drop_sampling") or is_anthropic(supplier.get("url"))):
        return payload
    return {k: v for k, v in payload.items() if k not in SAMPLING}


def call(supplier, path, payload, timeout=READ_TIMEOUT, stream=False):
    """Eine Anfrage an eine Bezugsquelle. Wirft nicht, sondern berichtet."""
    url = upstream_url(supplier["url"], path)
    data = json.dumps(outgoing(supplier, payload)).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "*/*"}
    if supplier.get("credential"):
        headers["Authorization"] = "Bearer " + supplier["credential"]
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        resp = _open(req, timeout)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            exc.close()
            return Upstream(0, error=MOVED.format(exc.code))
        body = b""
        try:
            body = exc.read()
        except Exception:
            pass
        return Upstream(exc.code, exc.headers.get("Content-Type", ""), body)
    except Exception as exc:  # Verbindung, DNS, TLS, Zeitüberschreitung
        # Absichtlich nur die Art des Fehlers, nie die URL mit etwaigen
        # Zugangsdaten darin.
        return Upstream(0, error=f"{type(exc).__name__}: {exc}")
    ctype = resp.headers.get("Content-Type", "")
    if stream:
        return Upstream(resp.status, ctype, resp=resp)
    body = resp.read()
    resp.close()
    return Upstream(resp.status, ctype, body)


def probe(supplier, timeout=15):
    """Wie probe_list, aber nur die Kennungen der Modelle (die Form vor 0.11)."""
    status, ms, entries, error = probe_list(supplier, timeout)
    return status, ms, [e["id"] for e in entries], error


def probe_list(supplier, timeout=15):
    """Verbindungstest (0.6): `GET …/models` bei der Quelle -- ein Ping, der
    auch die Anmeldung prüft, aber kein Modell rechnen lässt und nichts kostet.

    Gibt (status, ms, einträge, error) zurück; ein Eintrag ist
    {"id": …, "props": {…}} -- `props` ist, was die Quelle über das Modell
    ausdrücklich sagt (props.from_listing, RFC-0106 §2.3). Wie überall hier: nie die
    Zugangsdaten, und bei einem Fehler nur seine Art. Bei einer HTTP-Ablehnung
    ist `error` der Anfang ihres Rumpfs (höchstens 300 Zeichen): Die Plattform
    sagt dort, ob ein Tunnel fehlt oder ein Angebot (oaap.net.connector).
    """
    url = upstream_url(supplier["url"], "/v1/models")
    headers = {"Accept": "application/json"}
    if supplier.get("credential"):
        headers["Authorization"] = "Bearer " + supplier["credential"]
    if is_anthropic(supplier["url"]):
        # Die Modellliste von Anthropic verlangt die Version (gemessen
        # 13.11.: ohne sie 400 „anthropic-version: header is required“,
        # mit ihr 200) und blättert ab 20 Einträgen.
        headers["anthropic-version"] = "2023-06-01"
        url += "?limit=1000"
    started = time.monotonic()
    try:
        resp = _open(urllib.request.Request(url, headers=headers), timeout)
        body = resp.read(2 * 1024 * 1024)
        status = resp.status
        resp.close()
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            exc.close()
            return 0, int((time.monotonic() - started) * 1000), [], MOVED.format(exc.code)
        try:
            said = exc.read(300).decode("utf-8", "replace")
        except Exception:
            said = ""
        return exc.code, int((time.monotonic() - started) * 1000), [], said
    except Exception as exc:
        reason = getattr(exc, "reason", None)
        kind = type(reason).__name__ if reason is not None else type(exc).__name__
        text = str(reason if reason is not None else exc)
        return 0, int((time.monotonic() - started) * 1000), [], f"{kind}: {text}"[:200]
    ms = int((time.monotonic() - started) * 1000)
    doc = _safe_json(body)
    entries = []
    if isinstance(doc, dict) and isinstance(doc.get("data"), list):
        entries = [{"id": str(m.get("id")), "props": props.from_listing(m),
                    "owner": str(m.get("owned_by") or "")}
                   for m in doc["data"] if isinstance(m, dict) and m.get("id")]
    elif isinstance(doc, dict) and isinstance(doc.get("models"), list):     # Ollama /api/tags
        entries = [{"id": str(m.get("name")), "props": props.from_listing(m),
                    "owner": "library"}
                   for m in doc["models"] if isinstance(m, dict) and m.get("name")]
    return status, ms, entries, ""


def ollama_show(supplier, model, timeout=5):
    """`POST <basis>/api/show` bei einer Ollama-Quelle -- {prop: wert} oder {}.

    Nur für Ziele, über die die Modellliste nichts sagt (RFC-0106 §2.3); ein
    Fehler ist keine Auskunft und gibt {}.
    """
    base = supplier["url"].rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if supplier.get("credential"):
        headers["Authorization"] = "Bearer " + supplier["credential"]
    try:
        resp = _open(urllib.request.Request(
            base + "/api/show", data=json.dumps({"model": model}).encode("utf-8"),
            headers=headers, method="POST"), timeout)
        doc = _safe_json(resp.read(4 * 1024 * 1024))
        resp.close()
    except Exception:
        return {}
    return props.from_ollama_show(doc)


def call_json(supplier, path, payload, timeout=READ_TIMEOUT):
    """Nicht-Strom-Fall: Antwort plus Token-Zahlen aus `usage`."""
    up = call(supplier, path, payload, timeout=timeout, stream=False)
    counts = (None, None)
    if 200 <= up.status < 300:
        counts = usage_of(_safe_json(up.body))
    return up, counts


def open_stream(supplier, path, payload, timeout=READ_TIMEOUT, must_count=False):
    """Strom-Fall, mit einem Rückfall für Quellen ohne `stream_options`.

    Nach Token-Zahlen im Strom muss ausdrücklich gefragt werden
    (`stream_options.include_usage`). Nicht jede OpenAI-kompatible
    Quelle kennt das Feld; manche antworten darauf mit 400. Dann wird
    **einmal ohne** wiederholt — und die Messzeile sagt später ehrlich,
    dass es keine Zahlen gab, statt welche zu schätzen (Spec §5).

    Gefragt wird immer, auch wenn der Aufrufer `include_usage` abgeschaltet
    hat: sonst wählte er selbst, ob sein Budget zählt (CS 1293).
    `must_count` (ein Schlüssel mit Budget): kein Rückfall ohne Zahlen.
    """
    given = payload.get("stream_options")
    asked = dict(payload)
    asked["stream_options"] = {**(given if isinstance(given, dict) else {}), "include_usage": True}
    up = call(supplier, path, asked, timeout=timeout, stream=True)
    if up.status == 400:
        if must_count:
            if b"stream_options" in up.body or b"include_usage" in up.body:
                return Upstream(0, error=NO_COUNTS), False
            return up, True
        up.close()
        plain = {k: v for k, v in payload.items() if k != "stream_options"}
        return call(supplier, path, plain, timeout=timeout, stream=True), False
    return up, True


NO_COUNTS = "nennt keinen Verbrauch, dieser Schlüssel hat ein Budget"
DRAIN_SECONDS = 900.0


def usage_unwanted(payload):
    """Hat der Aufrufer die Zahlen im Strom ausdrücklich abbestellt?"""
    given = payload.get("stream_options", {})
    return not isinstance(given, dict) or given.get("include_usage", True) is not True


def pump(up, write, on_usage=None, drain=False, hide_usage=False):
    """Schreibt einen SSE-Strom durch und liest dabei nur `usage` mit.

    Zeilenweise, weil SSE zeilenweise ist. Der Inhalt wird
    weitergereicht, nicht gesammelt: Was hier nicht im Speicher landet,
    kann auch nirgends hinfallen.

    `on_usage(ein, aus, dokument)` (RFC-0155): darf für das Stück mit den
    Token-Zahlen ein geändertes Dokument zurückgeben -- `usage.oaap_points`.
    Nur dieses Stück; jedes andere geht Byte für Byte durch.

    `drain` (Schlüssel mit Budget): Geht der Client vorzeitig, wird die Quelle
    trotzdem zu Ende gelesen, höchstens DRAIN_SECONDS -- die Zahlen stehen erst
    im letzten Stück. Ohne Budget endet der Strom wie bisher sofort und gibt die
    Quelle frei. `hide_usage`: das reine Zahlenstück nicht weiterreichen.
    """
    in_tokens = out_tokens = None
    until = None                       # gesetzt, sobald der Client weg ist
    while True:
        if until is not None and time.monotonic() > until:
            raise TimeoutError("nach dem Client nicht zu Ende gekommen")
        line = up.resp.readline()
        if not line:
            break
        if line.startswith(b"data:"):
            chunk = line[5:].strip()
            if chunk and chunk != b"[DONE]":
                doc = _safe_json(chunk)
                got = usage_of(doc)
                if got[0] is not None or got[1] is not None:
                    in_tokens, out_tokens = got
                    changed = on_usage(got[0], got[1], doc) if on_usage else None
                    if changed is not None:
                        end = b"\r\n" if line.endswith(b"\r\n") else b"\n"
                        line = (b"data: " + json.dumps(changed, ensure_ascii=False).encode("utf-8")
                                + end)
                    if hide_usage and doc.get("choices") == []:
                        continue
        if until is None:
            try:
                write(line)
            except Exception:
                if not drain:
                    raise
                until = time.monotonic() + DRAIN_SECONDS
    return in_tokens, out_tokens


def whole(up, write, on_usage=None):
    """Die Quelle antwortet trotz `stream` mit einem ganzen Dokument (0.20.12): durchreichen und die
    Token-Zahlen daraus lesen. Ist der Client schon weg, zählen sie trotzdem."""
    raw = up.resp.read()
    doc = _safe_json(raw)
    counts = usage_of(doc)
    if counts != (None, None) and on_usage:
        changed = on_usage(counts[0], counts[1], doc)
        if changed is not None:
            raw = json.dumps(changed, ensure_ascii=False).encode("utf-8")
    try:
        write(raw)
    except OSError:
        pass
    return counts


def usage_of(doc):
    """`prompt_tokens` / `completion_tokens`, wenn die Quelle sie nennt."""
    if not isinstance(doc, dict):
        return None, None
    usage = doc.get("usage")
    if not isinstance(usage, dict):
        return None, None
    def num(*names):
        for name in names:
            value = usage.get(name)
            if isinstance(value, int):
                return value
        return None
    return num("prompt_tokens", "input_tokens"), num("completion_tokens", "output_tokens")


def error_body(raw):
    """Eine 4xx-Antwort der Quelle so, wie OpenAI-Clients sie lesen (seit 0.18.1).

    OpenRouter schreibt `error.code` als Zahl (`429`), OpenAI als Text. Copilot
    in Eclipse ruft darauf `startsWith` auf und meldet dann nur „o?.startsWith
    is not a function“ statt der Meldung der Quelle. Also: `code` und `type`
    als Text; alles andere bleibt Byte für Byte, wie die Quelle es schickte.
    """
    doc = _safe_json(raw)
    err = doc.get("error") if isinstance(doc, dict) else None
    if not isinstance(err, dict):
        return raw
    changed = False
    for field in ("code", "type"):
        value = err.get(field)
        if value is not None and not isinstance(value, str):
            err[field] = str(value)
            changed = True
    return json.dumps(doc, ensure_ascii=False).encode("utf-8") if changed else raw


def _safe_json(raw):
    try:
        return json.loads(raw)
    except Exception:
        return None
