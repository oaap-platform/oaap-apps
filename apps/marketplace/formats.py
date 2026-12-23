"""Dateiformate (RFC-0077 §17, D21): Endung, Medientyp, Prüfung, Ansicht -- an EINER Stelle.

Ein weiteres Format ist eine Zeile in FORMATS. Mit `show` lässt es sich auf der
Seite lesen: `rendered()` macht daraus HTML, roh ist immer der Text selbst.
Unbekanntes kann man nur laden.

SVG ist ein Dokument und könnte Skript tragen. Angenommen wird nur ein passives
(`check_svg`), gezeigt wird es nur als <img> (dort läuft kein Skript), und
ausgeliefert mit einer Sandbox-Richtlinie. Drei Riegel, weil fremde Seiten die
Datei auch auf andere Art einbinden können.
"""
import base64
import html
import json
import re
from xml.parsers import expat

import yaml

import render

# Endung: (Medientyp, Ansicht oder "")
FORMATS = {
    "md": ("text/markdown", "markdown"), "yaml": ("application/yaml", "yaml"), "yml": ("application/yaml", "yaml"),
    "json": ("application/json", "json"), "svg": ("image/svg+xml", "svg"), "txt": ("text/plain", "text"),
    "csv": ("text/csv", "text"),
    "pdf": ("application/pdf", ""), "png": ("image/png", ""), "jpg": ("image/jpeg", ""),
    "jpeg": ("image/jpeg", ""), "webp": ("image/webp", ""), "zip": ("application/zip", ""),
}
DEFAULT_EXTENSIONS = "zip,pdf,png,jpg,jpeg,webp,svg,txt,md,json,yaml,yml,csv"
OLD_DEFAULT = "zip,pdf,png,jpg,txt,md,json"      # Vorgabe bis 0.6: steht in alten Instanzen als Wert
MAX_SHOW = 2 * 1024 * 1024                       # so viel zeigt die Seite; der Rest nur zum Laden
MAX_SVG = 2 * 1024 * 1024
MAX_TEXT = 32 * 1024 * 1024                      # größer wird kein Textformat geprüft, also abgelehnt


class Bad(Exception):
    pass


def ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in (name or "") else ""


def extensions(raw):
    """Die erlaubten Endungen. Die alte Vorgabe gilt als „nichts eingestellt“."""
    raw = ",".join(x.strip().lower().lstrip(".") for x in (raw or "").split(",") if x.strip())
    return set((DEFAULT_EXTENSIONS if raw in ("", OLD_DEFAULT) else raw).split(","))


def media(name):
    return FORMATS.get(ext(name), ("application/octet-stream", ""))[0]


def kind(name):
    """markdown, yaml, json, svg, text -- oder "" = nur laden."""
    return FORMATS.get(ext(name), ("", ""))[1]


# ------------------------------------------------------------------ Prüfen ---
def check_text(name, data):
    """Textformate: lesbar und gültig? -> der Text. Wirft Bad mit der Stelle."""
    if len(data) > MAX_TEXT:
        raise Bad(f"Eine Textdatei darf höchstens {MAX_TEXT >> 20} MB groß sein; größer bitte als ZIP.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Bad("Die Datei ist nicht in UTF-8.")
    k = kind(name)
    if k == "json":
        try:
            json.loads(text)
        except ValueError as e:
            raise Bad(f"Kein gültiges JSON: {e}")
        except RecursionError:
            raise Bad("Das JSON ist zu tief verschachtelt.")
    elif k == "yaml":
        try:
            # nur zerlegen, nichts erzeugen: Verweise und eigene Typen bleiben Text
            for _ in yaml.parse(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
                pass
        except yaml.YAMLError as e:
            m = getattr(e, "problem_mark", None)
            # bricht der Text mitten im Ausdruck ab, nennt der Leser die Zeile hinter der letzten
            last = len(text.rstrip().splitlines()) or 1
            where = "" if not m else f" in Zeile {last}, am Ende der Datei" if m.line + 1 > last \
                else f" in Zeile {m.line + 1}, Spalte {m.column + 1}"
            raise Bad(f"Kein gültiges YAML{where}: {getattr(e, 'problem', None) or 'nicht lesbar'}")
        except RecursionError:
            raise Bad("Das YAML ist zu tief verschachtelt.")
    elif k == "svg":
        check_svg(data)
    return text


SVG_NS = "http://www.w3.org/2000/svg"
SVG_BAD = {"script", "foreignobject", "iframe", "embed", "object", "handler", "listener", "audio", "video", "canvas"}
CSS_URL = re.compile(r"url\(\s*['\"]?\s*([^)'\"\s]*)", re.I)
DATA_IMAGE = re.compile(r"^data:image/(png|jpeg|webp|gif);base64,", re.I)


def _css(text):
    if "\\" in text or "@import" in text.lower() or "expression(" in text.lower():
        raise Bad("Das SVG lädt etwas nach oder verschleiert es (Stilangaben).")
    for u in CSS_URL.findall(text):
        if not u.startswith("#") and not DATA_IMAGE.match(u):
            raise Bad("Das SVG verweist in seinen Stilangaben nach außen.")


def check_svg(data):
    """Nur ein passives SVG: kein Skript, keine Ereignisse, nichts von außen, keine Entitäten."""
    if len(data) > MAX_SVG:
        raise Bad(f"Ein SVG darf höchstens {MAX_SVG >> 20} MB groß sein.")
    stack, css = [], []

    def start(tag, attrs):
        ns, _, name = tag.rpartition("|")
        low = name.lower()
        if not stack and (low != "svg" or ns != SVG_NS):
            raise Bad("Das ist kein SVG (das erste Element ist nicht <svg> mit dem SVG-Namensraum).")
        if low in SVG_BAD or ns.endswith("/xhtml"):
            raise Bad(f"Das SVG enthält <{name[:30]}>; erlaubt ist nur eine Grafik ohne Skript und ohne HTML."
                      + (" Mermaid: mit htmlLabels: false exportieren." if low == "foreignobject" else ""))
        for k, v in attrs.items():
            a = k.rpartition("|")[2].lower()
            if a == "base":
                raise Bad("Das SVG setzt eine eigene Basisadresse (xml:base).")
            if a.startswith("on"):
                raise Bad(f"Das SVG enthält ein Ereignis ({a[:30]}).")
            if a in ("href", "src") and not v.strip().startswith("#") and not (
                    low in ("image", "feimage") and DATA_IMAGE.match(v.strip())):
                raise Bad(f"Das SVG verweist nach außen (<{name[:30]}>, {a}).")
            # animate/set kann ein Attribut erst später setzen
            if a == "attributename" and (v.strip().lower().endswith("href") or v.strip().lower().startswith("on")):
                raise Bad("Das SVG ändert Verweise oder Ereignisse zur Laufzeit.")
            if a == "style" or "url(" in v.lower():
                _css(v)
        stack.append(low)

    def end(_tag):
        if stack.pop() == "style":
            _css("".join(css))
            css.clear()

    def chars(t):
        if stack and stack[-1] == "style":
            css.append(t)

    def refuse(*_a):
        raise Bad("Das SVG enthält DOCTYPE, Entitäten oder ein eingebundenes Stylesheet. Bitte ohne exportieren.")
    x = expat.ParserCreate(namespace_separator="|")
    x.StartElementHandler, x.EndElementHandler, x.CharacterDataHandler = start, end, chars
    x.StartDoctypeDeclHandler = x.EntityDeclHandler = x.ProcessingInstructionHandler = refuse
    try:
        x.Parse(data, True)
    except expat.ExpatError as e:
        raise Bad(f"Kein gültiges SVG: {e}")


# ------------------------------------------------------------------ Zeigen ---
YAML_KEY = re.compile(r"^(\s*(?:- )*)([^\s#'\"\[{&*!|>%@`-][^:#]*?|'[^']*'|\"[^\"]*\")(:)(?=\s|$)")


def _yaml(text):
    out = []
    for line in text.split("\n"):
        m = YAML_KEY.match(line)
        if line.lstrip().startswith("#"):
            out.append(f'<span class="k-note">{html.escape(line)}</span>')
        elif m:
            out.append(f'{html.escape(m.group(1))}<span class="k-key">{html.escape(m.group(2))}</span>:'
                       + html.escape(line[m.end():]))
        else:
            out.append(html.escape(line))
    return "<pre><code>" + "\n".join(out) + "</code></pre>"


def rendered(name, text, image_for=None):
    """Die dargestellte Fassung als HTML, oder None, wenn es nur den Text gibt."""
    k = kind(name)
    if k == "markdown":
        return render.to_html(text, image_for=image_for)
    if k == "yaml":
        return _yaml(text)
    if k == "json":
        try:
            nice = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except (ValueError, RecursionError):
            return None
        return "<pre><code>" + html.escape(nice) + "</code></pre>"
    if k == "svg":
        try:                                      # auch was vor 0.7 hereinkam, wird erst jetzt geprüft
            check_svg(text.encode())
        except Bad:
            return None
        return ('<p><img class="svg-img" alt="" src="data:image/svg+xml;base64,'
                + base64.b64encode(text.encode()).decode() + '"></p>')
    return None
