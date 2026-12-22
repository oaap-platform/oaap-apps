"""Figuren prüfen (RFC-0157 §10): eine SVG ist Programmcode, bis das Gegenteil feststeht.

Erlaubt ist nur, was auf der Liste steht: Zeichenelemente und ihre Attribute. Alles andere
wird mit seinem Namen abgelehnt, nichts wird still entfernt -- wer die Figur schickt, soll
wissen, was daran nicht ging. Gespeichert werden die Bytes, wie sie kamen.
"""
import re
from xml.parsers import expat

MAX_SVG = 512 * 1024
MAX_IMAGE = 1024 * 1024
MAX_ELEMENTS = 20000
SVG_NS = "http://www.w3.org/2000/svg"

ELEMENTS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "defs",
            "linearGradient", "radialGradient", "stop", "clipPath", "title", "desc"}
ATTRS = {"id", "class", "d", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "width",
         "height", "points", "transform", "viewBox", "preserveAspectRatio", "version", "role", "aria-label",
         "aria-hidden", "fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-linecap",
         "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "stroke-opacity",
         "opacity", "color", "display", "visibility", "clip-path", "clip-rule", "clipPathUnits", "offset",
         "stop-color", "stop-opacity", "gradientUnits", "gradientTransform", "spreadMethod", "vector-effect",
         "paint-order", "pathLength", "shape-rendering"}
LOCAL_REF = re.compile(r"url\(\s*[\"']?#[A-Za-z_][\w.-]*[\"']?\s*\)")


class Refused(ValueError):
    pass


def check_svg(data):
    if len(data) > MAX_SVG:
        raise Refused(f"Die SVG ist größer als {MAX_SVG // 1024} KB.")
    state = {"n": 0, "root": None}

    def no(what):
        raise Refused(f"Nicht erlaubt: {what}.")

    def start(name, attrs):
        ns, _, tag = name.rpartition("|")
        if state["root"] is None:
            state["root"] = tag
            if tag != "svg" or ns != SVG_NS:
                raise Refused("Das ist keine SVG (Wurzelelement svg mit seinem Namensraum).")
        if ns != SVG_NS or tag not in ELEMENTS:
            no(f"Element <{tag[:40]}>")
        state["n"] += 1
        if state["n"] > MAX_ELEMENTS:
            raise Refused(f"Mehr als {MAX_ELEMENTS} Elemente.")
        for k, v in attrs.items():
            if k not in ATTRS:
                no(f"Attribut {k.rpartition('|')[2][:40]} an <{tag}>")
            rest = LOCAL_REF.sub("", v).lower()
            if "url(" in rest or "://" in rest or "javascript:" in rest or "data:" in rest or "\\" in rest:
                no(f"Verweis nach außen in {k} an <{tag}>")

    p = expat.ParserCreate(namespace_separator="|")
    p.StartElementHandler = start
    p.StartDoctypeDeclHandler = lambda *a: no("DOCTYPE")
    p.EntityDeclHandler = lambda *a: no("eine Entität")
    p.ProcessingInstructionHandler = lambda target, data: no(f"Verarbeitungsanweisung {target[:40]}")
    try:
        p.Parse(data, True)
    except expat.ExpatError as e:
        raise Refused(f"Kein gültiges XML ({e}).") from None


def check(data):
    """Prüft eine Figur und gibt ihren Typ zurück; Refused mit einem Satz sonst."""
    if not data:
        raise Refused("Leer.")
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        kind = "image/png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = "image/webp"
    else:
        check_svg(data)
        return "image/svg+xml"
    if len(data) > MAX_IMAGE:
        raise Refused(f"Das Bild ist größer als {MAX_IMAGE // 1024} KB.")
    return kind
