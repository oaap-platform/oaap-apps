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
import zipfile
from xml.parsers import expat

import yaml

import render

# Endung: (Medientyp, Ansicht oder "")
FORMATS = {
    "md": ("text/markdown", "markdown"), "yaml": ("application/yaml", "yaml"), "yml": ("application/yaml", "yaml"),
    "json": ("application/json", "json"), "svg": ("image/svg+xml", "svg"), "txt": ("text/plain", "text"),
    "csv": ("text/csv", "text"), "html": ("text/html", "html"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", ""),
    "pdf": ("application/pdf", ""), "png": ("image/png", ""), "jpg": ("image/jpeg", ""),
    "jpeg": ("image/jpeg", ""), "webp": ("image/webp", ""), "zip": ("application/zip", ""),
}
DEFAULT_EXTENSIONS = "zip,pdf,png,jpg,jpeg,webp,svg,txt,md,json,yaml,yml,csv,pptx"
# Frühere Vorgaben (bis 0.6, bis 0.7) stehen in alten Instanzen als Wert
OLD_DEFAULTS = ("zip,pdf,png,jpg,txt,md,json", "zip,pdf,png,jpg,jpeg,webp,svg,txt,md,json,yaml,yml,csv")
RENDERED = {"markdown", "yaml", "json", "svg"}    # die dargestellte Fassung baut die App; HTML nie (RFC-0158 §4)
MACROS = {"pptm", "potm", "ppsm", "ppam"}         # PowerPoint mit Makros: nie, auch wenn es jemand einstellt
MAX_HTML = 16 * 1024 * 1024                       # ein Entwurf bringt alles mit; mehr reicht kein Browser flott durch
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
    return set((DEFAULT_EXTENSIONS if raw in ("", *OLD_DEFAULTS) else raw).split(",")) - MACROS


def media(name):
    return FORMATS.get(ext(name), ("application/octet-stream", ""))[0]


def kind(name):
    """markdown, yaml, json, svg, text, html -- oder "" = nur laden."""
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
    if k == "html":
        if len(data) > MAX_HTML:
            raise Bad(f"Ein HTML-Entwurf darf höchstens {MAX_HTML >> 20} MB groß sein.")
        if "<" not in text:
            raise Bad("Das ist kein HTML.")
    elif k == "json":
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


# ---------------------------------------------------------- HTML-Entwürfe ---
# RFC-0158 §4: Ein Entwurf darf nichts aus dem Netz holen. Er wird trotzdem angenommen;
# gesagt wird, was ihm in der Vorschau fehlen wird. Muster, keine Auswertung: gefunden
# wird, was wörtlich dasteht. Jede Wiederholung ist begrenzt (fremder Text).
_W = r"[ \t\r\n]{0,20}"
H_TAG = re.compile(r"<(script|img|link|source|video|audio|iframe|frame|embed|object|input|image)\b([^<>]{0,5000})>", re.I)
H_ATTR = re.compile(r"[ \t\r\n\"'](src|href|data|poster|rel|xlink:href)" + _W + "=" + _W
                    + r"(?:\"([^\"]{0,2000})|'([^']{0,2000})|([^ \t\r\n\"'>]{1,2000}))", re.I)
H_CSS = re.compile(r"(?:\burl\(" + _W + r"|@import" + _W + r"(?=[\"']))[\"']?([^)\"' \t\r\n]{1,2000})", re.I)
H_JS = re.compile(r"(?:\bfrom|\bimport|\bfetch|\bimportScripts|\bWebSocket|\bEventSource)" + _W + r"\(?" + _W
                  + r"[\"'`]((?:(?:https?|wss?):)?//[^\"'`\s]{1,300})", re.I)
H_STORE = re.compile(r"\b(localStorage|sessionStorage|indexedDB)\b")
INSIDE = ("#", "data:", "blob:", "about:", "javascript:")
FRAMES = {"iframe", "frame", "embed", "object"}


def check_html(text):
    """Was der Vorschau eines HTML-Entwurfs fehlen wird: {loads: […], frames: bool, store: bool}."""
    loads, frames = {}, False

    def add(v):
        v = html.unescape(v).strip()
        # Platzhalter aus Skripten (${x}, {{x}}, ' + x) sind keine Adresse
        if v and not v.lower().startswith(INSIDE) and not re.search(r"[${}<\\'\"]", v) and len(loads) < 20:
            loads[v[:160]] = 1
    for m in H_TAG.finditer(text):
        tag = m.group(1).lower()
        attrs = {a.group(1).lower(): next((g for g in a.groups()[1:] if g is not None), "")
                 for a in H_ATTR.finditer(" " + m.group(2))}
        if tag in FRAMES:
            frames = True
        elif tag == "link":
            if re.search(r"stylesheet|preload|manifest", attrs.get("rel", ""), re.I):
                add(attrs.get("href", ""))
        else:
            for k in ("src", "poster", "xlink:href") + (("href",) if tag == "image" else ()):
                add(attrs.get(k, ""))
    for rx in (H_CSS, H_JS):
        for m in rx.finditer(text):
            add(m.group(1))
    return {"loads": list(loads), "frames": frames, "store": bool(H_STORE.search(text))}


# ------------------------------------------------------------- PowerPoint ---
MAX_SLIDES, MAX_XML, MAX_SLIDE_TEXT = 500, 8 * 1024 * 1024, 200_000
SLIDE = re.compile(r"^ppt/(slides|notesSlides)/[A-Za-z]+(\d{1,5})\.xml$")
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main|"


def _slide_text(data):
    out, on = [], [False]

    def start(tag, _a):
        on[0] = tag == A_NS + "t"
        if tag == A_NS + "p":
            out.append(" ")

    def end(_tag):
        on[0] = False

    def refuse(*_a):
        raise Bad("Die PowerPoint-Datei enthält eine unerlaubte Dokumentart (DOCTYPE).")
    x = expat.ParserCreate(namespace_separator="|")
    x.StartElementHandler, x.EndElementHandler = start, end
    x.CharacterDataHandler = lambda t: out.append(t) if on[0] else None
    x.StartDoctypeDeclHandler = x.EntityDeclHandler = refuse
    try:
        x.Parse(data, True)
    except expat.ExpatError as e:
        raise Bad(f"Eine Folie ist nicht lesbar: {e}")
    return " ".join("".join(out).split())


def read_pptx(path):
    """Der Text der Folien, im Speicher gelesen, nichts wird ausgeführt: {slides, text, notes}.
    Wirft Bad, wenn es keine PowerPoint-Datei ist oder Makros darin stehen."""
    slides, notes, budget = [], [], 4 * MAX_XML
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            names = {i.filename for i in infos}
            if "ppt/presentation.xml" not in names or len(infos) > 20000:
                raise Bad("Das ist keine PowerPoint-Datei (.pptx).")
            if any(n.lower().endswith((".bin",)) and "vba" in n.lower() for n in names):
                raise Bad("Die PowerPoint-Datei enthält Makros. Bitte ohne Makros speichern (.pptx).")
            parts = sorted(((m.group(1), int(m.group(2)), i) for i in infos
                            for m in [SLIDE.match(i.filename)] if m), key=lambda x: x[:2])
            if sum(1 for p in parts if p[0] == "slides") > MAX_SLIDES:
                raise Bad(f"Höchstens {MAX_SLIDES} Folien.")
            for where, _n, i in parts:
                with z.open(i) as f:                  # nicht der angegebenen Größe glauben
                    data = f.read(MAX_XML + 1)
                budget -= len(data)
                if len(data) > MAX_XML or budget < 0:
                    raise Bad("Die Folien sind ausgepackt zu groß.")
                (slides if where == "slides" else notes).append(_slide_text(data))
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError, ValueError) as e:
        raise Bad(f"Die PowerPoint-Datei ist nicht lesbar ({type(e).__name__}).")
    except Exception as e:                            # zlib.error und Verwandte
        if isinstance(e, Bad):
            raise
        raise Bad("Die PowerPoint-Datei ist nicht lesbar.")
    return {"slides": len(slides), "text": "\n".join(slides)[:MAX_SLIDE_TEXT], "notes": "\n".join(notes)[:MAX_SLIDE_TEXT]}


def about(name, path):
    """Was sich ein Eintrag über eine hochgeladene Datei merkt (entry_blob.info)."""
    if kind(name) == "html":
        with open(path, "rb") as f:
            return check_html(f.read(MAX_HTML + 1).decode("utf-8-sig", "replace"))
    if ext(name) == "pptx":
        got = read_pptx(path)
        return {"slides": got["slides"], "text": got["text"], "notes": bool(got["notes"].strip())}
    return {}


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
