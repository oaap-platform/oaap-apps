"""Markdown → HTML für die Leseseite (RFC-0078 §9, §11).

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

from index import IMAGE, image_path, slug

INLINE_CODE = re.compile(r"`([^`]+)`")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
YOUTUBE = re.compile(r"https://(?:(?:www\.|m\.)?youtube\.com/(?:watch\?(?:[\w=&%.-]{0,200}&)?v=|embed/|shorts/)|youtu\.be/|"
                     r"www\.youtube-nocookie\.com/embed/)([A-Za-z0-9_-]{11})(?:[?&#][^\s]*)?")
VIDEO_MARK = '<figure class="video">'     # aus dem Text kann das nie kommen: dort ist jedes < escaped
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


def _video(text):
    """Ein Absatz, der nur `![Titel](YouTube-Adresse)` ist: eine Fläche zum Anklicken. Geladen wird
    erst nach dem Klick (video.js); ohne Skript bleibt der Link (RFC-0156 §6.1). Sonst None."""
    m = IMAGE.fullmatch(text.strip())
    v = YOUTUBE.fullmatch(m.group(2)) if m else None
    if not v:
        return None
    vid, title = v.group(1), html.escape(m.group(1).strip() or "Video", quote=True)
    return (f'{VIDEO_MARK}<button type="button" data-yt="{vid}" data-title="{title}">'
            f'<span class="play" aria-hidden="true">▶</span><span>Video abspielen: {title}</span></button>'
            f'<figcaption>Erst beim Abspielen verbindet sich Ihr Browser mit YouTube (Google). '
            f'<a href="https://www.youtube.com/watch?v={vid}" rel="noopener noreferrer" target="_blank">Bei YouTube öffnen</a>'
            f'</figcaption></figure>')


def _image(alt, target, doc_path, image_for):
    """Ein Bild der eigenen Quelle als <img>. Eine fremde Adresse wird nie
    geladen (sie erführe, wer liest): dort steht ein Link (RFC-0156 §6)."""
    t = html.unescape(target).strip("<>")
    word = "Video" if YOUTUBE.fullmatch(t) else "Bild"
    label = f"{word}: {alt}" if alt.strip() else word
    if re.match(r"^https?://", t, re.I):
        return (f'<a href="{html.escape(t, quote=True)}" rel="noopener noreferrer" '
                f'target="_blank">{label}</a>')
    path = image_path(t, doc_path) if doc_path is not None else None
    src = image_for(path) if path and image_for else None
    if not src:
        return f"[{label}]"
    return (f'<img src="{html.escape(src, quote=True)}" '
            f'alt="{html.escape(html.unescape(alt), quote=True)}" loading="lazy">')


def inline(text, doc_path=None, link_for=lambda p: "#", image_for=None):
    """`image_for(Pfad)` nennt die Adresse eines Bildes, das es gibt, sonst None."""
    codes = []

    def stash(markup):
        codes.append(markup)
        return f"\x00{len(codes) - 1}\x00"

    def keep(m):
        return stash(f"<code>{m.group(1)}</code>")


    def plain(t):                              # in Attributen steht Code als Text, nie als Element (CS 1299)
        def back(m):
            c = codes[int(m.group(1))]
            return "`" + c[6:-7] + "`" if c.startswith("<code>") else ""
        return re.sub(r"\x00(\d+)\x00", back, t)

    def link(m):                               # das öffnende Tag beiseite: Fett und Kursiv greifen nie in die Adresse
        h = _link(m.group(1), plain(m.group(2)), doc_path, link_for)
        i = h.index(">") + 1 if h.startswith("<a ") else 0
        return (stash(h[:i]) if i else "") + h[i:]

    s = INLINE_CODE.sub(keep, html.escape(text.replace("\x00", ""), quote=False))
    s = IMAGE.sub(lambda m: stash(_image(re.sub(r"\x00\d+\x00", "", m.group(1)), plain(m.group(2)),
                                         doc_path, image_for)), s)
    s = LINK.sub(link, s)
    s = BOLD.sub(r"<strong>\1</strong>", s)
    s = ITALIC.sub(r"<em>\1</em>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def _cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)]


MAX_QUOTE = 20          # so tief dürfen Zitate ineinander stehen; was tiefer steht, bleibt auf dieser Ebene


def to_html(md, doc_path=None, link_for=lambda p: "#", image_for=None, deep=1):
    lines = md.replace("\r\n", "\n").split("\n")
    out, i, para = [], 0, []
    il = lambda t: inline(t, doc_path, link_for, image_for)  # noqa: E731

    def flush():
        if para:
            text = " ".join(para)
            out.append(_video(text) or "<p>" + il(text) + "</p>")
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
            out.append(f"<pre><code{cls}>" + html.escape("\n".join(buf), quote=False) + "</code></pre>")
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
                buf.append(re.sub(r"^\s*>\s?" if deep < MAX_QUOTE else r"^[\s>]+", "", lines[i]))
                i += 1
            out.append("<blockquote>" + to_html("\n".join(buf), doc_path, link_for, image_for, deep + 1) + "</blockquote>")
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
            ordered = bool(OLIST.match(line))
            tag = "ol" if ordered else "ul"
            items = []
            while i < len(lines):
                mm = (OLIST if ordered else ULIST).match(lines[i])
                if mm:
                    items.append(mm.group(2))
                elif lines[i].startswith(("  ", "\t")) and lines[i].strip() and items:
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{il(x)}</li>" for x in items) + f"</{tag}>")
            continue
        para.append(line.strip())
        i += 1
    flush()
    return "\n".join(out)
