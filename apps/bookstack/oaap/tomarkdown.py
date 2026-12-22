"""HTML aus BookStacks visuellem Editor -> Markdown, nur wenn nichts verloren geht (RFC-0157 §14 W2).

Wer eine Markdown-Seite im visuellen Editor speichert, macht HTML daraus. Damit
die Ablage solche Seiten weiter bearbeiten kann, übersetzt dieses Modul sie
zurück. Es kennt eine kurze Liste einfacher Elemente. Alles andere (Tabellen,
Hinweiskästen, Farben, Ausrichtung, Zeichnungen, Bildgrößen ...) führt zu
`NotSimple` mit einem Wort dafür: die Seite bleibt dann HTML und nur lesbar,
statt dass ein Schreiben die Gestaltung still entfernt.
"""
import re
from html.parser import HTMLParser

VOID = {"br", "hr", "img"}
HEADS = {f"h{i}": i for i in range(1, 7)}
INLINE = {"strong": "**", "b": "**", "em": "*", "i": "*", "s": "~~", "del": "~~"}
ALLOWED = set(HEADS) | set(INLINE) | VOID | {"p", "a", "code", "pre", "blockquote", "ul", "ol", "li", "span"}
WORDS = {"table": "eine Tabelle", "div": "einen Kasten oder eine Zeichnung", "details": "einen Klappbereich",
         "iframe": "einen eingebetteten Inhalt", "u": "Unterstreichung", "input": "eine Aufgabenliste",
         "sup": "Hochstellung", "sub": "Tiefstellung", "video": "ein Video"}
WS = re.compile(r"[ \t\r\n\f]+")


class NotSimple(ValueError):
    """Was die Seite enthält und Markdown nicht (sicher) wiedergibt."""


class Node:
    def __init__(self, tag, attrs=()):
        self.tag, self.attrs, self.kids = tag, dict(attrs), []


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED:
            raise NotSimple(WORDS.get(tag, f"das Element <{tag}>"))
        node = Node(tag, _attrs(tag, attrs))
        self.stack[-1].kids.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if self.stack[-1].tag != tag:
            raise NotSimple("unsauber verschachteltes HTML")
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1].kids.append(data)

    def handle_comment(self, data):
        raise NotSimple("einen versteckten Kommentar")


def _attrs(tag, attrs):
    """Nur Angaben, die Markdown trägt. BookStacks eigene Sprungmarken entstehen neu."""
    out = {}
    for k, v in attrs:
        v = v or ""
        if k == "id":
            if not v.startswith("bkmrk"):
                raise NotSimple("eine eigene Sprungmarke")
        elif (tag, k) in (("a", "href"), ("img", "src"), ("img", "alt")):
            out[k] = v
        elif tag == "code" and k == "class" and re.fullmatch(r"language-[A-Za-z0-9+#-]+", v):
            out["lang"] = v[len("language-"):]
        elif v or k not in ("alt", "title"):
            raise NotSimple({"style": "eigene Formatierung (Farbe, Größe, Ausrichtung)",
                             "class": "eine besondere Darstellung (z. B. Hinweiskasten)",
                             "target": "einen Link, der ein neues Fenster öffnet"}.get(
                                 k, f"die Angabe {k} an <{tag}>"))
    return out


def _esc(text):
    text = re.sub(r"([\\`*_\[\]<>])", r"\\\1", text)
    text = text.replace("~~", "\\~\\~")
    return re.sub(r"&(?=#?\w+;)", "&amp;", text)


def _line_start(text):
    """Was am Zeilenanfang etwas anderes bedeuten würde."""
    text = re.sub(r"^(#{1,6})(?=\s|$)", r"\\\1", text)
    text = re.sub(r"^([-+=~|:])", r"\\\1", text)
    return re.sub(r"^(\d{1,9})([.)])(?=\s|$)", r"\1\\\2", text)


def _is_punct(c):
    return bool(c) and not c.isalnum() and not c.isspace()


def _url(u):
    if re.search(r"[<>\n\r]", u):
        raise NotSimple("eine ungewöhnliche Adresse")
    return f"<{u}>" if re.search(r"[\s()\\]", u) or not u else u


def _inline(kids):
    """Inline-Inhalt als Text; Umbrüche (<br>) als Zeilenende mit Rückstrich."""
    parts = []            # (text, marke oder "")
    for k in kids:
        if isinstance(k, str):
            parts.append((_esc(WS.sub(" ", k)), ""))
        elif k.tag == "br":
            parts.append(("\\\n", ""))
        elif k.tag == "span":
            if _raw(k).strip():
                parts.append((_inline(k.kids), ""))
        elif k.tag == "img":
            parts.append((f"![{_esc(k.attrs.get('alt', ''))}]({_url(k.attrs.get('src', ''))})", ""))
        elif k.tag == "code":
            raw = _raw(k)
            if not raw.strip() or "\n" in raw or raw != raw.strip():
                raise NotSimple("Programmtext mit Leerraum am Rand")
            f = "`" * (1 + max([len(x) for x in re.findall(r"`+", raw)] or [0]))
            pad = " " if raw[0] == "`" or raw[-1] == "`" else ""
            parts.append((f + pad + raw + pad + f, ""))
        elif k.tag == "a":
            if "href" not in k.attrs:
                if _raw(k).strip():
                    raise NotSimple("eine Sprungmarke mit Text")
                continue          # nur BookStacks Marke, ohne Inhalt
            inner = _inline(k.kids)
            if not inner.strip():
                raise NotSimple("einen Link ohne Text")
            parts.append((f"[{inner}]({_url(k.attrs['href'])})", ""))
        elif k.tag in INLINE:
            inner = _inline(k.kids)
            core = inner.strip(" ")
            if not core:
                parts.append((inner, ""))
                continue
            # Leerraum am Rand gehört in Markdown vor bzw. hinter die Marken
            parts.append((inner[:len(inner) - len(inner.lstrip(" "))], ""))
            parts.append((core, INLINE[k.tag]))
            parts.append((inner[len(inner.rstrip(" ")):], ""))
        else:
            raise NotSimple(f"<{k.tag}> mitten im Text")
    parts = [p for p in parts if p[0]]
    out = ""
    for i, (text, mark) in enumerate(parts):
        if mark:
            before = out[-1:]
            after = parts[i + 1][0][:1] if i + 1 < len(parts) and not parts[i + 1][1] else \
                ("*" if i + 1 < len(parts) else "")
            # CommonMark: eine Marke öffnet/schließt nur an solchen Rändern
            if text[0].isspace() or text[-1].isspace() or before == mark[0] or after == mark[0] \
                    or text[0] == mark[0] or text[-1] == mark[0] \
                    or (_is_punct(text[0]) and before and before.isalnum()) \
                    or (_is_punct(text[-1]) and after and after.isalnum()):
                raise NotSimple("Hervorhebungen, die Markdown so nicht trennt")
            text = mark + text + mark
        out += text
    return re.sub(r"(?<!\\) +", " ", out)


def _raw(node):
    return "".join(k if isinstance(k, str) else ("\n" if k.tag == "br" else _raw(k)) for k in node.kids)


def _para(kids):
    text = _inline(kids).strip(" ")
    while text.endswith("\\\n"):
        text = text[:-2].rstrip(" ")
    lines = [_line_start(ln.strip(" ")) for ln in text.split("\n")]
    if any(ln in ("", "\\") for ln in lines[:-1]):
        raise NotSimple("mehrere Zeilenumbrüche hintereinander")
    return "\n".join(lines) if text.strip() else ""


def _list(node, tight=True):
    out, n = [], 0
    for li in node.kids:
        if isinstance(li, str):
            if li.strip():
                raise NotSimple("Text zwischen Listenpunkten")
            continue
        if li.tag != "li":
            raise NotSimple("eine ungewöhnliche Liste")
        n += 1
        head = [k for k in li.kids if isinstance(k, str) or k.tag not in ("ul", "ol")]
        subs = [k for k in li.kids if not isinstance(k, str) and k.tag in ("ul", "ol")]
        if subs and any(not isinstance(k, str) or k.strip() for k in li.kids[li.kids.index(subs[0]):]
                        if k not in subs):
            raise NotSimple("Text nach einer Unterliste")
        if len(subs) > 1:
            raise NotSimple("mehrere Unterlisten in einem Punkt")
        mark = "- " if node.tag == "ul" else f"{n}. "
        body = _para(head)
        if not body:
            raise NotSimple("einen leeren Listenpunkt")
        lines = body.split("\n") + (_list(subs[0]).split("\n") if subs else [])
        pad = " " * len(mark)
        out.append(mark + ("\n" + pad).join(lines))
    if not out:
        raise NotSimple("eine leere Liste")
    return "\n".join(out)


def _blocks(kids):
    out, last = [], ""
    for k in kids:
        if isinstance(k, str):
            if k.strip():
                raise NotSimple("Text außerhalb eines Absatzes")
            continue
        if k.tag == "p":
            b = _para(k.kids)
            if not b.replace("\xa0", "").strip():
                continue          # leerer Absatz: Abstand, kein Inhalt
        elif k.tag in HEADS:
            b = _inline(k.kids).strip()
            if "\n" in b:
                raise NotSimple("eine Überschrift über mehrere Zeilen")
            if not b.replace("\xa0", ""):
                continue
            b = "#" * HEADS[k.tag] + " " + re.sub(r"(#+)$", r"\\\1", b)
        elif k.tag == "hr":
            b = "---"
        elif k.tag == "pre":
            code = k.kids[0] if len(k.kids) == 1 and not isinstance(k.kids[0], str) else k
            if (code is not k and code.tag != "code") or any(not isinstance(x, str) for x in code.kids):
                raise NotSimple("gestalteten Programmtext")
            raw = _raw(code)
            f = "`" * max(3, 1 + max([len(x) for x in re.findall(r"`+", raw)] or [0]))
            b = f + code.attrs.get("lang", "") + "\n" + raw.rstrip("\n") + "\n" + f
        elif k.tag == "blockquote":
            inner = _blocks(k.kids)
            if not inner:
                continue
            if last == "blockquote":
                raise NotSimple("zwei Zitate direkt hintereinander")
            b = "\n".join(("> " + ln) if ln else ">" for ln in inner.split("\n"))
        elif k.tag in ("ul", "ol"):
            if last == k.tag:
                raise NotSimple("zwei Listen direkt hintereinander")
            b = _list(k)
        else:
            raise NotSimple(f"<{k.tag}> außerhalb eines Absatzes")
        out.append(b)
        last = k.tag
    return "\n\n".join(out)


def convert(html):
    """Markdown zu diesem HTML, oder NotSimple mit dem Grund."""
    p = _Tree()
    p.feed(html or "")
    p.close()
    if len(p.stack) != 1:
        raise NotSimple("unvollständiges HTML")
    text = _blocks(p.root.kids)
    return text + "\n" if text else ""
