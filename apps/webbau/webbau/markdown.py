"""Markdown eines Hilfeartikels → HTML der veröffentlichten Seite (RFC-0156 §8.2).

Eigene Darstellung, nichts Fertiges aus der Hilfe: erst wird ALLES escaped, dann
bekommen wenige Formen ihre Tags. Rohes HTML erscheint als Text, nie als Element.
Links nur http(s), auf einen Anker desselben Bausteins oder auf eine andere Seite
der Hilfe; Bilder nur die, die beim Veröffentlichen mitkopiert wurden.
"""
import html
import posixpath
import re
from urllib.parse import quote, unquote

esc = html.escape
CODE = re.compile(r"(`+)(.+?)\1")
IMAGE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
LINK = re.compile(r"\[([^\]]+)\]\(\s*<?([^)\s>]+)>?(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")


def heading(line):
    """(Ebene, Text) einer Überschrift, sonst None. Die Rauten am Ende nimmt Python weg, nicht
    das Muster: „\\s+(.+?)\\s*#*\\s*$“ rechnet bei n Leerzeichen n³ Schritte und hält dabei
    den ganzen Prozess an (CS 1360)."""
    m = HEADING.match(line)
    return (len(m.group(1)), m.group(2).rstrip().rstrip("#").rstrip() or "#") if m else None


FENCE = re.compile(r"^\s*(```+|~~~+)")
LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
RULE = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
TABLE_SEP = re.compile(r"^\s*+\|?\s*+:?-{3,}+:?\s*+(?:\|\s*+:?-{3,}+:?\s*+)*+\|?\s*+$")
DEPTH = 6


def slug(heading):
    """Der Anker, wie ihn die Hilfe, GitHub und Forgejo bilden."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower(), flags=re.UNICODE).replace(" ", "-")


def strip_title(md):
    """Ohne die erste Überschrift: sie ist die Überschrift des Bausteins."""
    lines = md.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1
    return "\n".join(lines[i + 1:] if i < len(lines) and heading(lines[i]) else lines).strip("\n")


class Writer:
    """prefix: vor jeden Anker (zwei Artikel auf einer Seite). shift: um so viel
    rutschen Überschriften nach unten. images: {Ziel im Text: {src, w, h}}.
    base: Wurzel der öffentlichen Hilfe oder "", source/path: wo der Text liegt."""

    def __init__(self, prefix="", shift=0, images=None, media="/img/", base="", source="", path=""):
        self.prefix, self.shift, self.images, self.media = prefix, shift, images or {}, media
        self.base, self.source, self.path = base, source, path

    def _image(self, m):
        alt, img = m.group(1).strip(), self.images.get(m.group(2))
        if not img:
            return f"[Bild: {esc(alt)}]" if alt else ""
        size = f' width="{int(img["w"])}" height="{int(img["h"])}"'
        return f'<img src="{esc(self.media + img["src"])}" alt="{esc(alt)}"{size} loading="lazy" decoding="async">'

    def _href(self, t):
        """Die Adresse eines Links oder "" -- dann bleibt nur der Text."""
        if re.match(r"^https?://[^\s\"'<>\\]+$", t, re.I):
            return t
        if t.startswith("#"):
            return "#" + self.prefix + quote(unquote(t[1:]))
        if re.match(r"^[a-z][a-z0-9+.-]*:", t, re.I) or t.startswith("/") or not self.base:
            return ""
        path, _, frag = t.partition("#")
        if not path.endswith(".md"):
            return ""
        rel = posixpath.normpath(posixpath.join(posixpath.dirname(self.path), unquote(path)))
        if rel.startswith(".."):
            return ""
        return f"{self.base}/p/{quote(self.source)}/{quote(rel)}" + (f"#{quote(unquote(frag))}" if frag else "")

    def inline(self, text):
        kept = []

        def keep(markup):
            kept.append(markup)
            return f"\x00{len(kept) - 1}\x00"

        def link(m):
            href = self._href(m.group(2))
            if not href:
                return m.group(1)
            out = "" if href.startswith("#") else ' rel="noopener"'
            return keep(f'<a href="{esc(href)}"{out}>') + m.group(1) + keep("</a>")

        s = CODE.sub(lambda m: keep(f"<code>{esc(m.group(2).strip(), quote=False)}</code>"), text.replace("\x00", ""))
        s = LINK.sub(link, IMAGE.sub(lambda m: keep(self._image(m)), s))
        s = esc(s, quote=False)
        s = ITALIC.sub(r"<em>\1</em>", BOLD.sub(r"<strong>\1</strong>", s))
        for _ in range(3):              # ein Bild oder Code in einem Link
            s = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], s)
        return s

    @staticmethod
    def _cells(line):
        line = line.strip()
        line = line[1:] if line.startswith("|") else line
        line = line[:-1] if line.endswith("|") and not line.endswith("\\|") else line
        return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]

    def _list(self, lines, i, depth):
        """(HTML, nächste Zeile) einer Liste samt eingerückter Unterlisten."""
        first = LIST.match(lines[i])
        indent, ordered = len(first.group(1)), first.group(2)[0].isdigit()
        items, sub = [], []

        def close():
            if sub and items:
                items[-1] += self.blocks("\n".join(sub), depth + 1)
            sub.clear()

        while i < len(lines):
            m = LIST.match(lines[i])
            deep = len(lines[i]) - len(lines[i].lstrip())
            if m and len(m.group(1)) <= indent + 1:
                if len(m.group(1)) < indent or m.group(2)[0].isdigit() != ordered:
                    break
                close()
                items.append(self.inline(m.group(3)))
            elif lines[i].strip() and deep > indent + 1:
                if m or sub:
                    sub.append(lines[i][indent + 2:])
                else:
                    items[-1] += " " + self.inline(lines[i].strip())
            elif not lines[i].strip() and i + 1 < len(lines) and (
                    LIST.match(lines[i + 1]) or lines[i + 1].startswith(" " * (indent + 2))):
                if sub:
                    sub.append("")
            else:
                break
            i += 1
        close()
        tag = "ol" if ordered else "ul"
        return f"<{tag}>" + "".join(f"<li>{x}</li>" for x in items) + f"</{tag}>", i

    def blocks(self, md, depth=0):
        lines = md.replace("\r\n", "\n").split("\n")
        out, para, i = [], [], 0

        def flush():
            if para:
                out.append("<p>" + self.inline(" ".join(para)) + "</p>")
                para.clear()

        while i < len(lines):
            line = lines[i]
            fence = FENCE.match(line)
            if fence:
                flush()
                buf, mark = [], fence.group(1)
                i += 1
                while i < len(lines) and not lines[i].strip().startswith(mark):
                    buf.append(lines[i])
                    i += 1
                out.append("<pre><code>" + esc("\n".join(buf), quote=False) + "</code></pre>")
                i += 1
                continue
            m = heading(line)
            if m:
                flush()
                n = min(6, m[0] + self.shift)
                out.append(f'<h{n} id="{esc(self.prefix + slug(m[1]))}">{self.inline(m[1])}</h{n}>')
            elif not line.strip():
                flush()
            elif RULE.match(line):
                flush()
                out.append("<hr>")
            elif line.lstrip().startswith(">"):
                flush()
                buf = []
                while i < len(lines) and lines[i].lstrip().startswith(">"):
                    buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                inner = self.blocks("\n".join(buf), depth + 1) if depth < DEPTH else esc("\n".join(buf))
                out.append(f"<blockquote>{inner}</blockquote>")
                continue
            elif "|" in line and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]) and "|" in lines[i + 1]:
                flush()
                head, rows = self._cells(line), []
                i += 2
                while i < len(lines) and "|" in lines[i] and lines[i].strip():
                    rows.append(self._cells(lines[i]))
                    i += 1
                out.append('<div class="wb-art-tab"><table><thead><tr>' + "".join(f"<th>{self.inline(c)}</th>" for c in head)
                           + "</tr></thead><tbody>" + "".join(
                               "<tr>" + "".join(f"<td>{self.inline(c)}</td>" for c in r) + "</tr>" for r in rows)
                           + "</tbody></table></div>")
                continue
            elif LIST.match(line) and depth < DEPTH and not para:
                markup, i = self._list(lines, i, depth)
                out.append(markup)
                continue
            else:
                para.append(line.strip())
            i += 1
        flush()
        return "\n".join(out)
