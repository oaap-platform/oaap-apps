"""Markdown → HTML für Beschreibungen und Release-Notizen (RFC-0077 §8).

Aus apps/help/render.py entstanden (RFC-0078 §9, §11); seit 0.7.0 eigenständig (§17):
verschachtelte Listen, Bilder des Eintrags, ```mermaid und ```svg als Platzhalter,
die lib/mdview zeichnet (ohne Skript bleibt der Quelltext stehen).

Erst wird ALLES escaped, dann bekommen wenige Formen ihre Tags:
Überschriften, Absätze, Listen, Zitate, Tabellen, Codeblöcke, `code`,
**fett**, *kursiv*, Links. Rohes HTML aus einer Quelle erscheint als Text,
nie als Element (M7). Links: http(s) nach außen mit rel=noopener,
relative Links auf ein anderes Dokument derselben Quelle zeigen auf dessen
Leseseite, alles andere (javascript:, data: …) wird zu Text.
"""
import html
import posixpath
import re
from urllib.parse import quote



def slug(heading):
    """Der Anker wie bei GitHub: klein, Leerzeichen zu Bindestrich, Satzzeichen weg."""
    s = heading.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE)
    return s.replace(" ", "-")

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")


def heading(line):
    """(Ebene, Text) einer Überschrift, sonst None. Die Rauten am Ende nimmt Python weg, nicht
    das Muster: „\\s+(.+?)\\s*#*\\s*$“ rechnet bei n Leerzeichen n³ Schritte und hält dabei
    den ganzen Prozess an (CS 1360)."""
    m = HEADING.match(line)
    return (len(m.group(1)), m.group(2).rstrip().rstrip("#").rstrip() or "#") if m else None


ULIST = re.compile(r"^(\s*)[-*+]\s+(.*)$")
OLIST = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
TABLE_SEP = re.compile(r"^\s*+\|?\s*+:?-{3,}+:?\s*+(?:\|\s*+:?-{3,}+:?\s*+)*+\|?\s*+$")


def _link(label, target, doc_path, link_for):
    t = html.unescape(target)
    if re.match(r"^https?://", t, re.I):
        return (f'<a href="{html.escape(t, quote=True)}" rel="noopener noreferrer" '
                f'target="_blank">{label}</a>')
    if t.startswith("#"):
        return f'<a href="{html.escape(t, quote=True)}">{label}</a>'
    if re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I):
        return label                           # javascript:, data:, mailto: … nicht
    path, _, frag = t.partition("#")
    if path.endswith(".md") and doc_path is not None:
        rel = posixpath.normpath(posixpath.join(posixpath.dirname(doc_path), path))
        if not rel.startswith(".."):
            href = link_for(rel) + (("#" + quote(frag)) if frag else "")
            return f'<a href="{html.escape(href, quote=True)}">{label}</a>'
    return label


def _image(alt, target, image_for):
    """Nur Bilder des Eintrags selbst; ein fremdes wird zum Verweis und nie geladen."""
    t = html.unescape(target)
    src = image_for(t) if image_for else None
    if src:
        return (f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(html.unescape(alt), quote=True)}" '
                'loading="lazy">')
    if re.match(r"^https?://", t, re.I):
        return _link(alt or html.escape(t), target, None, None)
    return alt


def inline(text, doc_path=None, link_for=lambda p: "#", image_for=None):
    codes = []

    def keep(m):
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = INLINE_CODE.sub(keep, html.escape(re.sub(r"[\x00\x01]", "", text), quote=False))
    done = []

    def aside(tag):                            # fertiges HTML beiseite: keine weitere Regel greift hinein
        done.append(tag)
        return f"\x01{len(done) - 1}\x01"

    def plain(t):                              # in Attributen steht Code als Text, nie als Element (CS 1299)
        return re.sub(r"\x00(\d+)\x00", lambda m: "`" + codes[int(m.group(1))][6:-7] + "`",
                      re.sub(r"\x01\d+\x01", "", t))

    def link(m):                               # das öffnende Tag beiseite: Fett und Kursiv greifen nie in die Adresse
        h = _link(m.group(1), plain(m.group(2)), doc_path, link_for)
        i = h.index(">") + 1 if h.startswith("<a ") else 0
        return (aside(h[:i]) if i else "") + h[i:]

    s = IMAGE.sub(lambda m: aside(_image(plain(m.group(1)), plain(m.group(2)), image_for)), s)
    s = LINK.sub(link, s)
    s = BOLD.sub(r"<strong>\1</strong>", s)
    s = ITALIC.sub(r"<em>\1</em>", s)
    s = re.sub(r"\x01(\d+)\x01", lambda m: done[int(m.group(1))], s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


def _list(items, il):
    """[(Einrückung, geordnet?, Text)] -> verschachtelte Listen."""
    out, stack = [], []                        # stack: (Einrückung, Tag)
    for ind, ordered, text in items:
        tag = "ol" if ordered else "ul"
        while len(stack) > 1 and ind < stack[-1][0]:
            out.append(f"</li></{stack.pop()[1]}>")
        if not stack or ind > stack[-1][0] + 1:
            out.append(f"<{tag}><li>")
            stack.append((ind, tag))
        elif stack[-1][1] != tag:
            out.append(f"</li></{stack.pop()[1]}><{tag}><li>")
            stack.append((ind, tag))
        else:
            out.append("</li><li>")
        out.append(il(text))
    while stack:
        out.append(f"</li></{stack.pop()[1]}>")
    return "".join(out)


def to_html(md, doc_path=None, link_for=lambda p: "#", image_for=None):
    lines = md.replace("\r\n", "\n").split("\n")
    out, i, para = [], 0, []
    il = lambda t: inline(t, doc_path, link_for, image_for)  # noqa: E731

    def flush():
        if para:
            out.append("<p>" + il(" ".join(para)) + "</p>")
            para.clear()

    while i < len(lines):
        line = lines[i]
        if re.match(r"^\s*(```|~~~)", line):
            flush()
            fence = line.strip()[:3]
            lang = line.strip()[3:].strip()
            buf = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                buf.append(lines[i])
                i += 1
            cls = f' class="lang-{html.escape(lang, quote=True)}"' if re.fullmatch(r"[\w-]+", lang or "") else ""
            pre = f"<pre><code{cls}>" + html.escape("\n".join(buf), quote=False) + "</code></pre>"
            if lang.lower() in ("mermaid", "svg"):
                pre = (f'<div class="{lang.lower()}-src" data-src="{html.escape(chr(10).join(buf), quote=True)}">'
                       f"{pre}</div>")
            out.append(pre)
            i += 1
            continue
        m = heading(line)
        if m:
            flush()
            n, text = m
            out.append(f'<h{n} id="{html.escape(slug(text), quote=True)}">{il(text)}</h{n}>')
            i += 1
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        if re.match(r"^\s*(-{3,}|\*{3,})\s*$", line):
            flush()
            out.append("<hr>")
            i += 1
            continue
        if line.lstrip().startswith(">"):
            flush()
            buf = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote>" + to_html("\n".join(buf), doc_path, link_for, image_for) + "</blockquote>")
            continue
        if "|" in line and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
            flush()
            head = _cells(line)
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            t = ["<table><thead><tr>" + "".join(f"<th>{il(c)}</th>" for c in head) + "</tr></thead><tbody>"]
            t += ["<tr>" + "".join(f"<td>{il(c)}</td>" for c in r) + "</tr>" for r in rows]
            out.append("".join(t) + "</tbody></table>")
            continue
        if ULIST.match(line) or OLIST.match(line):
            flush()
            items = []
            while i < len(lines):
                mm = ULIST.match(lines[i]) or OLIST.match(lines[i])
                if mm:
                    n = len(mm.group(1).expandtabs(4))
                    if items and n <= items[0][0] and bool(OLIST.match(lines[i])) != items[0][1]:
                        break                  # auf der obersten Ebene beginnt eine andere Liste
                    items.append([n, bool(OLIST.match(lines[i])), mm.group(2)])
                elif lines[i].startswith(("  ", "\t")) and lines[i].strip() and items:
                    items[-1][2] += " " + lines[i].strip()
                else:
                    break
                i += 1
            out.append(_list(items, il))
            continue
        para.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)
